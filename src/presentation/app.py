"""Aplicación Streamlit con auditoría paso a paso y aprobación humana."""
from decimal import Decimal
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.application.strategies import MinCostSplitStrategy
from src.application.workflow_service import ProcurementWorkflowService
from src.config import ConfigurationError, Settings
from src.domain.models import (
    IGV_FACTOR,
    InsufficientStockError,
    InvalidOrderTransitionError,
    OrderStatus,
    QuoteValidationError,
    money,
)
from src.infrastructure.file_loader import FileLoader, SimulatedEmailNotifier
from src.infrastructure.llm_quote_adapter import OpenAICompatibleQuoteAdapter


st.set_page_config(page_title="Sistema Inteligente de Compras", layout="wide")
st.title("Sistema Inteligente de Compras")
st.caption("Grupo Horizonte S.A.C. · Interpretación agéntica, optimización determinista y aprobación humana")

loader = FileLoader(PROJECT_ROOT / "data", PROJECT_ROOT / "output")

if st.button("Cargar caso desde ./data"):
    st.session_state["loaded"] = True

if st.session_state.get("loaded"):
    st.subheader("Paso 1 - Solicitud, proveedores y cotizaciones crudas")
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Solicitud de compra**")
        st.dataframe(
            pd.DataFrame([
                {
                    "Código": item.code,
                    "Producto": item.name,
                    "Especificación": item.specification,
                    "Cantidad solicitada": item.quantity,
                    "Unidad base": item.base_unit,
                }
                for item in loader.load_requests()
            ]),
            hide_index=True,
        )
    with col2:
        st.markdown("**Proveedores registrados**")
        st.dataframe(
            pd.DataFrame([
                {
                    "Código": item.code,
                    "Razón social": item.business_name,
                    "Contacto": item.contact,
                    "Correo": item.email,
                    "Plazo de entrega": item.delivery_time,
                    "Forma de pago": item.payment_terms,
                }
                for item in loader.load_suppliers().values()
            ]),
            hide_index=True,
        )

    with st.expander("Ver cotizaciones originales recibidas (CSV / texto libre)"):
        tab_a, tab_b, tab_c = st.tabs([
            "Proveedor A (CSV)",
            "Proveedor B (CSV ; y coma decimal)",
            "Proveedor C (Correo texto libre)",
        ])
        with tab_a:
            st.code(loader.read_quote("cotizacion_proveedor_A.csv"), language="csv")
        with tab_b:
            st.code(loader.read_quote("cotizacion_proveedor_B.csv"), language="csv")
        with tab_c:
            st.code(loader.read_quote("cotizacion_proveedor_C.txt"), language="text")

    if st.button("Interpretar cotizaciones con Agente IA y optimizar", type="primary"):
        try:
            with st.spinner("Interpretando las 3 cotizaciones con el agente de IA y optimizando..."):
                settings = Settings(PROJECT_ROOT / ".env")
                adapter = OpenAICompatibleQuoteAdapter(settings)
                workflow = ProcurementWorkflowService(
                    loader,
                    adapter,
                    MinCostSplitStrategy(),
                    notifier=SimulatedEmailNotifier(loader.output_dir),
                )
                workflow.run()
            st.session_state["workflow"] = workflow
            st.session_state.pop("exported_json", None)
            st.session_state.pop("exported_path", None)
            for key in list(st.session_state.keys()):
                if key.startswith("mail_preview_"):
                    del st.session_state[key]
            st.success("Cotizaciones interpretadas, validadas y asignadas al menor costo.")
        except (ConfigurationError, QuoteValidationError, InsufficientStockError, ValueError) as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Error al ejecutar el agente LLM: {exc}")

