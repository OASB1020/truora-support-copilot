"""Monitoreo proactivo: detecta patrones y PROPONE acciones (humano en el ciclo).

Nada se ejecuta solo: cada hallazgo queda como acción pendiente que el líder aprueba o rechaza.
"""
import json
from datetime import timedelta

from . import config, db, notifier

OPEN = "('nuevo','asignado','en_progreso','reabierto')"


def _pending_id(kind: str, key: str) -> int | None:
    rows = db.query("SELECT id, payload FROM pending_actions WHERE kind=? AND status='pendiente'", (kind,))
    return next((r["id"] for r in rows if json.loads(r["payload"]).get("key") == key), None)


def propose(kind: str, title: str, payload: dict, notify: bool = True, alert_text: str | None = None) -> int | None:
    """Crea la acción pendiente. Si ya existe una igual, la actualiza y devuelve su id."""
    existing = _pending_id(kind, payload.get("key", ""))
    if existing:
        db.execute("UPDATE pending_actions SET title=?, payload=? WHERE id=?",
                   (title, json.dumps(payload, ensure_ascii=False), existing))
        return existing
    pid = db.execute("INSERT INTO pending_actions(ts, kind, title, payload) VALUES (?,?,?,?)",
                     (db.fmt(db.utcnow()), kind, title, json.dumps(payload, ensure_ascii=False)))
    db.audit("monitor", "proponer_accion", {"id": pid, "kind": kind, "title": title})
    if notify:
        sent = notifier.notify_leader(alert_text or f"🔔 **Acción propuesta #{pid}**\n{title}",
                                      buttons=[[(f"✅ Aprobar #{pid}", f"act:{pid}:approve"),
                                                (f"✖️ Rechazar #{pid}", f"act:{pid}:reject")]])
        if sent:
            db.execute("UPDATE pending_actions SET notified=1 WHERE id=?", (pid,))
    return pid


def notify_digest() -> int:
    """Resumen proactivo de lo pendiente que el líder aún no conoce (sin spam: cada acción se avisa una vez)."""
    if not notifier.leader_chat_ids():
        return 0
    rows = db.query("SELECT id, kind, title FROM pending_actions WHERE status='pendiente' AND COALESCE(notified,0)=0 "
                    "ORDER BY id")
    if not rows:
        return 0
    icon = {"escalar_sla": "⏱️", "crear_problema": "🔁", "seguimiento_cliente": "⭐", "declarar_incidente_mayor": "🚨"}
    text = ("🔔 **Monitoreo automático**: encontré " + str(len(rows)) + " asunto(s) que requieren tu atención:\n"
            + "\n".join(f"{icon.get(r['kind'], '•')} #{r['id']} {r['title']}" for r in rows[:6]))
    notifier.notify_leader(text, buttons=[[("🛎️ Ver y decidir", "pend")]])
    db.execute(f"UPDATE pending_actions SET notified=1 WHERE id IN ({','.join('?' * len(rows))})", [r["id"] for r in rows])
    return len(rows)


def start_background_monitor(interval_min: float = 5) -> None:
    """Hilo que cada `interval_min` minutos revisa SLA, problemas recurrentes e incidentes masivos y avisa al líder."""
    import threading
    import time

    def loop():
        time.sleep(30)
        while True:
            try:
                run_scan()
                notify_digest()
            except Exception as e:  # el monitoreo nunca debe tumbar el servidor
                db.audit("monitor", "error", str(e))
            time.sleep(interval_min * 60)
    threading.Thread(target=loop, daemon=True, name="monitor").start()


