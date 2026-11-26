"""Lógica de las herramientas del Agente Analista (paso 12), en Python puro.

Separada del LLM para poder probarla sola (tests/test_core.py). El agente
(app/agents/analyst.py) solo envuelve estas funciones como herramientas.
"""
import json
import re

from . import db, metrics, monitor
from .assignment import current_shift, team_load
from .itsm import get_itsm

SCHEMA_DOC = """Tablas (SQLite):
- tickets(number, type[incidente|requerimiento|problema], client_id, service, category, short_description,
  channel, impact, urgency, priority[P1..P4], state[nuevo|asignado|en_progreso|resuelto|cerrado|reabierto],
  assigned_to, parent_id, opened_at, resolved_at, closed_at (texto UTC 'YYYY-MM-DD HH:MM:SS'),
  sla_target_hours, sla_breached[0|1], reopen_count, fcr[0|1], resolved_by_agent[0|1], csat[1..5])
- clients(id, name, segment, tier[premium|estandar])
- analysts(id, name, level[N1|N2|N3], skills, shift[manana|tarde|noche])
- agent_audit(ts, agent, action, detail)"""

FORBIDDEN = re.compile(r"\b(insert|update|delete|drop|alter|create|replace|attach|pragma|vacuum)\b", re.I)


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def kpis(dias: int = 30, cliente: str = "") -> str:
    return _j(metrics.kpis(dias, cliente or None))


def top_solicitudes(dias: int = 30, tipo: str = "", n: int = 8) -> str:
    return _j(metrics.top_categories(dias, n, tipo or None))


def por_cliente(dias: int = 30) -> str:
    return _j(metrics.by_client(dias))


def tendencia_semanal(semanas: int = 8) -> str:
    return _j(metrics.weekly_trend(semanas))


def scorecard_analistas(dias: int = 30) -> str:
    return _j({"scorecard": metrics.analyst_scorecard(dias), "coaching": metrics.coaching_insights(max(dias, 60))})


def carga_del_equipo() -> str:
    shift = current_shift()
    rows = [{**{k: r[k] for k in ("name", "level", "shift", "open_tickets", "weighted_load")},
             "en_turno": r["shift"] == shift} for r in team_load()]
    return _j({"turno_actual": shift, "equipo": rows})


def tickets_en_riesgo_sla(umbral_pct: int = 75) -> str:
    rows = monitor.sla_at_risk(umbral_pct / 100)
    return _j({"total": len(rows), "tickets": rows[:15]})


def problemas_recurrentes(dias: int = 30, minimo: int = 8) -> str:
    rows = monitor.find_recurrent_problems(dias, minimo)
    for r in rows:
        r["numbers"] = r["numbers"].split(",")[:10]
    return _j(rows)


def buscar_tickets(cliente: str = "", estado: str = "", servicio: str = "", limite: int = 10) -> str:
    itsm = get_itsm()
    client_id = None
    if cliente:
        c = itsm.identify_client(cliente)
        if not c:
            return f"No existe el cliente '{cliente}'."
        client_id = c["id"]
    return _j(itsm.list_tickets(client_id=client_id, state=estado or None, service=servicio or None, limit=limite))


def consulta_sql(sql: str) -> str:
    """SQL de SOLO LECTURA: conexión en modo read-only + filtro de palabras + límite de filas."""
    clean = sql.strip().rstrip(";")
    if ";" in clean or not re.match(r"^\s*(select|with)\b", clean, re.I) or FORBIDDEN.search(clean):
        return "Rechazado: solo se permite una consulta SELECT."
    try:
        with db.connect(readonly=True) as c:
            rows = [dict(r) for r in c.execute(clean).fetchmany(50)]
    except Exception as e:
        return f"Error SQL: {e}. Revisa el esquema:\n{SCHEMA_DOC}"
    db.audit("analista", "consulta_sql", {"sql": clean, "filas": len(rows)})
    return _j({"filas": len(rows), "resultado": rows})


