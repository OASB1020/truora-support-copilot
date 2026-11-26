"""Ejecución de acciones aprobadas por el líder (humano en el ciclo)."""
import json

from . import db, notifier
from .itsm import get_itsm

ACTOR = "lider_soporte"


def list_actions(status: str | None = "pendiente") -> list[dict]:
    sql = "SELECT * FROM pending_actions"
    params = []
    if status:
        sql += " WHERE status=?"
        params.append(status)
    rows = db.query(sql + " ORDER BY id DESC LIMIT 50", params)
    for r in rows:
        r["payload"] = json.loads(r["payload"])
        r["ts"] = db.to_local(r["ts"])
    return rows


def _create_parent(kind_prefix: str, ttype: str, payload: dict, title: str) -> tuple[str, list]:
    """Crea el ticket padre (incidente mayor o problema) y vincula los hijos."""
    itsm = get_itsm()
    children = [itsm.get_ticket(n) for n in payload.get("ticket_numbers", [])]
    children = [c for c in children if c]
    client_id = payload.get("client_id") or (children[0]["client_id"] if children else 1)
    number = f"{kind_prefix}{db.query('SELECT MAX(id) m FROM tickets')[0]['m'] + 1001:07d}"
    now = db.fmt(db.utcnow())
    pid = db.execute(
        """INSERT INTO tickets(number,type,client_id,service,category,short_description,description,channel,
           impact,urgency,priority,state,opened_at,first_response_at,sla_target_hours)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (number, ttype, client_id, payload.get("service"), payload.get("category", "Varios"), title,
         f"Creado al aprobar la acción. Hijos: {', '.join(c['number'] for c in children)}", "monitoreo",
         "alto", "alto", "P1" if ttype == "incidente" else "P2", "en_progreso", now, now, 4))
    for c in children:
        db.execute("UPDATE tickets SET parent_id=? WHERE id=?", (pid, c["id"]))
        itsm.add_event(c["id"], ACTOR, "vinculado", f"Vinculado a {number}")
    return number, children


def decide(action_id: int, approve: bool, actor: str = ACTOR) -> dict:
    rows = db.query("SELECT * FROM pending_actions WHERE id=?", (action_id,))
    if not rows or rows[0]["status"] != "pendiente":
        return {"ok": False, "error": "La acción no existe o ya fue decidida"}
    a = rows[0]
    payload = json.loads(a["payload"])
    result = "Rechazada por el líder"
    if approve:
        if a["kind"] == "declarar_incidente_mayor":
            number, children = _create_parent("INC", "incidente", payload,
                                              f"[MAYOR] Degradación en {payload['service']}")
            notified = 0
            for c in children:
                if c.get("chat_id"):
                    notified += notifier.send_telegram(
                        c["chat_id"],
                        f"Actualización de su caso {c['number']}: identificamos una degradación general en "
                        f"{payload['service']} que afecta a varios clientes. Lo gestionamos como incidente mayor "
                        f"{number}. Le enviaremos actualizaciones cada 30 minutos.")
            result = f"Incidente mayor {number} creado; {len(children)} tickets vinculados; {notified} clientes notificados"
        elif a["kind"] == "crear_problema":
            number, children = _create_parent("PRB", "problema", payload,
                                              f"Problema: {payload['category']} recurrente")
            result = f"Problema {number} creado con {len(children)} incidentes vinculados"
        elif a["kind"] == "escalar_sla":
            t = get_itsm().update_ticket(payload["ticket_number"], ACTOR, priority="P1")
            result = f"{payload['ticket_number']} escalado a P1" if t else "Ticket no encontrado"
        elif a["kind"] == "reasignar":
            t = get_itsm().update_ticket(payload["ticket_number"], ACTOR, assigned_to=payload["analyst_id"])
            result = f"{payload['ticket_number']} reasignado" if t else "Ticket no encontrado"
        elif a["kind"] == "seguimiento_cliente":
            result = "Seguimiento aprobado: el líder contactará al cliente"
        else:
            result = "Aprobada (acción informativa, sin ejecución automática)"
    db.execute("UPDATE pending_actions SET status=?, decided_at=?, result=? WHERE id=?",
               ("aprobada" if approve else "rechazada", db.fmt(db.utcnow()), result, action_id))
    db.audit(actor, "aprobar" if approve else "rechazar", {"action_id": action_id, "result": result})
    return {"ok": True, "result": result}