def check_mass_incident(service: str, now=None) -> dict | None:
    """¿Llegaron muchos tickets del mismo servicio, de varios clientes, en la ventana de tiempo?"""
    now = now or db.utcnow()
    since = db.fmt(now - timedelta(minutes=config.MASS_INCIDENT_WINDOW_MIN))
    rows = db.query(f"""SELECT id, number, client_id, category FROM tickets
                        WHERE type='incidente' AND service=? AND opened_at>=? AND parent_id IS NULL
                        AND state IN {OPEN}""", (service, since))
    clients = {r["client_id"] for r in rows}
    if len(rows) >= config.MASS_INCIDENT_THRESHOLD and len(clients) >= 2:
        key = f"{service}:{now.strftime('%Y%m%d%H')}"
        payload = {"key": key, "service": service, "ticket_numbers": [r["number"] for r in rows],
                   "clients_affected": len(clients)}
        names = [r["name"] for r in db.query(
            f"SELECT name FROM clients WHERE id IN ({','.join('?' * len(clients))})", list(clients))]
        title = (f"Posible incidente mayor en {service}: {len(rows)} tickets de {len(clients)} clientes "
                 f"en {config.MASS_INCIDENT_WINDOW_MIN} min")
        alert = (f"🚨 **POSIBLE INCIDENTE MAYOR**\n"
                 f"Servicio: **{service}**\n"
                 f"{len(rows)} incidentes de {len(clients)} clientes en los últimos {config.MASS_INCIDENT_WINDOW_MIN} min\n"
                 f"Clientes: {', '.join(names)}\n"
                 f"Tickets: {', '.join(r['number'] for r in rows[:8])}\n"
                 f"Categoría principal: {rows[0]['category']}\n\n"
                 f"Si apruebas: se crea el incidente mayor P1, se vinculan los tickets y se avisa a los clientes "
                 f"(protocolo RB-010).")
        existing = _pending_id("declarar_incidente_mayor", key)
        if existing:  # ya hay una alerta pendiente: solo se vuelve a avisar si creció en ≥ umbral tickets
            prev = json.loads(db.query("SELECT payload FROM pending_actions WHERE id=?", (existing,))[0]["payload"])
            last = prev.get("alerted_count", 0)
            payload["alerted_count"] = last
            pid = propose("declarar_incidente_mayor", title, payload, notify=False)
            if len(rows) - last >= config.MASS_INCIDENT_THRESHOLD:
                payload["alerted_count"] = len(rows)
                propose("declarar_incidente_mayor", title, payload, notify=False)
                notifier.notify_leader("🔁 **ACTUALIZACIÓN** del posible incidente mayor #" + str(pid) + "\n" + alert,
                                       buttons=[[(f"✅ Aprobar #{pid}", f"act:{pid}:approve"),
                                                 (f"✖️ Rechazar #{pid}", f"act:{pid}:reject")]])
        else:
            payload["alerted_count"] = len(rows)
            pid = propose("declarar_incidente_mayor", title, payload, alert_text=alert)
        return {"action_id": pid, **payload}
    return None


def find_recurrent_problems(days: int = 30, min_count: int = 8) -> list[dict]:
    since = db.fmt(db.utcnow() - timedelta(days=days))
    return db.query("""SELECT c.name AS client, t.client_id, t.service, t.category, COUNT(*) AS incidents,
                              GROUP_CONCAT(t.number) AS numbers
                       FROM tickets t JOIN clients c ON c.id=t.client_id
                       WHERE t.type='incidente' AND t.opened_at>=? AND t.parent_id IS NULL
                       GROUP BY t.client_id, t.service, t.category HAVING COUNT(*)>=?
                       ORDER BY incidents DESC""", (since, min_count))


def sla_at_risk(threshold: float = 0.75) -> list[dict]:
    """Tickets abiertos que ya consumieron más del 75% de su SLA (o lo vencieron)."""
    now = db.utcnow()
    rows = db.query(f"""SELECT t.number, t.priority, t.service, t.state, t.opened_at, t.sla_target_hours,
                               c.name AS client, a.name AS analyst
                        FROM tickets t JOIN clients c ON c.id=t.client_id LEFT JOIN analysts a ON a.id=t.assigned_to
                        WHERE t.state IN {OPEN} AND t.type!='problema'""")
    out = []
    for r in rows:
        elapsed = (now - db.parse(r["opened_at"])).total_seconds() / 3600
        used = elapsed / (r["sla_target_hours"] or 24)
        if used >= threshold:
            out.append({**r, "opened_at": db.to_local(r["opened_at"]), "elapsed_h": round(elapsed, 1),
                        "sla_used_pct": round(used * 100), "breached": used >= 1})
    return sorted(out, key=lambda x: -x["sla_used_pct"])


def run_scan() -> dict:
    """Barrido completo (botón 'Ejecutar monitoreo' o tarea periódica)."""
    proposals = []
    for p in find_recurrent_problems():
        key = f"{p['client_id']}:{p['category']}"
        has_problem = db.query("SELECT 1 FROM tickets WHERE type='problema' AND client_id=? AND category=?",
                               (p["client_id"], p["category"]))
        if not has_problem:
            pid = propose("crear_problema",
                          f"Problema recurrente: {p['category']} en {p['client']} ({p['incidents']} incidentes en 30 días)",
                          {"key": key, "client_id": p["client_id"], "service": p["service"],
                           "category": p["category"], "ticket_numbers": p["numbers"].split(",")}, notify=False)
            if pid:
                proposals.append(pid)
    breached = [t for t in sla_at_risk(0.9)]
    for t in breached[:5]:
        pid = propose("escalar_sla", f"{t['number']} ({t['priority']}, {t['client']}) lleva {t['sla_used_pct']}% de su SLA",
                      {"key": t["number"], "ticket_number": t["number"]}, notify=False)
        if pid:
            proposals.append(pid)
    for s in db.query("SELECT DISTINCT service FROM tickets"):
        alert = check_mass_incident(s["service"])
        if alert and alert.get("action_id"):
            proposals.append(alert["action_id"])
    return {"proposals": sorted(set(proposals)), "sla_at_risk": len(sla_at_risk())}
