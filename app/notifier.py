"""Mensajes salientes por Telegram (Bot API): texto con formato, botones y fotos de gráficas.

Si no hay token configurado, solo se registra en el log (modo local / pruebas).
"""
import html
import logging
import re

from . import config, db

log = logging.getLogger("notifier")
OUTBOX: list[dict] = []  # copia de lo enviado (útil en pruebas y para depurar)


def md_to_telegram_html(text: str) -> str:
    """Convierte el markdown básico del LLM al HTML que acepta Telegram (negritas, código, títulos)."""
    t = html.escape(text or "", quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)
    t = re.sub(r"(?<![\w])_([^_\n]+)_(?![\w])", r"<i>\1</i>", t)
    t = re.sub(r"^#{1,6}\s*(.+)$", r"<b>\1</b>", t, flags=re.M)
    t = re.sub(r"^\s*[-*]\s+", "• ", t, flags=re.M)
    return t


def _api(method: str, **kw):
    import httpx
    return httpx.post(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/{method}", timeout=20, **kw)


def send_telegram(chat_id, text: str, buttons: list[list[tuple[str, str]]] | None = None, fmt: bool = True) -> bool:
    """buttons: filas de (texto, callback_data) → botones dentro del mensaje (inline keyboard)."""
    OUTBOX.append({"chat_id": str(chat_id), "text": text, "buttons": buttons})
    if not config.TELEGRAM_BOT_TOKEN or not chat_id or str(chat_id).startswith(("web-", "cli-")):
        log.info("[sin envío] %s: %s", chat_id, (text or "")[:120])
        return False
    payload = {"chat_id": chat_id, "text": (md_to_telegram_html(text) if fmt else text)[:4000]}
    if fmt:
        payload["parse_mode"] = "HTML"
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons]}
    try:
        r = _api("sendMessage", json=payload)
        if r.status_code != 200 and fmt:  # si el HTML falla, reintenta en texto plano
            payload.pop("parse_mode")
            payload["text"] = text[:4000]
            r = _api("sendMessage", json=payload)
        return r.status_code == 200
    except Exception as e:  # nunca tumbar el flujo por una notificación
        log.warning("Error enviando a Telegram: %s", e)
        return False


def send_photo(chat_id, png: bytes, caption: str = "") -> bool:
    OUTBOX.append({"chat_id": str(chat_id), "photo_bytes": len(png), "caption": caption})
    if not config.TELEGRAM_BOT_TOKEN:
        return False
    try:
        r = _api("sendPhoto", data={"chat_id": chat_id, "caption": caption[:1000]},
                 files={"photo": ("grafica.png", png, "image/png")})
        return r.status_code == 200
    except Exception as e:
        log.warning("Error enviando foto: %s", e)
        return False


def send_status(chat_id, text: str) -> int | None:
    """Mensaje temporal ("Revisando…"); devuelve su id para borrarlo después."""
    if not config.TELEGRAM_BOT_TOKEN:
        return None
    try:
        r = _api("sendMessage", json={"chat_id": chat_id, "text": text})
        return r.json().get("result", {}).get("message_id")
    except Exception:
        return None


def delete_message(chat_id, message_id: int) -> None:
    if config.TELEGRAM_BOT_TOKEN and message_id:
        try:
            _api("deleteMessage", json={"chat_id": chat_id, "message_id": message_id})
        except Exception:
            pass


def answer_callback(callback_id: str, text: str = "") -> None:
    if config.TELEGRAM_BOT_TOKEN:
        try:
            _api("answerCallbackQuery", json={"callback_query_id": callback_id, "text": text[:180]})
        except Exception:
            pass


def leader_chat_ids() -> list[str]:
    ids = [r["chat_id"] for r in db.query("SELECT chat_id FROM telegram_users WHERE is_leader=1")]
    if config.LEADER_TELEGRAM_CHAT_ID and config.LEADER_TELEGRAM_CHAT_ID not in ids:
        ids.append(config.LEADER_TELEGRAM_CHAT_ID)
    return ids


def notify_leader(text: str, buttons=None) -> int:
    """Alerta proactiva: el bot escribe a TODOS los líderes registrados sin que pregunten."""
    sent = 0
    for cid in leader_chat_ids():
        sent += send_telegram(cid, text, buttons)
    db.audit("notificador", "alerta_lider", {"destinatarios": len(leader_chat_ids()), "texto": text[:200]})
    return sent
