"""Estrategias de optimización determinista para asignar compras."""
from decimal import Decimal

from src.domain.models import AllocationItem, NormalizedQuoteItem, PurchaseRequestItem


class MinCostSplitStrategy:
    """Minimiza costo SIN IGV con programación dinámica y presentaciones enteras."""

    def optimize(
        self,
        requests: list[PurchaseRequestItem],
        quotes: list[NormalizedQuoteItem],
    ) -> dict[str, list[AllocationItem]]:
        """Calcula una asignación global por producto respetando stock y empaques."""
        result: dict[str, list[AllocationItem]] = {}
        for request in requests:
            candidates = [q for q in quotes if q.product_code == request.code]
            result[request.code] = self._optimize_product(request, candidates)
        return result

    def _optimize_product(
        self,
        request: PurchaseRequestItem,
        candidates: list[NormalizedQuoteItem],
    ) -> list[AllocationItem]:
        demand = request.quantity
        if not candidates:
            return []

        max_quantity = demand
        for quote in candidates:
            units = quote.units_per_presentation
            stock_units = quote.stock_available
            available = stock_units if stock_units is not None else demand
            max_quantity = max(max_quantity, demand + units)

        # Estado DP: cantidad real acumulada -> (costo, asignaciones parciales).
        dp: dict[int, tuple[Decimal, list[tuple[NormalizedQuoteItem, int]]]] = {
            0: (Decimal("0"), [])
        }
        for quote in candidates:
            unit_count = quote.units_per_presentation
            available = quote.stock_available if quote.stock_available is not None else demand * 2
            max_packages = available // unit_count if quote.indivisible else available
            if available < 0:
                max_packages = 0

            new_dp = dict(dp)
            unit_price = quote.normalized_unit_price()
            package_cost = unit_price * Decimal(unit_count)
            for quantity, (cost, path) in dp.items():
                for packages in range(1, max_packages + 1):
                    added = packages * unit_count
                    next_quantity = quantity + added
                    if next_quantity > demand + unit_count:
                        break
                    next_cost = cost + package_cost * Decimal(packages)
                    next_path = path + [(quote, packages)]
                    current = new_dp.get(next_quantity)
                    if current is None or next_cost < current[0]:
                        new_dp[next_quantity] = (next_cost, next_path)
                    # La transición anterior compara por cantidad, no por mínimo greedy.
            dp = new_dp

        feasible = [
            (quantity, cost, path)
            for quantity, (cost, path) in dp.items()
            if quantity >= demand
        ]
        if not feasible:
            return []
        _quantity, cost, path = min(feasible, key=lambda row: (row[1], row[0] - demand))

        allocations: list[AllocationItem] = []
        for quote, presentations in path:
            quantity_base = presentations * quote.units_per_presentation
            presentation_cost = quote.normalized_unit_price() * Decimal(quantity_base)
            allocations.append(AllocationItem(
                supplier_code=quote.supplier_code,
                product_code=quote.product_code,
                presentation_name=quote.sale_unit,
                presentations=presentations,
                units_per_presentation=quote.units_per_presentation,
                quantity_base=quantity_base,
                unit_price_ex_igv=quote.normalized_unit_price(),
                presentation_cost_ex_igv=presentation_cost.quantize(Decimal("0.01")),
            ))
        return allocations
