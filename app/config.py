"""Configuración central. Todo se lee de variables de entorno (archivo .env en local)."""
import os
from pathlib import Path

try:  # python-dotenv es opcional: en Render las variables vienen del panel
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR.parent / "data" / "support.db"))
RUNBOOKS_DIR = BASE_DIR / "runbooks"
STATIC_DIR = BASE_DIR / "static"

# LLM
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
# Telegram solo acepta A-Z a-z 0-9 _ - en el secreto del webhook: se normaliza con un hash (siempre válido)
import hashlib as _hashlib
TELEGRAM_WEBHOOK_SECRET = _hashlib.sha256(
    os.getenv("TELEGRAM_WEBHOOK_SECRET", "cambia-este-secreto").encode()).hexdigest()
TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "")  # sin @, para el link de la landing
LEADER_TELEGRAM_CHAT_ID = os.getenv("LEADER_TELEGRAM_CHAT_ID", "")  # opcional: líder fijo que siempre recibe alertas
LEADER_ACCESS_CODE = os.getenv("LEADER_ACCESS_CODE", "LIDER2026")      # clave del modo líder en Telegram
LEADER_NAME = os.getenv("LEADER_NAME", "Oscar Sanabria")
NOTIFY_P1 = os.getenv("NOTIFY_P1", "true").lower() == "true"            # alerta al líder por cada P1 nuevo

# Publicación
PUBLIC_URL = os.getenv("PUBLIC_URL") or os.getenv("RENDER_EXTERNAL_URL", "")  # Render la define sola
ADMIN_TOKEN = os.getenv("ADMIN_TOKEN", "admin-demo")

# Protección de costos (la URL es pública)
MAX_LLM_CALLS_PER_DAY = int(os.getenv("MAX_LLM_CALLS_PER_DAY", "600"))
MAX_MSGS_PER_SESSION = int(os.getenv("MAX_MSGS_PER_SESSION", "40"))

# Reglas de negocio
MONITOR_INTERVAL_MIN = float(os.getenv("MONITOR_INTERVAL_MIN", "5"))  # monitoreo automático
MASS_INCIDENT_WINDOW_MIN = int(os.getenv("MASS_INCIDENT_WINDOW_MIN", "60"))
MASS_INCIDENT_THRESHOLD = int(os.getenv("MASS_INCIDENT_THRESHOLD", "4"))
AHT_N1_MIN = float(os.getenv("AHT_N1_MIN", "25"))  # tiempo medio de atención de un N1 (para horas ahorradas)
TZ_OFFSET_HOURS = -5  # Bogotá (sin horario de verano)

# Modo ITSM: "local" (SQLite con API tipo ServiceNow) o "servicenow" (instancia real PDI)
ITSM_MODE = os.getenv("ITSM_MODE", "local")
SERVICENOW_INSTANCE = os.getenv("SERVICENOW_INSTANCE", "")  # ej: dev12345.service-now.com
SERVICENOW_USER = os.getenv("SERVICENOW_USER", "")
SERVICENOW_PASSWORD = os.getenv("SERVICENOW_PASSWORD", "")
