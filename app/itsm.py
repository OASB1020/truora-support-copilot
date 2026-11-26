"""Adaptador ITSM.

Los agentes solo hablan con esta interfaz. Hoy la implementación es local (SQLite con una
API tipo ServiceNow expuesta en /api/now/table); para producción se cambia ITSM_MODE a
"servicenow" y se usa la instancia real, sin tocar los agentes.
"""
import difflib
import json

from . import assignment, catalog, config, db, monitor, notifier


def _next_number(prefix: str) -> str:
    row = db.query("SELECT MAX(id) AS m FROM tickets")[0]
    return f"{prefix}{(row['m'] or 0) + 1001:07d}"


def ticket_view(t: dict) -> dict:
    """Ticket con nombres legibles y horas en Bogotá."""
    if not t:
        return t
    out = dict(t)
    for k in ("opened_at", "first_response_at", "resolved_at", "closed_at"):
        out[k] = db.to_local(t.get(k))
    return out


class LocalITSM:
    # ---------- clientes y contactos ----------
    def identify_client(self, name: str) -> dict | None:
        clients = db.query("SELECT * FROM clients")
        names = {c["name"].lower(): c for c in clients}
        low = (name or "").lower().strip()
        for n, c in names.items():
            if low and (low in n or n in low):
                return c
        match = difflib.get_close_matches(low, list(names), n=1, cutoff=0.6)
        return names[match[0]] if match else None

    def list_clients(self) -> list[dict]:
        return db.query("SELECT id, name, segment, tier FROM clients ORDER BY name")

    def get_contact(self, chat_id: str) -> dict | None:
        rows = db.query("""SELECT ct.chat_id, ct.name AS contact_name, c.* FROM contacts ct
                           JOIN clients c ON c.id = ct.client_id WHERE ct.chat_id = ?""", (chat_id,))
        return rows[0] if rows else None

    def link_contact(self, chat_id: str, client_id: int, name: str, channel: str) -> None:
        db.execute("INSERT OR REPLACE INTO contacts VALUES (?,?,?,?,?)",
                   (chat_id, client_id, name, channel, db.fmt(db.utcnow())))

    def integration_status(self, client_id: int, service: str | None = None) -> list[dict]:
        sql = "SELECT service, requests_24h, error_rate, top_error, note FROM integration_status WHERE client_id=?"
        params: list = [client_id]
        if service:
            sql += " AND service=?"
            params.append(service)
        return db.query(sql, params)

    # ---------- tickets ----------
    def create_ticket(self, *, client: dict, ttype: str, service: str, category: str, short_description: str,
                      description: str, impact: str, urgency: str, channel: str, chat_id: str | None = None,
                      resolved_in_first_contact: bool = False, resolution_notes: str | None = None,
                      actor: str = "agente_mesa_ayuda") -> dict:
        service = catalog.normalize_service(service) or service
        ttype = "requerimiento" if ttype.lower().startswith("req") else "incidente"
        priority = catalog.priority_for(impact, urgency)
        if ttype == "requerimiento" and priority in ("P1", "P2"):
            priority = "P3"  # un requerimiento no es una interrupción del servicio
        sla = catalog.sla_for(client["tier"], priority)
        now = db.fmt(db.utcnow())
        number = _next_number("INC" if ttype == "incidente" else "REQ")
        if resolved_in_first_contact:
            analyst, why = None, "Resuelto por el agente en el primer contacto (sin asignación)"
            state, resolved_at = "resuelto", now
        else:
            analyst, why = assignment.choose_analyst(service, priority, ttype)
            state, resolved_at = ("asignado" if analyst else "nuevo"), None
        tid = db.execute(
            """INSERT INTO tickets(number,type,client_id,service,category,short_description,description,channel,
               impact,urgency,priority,state,assigned_to,opened_at,first_response_at,resolved_at,sla_target_hours,
               fcr,resolved_by_agent,resolution_notes,chat_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (number, ttype, client["id"], service, category, short_description, description, channel,
             impact, urgency, priority, state, analyst["id"] if analyst else None, now, now, resolved_at, sla,
             1 if resolved_in_first_contact else 0, 1 if resolved_in_first_contact else 0, resolution_notes, chat_id))
        self.add_event(tid, actor, "creado", f"{ttype} {priority} · {service} · {category}")
        self.add_event(tid, "motor_asignacion", "asignacion", why)
        db.audit(actor, "crear_ticket", {"number": number, "priority": priority, "assignment": why})
        if priority == "P1" and not resolved_in_first_contact and config.NOTIFY_P1 and channel != "simulacion":
            notifier.notify_leader(f"🔴 **Nuevo P1 {number}** · {client['name']} ({client['tier']})\n"
                                   f"{service} · {category}\n{short_description}\n"
                                   f"Asignado a: {analyst['name'] if analyst else 'cola'} · SLA {sla:.0f} h")
        alert = None if resolved_in_first_contact else monitor.check_mass_incident(service)
        return {"number": number, "type": ttype, "priority": priority, "sla_hours": sla, "state": state,
                "assigned_to": analyst["name"] if analyst else None, "assignment_reason": why,
                "mass_incident_alert": alert}

    def get_ticket(self, number: str) -> dict | None:
        rows = db.query("""SELECT t.*, c.name AS client_name, a.name AS analyst_name FROM tickets t
                           LEFT JOIN clients c ON c.id=t.client_id LEFT JOIN analysts a ON a.id=t.assigned_to
                           WHERE t.number = ?""", (number.strip().upper(),))
        return ticket_view(rows[0]) if rows else None

    def list_tickets(self, *, client_id=None, chat_id=None, state=None, service=None, limit=20) -> list[dict]:
        sql = """SELECT t.number, t.type, t.priority, t.state, t.service, t.category, t.short_description,
                 t.opened_at, t.sla_breached, c.name AS client_name, a.name AS analyst_name
                 FROM tickets t LEFT JOIN clients c ON c.id=t.client_id LEFT JOIN analysts a ON a.id=t.assigned_to
                 WHERE 1=1"""
        params: list = []
        for col, val in (("t.client_id", client_id), ("t.chat_id", chat_id), ("t.service", service)):
            if val:
                sql += f" AND {col} = ?"
                params.append(val)
        if state == "abiertos":
            sql += " AND t.state IN ('nuevo','asignado','en_progreso','reabierto')"
        elif state:
            sql += " AND t.state = ?"
            params.append(state)
        sql += " ORDER BY t.opened_at DESC LIMIT ?"
        params.append(int(limit))
        return [ticket_view(t) for t in db.query(sql, params)]

    def update_ticket(self, number: str, actor: str, **fields) -> dict | None:
        allowed = {"state", "assigned_to", "priority", "parent_id", "resolution_notes", "csat"}
        fields = {k: v for k, v in fields.items() if k in allowed and v is not None}
        t = self.get_ticket(number)
        if not t or not fields:
            return t
        sets = ", ".join(f"{k}=?" for k in fields)
        db.execute(f"UPDATE tickets SET {sets} WHERE id=?", (*fields.values(), t["id"]))
        self.add_event(t["id"], actor, "actualizacion", json.dumps(fields, ensure_ascii=False))
        return self.get_ticket(number)

    def reopen_ticket(self, number: str, reason: str, actor: str) -> dict | None:
        t = self.get_ticket(number)
        if not t:
            return None
        db.execute("UPDATE tickets SET state='reabierto', reopen_count=reopen_count+1, resolved_at=NULL, "
                   "closed_at=NULL WHERE id=?", (t["id"],))
        if not t.get("assigned_to"):
            analyst, why = assignment.choose_analyst(t["service"], t["priority"], t["type"])
            if analyst:
                db.execute("UPDATE tickets SET assigned_to=? WHERE id=?", (analyst["id"], t["id"]))
                self.add_event(t["id"], "motor_asignacion", "asignacion", why)
        self.add_event(t["id"], actor, "reabierto", reason)
        db.audit(actor, "reabrir_ticket", {"number": number, "reason": reason})
        return self.get_ticket(number)

    def rate_ticket(self, number: str, csat: int, comment: str, client_id: int, actor: str) -> str:
        """CSAT transaccional (1–5) dado por el cliente al cerrar la atención."""
        t = self.get_ticket(number)
        if not t or t["client_id"] != client_id:
            return f"No encontré el caso {number} para este cliente."
        csat = max(1, min(5, int(csat)))
        db.execute("UPDATE tickets SET csat=? WHERE id=?", (csat, t["id"]))
        self.add_event(t["id"], actor, "calificacion", f"CSAT {csat}/5 · {comment or ''}")
        db.audit(actor, "registrar_csat", {"number": number, "csat": csat})
        if csat <= 2:
            monitor.propose("seguimiento_cliente", f"Cliente insatisfecho: {t['client_name']} calificó {csat}/5 el caso "
                            f"{number} ({t['category']}). Comentario: {comment or 'sin comentario'}",
                            {"key": number, "ticket_number": number})
            return f"Calificación {csat}/5 registrada. Se alertó al líder para hacer seguimiento."
        return f"Calificación {csat}/5 registrada."

    def add_event(self, ticket_id: int, actor: str, event: str, detail: str) -> None:
        db.execute("INSERT INTO ticket_events(ticket_id, ts, actor, event, detail) VALUES (?,?,?,?,?)",
                   (ticket_id, db.fmt(db.utcnow()), actor, event, detail))


class ServiceNowITSM(LocalITSM):
    """Esqueleto para conectar una instancia real (Personal Developer Instance gratuita).

    Solo se reemplaza la creación/consulta de tickets por llamadas a la Table API:
    POST https://<instancia>/api/now/table/incident. El resto (clientes, telemetría) sigue local.
    """

    def _client(self):
        import httpx
        return httpx.Client(base_url=f"https://{config.SERVICENOW_INSTANCE}",
                            auth=(config.SERVICENOW_USER, config.SERVICENOW_PASSWORD),
                            headers={"Accept": "application/json"}, timeout=20)

    def create_ticket(self, **kw) -> dict:
        local = super().create_ticket(**kw)  # se mantiene la copia local para métricas
        table = "incident" if local["type"] == "incidente" else "sc_request"
        payload = {"short_description": kw["short_description"], "description": kw["description"],
                   "impact": {"alto": 1, "medio": 2, "bajo": 3}[kw["impact"]],
                   "urgency": {"alto": 1, "medio": 2, "bajo": 3}[kw["urgency"]],
                   "category": kw["service"], "subcategory": kw["category"]}
        with self._client() as c:
            r = c.post(f"/api/now/table/{table}", json=payload)
            r.raise_for_status()
            local["servicenow_number"] = r.json()["result"]["number"]
        return local


def get_itsm() -> LocalITSM:
    return ServiceNowITSM() if config.ITSM_MODE == "servicenow" else LocalITSM()
