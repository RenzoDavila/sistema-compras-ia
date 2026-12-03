"""Suite determinista de dominio, optimización y flujo de compra."""
from decimal import Decimal
from pathlib import Path

import pytest

from src.application.strategies import MinCostSplitStrategy
from src.application.workflow_service import ProcurementWorkflowService
from src.domain.models import (
    InvalidOrderTransitionError,
    MatchResult,
    NormalizedQuoteItem,
    PurchaseRequestItem,
)
from src.infrastructure.file_loader import FileLoader


class FakeQuoteInterpreter:
    def __init__(self) -> None:
        self.call_count = 0

    def interpret(
        self,
        supplier_code: str,
        raw_quote: str,
        requests: list[PurchaseRequestItem],
    ) -> tuple[list[NormalizedQuoteItem], list[MatchResult]]:
        self.call_count += 1
        items: list[NormalizedQuoteItem] = []
        matches: list[MatchResult] = []
        if supplier_code == "A":
            items = [
                quote("A", "SOL-001", "paquete", 1, "18.50", False, 500),
                quote("A", "SOL-002", "paquete", 4, "8.50", False, 300),
                quote("A", "SOL-003", "unidad", 1, "8.00", False, 200),
                quote("A", "SOL-004", "saco", 50, "220.00", False, 0),
            ]
            matches.append(MatchResult(
                supplier_code="A", product_code="PA-102", accepted=False,
                reason="Especificación: 70 gramos frente a 75 gramos requeridos.",
            ))
        elif supplier_code == "B":
            items = [
                quote("B", "SOL-001", "paquete", 1, "17.70", True, 120),
                quote("B", "SOL-002", "paquete", 4, "8.26", True, 120),
                quote("B", "SOL-003", "unidad", 1, "8.85", True, 20),
                quote("B", "SOL-004", "saco", 50, "212.40", True, 0),
            ]
            matches.append(MatchResult(
                supplier_code="B", product_code="PLU-003", accepted=False,
                reason="El artículo es plumón permanente, no archivador borrable en seco.",
            ))
        else:
            items = [
                quote("C", "SOL-001", "caja", 10, "152.00", False, 80),
                quote("C", "SOL-002", "unidad", 1, "8.50", False, 200),
                quote("C", "SOL-003", "unidad", 1, "7.20", False, 40),
                quote("C", "SOL-004", "saco", 50, "215.00", False, 50),
            ]
        return items, matches


def quote(
    supplier: str,
    product: str,
    unit: str,
    units: int,
    price: str,
    includes_igv: bool,
    stock: int,
) -> NormalizedQuoteItem:
    return NormalizedQuoteItem(
        supplier_code=supplier,
        product_code=product,
        description=product,
        sale_unit=unit,
        units_per_presentation=units,
        presentation_price=Decimal(price),
        includes_igv=includes_igv,
        stock_available=stock,
        indivisible=units > 1 or unit in {"caja", "saco", "paquete"},
    )


@pytest.fixture
def project_data() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


def test_exact_case_and_discarded_items(project_data: Path, tmp_path: Path) -> None:
    loader = FileLoader(project_data, tmp_path / "output")
    fake = FakeQuoteInterpreter()
    workflow = ProcurementWorkflowService(loader, fake, MinCostSplitStrategy())
    orders = workflow.run()

    assert any(m.product_code == "PA-102" and not m.accepted for m in workflow.matches)
    assert any(m.product_code == "PLU-003" and not m.accepted for m in workflow.matches)

    allocations = workflow.allocations
    sol1 = allocations["SOL-001"]
    assert sum(a.quantity_base for a in sol1) >= 200
    assert sum(a.presentation_cost_ex_igv for a in sol1) == Decimal("3016.00")

    sol2 = allocations["SOL-002"]
    assert sum(a.quantity_base for a in sol2) == 120
    assert sum(a.presentation_cost_ex_igv for a in sol2) == Decimal("210.00")

    sol3 = allocations["SOL-003"]
    assert sum(a.quantity_base for a in sol3) >= 60
    assert sum(a.presentation_cost_ex_igv for a in sol3) == Decimal("438.00")

    sol4 = allocations["SOL-004"]
    assert sum(a.presentation_cost_ex_igv for a in sol4) == Decimal("215.00")

    by_supplier = {order.supplier_code: order for order in orders}
    assert by_supplier["B"].subtotal == Decimal("2160.00")
    assert by_supplier["B"].igv == Decimal("388.80")
    assert by_supplier["B"].total == Decimal("2548.80")
    assert by_supplier["C"].subtotal == Decimal("1719.00")
    assert by_supplier["C"].igv == Decimal("309.42")
    assert by_supplier["C"].total == Decimal("2028.42")

    subtotal = sum((order.subtotal for order in orders), Decimal("0"))
    igv = sum((order.igv for order in orders), Decimal("0"))
    total = sum((order.total for order in orders), Decimal("0"))
    assert subtotal == Decimal("3879.00")
    assert igv == Decimal("698.22")
    assert total == Decimal("4577.22")


def test_b_igv_conversion_is_exact() -> None:
    item = quote("B", "SOL-001", "paquete", 1, "17.70", True, 500)
    assert item.normalized_unit_price() == Decimal("15.00")
    item = quote("B", "SOL-002", "paquete", 4, "8.26", True, 120)
    assert item.normalized_presentation_price() == Decimal("7.00")
    assert item.normalized_unit_price() == Decimal("1.75")


def test_human_approval_rules(project_data: Path, tmp_path: Path) -> None:
    loader = FileLoader(project_data, tmp_path / "output")
    workflow = ProcurementWorkflowService(loader, FakeQuoteInterpreter(), MinCostSplitStrategy())
    order = workflow.run()[0]

    with pytest.raises(InvalidOrderTransitionError):
        order.export_dict()

    order.approve("Ana")
    assert order.status.value == "APPROVED"
    assert order.export_dict()["status"] == "APPROVED"
    with pytest.raises(InvalidOrderTransitionError):
        order.approve("Otro")

    rejected = workflow.run()[0]
    rejected.reject("Luis", "Presupuesto insuficiente")
    with pytest.raises(InvalidOrderTransitionError):
        rejected.export_dict()
    with pytest.raises(InvalidOrderTransitionError):
        rejected.approve("Ana")


def test_dp_beats_greedy_overbuy_edge_case() -> None:
    demand = PurchaseRequestItem(
        code="TEST", name="Caja", specification="Prueba", quantity=7, base_unit="u"
    )
    cheap = NormalizedQuoteItem(
        supplier_code="X", product_code="TEST", description="Caja",
        sale_unit="caja", units_per_presentation=4,
        presentation_price=Decimal("2.00"), includes_igv=False,
        stock_available=4, indivisible=True,
    )
    costly = NormalizedQuoteItem(
        supplier_code="Y", product_code="TEST", description="Suelto",
        sale_unit="unidad", units_per_presentation=1,
        presentation_price=Decimal("2.00"), includes_igv=False,
        stock_available=7, indivisible=True,
    )
    allocations = MinCostSplitStrategy().optimize([demand], [cheap, costly])
    total = sum((a.presentation_cost_ex_igv for a in allocations["TEST"]), Decimal("0"))
    assert total == Decimal("8.00")
