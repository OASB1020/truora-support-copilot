"""Entrada 1 · Telegram, con dos modos en el mismo bot.

- Modo CLIENTE (por defecto): los mensajes van al orquestador → Agente RAG / Triage.
- Modo LÍDER (/lider CLAVE): los mensajes van al Agente Analista; además ese chat queda suscrito a las
  alertas proactivas (incidente mayor, P1 nuevo, cliente insatisfecho) y puede aprobar acciones.
  La clave (LEADER_ACCESS_CODE) permite que cualquier evaluador pruebe el rol de líder.
"""
import logging
import threading
import time
from datetime import timedelta

from . import actions, charts, config, db, notifier

log = logging.getLogger("telegram")
_last_msgs: dict[str, list[float]] = {}

CLIENT_GREETING = ("👋 ¡Hola! Te saluda la **Mesa de Ayuda de Soporte**. Estoy aquí para ayudarte con la "
                   "validación de identidad, la firma electrónica, WhatsApp o tu integración por API.\n\n"
                   "Para empezar, ¿me cuentas tu nombre y la empresa desde la que nos escribes?")
HELP_CLIENT = CLIENT_GREETING + "\n\nSi en algún momento quieres empezar de nuevo, escribe /reset."
LEADER_GREETING = ("Te habla el **Agente Analista**, tu copiloto como líder de soporte. Puedo ayudarte con:\n"
                   "• Cómo va la operación: FCR, reapertura, SLA y backlog\n"
                   "• Tu equipo: carga, señales de desgaste y preparación de 1:1\n"
                   "• Clientes en riesgo y por qué\n"
                   "• Gráficas e informes rápidos\n\n"
                   "Además, te escribiré sin que preguntes si detecto un posible incidente mayor, un P1 nuevo "
                   "o un cliente insatisfecho, para que decidas.\n\n"
                   "¿En qué quieres que trabajemos hoy?")
HELP_LEADER = (LEADER_GREETING + "\n\nComandos: /pendientes · /aprobar N · /rechazar N · /simular · "
               "/cliente (probar como cliente) · /salir")
MAX_ATTEMPTS = 5


def _user(chat_id: str) -> dict:
    rows = db.query("SELECT * FROM telegram_users WHERE chat_id=?", (chat_id,))
    if rows:
        return rows[0]
    db.execute("INSERT INTO telegram_users(chat_id, since) VALUES (?,?)", (chat_id, db.fmt(db.utcnow())))
    return _user(chat_id)


def _rate_limited(chat_id: str, per_minute: int = 12) -> bool:
    now = time.time()
    hist = [t for t in _last_msgs.get(chat_id, []) if now - t < 60] + [now]
    _last_msgs[chat_id] = hist
    return len(hist) > per_minute


def _login(chat_id: str, user: dict, code: str, name: str) -> str:
    last = db.parse(user["last_attempt"]) if user["last_attempt"] else None
    if user["failed_attempts"] >= MAX_ATTEMPTS and last and db.utcnow() - last < timedelta(hours=1):
        return "🔒 Demasiados intentos fallidos. Intenta de nuevo en una hora."
    if code.strip() != config.LEADER_ACCESS_CODE:
        db.execute("UPDATE telegram_users SET failed_attempts=failed_attempts+1, last_attempt=? WHERE chat_id=?",
                   (db.fmt(db.utcnow()), chat_id))
        db.audit("telegram", "login_lider_fallido", {"chat_id": chat_id})
        return "Clave incorrecta. Escribe /lider seguido de la clave, por ejemplo: /lider MICLAVE"
    db.execute("""UPDATE telegram_users SET mode='lider', is_leader=1, failed_attempts=0, name=?, since=?
                  WHERE chat_id=?""", (name, db.fmt(db.utcnow()), chat_id))
    db.audit("telegram", "login_lider", {"chat_id": chat_id, "nombre": name})
    return f"✅ Hola {name}, bienvenido al **modo líder**. " + LEADER_GREETING + \
        "\n\n(Comandos: /pendientes · /simular · /cliente · /salir)"


