# Bitácora de construcción – Copiloto de Soporte Agéntico (Truora)

Registro paso a paso de lo que se construyó con Claude Code, por qué y cómo se verificó.

## Arquitectura objetivo
- **Entradas:** (1) Telegram, lenguaje natural del cliente; (2) base de datos simulada con API tipo ServiceNow.
- **Orquestador (LangGraph):** decide qué agente atiende cada mensaje.
- **Agentes:** 1) Triage, 2) RAG de runbooks, 3) Analista.
- **Salidas:** respuesta en Telegram, ticket creado y asignado, dashboard y chat del líder. Humano en el ciclo para acciones críticas.

---

## Paso 1 · Estructura y configuración (`app/config.py`)
- **Qué:** carpeta del proyecto y lectura de variables de entorno (clave de OpenAI, token de Telegram, reglas).
- **Por qué:** ninguna clave queda escrita en el código; se cambian desde `.env` o desde el panel del hosting.

## Paso 2 · Base de datos (`app/db.py`)
- **Qué:** SQLite con tablas inspiradas en una herramienta ITSM: `tickets`, `clients`, `contacts`, `analysts`, `ticket_events`, `integration_status`, `agent_audit`, `pending_actions`.
- **Por qué:** es la "Entrada 2". `agent_audit` guarda cada decisión de un agente (trazabilidad para banca). `pending_actions` es la bandeja del humano en el ciclo.

## Paso 3 · Catálogo y reglas ITIL (`app/catalog.py`)
- **Qué:** servicios de Truora (validación facial, documento, firma electrónica, background checks, WhatsApp, API), categorías de incidentes y requerimientos, matriz **impacto × urgencia = prioridad** y SLA por prioridad y tipo de cliente (premium / estándar).
- **Por qué:** la prioridad y el SLA se calculan con reglas fijas, no por el LLM. El LLM solo extrae impacto y urgencia de la conversación.

## Paso 4 · Datos sintéticos (`app/seed.py`)
- **Qué:** unos 1.500 tickets de 90 días, 8 clientes y 10 analistas (todos ficticios), con patrones escondidos:
  - un incidente masivo de "Timeout en validación" hace 12 días,
  - webhooks del Banco del Caribe fallando de forma recurrente,
  - un analista con el doble de reaperturas,
  - backlog con tickets cerca de vencer el SLA,
  - telemetría de integraciones (token vencido, cuota superada, baja calidad de selfies).
- **Ejecutado:** `python -m app.seed` → `{'seeded': True, 'tickets': ~1500}`

## Paso 5 · Runbooks (`app/runbooks/*.md`)
- **Qué:** 11 runbooks ilustrativos con síntomas, diagnóstico, pasos para el cliente, pasos para el analista y escalamiento. Cada uno indica si es **resoluble en el primer contacto**.

## Paso 6 · Buscador RAG (`app/rag.py`)
- **Qué:** índice TF-IDF por secciones de cada runbook.
- **Por qué TF-IDF y no embeddings:** costo cero, funciona sin red y es explicable. La interfaz `search()` permite cambiarlo por embeddings después.
- **Verificado:** "la api me responde 401" → RB-001; "no llegan los eventos al webhook" → RB-006; "no pasan la prueba de vida" → RB-003.

## Paso 7 · Asignación explicable (`app/assignment.py`)
- **Regla:** skill del servicio → nivel según prioridad (P1/P2 a N2/N3) → analistas en turno → menor carga ponderada (P1=4, P2=3, P3=2, P4=1).
- **Verificado:** "5 analistas con skill 'Firma electrónica' · prioridad P1 → solo N2/N3 · en turno (tarde) · menor carga ponderada (9 pts)".

## Paso 8 · Adaptador ITSM (`app/itsm.py`)
- **Qué:** crear, consultar, actualizar y reabrir tickets; identificar al cliente; leer la telemetría de su integración.
- **Por qué:** los agentes solo hablan con esta interfaz. Para usar un ServiceNow real se cambia `ITSM_MODE=servicenow` (esqueleto incluido).

