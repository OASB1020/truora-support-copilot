"""Servidor web (paso 13): une los canales, la API ITSM y la consola del líder.

Rutas:
  /                 página de inicio del demo
  /cliente          simulador web del cliente (para probar sin Telegram)
  /lider            consola del líder: dashboard + aprobaciones + chat con el Agente Analista
  /docs             documentación interactiva de la API (Swagger)
  /api/now/table/*  API tipo ServiceNow sobre la base simulada (Entrada 2)
  /telegram/webhook mensajes de Telegram (Entrada 1)
Ejecutar en local:  uvicorn app.main:app --reload
"""
import logging
from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import actions, config, dashboard, db, itsm_table, monitor, seed, telegram_bot
from .itsm import get_itsm

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("Base de datos: %s", seed.seed())  # crea y llena la base si está vacía
    monitor.start_background_monitor(config.MONITOR_INTERVAL_MIN)
    try:  # si Telegram no responde, el servidor igual arranca
        log.info("Telegram: %s", telegram_bot.set_webhook() if config.PUBLIC_URL else "modo local")
    except Exception as e:
        log.warning("No se pudo registrar el webhook de Telegram: %s", e)
    yield


app = FastAPI(title="Copiloto de Soporte Agéntico · demo para Truora",
              description="Sistema multiagente (Orquestador + Triage + RAG + Analista) para un líder de soporte. "
                          "Incluye una API tipo ServiceNow Table API sobre datos sintéticos.",
              version="1.0", lifespan=lifespan)

app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")
_sessions: dict[str, int] = {}


# ------------------------------------------------------------------ páginas
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/cliente", include_in_schema=False)
def cliente():
    return FileResponse(config.STATIC_DIR / "cliente.html")


@app.get("/lider", include_in_schema=False)
def lider():
    return FileResponse(config.STATIC_DIR / "lider.html")


@app.get("/health", tags=["sistema"])
def health():
    return {"ok": True, "llm_configurado": bool(config.OPENAI_API_KEY),
            "telegram_configurado": bool(config.TELEGRAM_BOT_TOKEN), "bot": config.TELEGRAM_BOT_USERNAME}


@app.get("/api/telegram/status", tags=["sistema"])
def telegram_status():
    """Diagnóstico del bot: ¿Telegram tiene registrada la URL correcta? ¿hay errores?"""
    return telegram_bot.webhook_info()


@app.post("/api/telegram/register", tags=["sistema"])
def telegram_register(x_admin_token: str = Header(default="")):
    """Vuelve a registrar el webhook (por ejemplo, si se usó el bot en modo local)."""
    if x_admin_token != config.ADMIN_TOKEN:
        raise HTTPException(401, "Token de administrador inválido")
    return {"respuesta": telegram_bot.set_webhook()}


# ------------------------------------------------------------------ chat web
class ChatIn(BaseModel):
    session_id: str = Field(min_length=4, max_length=64)
    message: str = Field(min_length=1, max_length=2000)
    role: str = "cliente"  # cliente | lider


@app.post("/api/chat", tags=["chat"])
def chat(body: ChatIn):
    """Habla con el sistema como cliente (pasa por el orquestador) o como líder (Agente Analista)."""
    from .agents.orchestrator import chat_full as run
    key = f"{body.role}:{body.session_id}"
    _sessions[key] = _sessions.get(key, 0) + 1
    if _sessions[key] > config.MAX_MSGS_PER_SESSION:
        return {"reply": "Esta sesión de demo alcanzó su límite de mensajes. Recarga la página para empezar otra."}
    channel = "lider" if body.role == "lider" else "web"
    return run(f"web-{body.role}-{body.session_id}", body.message, channel)


@app.post("/api/chat/reset", tags=["chat"])
def chat_reset(body: ChatIn):
    from .agents import orchestrator
    chat_id = f"web-{body.role}-{body.session_id}"
    orchestrator.reset(chat_id)
    db.execute("DELETE FROM contacts WHERE chat_id=?", (chat_id,))
    return {"ok": True}


