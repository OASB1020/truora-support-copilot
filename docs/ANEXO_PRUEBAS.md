# Anexo A · Datos de prueba y guía de pruebas

Todos los clientes, analistas, tickets y encuestas son **ficticios** (generados por `app/seed.py`). Este anexo se genera automáticamente desde el código con `python scripts/generar_anexo.py`.

## A.1 Accesos para la prueba

| Qué | Dónde / cómo |
|---|---|
| Página de inicio | `https://<URL-PUBLICA>/` |
| Simulador de cliente (sin Telegram) | `https://<URL-PUBLICA>/cliente` |
| Consola del líder | `https://<URL-PUBLICA>/lider` |
| API tipo ServiceNow (Swagger) | `https://<URL-PUBLICA>/docs` |
| Bot de Telegram | `@<NOMBRE_DEL_BOT>` |
| Clave del modo líder en Telegram | `/lider LIDER2026` (variable `LEADER_ACCESS_CODE`) |
| Reiniciar los datos del demo | `POST /api/demo/reset` con el encabezado `X-Admin-Token` (lo tiene el autor) |

## A.2 Catálogo de servicios

Basado en las líneas de producto públicas de Truora. Las categorías y los runbooks son ilustrativos.

### Validación facial

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | Liveness falla | RB-003 | Sí, cuando la causa es la calidad de captura |
| Incidente | Rostro no coincide (falso rechazo) | RB-004 | No (requiere revisión de evidencias por N2) |
| Incidente | Timeout en validación | — (brecha: sin runbook) | No |
| Requerimiento | Ajuste de umbral de similitud | RB-011 | Según el requerimiento |
| Requerimiento | Reporte de evidencias de validación | RB-011 | Según el requerimiento |

### Validación de documento

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | OCR no lee el documento | RB-005 | Parcial (si es por calidad de la foto) |
| Incidente | Documento válido rechazado | RB-005 | Parcial (si es por calidad de la foto) |
| Incidente | Tipo de documento no soportado | RB-005 | Parcial (si es por calidad de la foto) |
| Requerimiento | Habilitar nuevo tipo de documento | RB-011 | Según el requerimiento |
| Requerimiento | Reporte de evidencias de validación | RB-011 | Según el requerimiento |

### Firma electrónica

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | Firma no se completa | RB-007 | Parcial |
| Incidente | Documento no llega al firmante | RB-007 | Parcial |
| Incidente | Evidencia o certificado faltante | RB-007 | Parcial |
| Requerimiento | Nueva plantilla de documento | RB-011 | Según el requerimiento |
| Requerimiento | Certificado de evidencias para auditoría | RB-011 | Según el requerimiento |

### Background checks

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | Consulta demorada | RB-009 | No (depende de fuentes externas) |
| Incidente | Resultado inconsistente | RB-009 | No (depende de fuentes externas) |
| Requerimiento | Agregar fuente o país de consulta | RB-011 | Según el requerimiento |
| Requerimiento | Exportar resultados | RB-011 | Según el requerimiento |

### WhatsApp (Truconnect)

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | Bot no responde | RB-008 | Sí para plantillas rechazadas; No para caídas del bot |
| Incidente | Plantilla rechazada por Meta | RB-008 | Sí para plantillas rechazadas; No para caídas del bot |
| Incidente | Flujo no avanza | RB-008 | Sí para plantillas rechazadas; No para caídas del bot |
| Requerimiento | Configurar nuevo flujo | RB-011 | Según el requerimiento |
| Requerimiento | Nueva plantilla de mensaje | RB-011 | Según el requerimiento |

### API e integraciones

| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |
|---|---|---|---|
| Incidente | Error 401 token inválido | RB-001 | Sí |
| Incidente | Error 429 límite de peticiones | RB-002 | Sí (mitigación); el aumento de cuota es un requerimiento |
| Incidente | Webhook no recibe eventos | RB-006 | Sí, cuando el endpoint del cliente responde lento o con error |
| Requerimiento | Nuevo token o API key | RB-011 | Según el requerimiento |
| Requerimiento | Aumento de cuota | RB-011 | Según el requerimiento |
| Requerimiento | Alta de usuario en plataforma | RB-011 | Según el requerimiento |
| Requerimiento | Capacitación de integración | RB-011 | Según el requerimiento |

## A.3 Prioridad (ITIL) y SLA de resolución

| Impacto \ Urgencia | alto | medio | bajo |
|---|---|---|---|
| **alto** | P1 | P2 | P3 |
| **medio** | P2 | P3 | P4 |
| **bajo** | P3 | P4 | P4 |

