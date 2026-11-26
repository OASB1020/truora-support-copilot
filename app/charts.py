"""Gráficas del Agente Analista con datos validados.

Regla clave: el LLM NO escribe los números. Solo elige QUÉ graficar (una métrica del catálogo
o una consulta SQL de solo lectura); el servidor calcula los datos desde la base y adjunta la fuente.
Las gráficas quedan en un buffer por chat y la API las devuelve junto con la respuesta.
"""
import json
from datetime import timedelta

from . import db, insights, metrics, monitor
from .analyst_tools import consulta_sql

_buffer: dict[str, list[dict]] = {}

METRICS = {
    "sla_incumplido_por_cliente": "Porcentaje de tickets resueltos fuera de SLA, por cliente",
    "tickets_por_servicio": "Volumen de tickets por servicio",
    "tendencia_semanal": "Tickets, FCR % y reapertura % por semana",
    "top_incidentes": "Categorías de incidente más frecuentes",
    "top_requerimientos": "Requerimientos más pedidos",
    "reapertura_por_analista": "Porcentaje de reapertura por analista",
    "fcr_por_analista": "FCR % por analista",
    "carga_del_equipo": "Carga abierta ponderada por analista",
    "salud_clientes": "Puntaje de salud (0-100) por cliente",
    "nps_por_cliente": "NPS por cliente (últimos 90 días)",
    "riesgo_sla_abiertos": "Tickets abiertos por % de SLA consumido",
    "radar_incidentes": "Incidentes de las últimas 2 h vs lo normal, por servicio",
}


def _spec(kind, title, labels, datasets, source):
    return {"type": kind, "title": title, "labels": [str(x) for x in labels],
            "datasets": [{"label": l, "data": [None if v is None else round(float(v), 2) for v in d]}
                         for l, d in datasets], "source": source}