def ejecutar_monitoreo() -> str:
    res = monitor.run_scan()
    from .actions import list_actions
    return _j({**res, "pendientes": [{"id": a["id"], "titulo": a["title"]} for a in list_actions()][:10]})


KINDS = ("reasignar", "escalar_sla", "crear_problema", "declarar_incidente_mayor", "informativa")


def proponer_accion(tipo: str, titulo: str, detalle: str = "", ticket: str = "", analista: str = "",
                    tickets_relacionados: list[str] | None = None) -> str:
    if tipo not in KINDS:
        return f"Tipo inválido. Usa uno de {KINDS}."
    payload = {"key": f"{tipo}:{ticket or titulo}", "detalle": detalle}
    if tipo in ("reasignar", "escalar_sla"):
        t = get_itsm().get_ticket(ticket) if ticket else None
        if not t:
            return f"No encontré el ticket '{ticket}'."
        payload["ticket_number"] = t["number"]
    if tipo == "reasignar":
        a = db.query("SELECT id, name FROM analysts WHERE name LIKE ?", (f"%{analista}%",)) if analista else []
        if not a:
            return f"No encontré al analista '{analista}'."
        payload["analyst_id"], payload["analyst_name"] = a[0]["id"], a[0]["name"]
    if tipo in ("crear_problema", "declarar_incidente_mayor"):
        nums = tickets_relacionados or []
        found = [get_itsm().get_ticket(n) for n in nums]
        found = [f for f in found if f]
        if not found:
            return "Indica los tickets relacionados (números) para vincularlos."
        payload.update({"ticket_numbers": [f["number"] for f in found], "service": found[0]["service"],
                        "category": found[0]["category"], "client_id": found[0]["client_id"]})
    pid = monitor.propose(tipo, titulo, payload, notify=False)
    db.audit("analista", "proponer_accion", {"id": pid, "tipo": tipo, "titulo": titulo})
    return f"Acción #{pid} creada y PENDIENTE de aprobación del líder en la consola. No se ha ejecutado nada aún."


# ------------------------------------------------------------------ insights (rediseño) y gráficas
def plan_mejora(analista: str = "", dias: int = 60) -> str:
    from . import insights
    return _j(insights.improvement_plans(dias, analista or None))


def salud_clientes(dias: int = 30, cliente: str = "") -> str:
    from . import insights
    rows = insights.customer_health(dias)
    if cliente:
        rows = [r for r in rows if cliente.lower() in r["cliente"].lower()]
    return _j(rows)


def nps_detalle(cliente: str = "") -> str:
    from . import insights
    data = insights.nps_by_client()
    clients = {c["id"]: c["name"] for c in db.query("SELECT id, name FROM clients")}
    out = [{"cliente": clients[cid], **d} for cid, d in data.items()
           if not cliente or cliente.lower() in clients[cid].lower()]
    return _j(sorted(out, key=lambda r: r["nps"]))


def bienestar_equipo(dias: int = 14) -> str:
    from . import insights
    return _j(insights.team_wellbeing(dias))


def brechas_conocimiento(dias: int = 60) -> str:
    from . import insights
    return _j(insights.knowledge_gaps(dias))


def impacto_ia(dias: int = 14) -> str:
    from . import insights
    return _j(insights.ai_impact(dias))


def radar_incidentes() -> str:
    from . import insights
    return _j(insights.incident_radar())


def generar_grafica(chat_id: str, metrica: str = "", dias: int = 30, cliente: str = "",
                    sql: str = "", columna_x: str = "", columna_y: str = "", titulo: str = "", tipo: str = "bar") -> str:
    from . import charts
    try:
        spec = charts.build_from_sql(sql, columna_x, columna_y, titulo or "Consulta", tipo) if sql \
            else charts.build(metrica, dias, cliente)
    except ValueError as e:
        return f"No se pudo generar la gráfica: {e}"
    charts.push(chat_id, spec)
    db.audit("analista", "generar_grafica", {"titulo": spec["title"], "fuente": spec["source"]})
    return charts.summary(spec)
