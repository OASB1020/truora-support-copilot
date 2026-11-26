"""API tipo ServiceNow Table API sobre la base simulada (paso 13) — lógica pura, sin FastAPI.

Imita: GET /api/now/table/{tabla}?sysparm_query=...&sysparm_limit=...&sysparm_offset=...&sysparm_fields=...
Respuesta: {"result": [...]}

sysparm_query soportado (sintaxis de ServiceNow):
  campo=valor  ·  campo!=valor  ·  campoLIKEtexto  ·  condiciones unidas con ^  ·  ORDERBYcampo / ORDERBYDESCcampo
"""
import re

from . import db

# tabla ServiceNow -> (filtro SQL base, columnas propias)
TABLES = {
    "incident": "t.type='incidente'",
    "sc_request": "t.type='requerimiento'",
    "problem": "t.type='problema'",
    "task": "1=1",
}

# nombre ServiceNow -> expresión SQL
FIELDS = {
    "sys_id": "t.id", "number": "t.number", "short_description": "t.short_description",
    "description": "t.description", "state": "t.state", "priority": "t.priority", "impact": "t.impact",
    "urgency": "t.urgency", "business_service": "t.service", "category": "t.service",
    "subcategory": "t.category", "company": "c.name", "assigned_to": "a.name",
    "assignment_level": "a.level", "contact_type": "t.channel", "opened_at": "t.opened_at",
    "resolved_at": "t.resolved_at", "closed_at": "t.closed_at", "parent": "p.number",
    "reopen_count": "t.reopen_count", "made_sla": "(1 - t.sla_breached)",
    "sla_target_hours": "t.sla_target_hours", "first_contact_resolution": "t.fcr",
    "resolved_by_ai_agent": "t.resolved_by_agent", "csat": "t.csat",
}
OTHER_TABLES = {
    "core_company": ("SELECT id AS sys_id, name, segment, tier FROM clients", {"name", "segment", "tier", "sys_id"}),
    "sys_user": ("SELECT id AS sys_id, name, level, skills, shift FROM analysts",
                 {"name", "level", "shift", "sys_id"}),
}


def _parse_query(q: str) -> tuple[list[str], list, str]:
    where, params, order = [], [], "t.opened_at DESC"
    for part in filter(None, (q or "").split("^")):
        m = re.match(r"^ORDERBY(DESC)?(\w+)$", part)
        if m:
            col = FIELDS.get(m.group(2))
            if col:
                order = f"{col} {'DESC' if m.group(1) else 'ASC'}"
            continue
        m = re.match(r"^(\w+)(!=|=|LIKE|>=|<=|>|<)(.*)$", part)
        if not m or m.group(1) not in FIELDS:
            raise ValueError(f"Condición no soportada: {part}")
        col, op, val = FIELDS[m.group(1)], m.group(2), m.group(3)
        if op == "LIKE":
            where.append(f"{col} LIKE ?")
            params.append(f"%{val}%")
        else:
            where.append(f"{col} {op} ?")
            params.append(val)
    return where, params, order


def table_get(table: str, sysparm_query: str = "", limit: int = 20, offset: int = 0,
              fields: str = "") -> dict:
    limit = max(1, min(int(limit), 200))
    if table in OTHER_TABLES:
        sql, _ = OTHER_TABLES[table]
        return {"result": db.query(f"{sql} LIMIT ? OFFSET ?", (limit, int(offset)))}
    if table not in TABLES:
        raise KeyError(f"Tabla '{table}' no existe. Disponibles: {', '.join([*TABLES, *OTHER_TABLES])}")
    wanted = [f.strip() for f in fields.split(",") if f.strip() in FIELDS] if fields else list(FIELDS)
    select = ", ".join(f"{FIELDS[f]} AS {f}" for f in wanted)
    where, params, order = _parse_query(sysparm_query)
    sql = f"""SELECT {select} FROM tickets t LEFT JOIN clients c ON c.id=t.client_id
              LEFT JOIN analysts a ON a.id=t.assigned_to LEFT JOIN tickets p ON p.id=t.parent_id
              WHERE {TABLES[table]} {''.join(' AND ' + w for w in where)}
              ORDER BY {order} LIMIT ? OFFSET ?"""
    rows = db.query(sql, [*params, limit, int(offset)])
    for r in rows:
        for k in ("opened_at", "resolved_at", "closed_at"):
            if k in r:
                r[k] = db.to_local(r[k])
    return {"result": rows}


def table_get_one(table: str, number: str) -> dict | None:
    res = table_get(table, f"number={number.upper()}", limit=1)["result"]
    return {"result": res[0]} if res else None
