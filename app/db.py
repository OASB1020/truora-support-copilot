"""Capa de datos: SQLite. Esquema inspirado en las tablas de una herramienta ITSM (ServiceNow)."""
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    segment TEXT NOT NULL,          -- banco | fintech | aseguradora | cooperativa
    tier TEXT NOT NULL              -- premium | estandar
);
CREATE TABLE IF NOT EXISTS contacts (
    chat_id TEXT PRIMARY KEY,       -- id de Telegram o de sesión web
    client_id INTEGER NOT NULL REFERENCES clients(id),
    name TEXT,
    channel TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS analysts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    level TEXT NOT NULL,            -- N1 | N2 | N3
    skills TEXT NOT NULL,           -- servicios separados por |
    shift TEXT NOT NULL,            -- manana | tarde | noche
    active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT UNIQUE,
    type TEXT NOT NULL,             -- incidente | requerimiento | problema
    client_id INTEGER REFERENCES clients(id),
    service TEXT,
    category TEXT,
    short_description TEXT,
    description TEXT,
    channel TEXT,                   -- telegram | web | email | portal | monitoreo
    impact TEXT, urgency TEXT, priority TEXT,
    state TEXT,                     -- nuevo | asignado | en_progreso | resuelto | cerrado | reabierto
    assigned_to INTEGER REFERENCES analysts(id),
    parent_id INTEGER,              -- incidente mayor o problema al que se vincula
    opened_at TEXT, first_response_at TEXT, resolved_at TEXT, closed_at TEXT,
    sla_target_hours REAL, sla_breached INTEGER DEFAULT 0,
    reopen_count INTEGER DEFAULT 0,
    fcr INTEGER DEFAULT 0,          -- resuelto en el primer contacto
    resolved_by_agent INTEGER DEFAULT 0,
    csat INTEGER,
    resolution_notes TEXT,
    chat_id TEXT
);
CREATE INDEX IF NOT EXISTS ix_tickets_opened ON tickets(opened_at);
CREATE INDEX IF NOT EXISTS ix_tickets_state ON tickets(state);
CREATE TABLE IF NOT EXISTS ticket_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER, ts TEXT, actor TEXT, event TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS integration_status (   -- telemetría simulada de la plataforma
    client_id INTEGER, service TEXT,
    requests_24h INTEGER, error_rate REAL, top_error TEXT, note TEXT,
    PRIMARY KEY (client_id, service)
);
CREATE TABLE IF NOT EXISTS agent_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, agent TEXT, action TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS pending_actions (       -- humano en el ciclo
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, kind TEXT, title TEXT, payload TEXT,
    status TEXT DEFAULT 'pendiente', decided_at TEXT, result TEXT
);
CREATE TABLE IF NOT EXISTS nps_responses (       -- encuestas NPS trimestrales/mensuales a contactos del cliente
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER, ts TEXT, score INTEGER, comment TEXT
);
CREATE TABLE IF NOT EXISTS telegram_users (      -- quién habla por Telegram y en qué modo
    chat_id TEXT PRIMARY KEY, name TEXT,
    mode TEXT DEFAULT 'cliente',      -- cliente | lider (a qué agente van sus mensajes)
    is_leader INTEGER DEFAULT 0,      -- 1 = recibe alertas proactivas y puede aprobar
    failed_attempts INTEGER DEFAULT 0, last_attempt TEXT, since TEXT
);
CREATE TABLE IF NOT EXISTS usage_counter (day TEXT PRIMARY KEY, calls INTEGER);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None


def parse(s: str | None) -> datetime | None:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S") if s else None


def to_local(s: str | None) -> str | None:
    """Convierte un timestamp UTC guardado a hora de Bogotá para mostrarlo."""
    dt = parse(s)
    return fmt(dt + timedelta(hours=config.TZ_OFFSET_HOURS)) if dt else None


def connect(readonly: bool = False) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    if readonly:
        conn = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True, check_same_thread=False)
    else:
        conn = sqlite3.connect(config.DB_PATH, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        try:  # columna nueva en bases creadas antes: ¿ya se le avisó al líder?
            c.execute("ALTER TABLE pending_actions ADD COLUMN notified INTEGER DEFAULT 0")
        except Exception:
            pass


def query(sql: str, params: tuple | list = ()) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def execute(sql: str, params: tuple | list = ()) -> int:
    with connect() as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def audit(agent: str, action: str, detail: dict | str) -> None:
    """Registro de auditoría: cada decisión de un agente queda trazada."""
    if not isinstance(detail, str):
        detail = json.dumps(detail, ensure_ascii=False, default=str)
    execute("INSERT INTO agent_audit(ts, agent, action, detail) VALUES (?,?,?,?)",
            (fmt(utcnow()), agent, action, detail))


def count_llm_call() -> bool:
    """Suma una llamada al LLM del día. Devuelve False si se superó el tope diario."""
    day = utcnow().strftime("%Y-%m-%d")
    with connect() as c:
        row = c.execute("SELECT calls FROM usage_counter WHERE day=?", (day,)).fetchone()
        calls = (row["calls"] if row else 0) + 1
        c.execute("INSERT OR REPLACE INTO usage_counter(day, calls) VALUES (?,?)", (day, calls))
    return calls <= config.MAX_LLM_CALLS_PER_DAY