def build(metric: str, days: int = 30, client: str = "") -> dict:
    if metric == "sla_incumplido_por_cliente":
        rows = metrics.by_client(days)
        return _spec("bar", f"% SLA incumplido por cliente · {days} días", [r["client"] for r in rows],
                     [("% SLA incumplido", [r.get("sla_incumplido_pct") for r in rows])], f"metrics.by_client({days})")
    if metric == "tickets_por_servicio":
        rows = metrics.by_service(days)
        return _spec("bar", f"Tickets por servicio · {days} días", [r["service"] for r in rows],
                     [("Tickets", [r["tickets"] for r in rows]), ("SLA incumplido", [r["sla_incumplido"] for r in rows])],
                     f"metrics.by_service({days})")
    if metric == "tendencia_semanal":
        rows = metrics.weekly_trend(max(4, days // 7))
        return _spec("line", "Tendencia semanal", [r["semana"][5:] for r in rows],
                     [("Tickets", [r["tickets"] for r in rows]), ("FCR %", [r["fcr_pct"] for r in rows]),
                      ("Reapertura %", [r["reapertura_pct"] for r in rows])], "metrics.weekly_trend")
    if metric in ("top_incidentes", "top_requerimientos"):
        kind = "incidente" if metric == "top_incidentes" else "requerimiento"
        rows = metrics.top_categories(days, 8, kind)
        return _spec("bar", f"{METRICS[metric]} · {days} días", [r["category"] for r in rows],
                     [("Tickets", [r["tickets"] for r in rows])], f"metrics.top_categories({days}, tipo={kind})")
    if metric in ("reapertura_por_analista", "fcr_por_analista"):
        rows = metrics.analyst_scorecard(days)
        col = "reapertura_pct" if metric.startswith("reap") else "fcr_pct"
        rows = sorted(rows, key=lambda r: -r[col])
        return _spec("bar", f"{METRICS[metric]} · {days} días", [r["analyst"] for r in rows],
                     [(col.replace("_pct", " %"), [r[col] for r in rows])], f"metrics.analyst_scorecard({days})")
    if metric == "carga_del_equipo":
        from .assignment import team_load
        rows = team_load()
        return _spec("bar", "Carga abierta ponderada (P1=4 … P4=1)", [r["name"] for r in rows],
                     [("Puntos de carga", [r["weighted_load"] for r in rows])], "assignment.team_load()")
    if metric == "salud_clientes":
        rows = insights.customer_health(days)
        return _spec("bar", f"Salud del cliente (0-100) · {days} días", [r["cliente"] for r in rows],
                     [("Salud", [r["salud"] for r in rows])], f"insights.customer_health({days})")
    if metric == "nps_por_cliente":
        rows = sorted(insights.customer_health(days), key=lambda r: r["nps"] or 0)
        return _spec("bar", "NPS por cliente (90 días)", [r["cliente"] for r in rows],
                     [("NPS", [r["nps"] for r in rows])], "insights.nps_by_client(90)")
    if metric == "riesgo_sla_abiertos":
        rows = monitor.sla_at_risk(0)[:15]
        return _spec("bar", "Tickets abiertos: % de SLA consumido", [r["number"] for r in rows],
                     [("% SLA usado", [r["sla_used_pct"] for r in rows])], "monitor.sla_at_risk(0)")
    if metric == "radar_incidentes":
        rows = insights.incident_radar()
        return _spec("bar", "Radar: incidentes últimas 2 h (veces lo normal)", [r["servicio"] for r in rows],
                     [("Veces lo normal", [r["veces_lo_normal"] for r in rows])], "insights.incident_radar()")
    raise ValueError(f"Métrica desconocida. Opciones: {', '.join(METRICS)}")


def build_from_sql(sql: str, x: str, y: str, title: str, kind: str = "bar") -> dict:
    res = consulta_sql(sql)
    if not res.startswith("{"):
        raise ValueError(res)
    rows = json.loads(res)["resultado"]
    if not rows or x not in rows[0] or y not in rows[0]:
        raise ValueError(f"La consulta debe devolver las columnas '{x}' y '{y}'. Columnas: {list(rows[0]) if rows else []}")
    return _spec(kind if kind in ("bar", "line", "pie") else "bar", title, [r[x] for r in rows],
                 [(y, [r[y] for r in rows])], f"SQL: {sql}")


def push(chat_id: str, spec: dict) -> None:
    _buffer.setdefault(chat_id, []).append(spec)


def pop(chat_id: str) -> list[dict]:
    return _buffer.pop(chat_id, [])


def summary(spec: dict) -> str:
    """Resumen en texto para el LLM: así comenta exactamente los mismos números que ve el líder."""
    pairs = [f"{l}: " + ", ".join(f"{d['label']}={v}" for d in spec["datasets"] for v in [d["data"][i]])
             for i, l in enumerate(spec["labels"][:15])]
    return f"Gráfica '{spec['title']}' mostrada al líder (fuente: {spec['source']}). Datos: " + " | ".join(pairs)


def to_png(spec: dict) -> bytes:
    """Dibuja la gráfica como imagen PNG (para enviarla por Telegram)."""
    import io

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    colors = ["#4f46e5", "#c4320a", "#12825b", "#b54708", "#7a5af8"]
    labels = spec["labels"]
    fig, ax = plt.subplots(figsize=(8, max(3.2, 0.42 * len(labels) + 1.2)) if spec["type"] == "bar" else (8, 4), dpi=130)
    if spec["type"] == "line":
        for i, d in enumerate(spec["datasets"]):
            ax.plot(labels, [v or 0 for v in d["data"]], marker="o", color=colors[i % 5], label=d["label"])
        ax.legend(frameon=False)
    elif spec["type"] == "pie":
        ax.pie([v or 0 for v in spec["datasets"][0]["data"]], labels=labels, colors=colors * 3, autopct="%1.0f%%")
    else:
        n = len(spec["datasets"])
        h = 0.8 / n
        for i, d in enumerate(spec["datasets"]):
            ys = [j + i * h for j in range(len(labels))]
            bars = ax.barh(ys, [v or 0 for v in d["data"]], height=h, color=colors[i % 5], label=d["label"])
            ax.bar_label(bars, fmt="%g", padding=3, fontsize=8)
        ax.set_yticks([j + h * (n - 1) / 2 for j in range(len(labels))], labels)
        ax.invert_yaxis()
        if n > 1:
            ax.legend(frameon=False)
    ax.set_title(spec["title"], fontsize=11, loc="left")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    fig.text(0.01, 0.01, f"Fuente: {spec['source']}"[:140], fontsize=7, color="#667085")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()
