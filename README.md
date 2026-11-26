# Copiloto de Soporte Agéntico · Prueba técnica Truora

Sistema multiagente para un líder de soporte técnico de una plataforma de identidad digital.
El cliente escribe en lenguaje natural por Telegram; el sistema intenta resolver en el primer contacto
con runbooks (Agente RAG) o crea y asigna el caso con prioridad ITIL (Agente Triage). El líder recibe
alertas proactivas, aprueba acciones críticas y consulta al Agente Analista, que responde con datos
validados de la base, gráficas incluidas.

- **Arquitectura:** 2 entradas (Telegram · base simulada con API tipo ServiceNow) → Orquestador → 3 agentes (RAG, Triage, Analista) → salidas (respuesta al cliente, ticket, consola y alertas del líder).
- **Stack:** Python · LangGraph · OpenAI · FastAPI · SQLite · pandas · scikit-learn · Telegram Bot API · Chart.js · matplotlib.
- **Datos:** todos ficticios (`app/seed.py`).
- **Cómo se construyó:** ver [`BITACORA.md`](BITACORA.md). Datos y escenarios de prueba: [`docs/ANEXO_PRUEBAS.md`](docs/ANEXO_PRUEBAS.md).

## Ejecutar en local

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env            # Mac/Linux: cp .env.example .env  → poner OPENAI_API_KEY
python tests/test_core.py         # 15 pruebas sin LLM
uvicorn app.main:app --reload     # abrir http://127.0.0.1:8000
```

- Chat por terminal: `python scripts/chat_cli.py` (cliente) · `python scripts/chat_cli.py --lider`
- Telegram en local (sin URL pública): poner `TELEGRAM_BOT_TOKEN` en `.env` y correr `python scripts/telegram_polling.py`

## Rutas

| Ruta | Qué es |
|---|---|
| `/` | Inicio del demo |
| `/cliente` | Simulador web del cliente |
| `/lider` | Consola del líder (insights, aprobaciones, chat con el Analista) |
| `/docs` | API documentada (Swagger) |
| `/api/now/table/{incident,sc_request,problem,sys_user,core_company}` | API tipo ServiceNow |
| `/telegram/webhook` | Webhook del bot |

## Publicar en Render

1. Subir este repositorio a GitHub (sin el archivo `.env`).
2. En Render: **New → Blueprint** → elegir el repositorio (usa `render.yaml`).
3. Completar los secretos: `OPENAI_API_KEY`, `TELEGRAM_BOT_TOKEN` y `TELEGRAM_BOT_USERNAME`. La URL pública la toma sola de `RENDER_EXTERNAL_URL`.
4. Al arrancar, el servidor crea la base de datos y registra el webhook de Telegram automáticamente.
5. Reiniciar los datos del demo: `POST /api/demo/reset` con el encabezado `X-Admin-Token`.

## Telegram

| Comando | Para |
|---|---|
| `/lider CLAVE` | Modo líder: Agente Analista + alertas proactivas |
| `/cliente` · `/salir` | Volver a modo cliente · dejar de ser líder |
| `/pendientes` · `/aprobar N` · `/rechazar N` | Aprobaciones |
| `/simular` | Incidente masivo de prueba (solo líder) |
| `/reset` | Conversación nueva |