## Paso 9 · Métricas y monitoreo (`app/metrics.py`, `app/monitor.py`, `app/actions.py`)
- **KPIs:** FCR, reapertura, MTTR, cumplimiento de SLA, CSAT, backlog, % resuelto por el agente IA, top de solicitudes, scorecard por analista, sugerencias de coaching.
- **Monitoreo:** incidente masivo (≥4 tickets del mismo servicio, de ≥2 clientes, en 60 min), problemas recurrentes y riesgo de SLA. **Solo propone**; el líder aprueba en `actions.py`.
- **Ejecutado:** `python tests/test_core.py` → 8 pruebas OK.
- **Resultado (30 días):** FCR 41,6% · reapertura 6,8% · MTTR 11,6 h · SLA 90,1% · backlog 57.

## Paso 10 · Orquestador + Agente 1 · Triage (`app/agents/base.py`, `triage.py`, `orchestrator.py`)
- **base.py:** el estado del grafo (`SupportState`), el modelo (`get_llm`), el tope diario de costo (`guard_budget`) y `build_react_agent`, que arma cada agente como un ciclo ReAct: *razona → pide herramienta → ve el resultado → responde*. `view_for` muestra a cada agente solo sus propias llamadas a herramientas y recorta el historial para controlar el costo.
- **triage.py:** 4 herramientas: `identificar_cliente`, `crear_caso`, `consultar_casos`, `reabrir_caso`. El LLM extrae tipo, servicio, categoría, impacto y urgencia; la prioridad, el SLA y la asignación los calcula el código.
- **orchestrator.py:** grafo principal. El orquestador clasifica la intención con **salida estructurada** (Pydantic `Route`) y enruta: problema → RAG (paso 11, mientras tanto va a Triage), requerimiento o estado de caso → Triage, líder → Analista (paso 12). `MemorySaver` guarda la conversación por chat (`thread_id`). Cada ruta queda en `agent_audit`.
- **scripts/chat_cli.py:** chat por terminal para probar sin Telegram (`/audit` muestra las decisiones de los agentes).
- **Verificado aquí:** sintaxis OK (`py_compile`). La prueba con el LLM se hace en el equipo local con la API key.

## Paso 11 · Agente 2 · RAG de runbooks (`app/agents/rag_agent.py`)
- **Meta:** resolver en el primer contacto (sube el FCR y baja la carga del equipo).
- **Herramientas:** `identificar_cliente`, `ver_estado_integracion` (telemetría de 24 h de la cuenta del cliente), `buscar_runbook`, `leer_runbook`, `registrar_resolucion_primer_contacto` (ticket resuelto con FCR = 1 y `resolved_by_agent` = 1) y `escalar_a_triage`.
- **Traspaso RAG → Triage:** `escalar_a_triage` es una *stop tool*: apenas se ejecuta, el agente RAG termina y el grafo pasa a Triage en el mismo turno. Triage ve el diagnóstico como "nota interna" y crea el caso sin repetir preguntas.
- **Casos desconocidos:** sin runbook aplicable, el agente no inventa pasos y escala. Un servicio fuera del catálogo se crea como "Por clasificar" y se asigna al N3 de menor carga.
- **Mejora del buscador:** palabras clave y sinónimos en cada runbook, más palabras genéricas como stopwords ("error", "falla"). "no autorizado" → RB-001 (antes daba RB-002); "factura" o "impresora" → sin resultados.
- **Verificado:** `python tests/test_core.py` → 10 pruebas OK.

