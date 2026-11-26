"""Generador de datos sintéticos realistas (90 días de operación de soporte).

Incluye patrones a propósito para que el sistema tenga algo que descubrir:
- Un incidente masivo de "Timeout en validación" hace 12 días (varios clientes a la vez).
- Un problema recurrente: webhooks del Banco del Caribe.
- Categorías con alta reapertura (rostro no coincide, OCR) y un analista con más reaperturas.
- Backlog abierto con tickets cerca de vencer su SLA.
- Encuestas NPS por cliente (el Banco del Caribe, afectado por los webhooks, es el más insatisfecho).
- Piloto del agente IA en los últimos 14 días (tickets resueltos por la IA en el primer contacto).
- Una analista (Paula Herrera) con sobrecarga de P1/P2 recientes y caída de CSAT: señal de desgaste.
Todos los nombres de clientes y analistas son ficticios.
"""
import random
from datetime import timedelta

from . import catalog, config, db

RNG = random.Random(42)

CLIENTS = [
    ("Banco Andino", "banco", "premium"),
    ("Banco del Caribe", "banco", "premium"),
    ("NeoBanco Nova", "banco", "premium"),
    ("FinPlus", "fintech", "estandar"),
    ("Credi Rápido", "fintech", "estandar"),
    ("PayLatam", "fintech", "estandar"),
    ("Seguros Horizonte", "aseguradora", "estandar"),
    ("Cooperativa Futuro", "cooperativa", "estandar"),
]

ALL = "|".join(catalog.SERVICE_NAMES)
ANALYSTS = [
    ("Laura Gómez", "N1", "Validación facial|Validación de documento|API e integraciones", "manana"),
    ("Andrés Rojas", "N1", "WhatsApp (Truconnect)|Firma electrónica|Background checks", "tarde"),
    ("Camilo Pérez", "N1", "Validación facial|Validación de documento|Firma electrónica", "manana"),
    ("Diana Torres", "N2", "Validación facial|Validación de documento|Background checks", "manana"),
    ("Jorge Díaz", "N2", "API e integraciones|WhatsApp (Truconnect)|Firma electrónica", "tarde"),
    ("Natalia Ruiz", "N2", "Firma electrónica|Validación de documento|API e integraciones", "tarde"),
    ("Felipe Castro", "N1", "API e integraciones|WhatsApp (Truconnect)|Background checks", "noche"),
    ("Valentina Ortiz", "N3", ALL, "manana"),
    ("Santiago Mejía", "N1", "Validación facial|API e integraciones|WhatsApp (Truconnect)", "noche"),
    ("Paula Herrera", "N2", "Validación facial|WhatsApp (Truconnect)|API e integraciones", "noche"),
]

# Probabilidad de resolver en el primer contacto y de reapertura por categoría
FCR_P = {"Error 401 token inválido": 0.65, "Error 429 límite de peticiones": 0.55, "Liveness falla": 0.45,
         "OCR no lee el documento": 0.30, "Rostro no coincide (falso rechazo)": 0.25,
         "Webhook no recibe eventos": 0.15, "Firma no se completa": 0.35}
REOPEN_P = {"Rostro no coincide (falso rechazo)": 0.20, "OCR no lee el documento": 0.15,
            "Firma no se completa": 0.10, "Webhook no recibe eventos": 0.18}
WEAK_ANALYST = "Camilo Pérez"  # más reaperturas: candidato a coaching

DESCRIPTIONS = {
    "Liveness falla": "Los usuarios no pasan la prueba de vida en el onboarding",
    "Rostro no coincide (falso rechazo)": "Usuarios reales son rechazados porque el rostro no coincide con el documento",
    "Timeout en validación": "La validación facial queda cargando y responde timeout",
    "OCR no lee el documento": "El OCR no extrae los datos de la cédula",
    "Documento válido rechazado": "Documentos válidos salen como rechazados",
    "Firma no se completa": "El firmante valida identidad pero la firma no queda completada",
    "Documento no llega al firmante": "El firmante no recibe el documento por WhatsApp",
    "Bot no responde": "El bot de WhatsApp no contesta a los usuarios",
    "Error 401 token inválido": "La API responde 401 Unauthorized",
    "Error 429 límite de peticiones": "La API responde 429 Too Many Requests en horas pico",
    "Webhook no recibe eventos": "No llegan los eventos de resultado al webhook",
}


def _weighted_hour() -> int:
    """Horas locales con más carga en horario laboral."""
    return RNG.choices(range(24), weights=[1, 1, 1, 1, 1, 2, 4, 8, 12, 14, 14, 12, 9, 10, 13, 13, 12, 10, 7, 5, 4, 3, 2, 1])[0]