if "workflow" in st.session_state:
    workflow: ProcurementWorkflowService = st.session_state["workflow"]

    st.subheader("Paso 2 - Equivalencias técnicas y comparativa normalizada")
    eval_rows = [
        {
            "Código de proveedor": m.supplier_code,
            "Ítem del proveedor": m.supplier_item_code or "-",
            "Código de solicitud": m.product_code,
            "Descripción cotizada": m.description or m.product_code,
            "Resultado": "Aceptado" if m.accepted else "Descartado",
            "Motivo técnico": m.reason,
        }
        for m in workflow.matches
    ]
    st.markdown("**Evaluación de equivalencias y descartes**")
    st.dataframe(pd.DataFrame(eval_rows), hide_index=True)

    discarded = [m for m in workflow.matches if not m.accepted]
    if discarded:
        st.info(
            "Ítems descartados por incumplir especificación: "
            + "; ".join(f"{m.supplier_code} ({m.supplier_item_code or m.product_code}): {m.reason}" for m in discarded)
        )

    st.markdown("**Comparativa en las mismas condiciones (unidad base, SIN/CON IGV y disponibilidad)**")
    comp_rows = [
        {
            "Código de solicitud": item.product_code,
            "Código de proveedor": item.supplier_code,
            "Código de artículo": item.supplier_item_code or "-",
            "Presentación": item.sale_unit,
            "Unidades por presentación": item.units_per_presentation,
            "Precio de presentación original": f"S/ {item.presentation_price:,.2f}",
            "Incluye IGV": "Sí" if item.includes_igv else "No",
            "Precio unitario sin IGV": f"S/ {item.normalized_unit_price():,.2f}",
            "Precio unitario con IGV": f"S/ {item.normalized_unit_price_inc_igv():,.2f}",
            "Stock (presentaciones)": str(item.stock_presentations()) if item.stock_presentations() is not None else "Sin límite",
            "Stock (unidades base)": str(item.stock_available) if item.stock_available is not None else "Sin límite",
        }
        for item in sorted(
            workflow.normalized_quotes,
            key=lambda q: (q.product_code, q.normalized_unit_price(), q.supplier_code),
        )
    ]
    st.dataframe(pd.DataFrame(comp_rows), hide_index=True)

    st.subheader("Paso 3 - Propuesta de menor costo y justificación")
    total_subtotal = money(sum((o.subtotal for o in workflow.orders), Decimal("0")))
    total_igv = money(sum((o.igv for o in workflow.orders), Decimal("0")))
    total_grand = money(sum((o.total for o in workflow.orders), Decimal("0")))
    m1, m2, m3 = st.columns(3)
    m1.metric("Subtotal global SIN IGV", f"S/ {total_subtotal:,.2f}")
    m2.metric("IGV 18% global", f"S/ {total_igv:,.2f}")
    m3.metric("Total global CON IGV", f"S/ {total_grand:,.2f}")

    alloc_rows = []
    for request in workflow.requests:
        for allocation in workflow.allocations.get(request.code, []):
            line_inc_igv = money(allocation.line_subtotal_ex_igv * IGV_FACTOR)
            alloc_rows.append({
                "Código de producto": allocation.product_code,
                "Descripción": allocation.product_name or request.name,
                "Código de proveedor": allocation.supplier_code,
                "Presentación": allocation.presentation_name,
                "Cantidad de presentaciones": allocation.presentations,
                "Cantidad en unidad base": f"{allocation.quantity_base} {allocation.base_unit or request.base_unit}",
                "Precio unitario sin IGV": f"S/ {allocation.unit_price_ex_igv:,.2f}",
                "Subtotal de línea sin IGV": f"S/ {allocation.line_subtotal_ex_igv:,.2f}",
                "Total de línea con IGV": f"S/ {line_inc_igv:,.2f}",
            })
    st.dataframe(pd.DataFrame(alloc_rows), hide_index=True)

    st.markdown("**Explicación por producto**")
    for request in workflow.requests:
        explanation = workflow.explanations.get(request.code)
        if explanation:
            st.markdown(f"- **{request.code} ({request.name})**: {explanation}")

    st.subheader("Paso 4 - Órdenes de compra preliminares y aprobación humana")
    for order in workflow.orders:
        status_label = {
            OrderStatus.PENDING_APPROVAL: "PENDIENTE DE APROBACIÓN",
            OrderStatus.APPROVED: "APROBADA",
            OrderStatus.REJECTED: "RECHAZADA",
        }[order.status]
        with st.expander(
            f"OC Proveedor {order.supplier_code} - {order.supplier.business_name} [{status_label}]",
            expanded=True,
        ):
            st.caption(
                f"Contacto: {order.supplier.contact} ({order.supplier.email}) · "
                f"Entrega: {order.supplier.delivery_time} · Pago: {order.supplier.payment_terms}"
            )
            st.write(order.executive_summary)
            order_rows = [
                {
                    "Código de producto": a.product_code,
                    "Descripción": a.product_name or a.product_code,
                    "Presentación": a.presentation_name,
                    "Cantidad de presentaciones": a.presentations,
                    "Cantidad en unidad base": a.quantity_base,
                    "Precio unitario sin IGV": f"S/ {a.unit_price_ex_igv:,.2f}",
                    "Subtotal de línea sin IGV": f"S/ {a.line_subtotal_ex_igv:,.2f}",
                    "Total de línea con IGV": f"S/ {money(a.line_subtotal_ex_igv * IGV_FACTOR):,.2f}",
                }
                for a in order.allocations
            ]
            st.dataframe(pd.DataFrame(order_rows), hide_index=True)
            c1, c2, c3 = st.columns(3)
            c1.metric("Subtotal SIN IGV", f"S/ {order.subtotal:,.2f}")
            c2.metric("IGV 18%", f"S/ {order.igv:,.2f}")
            c3.metric("Total CON IGV", f"S/ {order.total:,.2f}")

            if order.status == OrderStatus.PENDING_APPROVAL:
                approver = st.text_input(
                    "Nombre del aprobador",
                    key=f"approver_{order.supplier_code}",
                )
                reason = st.text_input(
                    "Motivo de rechazo (obligatorio solo si rechaza)",
                    key=f"reason_{order.supplier_code}",
                )
                col1, col2 = st.columns(2)
                if col1.button("Aprobar orden", key=f"approve_{order.supplier_code}", type="primary"):
                    try:
                        workflow.approve_order(order, approver)
                        st.rerun()
                    except InvalidOrderTransitionError as exc:
                        st.error(str(exc))
                if col2.button("Rechazar orden", key=f"reject_{order.supplier_code}"):
                    try:
                        workflow.reject_order(order, approver, reason)
                        st.rerun()
                    except InvalidOrderTransitionError as exc:
                        st.error(str(exc))
            elif order.status == OrderStatus.APPROVED:
                st.success(
                    f"Orden APROBADA por {order.approver_name} el "
                    f"{order.approved_at.strftime('%Y-%m-%d %H:%M:%S') if order.approved_at else ''}."
                )
            else:
                st.warning(
                    f"Orden RECHAZADA por {order.approver_name} "
                    f"({order.approved_at.strftime('%Y-%m-%d %H:%M:%S') if order.approved_at else ''}). "
                    f"Motivo: {order.rejection_reason}"
                )

    st.subheader("Paso 5 - Envío simulado de órdenes aprobadas")
    approved_orders = [
        order for order in workflow.orders if order.status == OrderStatus.APPROVED
    ]
    if not approved_orders:
        st.info("No hay órdenes aprobadas para preparar correos.")
    for order in approved_orders:
        st.markdown(f"**Proveedor {order.supplier_code}: {order.supplier.business_name}**")
        preview_key = f"mail_preview_{order.supplier_code}"
        if st.button(
            "Enviar OC por correo (simulado)",
            key=f"send_order_{order.supplier_code}",
        ):
            try:
                st.session_state[preview_key] = workflow.send_purchase_order(order)
                st.success("Correo simulado generado; no se envió por SMTP.")
            except (InvalidOrderTransitionError, ValueError, RuntimeError) as exc:
                st.error(str(exc))
        if preview_key in st.session_state:
            preview = st.session_state[preview_key]
            with st.expander(f"Vista previa del correo - proveedor {order.supplier_code}"):
                st.write(f"**Destinatario:** {preview['recipient']}")
                st.write(f"**Asunto:** {preview['subject']}")
                st.write(f"**Archivo .eml:** `{preview['path']}`")
                st.text(preview["body"])

    if st.button("Exportar órdenes aprobadas"):
        try:
            path = workflow.export_approved()
            st.session_state["exported_path"] = path
            st.session_state["exported_json"] = Path(path).read_text(encoding="utf-8")
        except (InvalidOrderTransitionError, ValueError) as exc:
            st.error(str(exc))

    if "exported_json" in st.session_state:
        st.success(f"Órdenes aprobadas exportadas en `{st.session_state['exported_path']}`")
        st.download_button(
            "Descargar ordenes_compra_aprobadas.json",
            data=st.session_state["exported_json"],
            file_name="ordenes_compra_aprobadas.json",
            mime="application/json",
        )
        with st.expander("Vista previa del JSON exportado"):
            st.code(st.session_state["exported_json"], language="json")