## Paso 12 · Agente 3 · Analista (`app/analyst_tools.py` + `app/agents/analyst.py`)
- **Dos capas:** `analyst_tools.py` tiene la lógica en Python puro (se prueba sin LLM) y `agents/analyst.py` solo la expone como herramientas al LLM.
- **12 herramientas:** `kpis`, `top_solicitudes`, `por_cliente`, `tendencia_semanal`, `scorecard_analistas` (incluye coaching), `carga_del_equipo`, `tickets_en_riesgo_sla`, `problemas_recurrentes`, `buscar_tickets`, `consulta_sql`, `ejecutar_monitoreo` y `proponer_accion`.
- **Seguridad de `consulta_sql` (text-to-SQL):** conexión SQLite en modo *read-only*, solo `SELECT`/`WITH`, una sola sentencia, palabras peligrosas bloqueadas y máximo 50 filas. Cada consulta queda auditada.
- **Humano en el ciclo:** `proponer_accion` nunca ejecuta; deja la acción en `pending_actions` para que el líder la apruebe.
- **Orquestador:** el canal `lider` va directo al Analista.
- **Verificado (preguntas del líder simuladas sobre las herramientas):**
  - KPIs 30 días: 530 tickets · FCR 41,2% · reapertura 6,7% · MTTR 11,7 h · SLA 90,1% · CSAT 4,0 · backlog 54.
  - Requerimiento más pedido: "Ajuste de umbral de similitud" (33). Incidente con más reapertura: "Rostro no coincide" (20%).
  - Coaching: Camilo Pérez, 12,2% de reapertura vs. 7,4% del equipo; reforzar "Evidencia o certificado faltante".
  - Problema recurrente: webhooks del Banco del Caribe (14 incidentes en 30 días).
  - SQL `DELETE`, `UPDATE` y sentencias encadenadas → rechazados.
  - `python tests/test_core.py` → 11 pruebas OK.

## Paso 13 · Canales, API y consola web
- **`itsm_table.py` + rutas `/api/now/table/*` (Entrada 2):** imita la Table API de ServiceNow sobre la base simulada. Tablas `incident`, `sc_request`, `problem`, `task`, `core_company` y `sys_user`; filtros `sysparm_query` (`=`, `!=`, `LIKE`, `^`, `ORDERBY`), `sysparm_limit` y `sysparm_fields`. Crear incidentes por API exige el encabezado `X-Admin-Token`.
- **`telegram_bot.py` (Entrada 1):** webhook protegido con un secreto, comandos `/start`, `/reset` y `/miid`, límite de mensajes por minuto, aviso de "escribiendo…". `scripts/telegram_polling.py` permite probar en local sin URL pública.
- **`main.py` (FastAPI):** páginas `/`, `/cliente`, `/lider` y `/docs` (Swagger); `/api/chat` con límite de mensajes por sesión; `/api/dashboard`; aprobar o rechazar acciones; monitoreo; simulación de incidente masivo; reinicio del demo.
- **`dashboard.py`:** arma todos los datos de la consola en una sola llamada.
- **Pantallas (`static/`):** consola del líder (8 KPIs, acciones pendientes con Aprobar/Rechazar, gráficas, riesgo de SLA, requerimientos más pedidos, equipo con coaching, carga y turno, últimos tickets, auditoría, chat con el Analista) y simulador de cliente con mensajes de prueba.
- **Verificado:** sintaxis de Python y JavaScript OK; capturas reales con datos (`docs/consola-lider.png`, `docs/cliente.png`). Robustez: si la librería de gráficas no carga, el resto de la consola sigue funcionando. `python tests/test_core.py` → 13 pruebas OK.

## Paso 13b · Rediseño: "lo que su herramienta ITSM no le dice"
**Por qué:** la consola mostraba lo mismo que ServiceNow (SLA vencidos, volúmenes). Ahora muestra insights que un ITSM no calcula; lo operativo clásico queda como franja de referencia y se le pide al Agente Analista.
- **`insights.py`**, 6 insights con fórmula documentada:
  1. **Plan de mejora por analista:** tema a reforzar (brecha de reapertura o de tiempo vs el equipo en la misma categoría), fortaleza, **mentor sugerido** y runbook a repasar (mapa explícito categoría → runbook en `catalog.py`).
  2. **Salud del cliente (0–100):** NPS 30% · SLA 25% · reapertura 20% · P1 15% · CSAT 10%; semáforo < 65 / 65–79 / ≥ 80, con el porqué y la voz del cliente.
  3. **Bienestar del equipo:** 4 señales de desgaste (carga, P1/P2, volumen, caída de CSAT); alto con 3 o más.
  4. **Brechas de conocimiento (KCS):** categorías con FCR bajo o reapertura alta → crear o mejorar el runbook.
  5. **Impacto del agente IA:** deflexión y horas ahorradas (parámetro `AHT_N1_MIN`, 25 min).
  6. **Radar de incidentes:** ventana de 2 h vs la tasa normal; alerta con ≥ 4 incidentes y ≥ 5× lo normal.
