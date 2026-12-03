# Decisiones técnicas

**Arquitectura:** se usa una estructura de capas compacta. El dominio concentra modelos, estados y excepciones; la aplicación define Protocols, Strategy y el orquestador; infraestructura adapta archivos y LLM; presentación expone Streamlit.

**Strategy + Adapter:** `MinCostSplitStrategy` usa programación dinámica entera sobre cantidades reales y presentaciones cerradas. `OpenAICompatibleQuoteAdapter` convierte formatos heterogéneos y produce JSON tipado. Ambos son reemplazables mediante puertos.

**IA vs. código:** el LLM interpreta texto, semántica y equivalencias técnicas. Python valida códigos y precios, convierte IGV con `Decimal`, verifica stock y presenta resultados. Justificaciones se generan con resultados ya calculados.

**Supuestos:** IGV peruano 18%; precios de cotizaciones heterogéneas se consideran por presentación según el texto. Los códigos de producto determinan la clave técnica; los distractores se descartan por especificación.

**Seguridad:** API keys solo en `.env`; datos de cotización están delimitados por `<untrusted_quote_data>` y el sistema instruye a ignorar órdenes incrustadas. Solo se exporta JSON local de órdenes aprobadas.

**Limitaciones:** requiere acceso al endpoint configurado para ejecutar interpretación real. El modelo puede clasificar mal equivalencias semánticas, por lo que el validador determinista y la revisión humana siguen siendo obligatorios.

**Uso real de herramientas de IA y correcciones manuales (completar):**

- Herramientas utilizadas:
- Correciones manuales realizadas:
- Limitaciones observadas y decisiones tomadas:
