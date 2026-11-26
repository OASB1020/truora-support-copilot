"""Asignación inteligente y explicable (no es una caja negra).

Regla: skill del servicio → nivel según prioridad → turno actual → menor carga ponderada.
Devuelve siempre el porqué de la decisión para la auditoría.
"""
from datetime import timedelta

from . import config, db

LOAD_WEIGHT = {"P1": 4, "P2": 3, "P3": 2, "P4": 1}
OPEN_STATES = ("nuevo", "asignado", "en_progreso", "reabierto")


def current_shift(now=None) -> str:
    local = (now or db.utcnow()) + timedelta(hours=config.TZ_OFFSET_HOURS)
    h = local.hour
    return "manana" if 6 <= h < 14 else ("tarde" if 14 <= h < 22 else "noche")


def team_load() -> list[dict]:
    rows = db.query(
        f"""SELECT a.id, a.name, a.level, a.skills, a.shift,
               COUNT(t.id) AS open_tickets,
               COALESCE(SUM(CASE t.priority WHEN 'P1' THEN 4 WHEN 'P2' THEN 3 WHEN 'P3' THEN 2 WHEN 'P4' THEN 1 END),0) AS weighted_load
            FROM analysts a
            LEFT JOIN tickets t ON t.assigned_to = a.id AND t.state IN {OPEN_STATES}
            WHERE a.active = 1 GROUP BY a.id ORDER BY weighted_load DESC""")
    return rows


def choose_analyst(service: str, priority: str, ttype: str) -> tuple[dict | None, str]:
    team = team_load()
    skilled = [a for a in team if service in a["skills"].split("|")]
    if not skilled:  # caso no clasificado: lo revisa el nivel más experto con menor carga
        n3 = [a for a in team if a["level"] == "N3"] or team
        best = min(n3, key=lambda a: a["weighted_load"])
        return best, f"Servicio '{service}' fuera del catálogo → N3 de menor carga para clasificación manual"
    reasons = [f"{len(skilled)} analistas con skill '{service}'"]
    pool = skilled
    if ttype == "incidente" and priority in ("P1", "P2"):
        senior = [a for a in pool if a["level"] in ("N2", "N3")]
        if senior:
            pool = senior
            reasons.append(f"prioridad {priority} → solo N2/N3")
    else:
        junior = [a for a in pool if a["level"] in ("N1", "N2")]
        if junior:
            pool = junior
            reasons.append("caso de menor complejidad → N1/N2")
    shift = current_shift()
    on_shift = [a for a in pool if a["shift"] == shift]
    if on_shift:
        pool = on_shift
        reasons.append(f"en turno ({shift})")
    else:
        reasons.append(f"nadie del grupo en turno {shift}; se toma el de menor carga")
    try:  # protege a quien tiene riesgo alto de desgaste, si hay alternativa
        from .insights import team_wellbeing
        burned = {w["analista"] for w in team_wellbeing() if w["riesgo"] == "alto"}
    except Exception:
        burned = set()
    rested = [a for a in pool if a["name"] not in burned]
    if burned & {a["name"] for a in pool} and rested:
        pool = rested
        reasons.append(f"se protege por desgaste a: {', '.join(sorted(burned & {a['name'] for a in skilled}))}")
    best = min(pool, key=lambda a: (a["weighted_load"], a["open_tickets"]))
    reasons.append(f"menor carga ponderada ({best['weighted_load']} pts, {best['open_tickets']} abiertos)")
    return best, " · ".join(reasons)
