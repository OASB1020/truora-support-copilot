"""KPIs del líder de soporte, calculados con pandas sobre la tabla de tickets.

Definiciones (para que no haya cajas negras):
- FCR (First Contact Resolution): % de tickets resueltos en el primer contacto.
- Tasa de reapertura: % de tickets resueltos que se reabrieron al menos una vez.
- MTTR: tiempo medio (horas) entre apertura y resolución de incidentes.
- Cumplimiento de SLA: % de tickets resueltos dentro de su tiempo objetivo.
- Backlog: tickets abiertos ahora.
- Resueltos por el agente IA: % resuelto por el agente sin intervención humana.
"""
from datetime import timedelta

import pandas as pd

from . import db

OPEN = ["nuevo", "asignado", "en_progreso", "reabierto"]


def _df(days: int | None = 30, client: str | None = None) -> pd.DataFrame:
    sql = """SELECT t.*, c.name AS client, c.tier, a.name AS analyst, a.level
             FROM tickets t LEFT JOIN clients c ON c.id=t.client_id LEFT JOIN analysts a ON a.id=t.assigned_to
             WHERE t.type != 'problema'"""
    params: list = []
    if days:
        sql += " AND t.opened_at >= ?"
        params.append(db.fmt(db.utcnow() - timedelta(days=days)))
    if client:
        sql += " AND c.name LIKE ?"
        params.append(f"%{client}%")
    df = pd.DataFrame(db.query(sql, params))
    if df.empty:
        return df
    for col in ("opened_at", "resolved_at", "closed_at"):
        df[col] = pd.to_datetime(df[col])
    df["resolution_h"] = (df["resolved_at"] - df["opened_at"]).dt.total_seconds() / 3600
    return df


def _pct(x: float) -> float:
    return round(float(x) * 100, 1) if pd.notna(x) else 0.0


def kpis(days: int = 30, client: str | None = None) -> dict:
    df = _df(days, client)
    if df.empty:
        return {"periodo_dias": days, "total": 0}
    resolved = df[df["resolved_at"].notna()]
    inc = resolved[resolved["type"] == "incidente"]
    return {
        "periodo_dias": days,
        "cliente": client or "todos",
        "total": int(len(df)),
        "incidentes": int((df["type"] == "incidente").sum()),
        "requerimientos": int((df["type"] == "requerimiento").sum()),
        "fcr_pct": _pct(resolved["fcr"].mean()),
        "reapertura_pct": _pct((resolved["reopen_count"] > 0).mean()),
        "mttr_incidentes_h": round(float(inc["resolution_h"].mean()), 1) if len(inc) else None,
        "tiempo_medio_requerimientos_h": round(float(resolved[resolved["type"] == "requerimiento"]["resolution_h"].mean()), 1),
        "cumplimiento_sla_pct": _pct(1 - resolved["sla_breached"].mean()),
        "csat_promedio": round(float(df["csat"].dropna().mean()), 2) if df["csat"].notna().any() else None,
        "backlog_abierto": int(db.query(f"SELECT COUNT(*) n FROM tickets WHERE state IN {tuple(OPEN)}")[0]["n"]),
        "resueltos_por_agente_ia_pct": _pct(df["resolved_by_agent"].mean()),
    }


def top_categories(days: int = 30, n: int = 10, ttype: str | None = None) -> list[dict]:
    df = _df(days)
    if ttype:
        df = df[df["type"] == ttype]
    g = df.groupby(["type", "service", "category"]).agg(
        tickets=("id", "count"), reapertura=("reopen_count", lambda s: (s > 0).mean()),
        fcr=("fcr", "mean")).reset_index().sort_values("tickets", ascending=False).head(n)
    g["reapertura_pct"] = (g.pop("reapertura") * 100).round(1)
    g["fcr_pct"] = (g.pop("fcr") * 100).round(1)
    return g.to_dict("records")


def by_service(days: int = 30) -> list[dict]:
    df = _df(days)
    g = df.groupby("service").agg(tickets=("id", "count"), sla_incumplido=("sla_breached", "sum")).reset_index()
    return g.sort_values("tickets", ascending=False).to_dict("records")


def by_client(days: int = 30) -> list[dict]:
    df = _df(days)
    res = df[df["resolved_at"].notna()]
    g = df.groupby(["client", "tier"]).agg(tickets=("id", "count")).reset_index()
    sla = res.groupby("client")["sla_breached"].mean().rename("sla_incumplido_pct").mul(100).round(1)
    return g.merge(sla, on="client", how="left").sort_values("tickets", ascending=False).to_dict("records")


def weekly_trend(weeks: int = 12) -> list[dict]:
    df = _df(weeks * 7)
    df["semana"] = df["opened_at"].dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
    res = df[df["resolved_at"].notna()]
    g = df.groupby("semana").agg(tickets=("id", "count")).reset_index()
    f = res.groupby("semana").agg(fcr=("fcr", "mean"), reap=("reopen_count", lambda s: (s > 0).mean())).reset_index()
    g = g.merge(f, on="semana", how="left").fillna(0)
    g["fcr_pct"] = (g.pop("fcr") * 100).round(1)
    g["reapertura_pct"] = (g.pop("reap") * 100).round(1)
    return g.to_dict("records")


def analyst_scorecard(days: int = 30) -> list[dict]:
    df = _df(days)
    df = df[df["analyst"].notna()]
    res = df[df["resolved_at"].notna()]
    g = res.groupby(["analyst", "level"]).agg(
        resueltos=("id", "count"), fcr=("fcr", "mean"),
        reapertura=("reopen_count", lambda s: (s > 0).mean()),
        mttr_h=("resolution_h", "mean"), csat=("csat", "mean"), sla_incumplido=("sla_breached", "mean")).reset_index()
    open_ = df[df["state"].isin(OPEN)].groupby("analyst").size().rename("abiertos")
    g = g.merge(open_, on="analyst", how="left").fillna({"abiertos": 0})
    for col in ("fcr", "reapertura", "sla_incumplido"):
        g[f"{col}_pct"] = (g.pop(col) * 100).round(1)
    g["mttr_h"] = g["mttr_h"].round(1)
    g["csat"] = g["csat"].round(2)
    g["abiertos"] = g["abiertos"].astype(int)
    return g.sort_values("reapertura_pct", ascending=False).to_dict("records")


def coaching_insights(days: int = 60) -> list[dict]:
    """Por analista: categoría donde más reabre, comparado con el promedio del equipo."""
    df = _df(days)
    res = df[df["resolved_at"].notna() & df["analyst"].notna()]
    team = (res["reopen_count"] > 0).mean()
    out = []
    for name, g in res.groupby("analyst"):
        rate = (g["reopen_count"] > 0).mean()
        if rate > team * 1.4 and len(g) >= 20:
            cats = g[g["type"] == "incidente"].groupby("category").filter(lambda x: len(x) >= 5)
            worst = cats.groupby("category")["reopen_count"].apply(lambda s: (s > 0).mean())
            out.append({"analista": name, "reapertura_pct": _pct(rate), "promedio_equipo_pct": _pct(team),
                        "categoria_a_reforzar": worst.idxmax(), "reapertura_en_esa_categoria_pct": _pct(worst.max())})
    return out
