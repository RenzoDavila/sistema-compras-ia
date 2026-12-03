# Decisiones técnicas, uso de IA y limitaciones

## 1. Arquitectura y separación IA vs. código determinista
- **Arquitectura en capas**: `domain` (modelos Pydantic, `Decimal`, reglas de transición de estados), `application` (puertos `Protocol`, estrategia de optimización `MinCostSplitStrategy` y servicio `ProcurementWorkflowService`), `infrastructure` (`FileLoader`, `OpenAICompatibleQuoteAdapter`) y `presentation` (Streamlit).
- **Qué resuelve el agente de IA**: `OpenAICompatibleQuoteAdapter` lee las tres cotizaciones heterogéneas (CSV estándar, CSV con `;` y coma decimal, y correo en texto libre), normaliza nombres de productos y presentaciones hacia los códigos `SOL-001`..`SOL-004`, y evalúa cumplimiento técnico descartando distractores (papel de 70 g/m² y plumón permanente).
- **Qué resuelve el código determinista**: validación estricta de esquema, conversión de stock de presentaciones a unidades base, cálculo monetario exacto con `Decimal` (IGV 18% con `ROUND_HALF_UP`), programación dinámica entera (`MinCostSplitStrategy`) para minimizar costo total respetando stock y empaques cerrados, generación de explicaciones verificables y control de aprobación humana (`PENDING_APPROVAL` → `APPROVED` / `REJECTED`).

## 2. Supuestos adoptados
- IGV peruano del 18% (`IGV_FACTOR = 1.18`); la comparación de menor costo se realiza en soles **SIN IGV** (equivalente en ordenamiento a comparar CON IGV) y las órdenes muestran subtotal, IGV y total verificables.
- En los CSV de los proveedores A y B, las columnas `stock` y `disponible` representan unidades de venta/presentación (ej. `40` cajas × 12, `50` paquetes × 4, `20` bolsas × 15 kg, `10` sacos × 25 kg). Cuando la cotización C no declara límite de stock (papel, plumones y detergente), se asume disponibilidad suficiente para cubrir la solicitud; para archivadores C se respeta el límite explícito de 40 unidades.
- Las presentaciones en caja, paquete, bolsa, saco y docena se modelan como indivisibles; el detergente de C ("se vende por kilo") es divisible por kilo.
- Los correos de `proveedores.csv` terminan en `.example.com`; el prototipo no realiza envíos SMTP reales y exporta únicamente las órdenes explícitamente aprobadas en `output/ordenes_compra_aprobadas.json`.

## 3. Seguridad
- Claves de API únicamente en `.env` (excluido en `.gitignore`; plantilla en `.env.example`), nunca en el código fuente.
- Mitigación de *prompt injection*: las cotizaciones crudas se encapsulan en `<untrusted_quote_data>` sanitizando cierres de etiqueta internos, y Python valida códigos `SOL-*`, precios positivos, unidades enteras y stock no negativo sin confiar en totales ni instrucciones del texto externo.

## 4. Uso de IA, revisiones y correcciones realizadas
- **Tareas asistidas por IA**: generación de estructura modular inicial, adaptador compatible con OpenAI, estrategia DP, interfaz Streamlit y suite `pytest`.
- **Errores detectados y corregidos manualmente durante la revisión**:
  1. `FileLoader` esperaba columnas `unidad_base` y `codigo` en lugar de `unidad` (`solicitud_compra.csv`) e `id` (`proveedores.csv`), lo que provocaba `KeyError`.
  2. El adaptador LLM no enviaba `supplier_code` en el prompt, no manejaba coma decimal (`17,70`) y no distinguía si el stock venía por presentación o unidad base.
  3. El filtro de descartes por `(supplier_code, product_code)` podía colisionar cuando un mismo proveedor ofertaba un ítem válido y un distractor para el mismo `SOL-*` (`PA-101` vs. `PA-102`; ítem `2` vs. `3`); se añadió `supplier_item_code`.
  4. `MinCostSplitStrategy` multiplicaba el precio unitario redondeado en lugar del precio de presentación, no limitaba correctamente presentaciones divisibles y fallaba silenciosamente ante stock insuficiente en vez de lanzar `InsufficientStockError`.
  5. En la UI Streamlit, el campo `Motivo` de rechazo estaba dentro del `if button("Rechazar")`, impidiendo rechazar órdenes; además `export_approved()` bloqueaba exportar órdenes aprobadas si otra había sido rechazada.

## 5. Limitaciones conocidas
- La extracción inicial depende de la disponibilidad y calidad del endpoint LLM configurado en `.env` (aunque las pruebas deterministas corren 100% offline con mocks).
- No implementa envío real de correos ni re-optimización automática si un aprobador rechaza una orden parcial (requiere volver a ejecutar o ajustar criterios).
- La optimización prioriza exclusivamente el menor costo total cumpliendo especificación y stock; no pondera plazo de entrega ni forma de pago (crédito vs. contado).
