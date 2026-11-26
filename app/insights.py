"""Insights que una herramienta ITSM no calcula (rediseño de la consola del líder).

Cada función devuelve datos + el "porqué" en texto, para que el líder pueda justificar decisiones.
Fórmulas documentadas en cada función.
"""
from datetime import timedelta

import pandas as pd

from . import catalog, config, db, rag

OPEN = ("nuevo", "asignado", "en_progreso", "reabierto")


def _tickets(days: int) -> pd.DataFrame:
    df = pd.DataFrame(db.query(
        """SELECT t.*, c.name AS client, c.tier, a.name AS analyst, a.level, a.shift FROM tickets t
           LEFT JOIN clients c ON c.id=t.client_id LEFT JOIN analysts a ON a.id=t.assigned_to
           WHERE t.type!='problema' AND t.opened_at>=?""", (db.fmt(db.utcnow() - timedelta(days=days)),)))
    if df.empty:
        return df
    for col in ("opened_at", "resolved_at"):
        df[col] = pd.to_datetime(df[col])
    df["res_h"] = (df["resolved_at"] - df["opened_at"]).dt.total_seconds() / 3600
    df["reopened"] = (df["reopen_count"] > 0).astype(int)
    return df


def _runbook_for(category: str) -> dict | None:
    """Mapa explícito categoría → runbook (catalog.CATEGORY_RUNBOOK); si la categoría no está en el mapa,
    se intenta con el buscador RAG con un umbral alto."""
    if category in catalog.CATEGORY_RUNBOOK:
        rb_id = catalog.CATEGORY_RUNBOOK[category]
        return {"id": rb_id, "title": rag.index().docs[rb_id]["title"]} if rb_id else None
    hits = rag.index().search(category, k=1)
    return hits[0] if hits and hits[0]["score"] >= 0.2 else None


# ------------------------------------------------------------------ 1. plan de mejora por analista
def improvement_plans(days: int = 60, only: str | None = None) -> list[dict]:
    """Por analista, compara cada categoría de incidente contra el promedio del equipo en esa misma categoría.

    - A mejorar: la categoría (con ≥5 tickets suyos) con mayor brecha de reapertura (en puntos porcentuales);
      si no hay brecha de reapertura >5 pp, la de mayor brecha de tiempo de resolución (≥30% más lento).
    - Fortaleza: la categoría donde más supera al equipo en FCR.
    - Mentor sugerido: el compañero con ≥5 tickets en esa categoría y menor reapertura (luego mayor FCR).
    - Runbook a repasar: el runbook que el buscador RAG asocia a esa categoría.
    """
    df = _tickets(days)
    res = df[df["resolved_at"].notna() & df["analyst"].notna() & (df["type"] == "incidente")]
    team = res.groupby("category").agg(t_reop=("reopened", "mean"), t_fcr=("fcr", "mean"), t_mttr=("res_h", "mean"))
    per = res.groupby(["analyst", "category"]).agg(n=("id", "count"), reop=("reopened", "mean"),
                                                   fcr=("fcr", "mean"), mttr=("res_h", "mean")).reset_index()
    per = per.merge(team, on="category")
    per["gap_reop"] = (per["reop"] - per["t_reop"]) * 100
    per["gap_mttr"] = per["mttr"] / per["t_mttr"] - 1
    per["gap_fcr"] = (per["fcr"] - per["t_fcr"]) * 100
    plans = []
    for name, g in per[per["n"] >= 5].groupby("analyst"):
        if only and only.lower() not in name.lower():
            continue
        overall = res[res["analyst"] == name]
        plan = {"analista": name, "nivel": overall["level"].iloc[0], "resueltos": int(len(overall)),
                "fcr_pct": round(overall["fcr"].mean() * 100, 1),
                "reapertura_pct": round(overall["reopened"].mean() * 100, 1),
                "equipo_reapertura_pct": round(res["reopened"].mean() * 100, 1),
                "a_mejorar": None, "fortaleza": None}
        worst = g.sort_values("gap_reop", ascending=False).iloc[0]
        reason = None
        if worst["gap_reop"] > 5:
            reason = f"reabre {worst['reop']*100:.0f}% vs {worst['t_reop']*100:.0f}% del equipo"
        else:
            worst = g.sort_values("gap_mttr", ascending=False).iloc[0]
            if worst["gap_mttr"] >= 0.3:
                reason = f"tarda {worst['mttr']:.1f} h vs {worst['t_mttr']:.1f} h del equipo"
        if reason:
            cat = worst["category"]
            peers = per[(per["category"] == cat) & (per["analyst"] != name) & (per["n"] >= 5)]
            mentor = peers.sort_values(["reop", "fcr"], ascending=[True, False]).iloc[0] if len(peers) else None
            rb = _runbook_for(cat)
            plan["a_mejorar"] = {"categoria": cat, "porque": reason, "tickets": int(worst["n"]),
                                 "mentor": None if mentor is None else
                                 f"{mentor['analyst']} (reabre {mentor['reop']*100:.0f}%, FCR {mentor['fcr']*100:.0f}%)",
                                 "runbook": rb["title"] if rb else "No hay runbook: proponer su creación"}
        best = g.sort_values("gap_fcr", ascending=False).iloc[0]
        if best["gap_fcr"] > 5:
            plan["fortaleza"] = f"{best['category']}: FCR {best['fcr']*100:.0f}% vs {best['t_fcr']*100:.0f}% del equipo"
        plans.append(plan)
    return sorted(plans, key=lambda p: (p["a_mejorar"] is None, -p["reapertura_pct"]))


