"""Aplicación Streamlit con auditoría paso a paso y aprobación humana."""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.application.strategies import MinCostSplitStrategy
from src.application.workflow_service import ProcurementWorkflowService
from src.config import ConfigurationError, Settings
from src.infrastructure.file_loader import FileLoader
from src.infrastructure.llm_quote_adapter import OpenAICompatibleQuoteAdapter


st.set_page_config(page_title="Sistema Inteligente de Compras", layout="wide")
st.title("Sistema Inteligente de Compras")

loader = FileLoader(PROJECT_ROOT / "data", PROJECT_ROOT / "output")

if st.button("Cargar caso desde ./data"):
    st.session_state["loaded"] = True
    st.success("Archivos del caso cargados.")

if st.session_state.get("loaded"):
    st.subheader("Paso 1 - Solicitud y proveedores")
    col1, col2 = st.columns(2)
    with col1:
        st.dataframe(pd.DataFrame([item.model_dump() for item in loader.load_requests()]))
    with col2:
        st.dataframe(pd.DataFrame([item.model_dump() for item in loader.load_suppliers().values()]))

    if st.button("Interpretar cotizaciones y optimizar"):
        try:
            settings = Settings(PROJECT_ROOT / ".env")
            adapter = OpenAICompatibleQuoteAdapter(settings)
            workflow = ProcurementWorkflowService(
                loader, adapter, MinCostSplitStrategy()
            )
            workflow.run()
            st.session_state["workflow"] = workflow
            st.success("Cotizaciones interpretadas y asignación calculada.")
        except (ConfigurationError, ValueError) as exc:
            st.error(str(exc))

if "workflow" in st.session_state:
    workflow: ProcurementWorkflowService = st.session_state["workflow"]

    st.subheader("Paso 2 - Cotizaciones normalizadas")
    st.dataframe(pd.DataFrame([item.model_dump(mode="json") for item in workflow.normalized_quotes]))

    st.subheader("Items descartados")
    discarded = [match.model_dump() for match in workflow.matches if not match.accepted]
    st.dataframe(pd.DataFrame(discarded) if discarded else pd.DataFrame({"resultado": ["Sin descartes"]}))

    st.subheader("Paso 3 - Asignación óptima")
    rows = []
    for product_code, allocations in workflow.allocations.items():
        for allocation in allocations:
            rows.append({
                "Producto": product_code,
                "Proveedor": allocation.supplier_code,
                "Presentación": allocation.presentation_name,
                "Cantidad": allocation.presentations,
                "Unidades base": allocation.quantity_base,
                "Costo SIN IGV": f"S/ {allocation.presentation_cost_ex_igv:.2f}",
            })
    st.dataframe(pd.DataFrame(rows))

    st.subheader("Paso 4 - Órdenes de compra preliminares")
    for order in workflow.orders:
        with st.expander(f"Proveedor {order.supplier_code} - {order.supplier.business_name}", expanded=True):
            st.write(order.executive_summary)
            st.dataframe(pd.DataFrame([item.model_dump(mode="json") for item in order.allocations]))
            c1, c2, c3 = st.columns(3)
            c1.metric("Subtotal SIN IGV", f"S/ {order.subtotal:.2f}")
            c2.metric("IGV 18%", f"S/ {order.igv:.2f}")
            c3.metric("Total", f"S/ {order.total:.2f}")

            approver = st.text_input(
                "Nombre del aprobador",
                key=f"approver_{order.supplier_code}",
            )
            col1, col2 = st.columns(2)
            if col1.button("Aprobar", key=f"approve_{order.supplier_code}"):
                try:
                    workflow.approve_order(order, approver)
                    st.success("Orden aprobada.")
                except Exception as exc:
                    st.error(str(exc))
            if col2.button("Rechazar", key=f"reject_{order.supplier_code}"):
                reason = st.text_input(
                    "Motivo", key=f"reason_{order.supplier_code}"
                )
                try:
                    workflow.reject_order(order, approver, reason)
                    st.warning("Orden rechazada.")
                except Exception as exc:
                    st.error(str(exc))
            st.write(f"Estado: **{order.status.value}**")

    if st.button("Exportar aprobadas"):
        try:
            path = workflow.export_approved()
            st.success(f"Exportado en {path}")
        except Exception as exc:
            st.error(str(exc))