- **Datos nuevos (`seed.py`):** encuestas NPS con comentarios (40–60 por cliente), piloto del agente IA (14 días) y señal de desgaste en una analista.
- **Gráficas validadas (`charts.py`):** el Analista elige QUÉ graficar (12 métricas o un SELECT de solo lectura) y el servidor calcula los datos y adjunta la **fuente**. El LLM recibe los mismos números para comentarlos. +8 herramientas del Analista (plan de mejora, salud, NPS, bienestar, brechas, impacto IA, radar, gráfica).
- **Problemas encontrados y corregidos en las pruebas:**
  - El runbook sugerido era incorrecto por búsqueda de texto → mapa explícito; "Timeout en validación" no tiene runbook y aparece como brecha.
  - El radar de 24 h daba falsas alarmas y no detectaba la ráfaga → ventana de 2 h.
  - El NPS variaba por muestra pequeña → 40–60 encuestas por cliente.
- **Verificado:** `python tests/test_core.py` → 14 pruebas OK; captura `docs/consola-lider.png` sin errores de JavaScript.

## Paso 13c · Datos en vivo: cada interacción actualiza la consola y el histórico
- **Cómo fluye:** Telegram → agente → escribe en la misma base (ticket, eventos, auditoría) → la consola recalcula KPIs e insights desde la base cada 10 s (sin caché) → el Agente Analista consulta la base en el momento.
- **Actividad en vivo:** panel con los últimos eventos (creado, asignado y por qué, resuelto por IA, calificado, reabierto) con su canal; lo nuevo se resalta.
- **Indicadores de cambio:** ▲/▼ durante 60 s cuando cambian el FCR, la reapertura, el backlog, los clientes en riesgo, el desgaste o las horas ahorradas por IA.
- **CSAT desde el chat:** tras resolver en el primer contacto, el Agente RAG pide una calificación de 1 a 5 (`registrar_calificacion`). Con ≤ 2 se propone al líder "seguimiento a cliente insatisfecho". Solo el cliente dueño del caso puede calificarlo.
- **NPS vs CSAT:** el NPS es relacional (encuesta periódica) y no se pregunta en cada caso; el CSAT es transaccional (por atención).
- **Verificado:** con la consola abierta en un navegador, se simularon dos conversaciones de Telegram y, sin recargar, la consola mostró los casos nuevos, horas IA 6,7 → 7,1 h ▲, backlog +1 y la alerta de cliente insatisfecho (`docs/consola-en-vivo.png`). `python tests/test_core.py` → 15 pruebas OK.

## Paso 13d · Líder en Telegram (modo con clave), alertas proactivas y anexo de pruebas
- **Dos modos en el mismo bot (`telegram_bot.py`):** cliente (por defecto) y líder (`/lider CLAVE`, variable `LEADER_ACCESS_CODE`). Comandos `/cliente`, `/salir`, `/pendientes`, `/aprobar N`, `/rechazar N` y `/simular`. Bloqueo de 1 hora tras 5 claves incorrectas. La tabla `telegram_users` guarda el modo y quién recibe alertas.
- **Alertas proactivas (`notifier.notify_leader`):** el bot escribe por iniciativa propia a todos los líderes registrados. *Posible incidente mayor* (servicio, clientes, tickets y botones ✅/✖️ que ejecutan la aprobación), *nuevo P1* y *cliente insatisfecho* (CSAT ≤ 2). Si el incidente pendiente crece en ≥ 4 tickets, envía una actualización.
- **Respuestas del Analista en Telegram:** formato HTML de Telegram (negritas, listas, sin tablas) y las gráficas llegan como **imagen PNG** (`charts.to_png`, matplotlib) con su fuente.
- **Consola:** muestra qué líderes reciben alertas por Telegram.
- **Anexo de pruebas (`scripts/generar_anexo.py` → `docs/ANEXO_PRUEBAS.md`):** se genera desde el código y la base: accesos, catálogo con runbooks, matriz ITIL y SLA, clientes con qué probar en cada uno, equipo, runbooks, escenarios C1–C8 (cliente) y L1–L8 (líder), y patrones sembrados.
- **Verificado:** prueba de punta a punta del bot (cliente → clave errada → clave correcta → Analista → /simular → alerta con botones → clic en Aprobar → incidente mayor creado → alerta P1 → bloqueo por fuerza bruta → gráfica PNG). `python tests/test_core.py` → 15 pruebas OK.