def _pick_analyst(analysts, service, priority, ttype):
    pool = [a for a in analysts if service in a["skills"].split("|")]
    if ttype == "incidente" and priority in ("P1", "P2"):
        pool = [a for a in pool if a["level"] in ("N2", "N3")] or pool
    return RNG.choice(pool)


def _make_ticket(c, n, *, client, analysts, opened, ttype, service, category, impact, urgency,
                 channel=None, state=None, parent_id=None, description=None, age_factor=None):
    priority = catalog.priority_for(impact, urgency)
    sla = catalog.sla_for(client["tier"], priority)
    if age_factor is not None:  # backlog: antigüedad relativa a su SLA
        opened = db.utcnow() - timedelta(hours=sla * age_factor)
    analyst = _pick_analyst(analysts, service, priority, ttype)
    prefix = "INC" if ttype == "incidente" else "REQ"
    number = f"{prefix}{n:07d}"
    first_resp = opened + timedelta(minutes=RNG.randint(2, 45))
    fcr = 1 if RNG.random() < FCR_P.get(category, 0.35 if ttype == "incidente" else 0.5) else 0
    if fcr:
        hours = RNG.uniform(0.1, 0.8)
    else:
        hours = RNG.lognormvariate(0, 0.6) * sla * 0.55
    resolved = opened + timedelta(hours=hours)
    breached = 1 if hours > sla else 0
    reopen_p = REOPEN_P.get(category, 0.08)
    if analyst["name"] == WEAK_ANALYST:
        reopen_p = max(reopen_p * 3, 0.30)
    reopen = 1 if (not fcr and RNG.random() < reopen_p) else 0
    csat = RNG.choices([5, 4, 3, 2, 1], weights=[45, 30, 12, 8, 5])[0]
    if reopen or breached:
        csat = RNG.choice([1, 2, 3])
    if fcr:
        csat = RNG.choice([4, 5, 5])
    closed = resolved + timedelta(days=RNG.uniform(1, 3))
    now = db.utcnow()
    if state is None:
        state = "cerrado" if closed < now else ("resuelto" if resolved < now else "en_progreso")
    if state in ("nuevo", "asignado", "en_progreso", "reabierto"):
        resolved_s = closed_s = None
        csat = None
        breached = 1 if (now - opened).total_seconds() / 3600 > sla else 0
    else:
        resolved_s, closed_s = db.fmt(resolved), (db.fmt(closed) if state == "cerrado" else None)
    desc = description or DESCRIPTIONS.get(category, f"Solicitud de {category.lower()}")
    c.execute(
        """INSERT INTO tickets(number,type,client_id,service,category,short_description,description,channel,
        impact,urgency,priority,state,assigned_to,parent_id,opened_at,first_response_at,resolved_at,closed_at,
        sla_target_hours,sla_breached,reopen_count,fcr,resolved_by_agent,csat,resolution_notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (number, ttype, client["id"], service, category, f"{category} - {client['name']}", desc,
         channel or RNG.choice(["email", "portal", "whatsapp", "email", "portal"]),
         impact, urgency, priority, state, None if state == "nuevo" else analyst["id"], parent_id,
         db.fmt(opened), db.fmt(first_resp) if state != "nuevo" else None, resolved_s, closed_s,
         sla, breached, reopen, fcr, 0, csat,
         "Resuelto en primer contacto siguiendo runbook" if fcr and resolved_s else None),
    )
    return number


def seed(force: bool = False) -> dict:
    db.init_db()
    if not force and db.query("SELECT COUNT(*) n FROM tickets")[0]["n"] > 0:
        return {"seeded": False}
    RNG.seed(42)
    with db.connect() as c:
        for t in ("tickets", "ticket_events", "clients", "analysts", "contacts", "integration_status",
                  "agent_audit", "pending_actions", "nps_responses"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM sqlite_sequence WHERE name='tickets'")
        for i, (name, seg, tier) in enumerate(CLIENTS, 1):
            c.execute("INSERT INTO clients VALUES (?,?,?,?)", (i, name, seg, tier))
        for i, (name, lvl, skills, shift) in enumerate(ANALYSTS, 1):
            c.execute("INSERT INTO analysts VALUES (?,?,?,?,?,1)", (i, name, lvl, skills, shift))
    clients = db.query("SELECT * FROM clients")
    analysts = db.query("SELECT * FROM analysts")
    by_name = {cl["name"]: cl for cl in clients}
    now = db.utcnow()
    n = 1000
    with db.connect() as c:
        # 1) Operación normal: ~90 días
        for day in range(90, 0, -1):
            for _ in range(RNG.randint(10, 20)):
                n += 1
                client = RNG.choices(clients, weights=[18, 16, 12, 14, 12, 10, 9, 9])[0]
                ttype = "incidente" if RNG.random() < 0.58 else "requerimiento"
                service = RNG.choices(catalog.SERVICE_NAMES, weights=[26, 20, 16, 8, 12, 18])[0]
                category = RNG.choice(catalog.SERVICES[service][ttype])
                if ttype == "incidente":
                    impact = RNG.choices(catalog.LEVELS, weights=[12, 50, 38])[0]
                    urgency = RNG.choices(catalog.LEVELS, weights=[20, 50, 30])[0]
                else:
                    impact, urgency = "bajo", RNG.choice(["medio", "bajo"])
                local = (now - timedelta(days=day)).replace(hour=_weighted_hour(), minute=RNG.randint(0, 59))
                opened = local - timedelta(hours=config.TZ_OFFSET_HOURS)  # local -> UTC
                if opened > now:
                    opened = now - timedelta(hours=RNG.randint(1, 5))
                _make_ticket(c, n, client=client, analysts=analysts, opened=opened, ttype=ttype,
                             service=service, category=category, impact=impact, urgency=urgency)

        # 2) Incidente masivo hace 12 días: timeout de validación facial en varios clientes
        base = now - timedelta(days=12, hours=3)
        n += 1
        parent = _make_ticket(c, n, client=by_name["Banco Andino"], analysts=analysts, opened=base,
                              ttype="incidente", service="Validación facial", category="Timeout en validación",
                              impact="alto", urgency="alto", channel="monitoreo",
                              description="INCIDENTE MAYOR: timeouts masivos en validación facial (degradación del proveedor de cómputo)")
        parent_id = c.execute("SELECT id FROM tickets WHERE number=?", (parent,)).fetchone()[0]
        c.execute("UPDATE tickets SET short_description='[MAYOR] Timeout masivo en validación facial' WHERE id=?", (parent_id,))
        for k in range(22):
            n += 1
            _make_ticket(c, n, client=RNG.choice(clients), analysts=analysts,
                         opened=base + timedelta(minutes=RNG.randint(1, 90)), ttype="incidente",
                         service="Validación facial", category="Timeout en validación",
                         impact=RNG.choice(["alto", "medio"]), urgency="alto", parent_id=parent_id)

        # 3) Problema recurrente: webhooks del Banco del Caribe (sin registro de problema aún)
        for k in range(9):
            n += 1
            _make_ticket(c, n, client=by_name["Banco del Caribe"], analysts=analysts,
                         opened=now - timedelta(days=RNG.randint(2, 28), hours=RNG.randint(0, 10)),
                         ttype="incidente", service="API e integraciones", category="Webhook no recibe eventos",
                         impact="medio", urgency="alto")

        # 4) Backlog abierto actual (algunos cerca de vencer SLA)
        for k in range(30):
            n += 1
            client = RNG.choice(clients)
            ttype = "incidente" if RNG.random() < 0.6 else "requerimiento"
            service = RNG.choice(catalog.SERVICE_NAMES)
            category = RNG.choice(catalog.SERVICES[service][ttype])
            state = RNG.choices(["nuevo", "asignado", "en_progreso", "reabierto"], weights=[6, 14, 18, 4])[0]
            _make_ticket(c, n, client=client, analysts=analysts,
                         opened=None, age_factor=RNG.choices([RNG.uniform(0.05, 0.6), RNG.uniform(0.6, 0.95),
                                                              RNG.uniform(1.0, 1.6)], weights=[70, 20, 10])[0],
                         ttype=ttype,
                         service=service, category=category,
                         impact=RNG.choices(catalog.LEVELS, weights=[1, 4, 5])[0] if ttype == "incidente" else "bajo",
                         urgency=RNG.choices(catalog.LEVELS, weights=[2, 5, 3])[0], state=state)

        # 5) Telemetría simulada de integraciones (lo que el agente "ve" de la plataforma)
        expiry = (now - timedelta(days=1)).strftime("%Y-%m-%d")
        special = {
            ("Banco Andino", "API e integraciones"): (0.22, "401 Unauthorized",
                f"El token de API del cliente venció el {expiry}. Las llamadas con el token anterior responden 401."),
            ("FinPlus", "API e integraciones"): (0.15, "429 Too Many Requests",
                "El cliente supera su cuota contratada de 50 peticiones/segundo entre 9:00 y 11:00."),
            ("Credi Rápido", "Validación facial"): (0.18, "LIVENESS_LOW_QUALITY",
                "18% de rechazos por imagen de baja calidad o rostro fuera de cuadro, sobre todo en Android de gama baja."),
            ("Banco del Caribe", "API e integraciones"): (0.09, "WEBHOOK_TIMEOUT",
                "El endpoint del webhook del cliente responde timeout (>10 s) desde hace 3 días; los reintentos se agotan."),
        }
        for cl in clients:
            for s in catalog.SERVICE_NAMES:
                rate, err, note = special.get((cl["name"], s), (round(RNG.uniform(0.002, 0.015), 4), "-", "Operación normal"))
                c.execute("INSERT INTO integration_status VALUES (?,?,?,?,?,?)",
                          (cl["id"], s, RNG.randint(800, 40000), rate, err, note))
    _seed_nps(clients, now)
    _seed_ai_pilot_and_wellbeing(now)
    total = db.query("SELECT COUNT(*) n FROM tickets")[0]["n"]
    return {"seeded": True, "tickets": total}


NPS_PROFILE = {  # probabilidad de promotor / detractor por cliente
    "Banco Andino": (0.55, 0.12), "Banco del Caribe": (0.15, 0.55), "NeoBanco Nova": (0.65, 0.08),
    "FinPlus": (0.40, 0.25), "Credi Rápido": (0.30, 0.35), "PayLatam": (0.55, 0.12),
    "Seguros Horizonte": (0.50, 0.15), "Cooperativa Futuro": (0.45, 0.18),
}
COMMENTS = {
    "promotor": ["El equipo de soporte responde rápido y explica bien.", "La validación facial nos ha bajado el fraude.",
                 "Muy buena atención por WhatsApp.", "Resolvieron nuestro caso en el primer contacto."],
    "pasivo": ["Bien en general, pero a veces hay que insistir.", "Los tiempos de respuesta podrían mejorar.",
               "El servicio funciona, la documentación técnica podría ser más clara."],
    "detractor": ["Los webhooks fallan seguido y nadie atiende la causa de fondo.", "Nos reabren los mismos casos una y otra vez.",
                  "Tuvimos caídas en horario pico y nos enteramos por nuestros clientes.",
                  "Demasiados rechazos de usuarios reales en la validación facial.", "Las respuestas tardan más de lo prometido."],
}


def _seed_nps(clients, now):
    with db.connect() as c:
        for cl in clients:
            p_prom, p_det = NPS_PROFILE.get(cl["name"], (0.4, 0.2))
            for _ in range(RNG.randint(40, 60)):
                r = RNG.random()
                if r < p_prom:
                    score, kind = RNG.choice([9, 10]), "promotor"
                elif r < p_prom + p_det:
                    score, kind = RNG.randint(0, 6), "detractor"
                else:
                    score, kind = RNG.choice([7, 8]), "pasivo"
                comment = RNG.choice(COMMENTS[kind]) if RNG.random() < 0.6 else None
                if cl["name"] == "Banco del Caribe" and kind == "detractor":
                    comment = RNG.choice(COMMENTS["detractor"][:2])
                c.execute("INSERT INTO nps_responses(client_id, ts, score, comment) VALUES (?,?,?,?)",
                          (cl["id"], db.fmt(now - timedelta(days=RNG.randint(1, 90))), score, comment))


AI_CATEGORIES = ("Error 401 token inválido", "Error 429 límite de peticiones", "Liveness falla",
                 "Webhook no recibe eventos", "Plantilla rechazada por Meta", "OCR no lee el documento")


def _seed_ai_pilot_and_wellbeing(now):
    since14 = db.fmt(now - timedelta(days=14))
    with db.connect() as c:
        # Piloto del agente IA: parte de los casos resolubles con runbook los resolvió la IA
        rows = c.execute(f"""SELECT id FROM tickets WHERE opened_at>=? AND fcr=1 AND resolved_at IS NOT NULL
                             AND category IN ({','.join('?' * len(AI_CATEGORIES))})""", (since14, *AI_CATEGORIES)).fetchall()
        for (tid,) in rows:
            if RNG.random() < 0.6:
                c.execute("""UPDATE tickets SET resolved_by_agent=1, assigned_to=NULL, channel='telegram',
                             resolution_notes='Resuelto por el agente IA con runbook (piloto)' WHERE id=?""", (tid,))
        # Señal de desgaste: Paula Herrera concentra P1/P2 recientes y su CSAT cae
        paula = c.execute("SELECT id FROM analysts WHERE name='Paula Herrera'").fetchone()[0]
        hot = c.execute("""SELECT id FROM tickets WHERE opened_at>=? AND priority IN ('P1','P2') AND type='incidente'
                           AND service IN ('Validación facial','WhatsApp (Truconnect)','API e integraciones')
                           AND resolved_by_agent=0 ORDER BY RANDOM() LIMIT 14""", (since14,)).fetchall()
        for (tid,) in hot:
            c.execute("UPDATE tickets SET assigned_to=? WHERE id=?", (paula, tid))
        c.execute("""UPDATE tickets SET csat = CASE WHEN csat > 3 THEN csat - 2 ELSE csat END
                     WHERE assigned_to=? AND opened_at>=? AND csat IS NOT NULL""", (paula, since14))


if __name__ == "__main__":
    print(seed(force=True))
