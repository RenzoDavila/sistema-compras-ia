# Decisiones técnicas

## Arquitectura y responsabilidades
El prototipo separa dominio, aplicación, infraestructura y presentación. `OpenAICompatibleQuoteAdapter` interpreta cotizaciones heterogéneas y clasifica equivalencias; `MinCostSplitStrategy` optimiza la compra usando código determinista. Python valida la respuesta del modelo, normaliza stock y presentaciones, calcula importes con `Decimal` y aplica IGV de 18%. La comparación busca el menor costo SIN IGV, respetando existencias y empaques indivisibles. Las órdenes permanecen preliminares hasta que una persona las aprueba o rechaza.

El envío opcional también requiere aprobación. `SimulatedEmailNotifier` genera un `.eml` local con la orden JSON adjunta usando `EmailMessage`; no conecta a SMTP. Solo permite direcciones bajo `.example.com`, y la interfaz muestra la vista previa y la ruta del archivo.

## Supuestos y limitaciones
- `stock` y `disponible` en las cotizaciones A/B se interpretan como presentaciones; C no limita el stock de papel, plumones ni detergente, y declara 40 archivadores. El detergente C se vende por kilo.
- El objetivo de optimización es exclusivamente costo; no pondera plazo de entrega ni forma de pago.
- La interpretación depende del modelo y endpoint configurados. Una persona debe revisar la propuesta; la IA no autoriza compras ni calcula precios, impuestos o asignaciones.
- Las cotizaciones se tratan como datos no confiables, se delimitan con `<untrusted_quote_data>` y se neutralizan etiquetas de cierre. El adaptador valida esquema, booleanos, códigos, precios, unidades y stock.
- Las claves se configuran en `.env`, excluido por `.gitignore`; `.env.example` no contiene secretos. Los archivos `.eml` y JSON son artefactos locales ignorados en `output/`.

## Uso de IA y revisión
Se usó Copilot en VS Code como apoyo para implementar y revisar el adaptador, la estrategia de optimización, la interfaz y las pruebas. Las sugerencias se contrastaron con los cinco archivos reales del caso y con `pytest`. Durante la revisión se corrigieron los encabezados reales (`unidad`, `id`), la coma decimal y la conversión de stock; también se reforzó el rechazo de respuestas con decisiones booleanas ausentes o inválidas. El envío simulado se verificó con archivos `.eml` temporales, sin contactar destinatarios. Quien presente el proyecto debe revisar y poder explicar estos componentes y sus límites.
