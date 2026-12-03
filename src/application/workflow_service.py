"""Orquestador del flujo de compra desde archivos hasta aprobación humana."""
from decimal import Decimal
from typing import Optional

from src.application.ports import (
    OptimizationStrategy,
    OrderNotifierPort,
    OrderNotificationPreview,
    QuoteInterpreterPort,
)
from src.domain.models import (
    IGV_FACTOR,
    IGV_RATE,
    AllocationItem,
    InvalidOrderTransitionError,
    MatchResult,
    NormalizedQuoteItem,
    OrderStatus,
    PurchaseOrder,
    PurchaseRequestItem,
    money,
)
from src.infrastructure.file_loader import FileLoader


def _format_soles(value: Decimal) -> str:
    return f"{value:,.2f}"


class ProcurementWorkflowService:
    """Coordina ingesta, interpretación, validación, optimización y aprobación."""

    def __init__(
        self,
        loader: FileLoader,
        interpreter: QuoteInterpreterPort,
        strategy: OptimizationStrategy,
        notifier: Optional[OrderNotifierPort] = None,
    ) -> None:
        self.loader = loader
        self.interpreter = interpreter
        self.strategy = strategy
        self.notifier = notifier
        self.requests = loader.load_requests()
        self.suppliers = loader.load_suppliers()
        self.normalized_quotes: list[NormalizedQuoteItem] = []
        self.matches: list[MatchResult] = []
        self.allocations: dict[str, list[AllocationItem]] = {}
        self.explanations: dict[str, str] = {}
        self.orders: list[PurchaseOrder] = []

    def run(self) -> list[PurchaseOrder]:
        """Ejecuta el flujo determinista completo hasta generar OC preliminares."""
        self.normalized_quotes = []
        self.matches = []
        self.allocations = {}
        self.explanations = {}
        self.orders = []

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

        valid_quotes = self._filter_valid_quotes()
        self.allocations = self.strategy.optimize(self.requests, valid_quotes)
        self.explanations = self._build_explanations(valid_quotes)
        self.orders = self._build_orders()
        return self.orders

    def run_ingestion(self) -> list[PurchaseOrder]:
        """Alias explícito utilizado por la presentación paso a paso."""
        return self.run()

    def approve_order(self, order: PurchaseOrder, approver_name: str) -> None:
        order.approve(approver_name)

    def reject_order(self, order: PurchaseOrder, approver_name: str, reason: str) -> None:
        order.reject(approver_name, reason)

    def send_purchase_order(self, order: PurchaseOrder) -> OrderNotificationPreview:
        """Despacha la vista previa de una orden aprobada al notificador inyectado."""
        if order.status != OrderStatus.APPROVED:
            raise InvalidOrderTransitionError(
                "Solo se pueden enviar órdenes aprobadas."
            )
        if self.notifier is None:
            raise RuntimeError("No se configuró un notificador de órdenes.")
        supplier = self.suppliers.get(order.supplier_code)
        if supplier is None:
            raise ValueError(f"Proveedor desconocido: {order.supplier_code}.")
        return self.notifier.send_purchase_order(order, supplier)

    def export_approved(self) -> str:
        """Exporta las órdenes aprobadas una vez que todas han sido revisadas."""
        if not self.orders:
            raise InvalidOrderTransitionError("No hay órdenes generadas para exportar.")
        if any(order.status == OrderStatus.PENDING_APPROVAL for order in self.orders):
            raise InvalidOrderTransitionError(
                "Todas las órdenes deben ser revisadas (aprobadas o rechazadas) antes de exportar."
            )
        approved_orders = [
            order for order in self.orders if order.status == OrderStatus.APPROVED
        ]
        if not approved_orders:
            raise InvalidOrderTransitionError("No hay órdenes aprobadas para exportar.")
        path = self.loader.export_orders(approved_orders)
        return str(path)

    def _filter_valid_quotes(self) -> list[NormalizedQuoteItem]:
        rejected_by_item = {
            (match.supplier_code, match.supplier_item_code, match.product_code)
            for match in self.matches
            if not match.accepted and match.supplier_item_code
        }
        rejected_by_product = {
            (match.supplier_code, match.product_code)
            for match in self.matches
            if not match.accepted and not match.supplier_item_code
        }
        valid: list[NormalizedQuoteItem] = []
        for quote in self.normalized_quotes:
            if quote.supplier_item_code:
                if (quote.supplier_code, quote.supplier_item_code, quote.product_code) in rejected_by_item:
                    continue
            elif (quote.supplier_code, quote.product_code) in rejected_by_product:
                continue
            valid.append(quote)
        return valid

    def _build_explanations(
        self,
        valid_quotes: list[NormalizedQuoteItem],
    ) -> dict[str, str]:
        """Genera explicaciones verificables del porqué de cada asignación."""
        explanations: dict[str, str] = {}
        for request in self.requests:
            allocs = self.allocations.get(request.code, [])
            candidates = sorted(
                (q for q in valid_quotes if q.product_code == request.code),
                key=lambda q: (q.normalized_unit_price(), q.supplier_code),
            )
            chosen_parts = []
            for alloc in allocs:
                supplier_name = self.suppliers[alloc.supplier_code].business_name
                chosen_parts.append(
                    f"{alloc.presentations} x {alloc.presentation_name} ({alloc.quantity_base} {request.base_unit}) "
                    f"a {supplier_name} ({alloc.supplier_code}) a S/ {_format_soles(alloc.unit_price_ex_igv)}/{request.base_unit} "
                    f"SIN IGV (subtotal S/ {_format_soles(alloc.line_subtotal_ex_igv)})"
                )
            chosen_subtotal = sum(
                (a.line_subtotal_ex_igv for a in allocs),
                start=Decimal("0"),
            )
            chosen_total = money(chosen_subtotal * IGV_FACTOR)

            reasons: list[str] = []
            if len(allocs) > 1:
                reasons.append(
                    "Se divide la compra porque el proveedor más económico no cubre toda la demanda; "
                    "la combinación respeta stock y empaques al menor costo total."
                )
            comparison = ", ".join(
                f"{q.supplier_code}: S/ {_format_soles(q.normalized_unit_price())}/{request.base_unit} SIN IGV"
                + (
                    f" (stock {q.stock_available} {request.base_unit})"
                    if q.stock_available is not None
                    else " (sin límite de stock)"
                )
                for q in candidates
            )
            savings_text = self._single_supplier_savings_note(request, candidates, chosen_subtotal)
            summary = (
                f"Se compra {' + '.join(chosen_parts)}. "
                f"Costo óptimo: S/ {_format_soles(chosen_subtotal)} SIN IGV "
                f"(S/ {_format_soles(chosen_total)} CON IGV). "
                + (" ".join(reasons) + " " if reasons else "")
                + f"Comparativa válida: [{comparison}]."
                + (f" {savings_text}" if savings_text else "")
            )
            explanations[request.code] = summary.strip()
        return explanations

    def _single_supplier_savings_note(
        self,
        request: PurchaseRequestItem,
        candidates: list[NormalizedQuoteItem],
        chosen_subtotal: Decimal,
    ) -> str:
        """Calcula el ahorro respecto al mejor proveedor único capaz de cubrir la demanda."""
        single_costs: list[tuple[Decimal, str]] = []
        for quote in candidates:
            step = quote.units_per_presentation if quote.indivisible else 1
            step_cost = (
                quote.normalized_presentation_price()
                if quote.indivisible
                else quote.normalized_unit_price()
            )
            needed_steps = (request.quantity + step - 1) // step
            needed_units = needed_steps * step
            if quote.stock_available is not None and quote.stock_available < needed_units:
                continue
            single_costs.append((money(step_cost * Decimal(needed_steps)), quote.supplier_code))
        alternatives = [(cost, code) for cost, code in single_costs if cost > chosen_subtotal]
        if not alternatives:
            return ""
        best_alt_cost, best_alt_code = min(alternatives)
        saving: Optional[Decimal] = best_alt_cost - chosen_subtotal
        if saving and saving > 0:
            return (
                f"Ahorro de S/ {_format_soles(saving)} SIN IGV frente a la mejor alternativa "
                f"de proveedor único ({best_alt_code}: S/ {_format_soles(best_alt_cost)})."
            )
        return ""

    def _build_orders(self) -> list[PurchaseOrder]:
        by_supplier: dict[str, list[AllocationItem]] = {}
        for allocations in self.allocations.values():
            for allocation in allocations:
                by_supplier.setdefault(allocation.supplier_code, []).append(allocation)

        orders: list[PurchaseOrder] = []
        for supplier_code in sorted(by_supplier):
            supplier = self.suppliers[supplier_code]
            allocations = by_supplier[supplier_code]
            subtotal = money(sum(
                (item.line_subtotal_ex_igv for item in allocations),
                start=Decimal("0"),
            ))
            igv = money(subtotal * IGV_RATE)
            total = money(subtotal * IGV_FACTOR)
            items_summary = ", ".join(
                f"{a.product_code} ({a.presentations} x {a.presentation_name})"
                for a in allocations
            )
            product_codes = dict.fromkeys(a.product_code for a in allocations)
            product_reasons = []
            for product_code in product_codes:
                product_allocations = self.allocations[product_code]
                supplier_quantities = " y ".join(
                    f"{allocation.supplier_code} "
                    f"({allocation.quantity_base} {allocation.base_unit})"
                    for allocation in product_allocations
                )
                if len(product_allocations) > 1:
                    reason = "reparto por disponibilidad limitada y menor costo total"
                else:
                    reason = "oferta conforme de menor costo factible"
                product_reasons.append(f"- {product_code}: {supplier_quantities}; {reason}.")
            summary = (
                f"Orden para {supplier.business_name} ({supplier.delivery_time}, {supplier.payment_terms}).\n"
                f"Ítems: {items_summary}.\n"
                f"Subtotal S/ {_format_soles(subtotal)} | IGV (18%) S/ {_format_soles(igv)} | "
                f"Total S/ {_format_soles(total)}.\n"
                "Criterio: menor costo total SIN IGV, respetando stock y empaques; "
                "se excluyen ofertas que no cumplen las especificaciones técnicas.\n"
                "Justificación por producto:\n" + "\n".join(product_reasons)
            )
            orders.append(PurchaseOrder(
                supplier_code=supplier_code,
                supplier=supplier,
                allocations=allocations,
                executive_summary=summary,
            ))
        return orders
