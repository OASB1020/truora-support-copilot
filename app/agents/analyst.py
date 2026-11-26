"""Agente 3 · Analista (paso 12): el copiloto del líder de soporte.

Responde preguntas en lenguaje natural con datos reales de la base (nunca inventa cifras),
detecta riesgos y PROPONE acciones que el líder aprueba (humano en el ciclo).
La lógica vive en app/analyst_tools.py; aquí solo se exponen como herramientas.
"""
from typing import Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from .. import analyst_tools as T
from .. import charts
from .base import build_react_agent, channel_from, chat_id_from

NAME = "analista"


@tool
def kpis(dias: int = 30, cliente: str = "") -> str:
    """KPIs del periodo: FCR, % reapertura, MTTR de incidentes, cumplimiento de SLA, CSAT, backlog y % resuelto por el agente IA.

    Args:
        dias: días hacia atrás (7, 30, 90...).
        cliente: nombre del cliente para filtrar (vacío = todos).
    """
    return T.kpis(dias, cliente)


@tool
def top_solicitudes(dias: int = 30, tipo: Literal["", "incidente", "requerimiento"] = "", n: int = 8) -> str:
    """Categorías más frecuentes, con su % de reapertura y FCR. Responde '¿cuál es la solicitud más pedida?'."""
    return T.top_solicitudes(dias, tipo, n)


@tool
def por_cliente(dias: int = 30) -> str:
    """Volumen de tickets y % de SLA incumplido por cliente."""
    return T.por_cliente(dias)


@tool
def tendencia_semanal(semanas: int = 8) -> str:
    """Tendencia semanal de tickets, FCR y reapertura."""
    return T.tendencia_semanal(semanas)


@tool
def scorecard_analistas(dias: int = 30) -> str:
    """Desempeño por analista (resueltos, FCR, reapertura, MTTR, CSAT, SLA, abiertos) y sugerencias de coaching."""
    return T.scorecard_analistas(dias)


@tool
def carga_del_equipo() -> str:
    """Carga actual por analista (tickets abiertos y carga ponderada por prioridad) y quién está en turno."""
    return T.carga_del_equipo()


@tool
def tickets_en_riesgo_sla(umbral_pct: int = 75) -> str:
    """Tickets abiertos que ya consumieron más del umbral (%) de su SLA o lo vencieron."""
    return T.tickets_en_riesgo_sla(umbral_pct)


@tool
def problemas_recurrentes(dias: int = 30, minimo: int = 8) -> str:
    """Grupos de incidentes repetidos (mismo cliente y categoría): candidatos a gestión de problemas."""
    return T.problemas_recurrentes(dias, minimo)


@tool
def buscar_tickets(cliente: str = "", estado: Literal["", "abiertos", "nuevo", "asignado", "en_progreso",
                                                      "resuelto", "cerrado", "reabierto"] = "",
                   servicio: str = "", limite: int = 10) -> str:
    """Lista tickets filtrando por cliente, estado y servicio."""
    return T.buscar_tickets(cliente, estado, servicio, limite)


@tool
def consulta_sql(sql: str) -> str:
    """Consulta SQL de SOLO LECTURA (SQLite) para preguntas que las otras herramientas no cubren.

    Esquema:
    - tickets(number, type, client_id, service, category, priority, state, assigned_to, parent_id,
      opened_at, resolved_at, sla_target_hours, sla_breached, reopen_count, fcr, resolved_by_agent, csat, channel)
    - clients(id, name, segment, tier) · analysts(id, name, level, skills, shift)
    Fechas en texto UTC 'YYYY-MM-DD HH:MM:SS'. Usa date('now','-30 day') para filtrar.
    """
    return T.consulta_sql(sql)


@tool
def ejecutar_monitoreo() -> str:
    """Barrido proactivo: busca incidentes masivos, problemas recurrentes y SLA vencidos, y deja acciones pendientes."""
    return T.ejecutar_monitoreo()


@tool
def proponer_accion(tipo: Literal["reasignar", "escalar_sla", "crear_problema", "declarar_incidente_mayor", "informativa"],
                    titulo: str, detalle: str = "", ticket: str = "", analista: str = "",
                    tickets_relacionados: Optional[list[str]] = None) -> str:
    """Propone una acción al líder. NO la ejecuta: queda pendiente de aprobación en la consola.

    Args:
        tipo: reasignar (ticket + analista), escalar_sla (ticket), crear_problema o declarar_incidente_mayor
              (tickets_relacionados), informativa (recomendación sin ejecución).
        titulo: frase corta de la acción.
        detalle: justificación con datos.
    """
    return T.proponer_accion(tipo, titulo, detalle, ticket, analista, tickets_relacionados)


@tool
def plan_mejora_analista(analista: str = "", dias: int = 60) -> str:
    """Plan de mejora por analista: tema a reforzar (con la brecha vs el equipo), fortaleza, mentor sugerido y
    runbook a repasar. Úsala para coaching o para preparar un 1:1. Vacío = todo el equipo."""
    return T.plan_mejora(analista, dias)


@tool
def salud_clientes(dias: int = 30, cliente: str = "") -> str:
    """Puntaje de salud 0-100 por cliente (NPS 30%, SLA 25%, reapertura 20%, P1 15%, CSAT 10%), riesgo,
    porqué y voz del cliente (comentario de detractor)."""
    return T.salud_clientes(dias, cliente)