def _pending_text() -> tuple[str, list]:
    items = actions.list_actions("pendiente")
    order = {"declarar_incidente_mayor": 0, "seguimiento_cliente": 1, "crear_problema": 2}
    items = sorted(items, key=lambda a: (order.get(a["kind"], 3), -a["id"]))[:6]  # lo más crítico primero
    if not items:
        return "No hay acciones pendientes 👌", []
    text = "🛎️ **Acciones pendientes**\n" + "\n".join(f"#{a['id']} · {a['title']}" for a in items)
    buttons = [[(f"✅ #{a['id']}", f"act:{a['id']}:approve"), (f"✖️ #{a['id']}", f"act:{a['id']}:reject")] for a in items[:4]]
    return text, buttons


def handle_callback(cb: dict, send=None) -> str:
    """Botones Aprobar/Rechazar de las alertas."""
    send = send or notifier.send_telegram
    chat_id = str(cb.get("message", {}).get("chat", {}).get("id", ""))
    user = _user(chat_id)
    if not user["is_leader"]:
        notifier.answer_callback(cb.get("id", ""), "Solo un líder puede aprobar")
        return "no autorizado"
    if cb.get("data") == "pend":
        notifier.answer_callback(cb.get("id", ""))
        text, buttons = _pending_text()
        send(chat_id, text, buttons)
        return text
    try:
        _, aid, decision = cb.get("data", "").split(":")
        res = actions.decide(int(aid), decision == "approve", actor=f"lider:{user['name']}")
    except ValueError:
        return "dato inválido"
    msg = res.get("result") or res.get("error")
    notifier.answer_callback(cb.get("id", ""), msg)
    send(chat_id, f"{'✅' if decision == 'approve' else '✖️'} Acción #{aid}: {msg}")
    return msg


def handle_update(update: dict, chat_fn=None, send_fn=None) -> str | None:
    """Procesa un 'update' de Telegram. chat_fn/send_fn se pueden reemplazar en las pruebas."""
    send = send_fn or notifier.send_telegram
    if "callback_query" in update:
        return handle_callback(update["callback_query"], send)
    msg = update.get("message") or update.get("edited_message") or {}
    text = (msg.get("text") or "").strip()
    chat_id = str(msg.get("chat", {}).get("id", ""))
    if not chat_id:
        return None
    if not text:
        send(chat_id, "Por ahora solo entiendo mensajes de texto 🙂")
        return None
    name = msg.get("from", {}).get("first_name") or "Líder"
    user = _user(chat_id)
    cmd, _, arg = text.partition(" ")
    cmd = cmd.lower().split("@")[0]
    leader = bool(user["is_leader"])
    charts_out: list = []

    if cmd in ("/start", "/ayuda", "/help"):
        reply = HELP_LEADER if user["mode"] == "lider" else HELP_CLIENT
    elif cmd == "/miid":
        reply = f"Tu chat id es {chat_id}."
    elif cmd == "/lider":
        reply = _login(chat_id, user, arg, name) if arg else "Escribe /lider seguido de la clave de líder."
        if reply.startswith("✅"):  # recién entra: se le muestra lo que quedó pendiente mientras no estaba
            send(chat_id, reply)
            pend, buttons = _pending_text()
            if buttons:
                send(chat_id, "Mientras no estabas quedó esto pendiente:\n" + pend, buttons)
                db.execute("UPDATE pending_actions SET notified=1 WHERE status='pendiente'")
            return reply
    elif cmd == "/cliente":
        db.execute("UPDATE telegram_users SET mode='cliente' WHERE chat_id=?", (chat_id,))
        reply = (CLIENT_GREETING
                 + ("\n\n_(Modo cliente. Sigues recibiendo las alertas de líder; para volver: /lider CLAVE)_" if leader else ""))
    elif cmd == "/salir":
        db.execute("UPDATE telegram_users SET mode='cliente', is_leader=0 WHERE chat_id=?", (chat_id,))
        reply = "Saliste del modo líder y ya no recibirás alertas."
    elif cmd in ("/pendientes", "/aprobar", "/rechazar", "/simular") and not leader:
        reply = "Ese comando es solo para líderes: /lider CLAVE"
    elif cmd == "/pendientes":
        reply, buttons = _pending_text()
        send(chat_id, reply, buttons)
        return reply
    elif cmd in ("/aprobar", "/rechazar"):
        res = actions.decide(int(arg.strip("# ")) if arg.strip("# ").isdigit() else -1, cmd == "/aprobar",
                             actor=f"lider:{user['name']}")
        reply = res.get("result") or res.get("error")
    elif cmd == "/simular":
        from .dashboard import simulate_mass_incident
        r = simulate_mass_incident()
        if r.get("alert") and r["alert"].get("action_id"):
            return None  # la alerta proactiva ya le llegó al líder: no hace falta otro mensaje
        reply = "Ya hay un posible incidente mayor pendiente de tu decisión: /pendientes"
    elif cmd == "/reset":
        from .agents import orchestrator
        orchestrator.reset(chat_id)
        db.execute("DELETE FROM contacts WHERE chat_id=?", (chat_id,))
        db.execute("UPDATE telegram_users SET mode='cliente' WHERE chat_id=?", (chat_id,))  # siempre vuelve a cliente
        reply = (CLIENT_GREETING
                 + ("\n\n_(Modo cliente. Sigues recibiendo las alertas de líder; para volver: /lider CLAVE)_" if leader else ""))
    elif _rate_limited(chat_id):
        reply = "Estás enviando muchos mensajes seguidos; dame un momento 🙏"
    elif user["mode"] != "lider" and any(w in text.lower() for w in ("modo lider", "modo líder", "soy el lider", "soy el líder")):
        reply = "Para el modo líder escribe /lider seguido de la clave de líder."
    else:
        if chat_fn is None:
            from .agents.orchestrator import chat_full
            chat_fn = chat_full
        channel = "lider_tg" if user["mode"] == "lider" else "telegram"
        stop = threading.Event()  # mantiene "escribiendo…" visible mientras los agentes trabajan
        threading.Thread(target=_typing_loop, args=(chat_id, stop), daemon=True).start()
        holder: dict = {}
        notice = threading.Timer(3.0, lambda: holder.update(id=notifier.send_status(
            chat_id, "🔎 Revisando tu caso…" if channel == "telegram" else "📊 Consultando los datos…")))
        notice.start()  # si tarda más de 3 s, aparece un aviso visible que luego se borra
        try:
            out = chat_fn(chat_id, text[:2000], channel)
        finally:
            stop.set()
            notice.cancel()
            if holder.get("id"):
                notifier.delete_message(chat_id, holder["id"])
        reply, charts_out = (out["reply"], out.get("charts", [])) if isinstance(out, dict) else (out, [])
    if reply:
        send(chat_id, reply)
    for spec in charts_out:  # las gráficas del Analista llegan como imagen
        notifier.send_photo(chat_id, charts.to_png(spec), spec["title"])
    return reply