Un requerimiento nunca queda por encima de P3.

| Prioridad | Cliente premium | Cliente estándar |
|---|---|---|
| P1 | 2 h | 4 h |
| P2 | 6 h | 8 h |
| P3 | 16 h | 24 h |
| P4 | 40 h | 72 h |

## A.4 Clientes registrados

Para probar como cliente, preséntese con un nombre y una de estas empresas (ej.: *«Hola, soy Marta del Banco Andino»*).

| Cliente | Segmento | Nivel | NPS (90 d) | Salud | Qué probar |
|---|---|---|---|---|---|
| **Banco Andino** | banco | premium | 43 | 68 (medio) | Token de API vencido ayer → error 401. **Ideal para probar la resolución en el primer contacto.** |
| **Banco del Caribe** | banco | premium | -34 | 60 (alto) | Webhook con timeout desde hace 3 días + problema recurrente (14 incidentes) + NPS negativo. **Ideal para probar problema recurrente y salud del cliente.** |
| **NeoBanco Nova** | banco | premium | 37 | 67 (medio) | Operación normal: sirve para requerimientos y otros incidentes. |
| **FinPlus** | fintech | estandar | 13 | 72 (medio) | Supera su cuota de 50 peticiones/s en hora pico → error 429. Resoluble en el primer contacto. |
| **Credi Rápido** | fintech | estandar | -4 | 70 (medio) | 18% de rechazos de selfie por baja calidad → liveness. Resoluble en el primer contacto (pasos de captura). |
| **PayLatam** | fintech | estandar | 69 | 88 (bajo) | Operación normal: sirve para requerimientos y otros incidentes. |
| **Seguros Horizonte** | aseguradora | estandar | 53 | 79 (medio) | Operación normal: sirve para requerimientos y otros incidentes. |
| **Cooperativa Futuro** | cooperativa | estandar | 27 | 82 (bajo) | Operación normal: sirve para requerimientos y otros incidentes. |

## A.5 Equipo de soporte (analistas ficticios)

Líder de soporte: **Oscar Sanabria**.

| Analista | Nivel | Skills | Turno |
|---|---|---|---|
| Valentina Ortiz | N3 | Validación facial, Validación de documento, Firma electrónica, Background checks, WhatsApp (Truconnect), API e integraciones | mañana |
| Diana Torres | N2 | Validación facial, Validación de documento, Background checks | mañana |
| Jorge Díaz | N2 | API e integraciones, WhatsApp (Truconnect), Firma electrónica | tarde |
| Natalia Ruiz | N2 | Firma electrónica, Validación de documento, API e integraciones | tarde |
| Paula Herrera | N2 | Validación facial, WhatsApp (Truconnect), API e integraciones | noche |
| Andrés Rojas | N1 | WhatsApp (Truconnect), Firma electrónica, Background checks | tarde |
| Camilo Pérez | N1 | Validación facial, Validación de documento, Firma electrónica | mañana |
| Felipe Castro | N1 | API e integraciones, WhatsApp (Truconnect), Background checks | noche |
| Laura Gómez | N1 | Validación facial, Validación de documento, API e integraciones | mañana |
| Santiago Mejía | N1 | Validación facial, API e integraciones, WhatsApp (Truconnect) | noche |

Turnos (hora Bogotá): mañana 06–14 · tarde 14–22 · noche 22–06. Asignación: skill → nivel según prioridad → en turno → menor carga.

## A.6 Runbooks disponibles

- **RB-001 · Error 401 – token de API inválido o vencido** · resoluble en 1er contacto: Sí
- **RB-002 · Error 429 – límite de peticiones superado** · resoluble en 1er contacto: Sí (mitigación); el aumento de cuota es un requerimiento
- **RB-003 · Validación facial: liveness falla o hay muchos rechazos por calidad** · resoluble en 1er contacto: Sí, cuando la causa es la calidad de captura
- **RB-004 · Rostro no coincide (falso rechazo)** · resoluble en 1er contacto: No (requiere revisión de evidencias por N2)
- **RB-005 · Validación de documento: el OCR no lee el documento o rechaza uno válido** · resoluble en 1er contacto: Parcial (si es por calidad de la foto)
- **RB-006 · Webhook no recibe eventos** · resoluble en 1er contacto: Sí, cuando el endpoint del cliente responde lento o con error
- **RB-007 · Firma electrónica: la firma no se completa o el documento no llega** · resoluble en 1er contacto: Parcial
- **RB-008 · WhatsApp (Truconnect): el bot no responde, el flujo no avanza o la plantilla fue rechazada** · resoluble en 1er contacto: Sí para plantillas rechazadas; No para caídas del bot
- **RB-009 · Background checks: consulta demorada o resultado inconsistente** · resoluble en 1er contacto: No (depende de fuentes externas)
- **RB-010 · Protocolo de incidente mayor (P1 / varios clientes afectados)** · resoluble en 1er contacto: No
- **RB-011 · Catálogo de requerimientos frecuentes** · resoluble en 1er contacto: Depende del requerimiento