## Paso 13e · Documentación y preparación de la publicación
- **Documento de entrega (Claude Docs):** pestaña principal con esqueleto y preguntas guía para que Oscar redacte con sus palabras, el diagrama de arquitectura, el Anexo A y las Notas de apoyo (borrador de referencia que no se entrega).
- **Manual de usuario** y **guion del video (5 min)** en documentos aparte.
- **Publicación:** `render.yaml` (Blueprint de Render, plan starter para que el bot no se duerma), `README.md` con la ejecución local y la publicación. La URL pública se toma sola de `RENDER_EXTERNAL_URL` y el webhook de Telegram se registra al arrancar; si Telegram falla, el servidor arranca igual.

## Paso 14a · Primera prueba con OpenAI real: tono y velocidad
- **Tono:** guía de tono en los prompts de los agentes RAG y Triage (cálido, saluda por el nombre, reconoce el impacto, prioridad en palabras humanas, cierra con el siguiente paso).
- **Agente que "anunciaba" sin actuar:** el modelo respondía "voy a revisar, un momento" y terminaba su turno. `base.py` lo detecta y repite la consulta con `tool_choice="required"` en el mismo turno; queda auditado como `reintento_por_anuncio`.
- **Velocidad:** el RAG llama en paralelo a la telemetría y al buscador, y `buscar_runbook` adjunta el runbook principal (una consulta al modelo menos). En Telegram, el aviso "escribiendo…" se renueva cada 4 s mientras los agentes trabajan.

## Paso 14b · Revisión de escenarios, protección por desgaste y rediseño de la consola
- **Alertas pendientes al entrar como líder:** al activar `/lider`, el bot envía el resumen de lo pendiente (lo más crítico primero) con botones. Antes, lo ocurrido sin un líder registrado no le llegaba a nadie.
- **Revisión de los 16 escenarios del anexo:** las herramientas de cada escenario responden correctamente con datos reales; toda la lógica tarda 0,5 s (la espera es del modelo).
- **Asignación que protege el bienestar:** el P1 de C5 iba a la analista con riesgo alto de desgaste. Ahora, si hay alternativa, se protege y queda escrito en el motivo de la asignación.
- **Consola en 5 zonas:** Ahora mismo · Mi equipo (una tarjeta por analista que une desgaste y plan de mejora) · Mis clientes · Conocimiento · Trazabilidad (auditoría plegada). Radar como semáforo por servicio.

## Paso 14c · Calificación que no se registraba, consistencia y monitoreo automático
- **Causa encontrada en la auditoría:** el orquestador clasificaba "2, tardaron en entenderme" como saludo y lo enviaba a Triage, que no tenía la herramienta de calificar. Corrección: intención nueva `calificacion` → RAG, y Triage también tiene `registrar_calificacion`.
- **Consistencia:** el RAG a veces no consultaba la telemetría. Ahora la telemetría de la cuenta del cliente va siempre en su contexto; además recibe el catálogo para registrar la categoría exacta.
- **Monitoreo automático (`monitor.start_background_monitor`, cada 5 min):** revisa SLA, problemas recurrentes e incidentes masivos y envía al líder UN resumen con botón "Ver y decidir". Cada acción se avisa una sola vez (columna `notified`). Corre en el servidor y en el modo polling local.

## Paso 14d · Publicación en Render: webhook de Telegram y chat del líder
- **Bot sin respuesta en Render:** Telegram solo acepta `A-Z a-z 0-9 _ -` en el secreto del webhook; el valor generado por Render podía traer otros símbolos y el registro fallaba. Ahora el secreto se normaliza con SHA-256 (siempre válido). Si Telegram rechaza el webhook, queda en el log.
- **Diagnóstico:** `GET /api/telegram/status` (URL registrada, errores, mensajes en cola) y `POST /api/telegram/register` (con `X-Admin-Token`) para volver a registrarlo.
- **Chat del líder:** sugerencias en una sola fila desplazable que se ocultan tras la primera pregunta (botón 💡); panel más ancho y tablas con desplazamiento horizontal.
