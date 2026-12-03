"""Orquestador del flujo de compra desde archivos hasta aprobación humana."""
from decimal import Decimal

from src.application.ports import OptimizationStrategy, QuoteInterpreterPort
from src.domain.models import AllocationItem, MatchResult, NormalizedQuoteItem, PurchaseOrder
from src.infrastructure.file_loader import FileLoader


class ProcurementWorkflowService:
    """Coordina ingesta, interpretación, validación, optimización y aprobación."""

    def __init__(
        self,
        loader: FileLoader,
        interpreter: QuoteInterpreterPort,
        strategy: OptimizationStrategy,
    ) -> None:
        self.loader = loader
        self.interpreter = interpreter
        self.strategy = strategy
        self.requests = loader.load_requests()
        self.suppliers = loader.load_suppliers()
        self.normalized_quotes: list[NormalizedQuoteItem] = []
        self.matches: list[MatchResult] = []
        self.allocations: dict[str, list[AllocationItem]] = {}
        self.orders: list[PurchaseOrder] = []

    def run(self) -> list[PurchaseOrder]:
        """Ejecuta el flujo determinista completo hasta generar OC preliminares."""
        quote_files = {
            "A": "cotizacion_proveedor_A.csv",
            "B": "cotizacion_proveedor_B.csv",
            "C": "cotizacion_proveedor_C.txt",
        }
        for supplier_code, filename in quote_files.items():
            raw_quote = self.loader.read_quote(filename)
            items, matches = self.interpreter.interpret(
                supplier_code, raw_quote, self.requests
            )
            self.normalized_quotes.extend(items)
            self.matches.extend(matches)

        rejected = {
            (match.supplier_code, match.product_code)
            for match in self.matches
            if not match.accepted
        }
        valid_quotes = [
            quote
            for quote in self.normalized_quotes
            if (quote.supplier_code, quote.product_code) not in rejected
        ]
        self.allocations = self.strategy.optimize(self.requests, valid_quotes)
        self.orders = self._build_orders()
        return self.orders

    def run_ingestion(self) -> list[PurchaseOrder]:
        """Alias explícito utilizado por la presentación paso a paso."""
        return self.run()

    def approve_order(self, order: PurchaseOrder, approver_name: str) -> None:
        order.approve(approver_name)

    def reject_order(self, order: PurchaseOrder, approver_name: str, reason: str) -> None:
        order.reject(approver_name, reason)

    def export_approved(self) -> str:
        """Exporta únicamente si todas las OC están aprobadas."""
        if any(order.status.value != "APPROVED" for order in self.orders):
            raise ValueError("Todas las órdenes deben estar aprobadas antes de exportar.")
        path = self.loader.export_orders(self.orders)
        return str(path)

    def _build_orders(self) -> list[PurchaseOrder]:
        by_supplier: dict[str, list[AllocationItem]] = {}
        for allocations in self.allocations.values():
            for allocation in allocations:
                by_supplier.setdefault(allocation.supplier_code, []).append(allocation)

        orders: list[PurchaseOrder] = []
        for supplier_code in sorted(by_supplier):
            supplier = self.suppliers[supplier_code]
            allocations = by_supplier[supplier_code]
            subtotal = sum(
                (item.presentation_cost_ex_igv for item in allocations),
                start=Decimal("0"),
            )
            subtotal = subtotal.quantize(Decimal("0.01"))
            summary = (
                f"Asigna {sum(a.quantity_base for a in allocations)} unidades-base "
                f"a {supplier.business_name} por un subtotal de S/ {subtotal:.2f}."
            )
            orders.append(PurchaseOrder(
                supplier_code=supplier_code,
                supplier=supplier,
                allocations=allocations,
                executive_summary=summary,
            ))
        return orders
