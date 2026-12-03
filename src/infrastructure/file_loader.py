"""Carga y exportación de archivos locales del caso práctico."""
import csv
import json
from pathlib import Path

from src.domain.models import PurchaseOrder, PurchaseRequestItem, Supplier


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
