"""Modelos de dominio, conversiones monetarias y transiciones de órdenes."""
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


TWOPLACES = Decimal("0.01")
IGV_RATE = Decimal("0.18")


class InvalidOrderTransitionError(Exception):
    """Se usa cuando se modifica una orden ya resuelta o se exporta sin aprobación."""


class InsufficientStockError(Exception):
    """Se usa cuando una asignación excede la disponibilidad."""


class QuoteValidationError(Exception):
    """Se usa cuando una interpretación de cotización no supera la validación determinista."""


class OrderStatus(str, Enum):
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


def money(value: Decimal) -> Decimal:
    """Redondea una cantidad monetaria a dos decimales con ROUND_HALF_UP."""
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def decimal_from(value: object) -> Decimal:
    """Convierte un valor JSON seguro a Decimal sin pasar por float."""
    if isinstance(value, float):
        return Decimal(str(value))
    return Decimal(str(value))


class PurchaseRequestItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    name: str
    specification: str
    quantity: int = Field(gt=0)
    base_unit: str


class Supplier(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    business_name: str
    contact: str
    email: str
    delivery_time: str
    payment_terms: str


class NormalizedQuoteItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_code: str
    product_code: str
    description: str
    sale_unit: str
    units_per_presentation: int = Field(gt=0)
    presentation_price: Decimal = Field(gt=0)
    includes_igv: bool
    stock_available: Optional[int] = Field(default=None, ge=0)
    indivisible: bool = True
    unit_price_ex_igv: Optional[Decimal] = None

    @field_validator("presentation_price", "unit_price_ex_igv", mode="before")
    @classmethod
    def decimal_values(cls, value: object) -> Optional[Decimal]:
        if value is None:
            return None
        return decimal_from(value)

    def normalized_unit_price(self) -> Decimal:
        """Calcula el precio unitario SIN IGV para una presentación."""
        base_price = self.presentation_price
        if self.includes_igv:
            base_price = base_price / Decimal("1.18")
        return money(base_price / Decimal(self.units_per_presentation))

    def normalized_presentation_price(self) -> Decimal:
        """Calcula el precio completo de una presentación SIN IGV."""
        base_price = self.presentation_price
        if self.includes_igv:
            base_price = base_price / Decimal("1.18")
        return money(base_price)


class MatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_code: str
    product_code: str
    accepted: bool
    reason: str


class AllocationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supplier_code: str
    product_code: str
    presentation_name: str
    presentations: int = Field(ge=0)
    units_per_presentation: int = Field(gt=0)
    quantity_base: int
    unit_price_ex_igv: Decimal
    presentation_cost_ex_igv: Decimal

    @field_validator("unit_price_ex_igv", "presentation_cost_ex_igv", mode="before")
    @classmethod
    def decimal_values(cls, value: object) -> Decimal:
        return decimal_from(value)


class PurchaseOrder(BaseModel):
    model_config = ConfigDict(extra="allow")

    supplier_code: str
    supplier: Supplier
    allocations: list[AllocationItem]
    status: OrderStatus = OrderStatus.PENDING_APPROVAL
    approver_name: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    executive_summary: str = ""

    @property
    def subtotal(self) -> Decimal:
        return money(sum((a.presentation_cost_ex_igv for a in self.allocations), Decimal("0")))

    @property
    def igv(self) -> Decimal:
        return money(self.subtotal * IGV_RATE)

    @property
    def total(self) -> Decimal:
        return money(self.subtotal + self.igv)

    def approve(self, approver_name: str) -> None:
        """Aprueba una orden pendiente y registra al aprobador."""
        if self.status != OrderStatus.PENDING_APPROVAL:
            raise InvalidOrderTransitionError("Una orden ya resuelta no puede aprobarse nuevamente.")
        if not approver_name.strip():
            raise InvalidOrderTransitionError("El nombre del aprobador es obligatorio.")
        self.status = OrderStatus.APPROVED
        self.approver_name = approver_name.strip()
        self.approved_at = datetime.now()

    def reject(self, approver_name: str, reason: str) -> None:
        """Rechaza una orden pendiente con trazabilidad de la decisión."""
        if self.status != OrderStatus.PENDING_APPROVAL:
            raise InvalidOrderTransitionError("Una orden ya resuelta no puede modificarse.")
        if not approver_name.strip() or not reason.strip():
            raise InvalidOrderTransitionError("Aprobador y motivo son obligatorios.")
        self.status = OrderStatus.REJECTED
        self.approver_name = approver_name.strip()
        self.rejection_reason = reason.strip()
        self.approved_at = datetime.now()

    def export_dict(self) -> dict[str, object]:
        """Devuelve el JSON exportable solo para órdenes aprobadas."""
        if self.status != OrderStatus.APPROVED:
            raise InvalidOrderTransitionError("Solo se pueden exportar órdenes aprobadas.")
        return {
            "supplier_code": self.supplier_code,
            "supplier": self.supplier.model_dump(mode="json"),
            "status": self.status.value,
            "approver_name": self.approver_name,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "allocations": [a.model_dump(mode="json") for a in self.allocations],
            "subtotal": format(self.subtotal, ".2f"),
            "igv": format(self.igv, ".2f"),
            "total": format(self.total, ".2f"),
            "executive_summary": self.executive_summary,
        }
