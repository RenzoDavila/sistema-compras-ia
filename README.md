# Sistema Inteligente de Compras

Prototipo funcional para interpretar cotizaciones heterogéneas con un agente de IA, comparar ofertas en igualdad de condiciones, optimizar la compra al menor costo y someter las órdenes preliminares a aprobación humana explícita.

## Flujo

`data/ -> Agente IA (extracción y equivalencia) -> Validación y conversión Decimal/Stock -> Estrategia DP -> Órdenes preliminares -> Aprobación humana -> exportación JSON y correo .eml simulado`

El agente de IA interpreta texto, formatos heterogéneos y equivalencias técnicas. Todas las conversiones de IGV (18%), unidades de stock, cálculos monetarios (`Decimal`), optimización entera y totales se ejecutan determinísticamente en Python.

## Instalación

```powershell
cd sistema-compras-ia
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Configura `LLM_API_KEY`, `LLM_BASE_URL` y `LLM_MODEL` en `.env` (el archivo `.env` está excluido de Git). Consulta los presets comentados en `.env.example` (OpenAI, Gemini, Groq u Ollama local).

## Ejecución

```powershell
py -m streamlit run src/presentation/app.py
```

En la interfaz:
1. Pulsa **Cargar caso desde ./data** para inspeccionar la solicitud, proveedores y cotizaciones originales (`A`, `B`, `C`).
2. Pulsa **Interpretar cotizaciones con Agente IA y optimizar** para normalizar precios (SIN y CON IGV), descartar ítems no conformes y ver la asignación óptima con su explicación por producto.
3. Revisa cada orden preliminar, ingresa tu nombre de aprobador y pulsa **Aprobar orden** o **Rechazar orden** (indicando motivo).
4. Solo una orden aprobada habilita **Enviar OC por correo (simulado)**. Genera un `.eml` local en `output/`, con la OC en JSON adjunta; la vista previa aparece en un desplegable. No hay envío SMTP y el destinatario debe pertenecer a `.example.com`.
5. Una vez revisadas todas las órdenes, pulsa **Exportar órdenes aprobadas** para guardar y descargar `output/ordenes_compra_aprobadas.json`.

## Pruebas

```powershell
py -m pytest -v
```

Las pruebas usan dobles deterministas (`FakeQuoteInterpreter` y cliente OpenAI simulado) y no consumen API ni internet.

## Documentación y estructura

- `DECISIONES.md`: decisiones de arquitectura, supuestos, seguridad, uso de IA, errores corregidos y limitaciones.
- `src/domain/models.py`: modelos Pydantic, conversiones `Decimal` y máquina de estados de órdenes.
- `src/application/`: puertos (`Protocol`), estrategia DP (`MinCostSplitStrategy`) y orquestador (`ProcurementWorkflowService`).
- `src/infrastructure/`: carga/exportación (`FileLoader`), adaptador compatible con OpenAI (`OpenAICompatibleQuoteAdapter`) y notificador local (`SimulatedEmailNotifier`).
- `src/presentation/app.py`: aplicación Streamlit con trazabilidad y aprobación humana.
- `tests/test_procurement.py`: suite determinista de dominio, adaptador, optimización y aprobación.
