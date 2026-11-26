"""Datos para la consola del líder y acciones del demo.

La consola prioriza lo que una herramienta ITSM no calcula (insights.py). Lo operativo clásico
(SLA en riesgo, volúmenes, tendencias) queda como franja de referencia y se consulta al Agente Analista.
"""
from datetime import timedelta

from . import actions, db, insights, metrics
from .itsm import get_itsm


def _global_nps(days: int = 90) -> dict:
    r = db.query("""SELECT COUNT(*) n, SUM(score>=9) p, SUM(score<=6) d FROM nps_responses WHERE ts>=?""",
                 (db.fmt(db.utcnow() - timedelta(days=days)),))[0]
    return {"nps": round(((r["p"] or 0) - (r["d"] or 0)) / r["n"] * 100) if r["n"] else None, "encuestas": r["n"]}


def live_feed(limit: int = 10) -> list[dict]:
    """Últimos eventos de tickets (creado, asignado, resuelto por IA, calificado, reabierto…) con su canal."""
    rows = db.query("""SELECT e.id, e.ts, e.actor, e.event, e.detail, t.number, t.channel, t.priority,
                              c.name AS client FROM ticket_events e JOIN tickets t ON t.id=e.ticket_id
                       LEFT JOIN clients c ON c.id=t.client_id ORDER BY e.id DESC LIMIT ?""", (limit,))
    for r in rows:
        r["ts"] = db.to_local(r["ts"])
    return rows


def dashboard(days: int = 30) -> dict:
    audit = db.query("SELECT ts, agent, action, detail FROM agent_audit ORDER BY id DESC LIMIT 25")
    for a in audit:
        a["ts"] = db.to_local(a["ts"])
    health = insights.customer_health(days)
    wellbeing = insights.team_wellbeing(14)
    return {
        "kpis": metrics.kpis(days),
        "nps": _global_nps(),
        "health": health,
        "clients_at_risk": sum(1 for h in health if h["riesgo"] == "alto"),
        "plans": insights.improvement_plans(60),
        "wellbeing": wellbeing,
        "people_at_risk": sum(1 for w in wellbeing if w["riesgo"] != "bajo"),
        "gaps": insights.knowledge_gaps(60),
        "ai": insights.ai_impact(14),
        "radar": insights.incident_radar(),
        "pending": actions.list_actions("pendiente"),
        "decided": actions.list_actions(None)[:8],
        "audit": audit,
        "live": live_feed(),
        "generated_at": db.to_local(db.fmt(db.utcnow())),
        "leaders": [{"name": r["name"], "since": db.to_local(r["since"])} for r in
                    db.query("SELECT name, since FROM telegram_users WHERE is_leader=1")],
    }


def simulate_mass_incident() -> dict:
    """Para el demo: 4 clientes reportan timeouts de validación facial en pocos minutos."""
    itsm = get_itsm()
    clients = db.query("SELECT * FROM clients ORDER BY RANDOM() LIMIT 4")
    created, alert = [], None
    for c in clients:
        r = itsm.create_ticket(client=c, ttype="incidente", service="Validación facial",
                               category="Timeout en validación",
                               short_description=f"Timeout en validación facial - {c['name']}",
                               description="La validación facial queda cargando y responde timeout (simulación de demo)",
                               impact="alto", urgency="alto", channel="simulacion", actor="simulador_demo")
        created.append(r["number"])
        alert = r.get("mass_incident_alert") or alert
    return {"created": created, "alert": alert}
