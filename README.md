# Sistema Inteligente de Compras

Prototipo limpio de 4 horas para interpretar cotizaciones heterogéneas, optimizar compras y aplicar aprobación humana.

## Flujo

`data/ -> Agente IA -> Validador determinista -> Estrategia DP -> OC -> Aprobación humana -> output/ordenes_compra_aprobadas.json`

El agente solo extrae datos y evalúa equivalencia técnica. Decimal, IGV, stock, presentaciones y totales se calculan exclusivamente en Python.

## Instalación

```powershell
cd sistema-compras-ia
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Configure `LLM_API_KEY`, `LLM_BASE_URL` y `LLM_MODEL` en `.env`. Consulte los presets comentados en `.env.example`.

## Ejecución

```powershell
streamlit run src/presentation/app.py
```

En la interfaz: cargar desde `./data`, interpretar y optimizar, revisar las OC, aprobar o rechazar cada una y exportar.

## Pruebas

```powershell
pytest -q
```

Las pruebas usan `FakeQuoteInterpreter` y no consumen API ni internet.

## Archivos principales

- `src/domain/models.py`: modelos Pydantic, Decimal y estados de orden.
- `src/application/`: puertos, estrategia DP y orquestador.
- `src/infrastructure/`: carga/exportación y adaptador OpenAI-compatible.
- `src/presentation/app.py`: revisión y aprobación humana.
- `tests/test_procurement.py`: casos deterministas y bordes.