# ------------------------------------------------------------------ 2. salud del cliente
def nps_by_client(days: int = 90) -> dict[int, dict]:
    rows = db.query("SELECT client_id, score, comment, ts FROM nps_responses WHERE ts>=? ORDER BY ts DESC",
                    (db.fmt(db.utcnow() - timedelta(days=days)),))
    out: dict[int, dict] = {}
    for r in rows:
        d = out.setdefault(r["client_id"], {"n": 0, "prom": 0, "det": 0, "comentarios_detractores": []})
        d["n"] += 1
        d["prom"] += r["score"] >= 9
        d["det"] += r["score"] <= 6
        if r["score"] <= 6 and r["comment"] and len(d["comentarios_detractores"]) < 3:
            d["comentarios_detractores"].append(r["comment"])
    for d in out.values():
        d["nps"] = round((d["prom"] - d["det"]) / d["n"] * 100) if d["n"] else None
    return out


def customer_health(days: int = 30) -> list[dict]:
    """Puntaje de salud 0–100 por cliente (mayor = más sano).

    Componentes normalizados a 0–100 y ponderados:
      NPS 30% → (NPS + 100) / 2       · SLA 25% → % resueltos dentro del SLA
      Reapertura 20% → 100 − 5 × %reapertura    · P1 15% → 100 − 15 × nº de P1 en el periodo
      CSAT 10% → (CSAT − 1) / 4 × 100
    Riesgo: < 65 alto · 65–79 medio · ≥ 80 bajo (escala semáforo usual en customer success).
    """
    df = _tickets(days)
    nps = nps_by_client()
    out = []
    for cid, g in df.groupby("client_id"):
        res = g[g["resolved_at"].notna()]
        n = nps.get(cid, {})
        comp = {
            "NPS": ((n.get("nps") or 0) + 100) / 2,
            "SLA": (1 - res["sla_breached"].mean()) * 100 if len(res) else 100,
            "Reapertura": max(0, 100 - 5 * res["reopened"].mean() * 100) if len(res) else 100,
            "P1": max(0, 100 - 15 * int((g["priority"] == "P1").sum())),
            "CSAT": ((g["csat"].dropna().mean() or 3) - 1) / 4 * 100 if g["csat"].notna().any() else 50,
        }
        weights = {"NPS": .30, "SLA": .25, "Reapertura": .20, "P1": .15, "CSAT": .10}
        score = round(sum(comp[k] * w for k, w in weights.items()))
        labels = {"NPS": f"NPS {n.get('nps')}", "SLA": f"SLA {comp['SLA']:.0f}%",
                  "Reapertura": f"reapertura {res['reopened'].mean()*100:.0f}%" if len(res) else "",
                  "P1": f"{int((g['priority']=='P1').sum())} P1", "CSAT": f"CSAT {g['csat'].dropna().mean():.1f}"}
        weakest = sorted(comp, key=lambda k: comp[k])[:2]
        recent = g[g["opened_at"] >= db.utcnow() - timedelta(days=days // 2)]
        older = len(g) - len(recent)
        out.append({"cliente": g["client"].iloc[0], "nivel": g["tier"].iloc[0], "salud": score,
                    "riesgo": "alto" if score < 65 else ("medio" if score < 80 else "bajo"),
                    "nps": n.get("nps"), "encuestas": n.get("n", 0), "sla_pct": round(comp["SLA"], 1),
                    "p1": int((g["priority"] == "P1").sum()), "tickets": int(len(g)),
                    "tendencia_volumen_pct": round((len(recent) / older - 1) * 100) if older else None,
                    "porque": " · ".join(labels[k] for k in weakest),
                    "voz_del_cliente": (n.get("comentarios_detractores") or [None])[0]})
    return sorted(out, key=lambda r: r["salud"])


# ------------------------------------------------------------------ 3. bienestar del equipo
def team_wellbeing(days: int = 14) -> list[dict]:
    """Riesgo de desgaste por analista (señales, 1 punto cada una):
      - carga abierta ponderada ≥ 1,5 × el promedio del equipo
      - P1/P2 atendidos en el periodo ≥ 1,5 × el promedio
      - volumen asignado en el periodo ≥ 1,3 × el promedio
      - CSAT del periodo ≥ 0,4 puntos por debajo de su CSAT de los 60 días anteriores
    Riesgo: 3+ señales alto · 1–2 medio · 0 bajo.
    """
    recent = _tickets(days)
    recent = recent[recent["analyst"].notna()]
    hist = _tickets(days + 60)
    hist = hist[hist["analyst"].notna() & (hist["opened_at"] < db.utcnow() - timedelta(days=days))]
    load = pd.DataFrame(db.query(f"""SELECT a.name AS analyst, COALESCE(SUM(CASE t.priority WHEN 'P1' THEN 4
        WHEN 'P2' THEN 3 WHEN 'P3' THEN 2 ELSE 1 END),0) AS carga FROM analysts a LEFT JOIN tickets t
        ON t.assigned_to=a.id AND t.state IN {OPEN} GROUP BY a.id"""))
    vol = recent.groupby("analyst").size()
    hot = recent[recent["priority"].isin(["P1", "P2"])].groupby("analyst").size()
    csat_now = recent.groupby("analyst")["csat"].mean()
    csat_before = hist.groupby("analyst")["csat"].mean()
    out = []
    for _, row in load.iterrows():
        a = row["analyst"]
        signals = []
        if row["carga"] >= 1.5 * load["carga"].mean():
            signals.append(f"carga {row['carga']} pts vs {load['carga'].mean():.0f} del equipo")
        if hot.get(a, 0) >= 1.5 * hot.mean():
            signals.append(f"{hot.get(a, 0)} P1/P2 en {days} días vs {hot.mean():.0f} promedio")
        if vol.get(a, 0) >= 1.3 * vol.mean():
            signals.append(f"{vol.get(a, 0)} tickets en {days} días vs {vol.mean():.0f} promedio")
        if pd.notna(csat_now.get(a)) and pd.notna(csat_before.get(a)) and csat_before[a] - csat_now[a] >= 0.4:
            signals.append(f"CSAT bajó de {csat_before[a]:.1f} a {csat_now[a]:.1f}")
        out.append({"analista": a, "riesgo": "alto" if len(signals) >= 3 else ("medio" if signals else "bajo"),
                    "senales": signals, "carga": int(row["carga"]), "p1p2_periodo": int(hot.get(a, 0)),
                    "tickets_periodo": int(vol.get(a, 0))})
    order = {"alto": 0, "medio": 1, "bajo": 2}
    return sorted(out, key=lambda r: (order[r["riesgo"]], -r["carga"]))


# ------------------------------------------------------------------ 4. brechas de conocimiento (KCS)
def knowledge_gaps(days: int = 60, min_tickets: int = 10) -> list[dict]:
    """Categorías de incidente con FCR ≥10 pp por debajo del promedio o reapertura ≥1,5 × el promedio.
    Si el buscador RAG no encuentra runbook → "Crear runbook"; si lo encuentra → "Mejorar <runbook>"."""
    df = _tickets(days)
    res = df[df["resolved_at"].notna() & (df["type"] == "incidente")]
    avg_fcr, avg_reop = res["fcr"].mean(), res["reopened"].mean()
    g = res.groupby(["service", "category"]).agg(n=("id", "count"), fcr=("fcr", "mean"),
                                                  reop=("reopened", "mean")).reset_index()
    out = []
    for _, r in g[g["n"] >= min_tickets].iterrows():
        issues = []
        if r["fcr"] <= avg_fcr - 0.10:
            issues.append(f"FCR {r['fcr']*100:.0f}% vs {avg_fcr*100:.0f}%")
        if r["reop"] >= 1.5 * avg_reop:
            issues.append(f"reapertura {r['reop']*100:.0f}% vs {avg_reop*100:.0f}%")
        if issues:
            rb = _runbook_for(r["category"])
            out.append({"servicio": r["service"], "categoria": r["category"], "tickets": int(r["n"]),
                        "problema": " · ".join(issues),
                        "accion": f"Mejorar {rb['title'].split(' · ')[0]}" if rb else "Crear runbook",
                        "runbook": rb["title"] if rb else None})
    return sorted(out, key=lambda x: -x["tickets"])


# ------------------------------------------------------------------ 5. impacto del agente IA
def ai_impact(days: int = 14) -> dict:
    """Deflexión = resueltos por la IA ÷ contactos del periodo.
    Horas ahorradas = resueltos por la IA × AHT_N1_MIN (tiempo medio de atención de un N1, parámetro)."""
    df = _tickets(days)
    ai = df[df["resolved_by_agent"] == 1]
    human = df[(df["resolved_by_agent"] == 0) & df["resolved_at"].notna()]
    return {"periodo_dias": days, "contactos": int(len(df)), "resueltos_por_ia": int(len(ai)),
            "deflexion_pct": round(len(ai) / len(df) * 100, 1) if len(df) else 0,
            "horas_ahorradas": round(len(ai) * config.AHT_N1_MIN / 60, 1), "aht_n1_min": config.AHT_N1_MIN,
            "tiempo_resolucion_ia_min": int(round(float(ai["res_h"].mean()) * 60)) if len(ai) else None,
            "tiempo_resolucion_humano_h": round(float(human["res_h"].mean()), 1) if len(human) else None,
            "categorias_ia": ai["category"].value_counts().head(4).to_dict()}


# ------------------------------------------------------------------ 6. radar de incidentes
def incident_radar(window_h: int = 2) -> list[dict]:
    """Detecta ráfagas: incidentes de las últimas `window_h` horas por servicio vs lo esperado para esa ventana
    según la tasa normal de los 30 días previos (incidentes por hora × window_h).
    Alerta si hay ≥ 4 incidentes en la ventana y son ≥ 5 × lo esperado."""
    now = db.utcnow()
    w_start = db.fmt(now - timedelta(hours=window_h))
    rows = db.query("""SELECT service, SUM(opened_at>=?) AS ventana, SUM(opened_at>=?) AS ult24,
                              SUM(opened_at<?) AS previos
                       FROM tickets WHERE type='incidente' AND opened_at>=? GROUP BY service""",
                    (w_start, db.fmt(now - timedelta(hours=24)), w_start, db.fmt(now - timedelta(days=30))))
    out = []
    for r in rows:
        expected = (r["previos"] or 0) / (30 * 24) * window_h
        count = int(r["ventana"] or 0)
        ratio = count / expected if expected else 0
        out.append({"servicio": r["service"], f"ultimas_{window_h}h": count, "esperado": round(expected, 2),
                    "veces_lo_normal": round(ratio, 1), "ultimas_24h": int(r["ult24"] or 0),
                    "alerta": count >= 4 and ratio >= 5})
    return sorted(out, key=lambda r: (-r["alerta"], -r["veces_lo_normal"]))
