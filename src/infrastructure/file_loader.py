"""Carga y exportación de archivos locales del caso práctico."""
import csv
import json
import re
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from src.application.ports import OrderNotificationPreview
from src.domain.models import (
    InvalidOrderTransitionError,
    OrderStatus,
    PurchaseOrder,
    PurchaseRequestItem,
    Supplier,
)


class FileLoader:
    """Lee datos CSV y exporta órdenes aprobadas como un único JSON limpio."""

    def __init__(self, data_dir: str | Path = "data", output_dir: str | Path = "output") -> None:
        self.data_dir = Path(data_dir)
        self.output_dir = Path(output_dir)

    def load_requests(self) -> list[PurchaseRequestItem]:
        path = self.data_dir / "solicitud_compra.csv"
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return [
                PurchaseRequestItem(
                    code=row["codigo"].strip(),
                    name=row["producto"].strip(),
                    specification=row["especificacion"].strip(),
                    quantity=int(row["cantidad"]),
                    base_unit=row["unidad"].strip(),
                )
                for row in csv.DictReader(handle)
            ]

    def load_suppliers(self) -> dict[str, Supplier]:
        path = self.data_dir / "proveedores.csv"
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            suppliers: dict[str, Supplier] = {}
            for row in csv.DictReader(handle):
                supplier_id = row["id"].strip()
                suppliers[supplier_id] = Supplier(
                    code=supplier_id,
                    business_name=row["razon_social"].strip(),
                    contact=row["contacto"].strip(),
                    email=row["correo"].strip(),
                    delivery_time=row["plazo_entrega"].strip(),
                    payment_terms=row["forma_pago"].strip(),
                )
            return suppliers

    def read_quote(self, filename: str) -> str:
        path = self.data_dir / filename
        return path.read_text(encoding="utf-8-sig")

    def export_orders(self, orders: list[PurchaseOrder]) -> Path:
        """Exporta órdenes aprobadas juntas; rechaza cualquier orden no resuelta."""
        payload = [order.export_dict() for order in orders]
        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / "ordenes_compra_aprobadas.json"
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return path


class SimulatedEmailNotifier:
    """Genera correos .eml de vista previa sin enviarlos por SMTP."""

    def __init__(self, output_dir: str | Path = "output") -> None:
        self.output_dir = Path(output_dir)

    def send_purchase_order(
        self,
        order: PurchaseOrder,
        supplier: Supplier,
    ) -> OrderNotificationPreview:
        if order.status != OrderStatus.APPROVED:
            raise InvalidOrderTransitionError(
                "Solo se pueden enviar órdenes aprobadas."
            )
        if order.approver_name is None or order.approved_at is None:
            raise InvalidOrderTransitionError(
                "La aprobación debe incluir aprobador y fecha."
            )
        if supplier.code != order.supplier_code:
            raise ValueError("El proveedor no corresponde a la orden.")

        recipient = supplier.email.strip()
        local_part, separator, domain = recipient.rpartition("@")
        if (
            not local_part
            or not separator
            or not domain.lower().endswith(".example.com")
        ):
            raise ValueError("El envío simulado solo permite destinatarios .example.com.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", order.supplier_code):
            raise ValueError("El código del proveedor no es válido para el nombre del archivo.")

        lines = [
            f"Estimado/a {supplier.contact}:",
            "",
            "Adjuntamos la orden de compra aprobada por Grupo Horizonte S.A.C.",
            "",
            "Detalle de productos:",
        ]
        for item in order.allocations:
            lines.append(
                f"- {item.product_name or item.product_code} ({item.product_code}): "
                f"{item.presentations} x {item.presentation_name} = "
                f"{item.quantity_base} {item.base_unit}; "
                f"subtotal S/ {item.line_subtotal_ex_igv:,.2f} SIN IGV."
            )
        lines.extend([
            "",
            f"Subtotal: S/ {order.subtotal:,.2f}",
            f"IGV (18%): S/ {order.igv:,.2f}",
            f"Total: S/ {order.total:,.2f}",
            f"Plazo de entrega: {supplier.delivery_time}",
            f"Forma de pago: {supplier.payment_terms}",
            f"Aprobador: {order.approver_name}",
            f"Fecha y hora de aprobación: {order.approved_at.isoformat(sep=' ', timespec='seconds')}",
            "",
            "Este correo es una simulación local; no se ha enviado por SMTP.",
        ])
        body = "\n".join(lines)
        subject = (
            "Orden de compra aprobada - Grupo Horizonte S.A.C. - "
            f"{supplier.business_name}"
        )

        message = EmailMessage()
        message["From"] = "compras@grupo-horizonte.example.com"
        message["To"] = recipient
        approval_date = order.approved_at
        if approval_date.tzinfo is None:
            approval_date = approval_date.astimezone()
        message["Date"] = format_datetime(approval_date)
        message["Subject"] = subject
        message.set_content(body)
        attachment = json.dumps(order.export_dict(), ensure_ascii=False, indent=2)
        message.add_attachment(
            attachment.encode("utf-8"),
            maintype="application",
            subtype="json",
            filename=f"orden_compra_{order.supplier_code}.json",
        )

        self.output_dir.mkdir(parents=True, exist_ok=True)
        path = self.output_dir / f"orden_compra_{order.supplier_code}.eml"
        path.write_bytes(message.as_bytes())
        return {
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "path": str(path),
        }