# ------------------------------------------------------------------ consola del líder
@app.get("/api/dashboard", tags=["líder"])
def get_dashboard(days: int = 30):
    return dashboard.dashboard(days)


@app.post("/api/actions/{action_id}/{decision}", tags=["líder"])
def decide(action_id: int, decision: str):
    """Humano en el ciclo: el líder aprueba o rechaza una acción propuesta por los agentes."""
    if decision not in ("approve", "reject"):
        raise HTTPException(400, "decision debe ser approve o reject")
    return actions.decide(action_id, decision == "approve")


@app.post("/api/monitor/scan", tags=["líder"])
def scan():
    return monitor.run_scan()


@app.post("/api/demo/mass-incident", tags=["demo"])
def demo_mass_incident():
    """Crea 4 incidentes de distintos clientes en minutos para mostrar la detección de incidente mayor."""
    return dashboard.simulate_mass_incident()


@app.post("/api/demo/reset", tags=["demo"])
def demo_reset(x_admin_token: str = Header(default="")):
    if x_admin_token != config.ADMIN_TOKEN:
        raise HTTPException(401, "Token de administrador inválido")
    return seed.seed(force=True)


# ------------------------------------------------------------------ Entrada 2: API tipo ServiceNow
@app.get("/api/now/table/{table}", tags=["API tipo ServiceNow"])
def table_list(table: str, sysparm_query: str = "", sysparm_limit: int = 20, sysparm_offset: int = 0,
               sysparm_fields: str = ""):
    """Ej: /api/now/table/incident?sysparm_query=priority=P1^companyLIKEAndino&sysparm_limit=5

    Tablas: incident, sc_request, problem, task, core_company, sys_user.
    """
    try:
        return itsm_table.table_get(table, sysparm_query, sysparm_limit, sysparm_offset, sysparm_fields)
    except KeyError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/now/table/{table}/{number}", tags=["API tipo ServiceNow"])
def table_one(table: str, number: str):
    res = itsm_table.table_get_one(table, number)
    if not res:
        raise HTTPException(404, f"{number} no existe en {table}")
    return res


class NewIncident(BaseModel):
    company: str
    short_description: str
    description: str = ""
    business_service: str
    subcategory: str = "Otro"
    impact: int = Field(2, ge=1, le=3, description="1 alto · 2 medio · 3 bajo")
    urgency: int = Field(2, ge=1, le=3, description="1 alto · 2 medio · 3 bajo")


@app.post("/api/now/table/incident", tags=["API tipo ServiceNow"])
def table_create(body: NewIncident, x_admin_token: str = Header(default="")):
    """Crea un incidente (requiere el encabezado X-Admin-Token). Prioridad, SLA y asignación se calculan solos."""
    if x_admin_token != config.ADMIN_TOKEN:
        raise HTTPException(401, "Token de administrador inválido")
    itsm = get_itsm()
    client = itsm.identify_client(body.company)
    if not client:
        raise HTTPException(404, f"Empresa '{body.company}' no existe")
    lvl = {1: "alto", 2: "medio", 3: "bajo"}
    r = itsm.create_ticket(client=client, ttype="incidente", service=body.business_service,
                           category=body.subcategory, short_description=body.short_description,
                           description=body.description, impact=lvl[body.impact], urgency=lvl[body.urgency],
                           channel="api", actor="api")
    return {"result": r}


# ------------------------------------------------------------------ Entrada 1: Telegram
@app.post("/telegram/webhook", include_in_schema=False)
async def telegram_webhook(request: Request, background: BackgroundTasks,
                           x_telegram_bot_api_secret_token: str = Header(default="")):
    if x_telegram_bot_api_secret_token != config.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(401, "secreto inválido")
    update = await request.json()
    background.add_task(telegram_bot.handle_update, update)  # responde rápido a Telegram y procesa aparte
    return {"ok": True}
