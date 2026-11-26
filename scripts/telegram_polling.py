"""Telegram en modo local (sin URL pública): el script le pregunta a Telegram por mensajes nuevos.

Uso:  python scripts/telegram_polling.py
Requiere TELEGRAM_BOT_TOKEN en .env. Detener con Ctrl + C.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402

from app import config, seed  # noqa: E402
from app.telegram_bot import handle_update  # noqa: E402

API = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}"


def main():
    if not config.TELEGRAM_BOT_TOKEN:
        sys.exit("Falta TELEGRAM_BOT_TOKEN en el archivo .env")
    seed.seed()
    from app import monitor
    monitor.start_background_monitor(config.MONITOR_INTERVAL_MIN)  # el bot le escribe al líder sin que pregunte
    httpx.post(f"{API}/deleteWebhook", timeout=15)  # polling y webhook no pueden convivir
    print("Bot escuchando… escríbale en Telegram. Ctrl + C para detener.")
    offset = 0
    while True:
        try:
            r = httpx.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 30}, timeout=40).json()
            for upd in r.get("result", []):
                offset = upd["update_id"] + 1
                text = upd.get("message", {}).get("text", "")
                print(f"→ {text}")
                t0 = time.time()
                reply = handle_update(upd)
                print(f"← ({time.time() - t0:.1f} s) {(reply or '')[:200]}\n")
        except KeyboardInterrupt:
            break
        except Exception as e:
            print("Error:", e)
            time.sleep(3)


if __name__ == "__main__":
    main()
