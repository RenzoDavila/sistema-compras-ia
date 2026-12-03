"""Estrategias de optimización determinista para asignar compras."""
from decimal import Decimal

from src.domain.models import (
    AllocationItem,
    InsufficientStockError,
    NormalizedQuoteItem,
    PurchaseRequestItem,
    money,
)


class MinCostSplitStrategy:
    """Minimiza costo SIN IGV con programación dinámica y presentaciones enteras."""

    def optimize(
        self,
        requests: list[PurchaseRequestItem],
        quotes: list[NormalizedQuoteItem],
    ) -> dict[str, list[AllocationItem]]:
        """Calcula una asignación óptima por producto respetando stock y empaques."""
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
            raise InsufficientStockError(
                f"No hay ofertas válidas para {request.code} ({request.name})."
            )

        options: list[tuple[NormalizedQuoteItem, int, int, Decimal, str]] = []
        total_capacity = 0
        for quote in candidates:
            if quote.indivisible:
                step_units = quote.units_per_presentation
                step_cost = quote.normalized_presentation_price()
                pres_name = quote.sale_unit
            else:
                step_units = 1
                step_cost = quote.normalized_unit_price()
                pres_name = request.base_unit if quote.units_per_presentation > 1 else quote.sale_unit

            needed_steps = (demand + step_units - 1) // step_units
            if quote.stock_available is None:
                max_steps = needed_steps
            else:
                max_steps = min(quote.stock_available // step_units, needed_steps)

            if max_steps > 0:
                options.append((quote, step_units, max_steps, step_cost, pres_name))
                total_capacity += max_steps * step_units

        if total_capacity < demand:
            raise InsufficientStockError(
                f"Stock insuficiente para {request.code} ({request.name}): "
                f"requerido {demand} {request.base_unit}, disponible {total_capacity}."
            )

        # Estado DP: cantidad base acumulada -> (costo SIN IGV, asignaciones parciales).
        dp: dict[int, tuple[Decimal, list[tuple[NormalizedQuoteItem, int, int, Decimal, str]]]] = {
            0: (Decimal("0"), [])
        }
        for quote, step_units, max_steps, step_cost, pres_name in options:
            new_dp = dict(dp)
            for quantity, (cost, path) in dp.items():
                if quantity >= demand:
                    continue
                for packages in range(1, max_steps + 1):
                    added = packages * step_units
                    next_quantity = quantity + added
                    next_cost = cost + step_cost * Decimal(packages)
                    next_path = path + [(quote, packages, step_units, step_cost, pres_name)]
                    current = new_dp.get(next_quantity)
                    if current is None or next_cost < current[0]:
                        new_dp[next_quantity] = (next_cost, next_path)
                    if next_quantity >= demand:
                        break
            dp = new_dp

        feasible = [
            (quantity, cost, path)
            for quantity, (cost, path) in dp.items()
            if quantity >= demand
        ]
        if not feasible:
            raise InsufficientStockError(
                f"No existe combinación factible para {request.code} ({request.name}) con las presentaciones disponibles."
            )

        _quantity, _cost, path = min(
            feasible,
            key=lambda row: (row[1], row[0] - demand, len(row[2])),
        )

        allocations: list[AllocationItem] = []
        for quote, presentations, step_units, step_cost, pres_name in path:
            quantity_base = presentations * step_units
            allocations.append(AllocationItem(
                supplier_code=quote.supplier_code,
                product_code=quote.product_code,
                product_name=request.name,
                supplier_item_code=quote.supplier_item_code,
                base_unit=request.base_unit,
                presentation_name=pres_name,
                presentations=presentations,
                units_per_presentation=step_units,
                quantity_base=quantity_base,
                unit_price_ex_igv=quote.normalized_unit_price(),
                presentation_cost_ex_igv=money(step_cost * Decimal(presentations)),
            ))
        return allocations