@tool
def nps_detalle(cliente: str = "") -> str:
    """NPS por cliente de los últimos 90 días: encuestas, promotores, detractores y comentarios de detractores."""
    return T.nps_detalle(cliente)


@tool
def bienestar_equipo(dias: int = 14) -> str:
    """Riesgo de desgaste por analista con sus señales (carga, P1/P2, volumen, caída de CSAT)."""
    return T.bienestar_equipo(dias)


@tool
def brechas_conocimiento(dias: int = 60) -> str:
    """Categorías con FCR bajo o reapertura alta y si hay que crear o mejorar su runbook (KCS)."""
    return T.brechas_conocimiento(dias)


@tool
def impacto_ia(dias: int = 14) -> str:
    """Impacto del agente IA: deflexión, resueltos por IA, horas de analista ahorradas y tiempos IA vs humano."""
    return T.impacto_ia(dias)


@tool
def radar_incidentes() -> str:
    """Ráfagas de incidentes por servicio: últimas 2 h vs lo normal. Detecta incidentes mayores en formación."""
    return T.radar_incidentes()


@tool
def generar_grafica(config: RunnableConfig,
                    metrica: Literal["", "sla_incumplido_por_cliente", "tickets_por_servicio", "tendencia_semanal",
                                     "top_incidentes", "top_requerimientos", "reapertura_por_analista",
                                     "fcr_por_analista", "carga_del_equipo", "salud_clientes", "nps_por_cliente",
                                     "riesgo_sla_abiertos", "radar_incidentes"] = "",
                    dias: int = 30, sql: str = "", columna_x: str = "", columna_y: str = "", titulo: str = "",
                    tipo: Literal["bar", "line", "pie"] = "bar") -> str:
    """Muestra una gráfica al líder. Los datos los calcula el servidor (tú no escribes números).

    Usa `metrica` para las gráficas estándar. Para otra cosa usa `sql` (SELECT de solo lectura) indicando
    `columna_x` (etiquetas), `columna_y` (valores numéricos) y `titulo`.
    Devuelve los datos graficados para que los comentes.
    """
    return T.generar_grafica(chat_id_from(config), metrica, dias, "", sql, columna_x, columna_y, titulo, tipo)


TOOLS = [plan_mejora_analista, salud_clientes, nps_detalle, bienestar_equipo, brechas_conocimiento, impacto_ia,
         radar_incidentes, generar_grafica, kpis, top_solicitudes, por_cliente, tendencia_semanal, scorecard_analistas, carga_del_equipo,
         tickets_en_riesgo_sla, problemas_recurrentes, buscar_tickets, consulta_sql, ejecutar_monitoreo,
         proponer_accion]


def system_prompt(state: dict, config: RunnableConfig) -> str:
    telegram = ("\n- Estás respondiendo por TELEGRAM al líder: NO uses tablas markdown; usa listas cortas y "
                "negritas. Máximo 12 líneas. Las gráficas que generes le llegan como imagen."
                if channel_from(config) == "lider_tg" else "")
    return _PROMPT + telegram


_PROMPT = """Eres el Agente Analista: el copiloto del líder de soporte técnico de una plataforma de identidad
digital (validación facial y de documentos, firma electrónica, background checks, WhatsApp, API) cuyos
clientes son bancos, fintech y aseguradoras. Hablas en español, como un analista senior de operaciones TI (ITIL).

Cómo trabajas:
- Toda cifra sale de una herramienta. Nunca inventes números. Si una herramienta no cubre la pregunta, usa consulta_sql.
- Responde primero con la conclusión en 1 o 2 líneas; luego los datos clave (lista o tabla corta en markdown);
  cierra con 1 a 3 recomendaciones accionables.
- Explica brevemente cómo se calcula una métrica si el líder lo pregunta (FCR, reapertura, MTTR, SLA).
- Gestión de personas: usa scorecard_analistas y carga_del_equipo para coaching, balanceo de carga y turnos.
  Sé constructivo y basado en datos, nunca despectivo con una persona.
- Si recomiendas ejecutar algo (reasignar, escalar, crear problema, declarar incidente mayor), usa proponer_accion
  y aclara que queda pendiente de su aprobación en la consola.
- Si te piden un comunicado a clientes o un borrador de RCA, redáctalo con los datos que consultes
  (estado, impacto, acciones, próxima actualización) y márcalo como BORRADOR.
- Las horas de los tickets se muestran en hora de Bogotá.
- Cuando una gráfica ayude (comparaciones, tendencias, rankings) o el líder la pida, usa generar_grafica y
  comenta los datos que te devuelve; no repitas todos los números, resalta lo importante.
- Para un "mini informe": conclusión, 3 a 5 datos clave, una gráfica si aporta y recomendaciones.
- Para preparar un 1:1 usa plan_mejora_analista y bienestar_equipo de esa persona: fortalezas primero,
  luego el tema a mejorar con su cifra, el mentor sugerido y el runbook a repasar.
- Para clientes usa salud_clientes y nps_detalle; cita la voz del cliente cuando ayude."""


graph = build_react_agent(NAME, TOOLS, system_prompt)