def _typing_loop(chat_id: str, stop: threading.Event) -> None:
    while not stop.is_set():
        _typing(chat_id)
        stop.wait(4)


def _typing(chat_id: str) -> None:
    if not config.TELEGRAM_BOT_TOKEN:
        return
    try:
        import httpx
        r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendChatAction",
                       json={"chat_id": chat_id, "action": "typing"}, timeout=5)
        if r.status_code != 200:
            log.warning("Telegram rechazó 'escribiendo…': %s", r.text[:150])
    except Exception as e:
        log.warning("No se pudo enviar 'escribiendo…': %s", e)


def set_webhook() -> str:
    """Registra la URL pública en Telegram (se llama al arrancar el servidor publicado)."""
    if not (config.TELEGRAM_BOT_TOKEN and config.PUBLIC_URL):
        return "Webhook no configurado (falta TELEGRAM_BOT_TOKEN o PUBLIC_URL)"
    import httpx
    r = httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/setWebhook",
                   json={"url": f"{config.PUBLIC_URL.rstrip('/')}/telegram/webhook",
                         "secret_token": config.TELEGRAM_WEBHOOK_SECRET,
                         "allowed_updates": ["message", "edited_message", "callback_query"],
                         "drop_pending_updates": True}, timeout=15)
    if '"ok":true' not in r.text.replace(" ", ""):
        log.error("Telegram rechazó el webhook: %s", r.text)
    return r.text


def webhook_info() -> dict:
    """Estado del webhook según Telegram (sin exponer el token): URL, errores y mensajes en cola."""
    if not config.TELEGRAM_BOT_TOKEN:
        return {"configurado": False}
    import httpx
    info = httpx.get(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/getWebhookInfo", timeout=15).json()
    res = info.get("result", {})
    return {"url": res.get("url"), "esperada": f"{config.PUBLIC_URL.rstrip('/')}/telegram/webhook",
            "mensajes_en_cola": res.get("pending_update_count"), "ultimo_error": res.get("last_error_message"),
            "fecha_ultimo_error": res.get("last_error_date")}
