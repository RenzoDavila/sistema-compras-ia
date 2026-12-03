"""Interfaces de entrada y salida para conservar inversión de dependencias."""
from typing import Protocol, TypedDict

from src.domain.models import (
    AllocationItem,
    MatchResult,
    NormalizedQuoteItem,
    PurchaseOrder,
    PurchaseRequestItem,
    Supplier,
)


class OrderNotificationPreview(TypedDict):
    recipient: str
    subject: str
    body: str
    path: str


class QuoteInterpreterPort(Protocol):
    """Contrato que implementa el adaptador compatible con proveedores LLM."""

    def interpret(
        self,
        supplier_code: str,
        raw_quote: str,
        requests: list[PurchaseRequestItem],
    ) -> tuple[list[NormalizedQuoteItem], list[MatchResult]]:
        """Interpreta una cotización heterogénea y devuelve items y equivalencias."""
        ...


class OrderNotifierPort(Protocol):
    """Contrato para notificar órdenes aprobadas sin acoplarse al transporte."""

    def send_purchase_order(
        self,
        order: PurchaseOrder,
        supplier: Supplier,
    ) -> OrderNotificationPreview:
        """Genera y devuelve la vista previa de la notificación de compra."""
        ...


class OptimizationStrategy(Protocol):
    """Contrato para estrategias intercambiables de asignación."""

    def optimize(
        self,
        requests: list[PurchaseRequestItem],
        quotes: list[NormalizedQuoteItem],
    ) -> dict[str, list[AllocationItem]]:
        """Devuelve la asignación óptima indexada por código de producto."""
        ...