## A.7 Escenarios de prueba

### Como cliente (Telegram o `/cliente`)

| # | Escriba | Resultado esperado |
|---|---|---|
| C1 | «Hola, soy Marta del Banco Andino» | El agente identifica a la empresa. |
| C2 | «Desde ayer la integración nos rechaza todo y dice no autorizado» | Agente RAG: revisa la telemetría, detecta el token vencido y da los pasos del RB-001. |
| C3 | «Listo, ya generé la key nueva y funciona» | Registra el caso resuelto en el primer contacto y pide calificación de 1 a 5. |
| C4 | «2, tardaron en entenderme» | Registra CSAT 2/5 → alerta «Cliente insatisfecho» al líder. |
| C5 | /reset · «Soy Pedro de FinPlus. Usuarios reales salen rechazados porque el rostro no coincide con la cédula, van 40 hoy» | No es resoluble en primer contacto (RB-004) → pasa a Triage: incidente P1/P2 asignado a un N2/N3 de Validación facial, con el motivo. |
| C6 | «Necesito dar de alta un usuario para el área de riesgo» | Triage: requerimiento P3/P4 asignado a un N1/N2. |
| C7 | «¿Cómo van mis casos?» | Lista los casos abiertos de la empresa. |
| C8 | «El portal de facturación no me deja descargar la factura» | Fuera del catálogo: no inventa pasos; crea el caso «Por clasificar» asignado a N3. |

### Como líder por Telegram

| # | Escriba | Resultado esperado |
|---|---|---|
| L1 | /lider LIDER2026 | Activa el modo líder y suscribe el chat a las alertas. |
| L2 | /simular | En segundos, el bot ENVÍA por iniciativa propia «🚨 POSIBLE INCIDENTE MAYOR» con clientes, tickets y botones. |
| L3 | Botón «✅ Aprobar» | Crea el incidente mayor P1 y vincula los tickets; queda en la auditoría. |
| L4 | «¿Cómo vamos este mes?» | Mini informe con FCR, reapertura, MTTR, SLA y CSAT. |
| L5 | «Muéstrame en una gráfica la salud de los clientes» | Respuesta con la imagen de la gráfica y su fuente. |
| L6 | «Prepárame el 1:1 con Paula Herrera» | Fortalezas, tema a mejorar con su cifra, mentor sugerido y señales de desgaste. |
| L7 | /cliente → probar C1–C8 → /lider CLAVE | Cambia de rol sin perder las alertas de líder. |
| L8 | /pendientes · /aprobar N · /rechazar N | Gestiona las aprobaciones desde Telegram. |

### En la consola del líder (`/lider`)

- **Simular incidente masivo** → el radar marca 🚨, aparece la acción pendiente y llega la alerta por Telegram.
- Hacer C1–C4 desde Telegram con la consola abierta → la Actividad en vivo y los indicadores ▲/▼ cambian solos.
- Chat: *«Muéstrame en una gráfica el SLA incumplido por cliente este mes»* → gráfica con su fuente.

### Por API (Entrada 2)

- `GET /api/now/table/incident?sysparm_query=priority=P1^companyLIKEAndino&sysparm_limit=5`
- `GET /api/now/table/sys_user` (analistas) · `GET /api/now/table/core_company` (clientes)

## A.8 Patrones sembrados en los datos (lo que el sistema debería descubrir)

- Incidente masivo de *Timeout en validación* hace 12 días (varios clientes a la vez).
- Problema recurrente: webhooks del **Banco del Caribe**.
- Reapertura alta en *Rostro no coincide* y *OCR*; la categoría *Timeout en validación* **no tiene runbook** (brecha).
- **Paula Herrera** con sobrecarga de P1/P2 y caída de CSAT (riesgo de desgaste).
- Piloto del agente IA en los últimos 14 días (casos resueltos por IA).
- Backlog con tickets cerca de vencer el SLA.
