"""Chat por terminal para probar los agentes sin Telegram.

Uso:
    python scripts/chat_cli.py            # como cliente (pasa por el orquestador)
    python scripts/chat_cli.py --lider    # como líder de soporte (Agente Analista)

Escriba /reset para empezar una conversación nueva, /audit para ver las últimas
decisiones de los agentes y /salir para terminar.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, seed  # noqa: E402
from app.agents import orchestrator  # noqa: E402


def main():
    seed.seed()  # crea la base con datos sintéticos si no existe
    channel = "lider" if "--lider" in sys.argv else "web"
    chat_id = "cli-lider" if channel == "lider" else "cli-cliente"
    print(f"Chat como {'LÍDER' if channel == 'lider' else 'CLIENTE'}. /reset · /audit · /salir\n")
    while True:
        text = input("Tú: ").strip()
        if not text:
            continue
        if text == "/salir":
            break
        if text == "/reset":
            orchestrator.reset(chat_id)
            db.execute("DELETE FROM contacts WHERE chat_id=?", (chat_id,))
            print("(conversación nueva)\n")
            continue
        if text == "/audit":
            for r in db.query("SELECT ts, agent, action, detail FROM agent_audit ORDER BY id DESC LIMIT 8")[::-1]:
                print(f"  [{db.to_local(r['ts'])}] {r['agent']} · {r['action']} · {r['detail'][:150]}")
            print()
            continue
        print(f"\nAgente: {orchestrator.chat(chat_id, text, channel)}\n")


if __name__ == "__main__":
    main()
