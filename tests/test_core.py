"""Pruebas de la lógica determinística (no necesitan OpenAI ni internet).

Ejecutar:  python -m pytest -q   (o)   python tests/test_core.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from app import actions, analyst_tools, assignment, catalog, db, metrics, monitor, rag, seed  # noqa: E402
from app.itsm import LocalITSM  # noqa: E402


def setup_module(_=None):
    seed.seed(force=True)


def test_seed_volume():
    n = db.query("SELECT COUNT(*) n FROM tickets")[0]["n"]
    assert n > 1000


def test_priority_matrix():
    assert catalog.priority_for("alto", "alto") == "P1"
    assert catalog.priority_for("bajo", "bajo") == "P4"
    assert catalog.sla_for("premium", "P1") == 2


def test_kpis_reasonable():
    k = metrics.kpis(30)
    assert 0 < k["fcr_pct"] < 100 and 0 < k["reapertura_pct"] < 50 and k["backlog_abierto"] > 0
    print("KPIs 30d:", k)


def test_assignment_skill_and_level():
    a, why = assignment.choose_analyst("Firma electrónica", "P1", "incidente")
    assert "Firma electrónica" in a["skills"] and a["level"] in ("N2", "N3")
    print("Asignación:", a["name"], "|", why)


def test_rag_finds_runbooks():
    r = rag.index().search("la api me responde 401 unauthorized")
    assert r[0]["id"] == "RB-001"
    r = rag.index().search("no nos llegan los eventos al webhook")
    assert r[0]["id"] == "RB-006"
    r = rag.index().search("los usuarios no pasan la prueba de vida selfie")
    assert r[0]["id"] == "RB-003"


def test_create_ticket_and_mass_incident():
    itsm = LocalITSM()
    clients = db.query("SELECT * FROM clients")
    alert = None
    for i in range(4):
        res = itsm.create_ticket(client=clients[i], ttype="incidente", service="Firma electrónica",
                                 category="Firma no se completa", short_description="Firma no se completa",
                                 description="prueba", impact="alto", urgency="alto", channel="test")
        alert = res["mass_incident_alert"] or alert
    assert res["priority"] == "P1" and res["assigned_to"]
    assert alert and alert["action_id"]
    out = actions.decide(alert["action_id"], approve=True)
    assert out["ok"] and "Incidente mayor" in out["result"]
    print("Acción aprobada:", out)


def test_first_contact_resolution_and_unclassified():
    itsm = LocalITSM()
    client = db.query("SELECT * FROM clients WHERE name='Banco Andino'")[0]
    res = itsm.create_ticket(client=client, ttype="incidente", service="API e integraciones",
                             category="Error 401 token inválido", short_description="401", description="token vencido",
                             impact="bajo", urgency="medio", channel="test", resolved_in_first_contact=True)
    assert res["state"] == "resuelto" and res["assigned_to"] is None
    assert metrics.kpis(1)["resueltos_por_agente_ia_pct"] > 0
    res = itsm.create_ticket(client=client, ttype="incidente", service="Portal de facturación",
                             category="Otro", short_description="x", description="x",
                             impact="medio", urgency="medio", channel="test")
    assert "N3" in res["assignment_reason"], res
    print("FCR y no clasificado:", res["assigned_to"], "|", res["assignment_reason"])


def test_rag_unknown_returns_nothing():
    assert rag.index().search("el portal de facturación no deja descargar la factura") == []
    assert rag.index().search("la api nos rechaza todo y dice no autorizado")[0]["id"] == "RB-001"


def test_scan_finds_recurrent_problem():
    res = monitor.run_scan()
    titles = [a["title"] for a in actions.list_actions()]
    assert any("Banco del Caribe" in t and "Webhook" in t for t in titles), titles
    print("Escaneo:", res, titles[:5])


def test_scorecard_and_coaching():
    sc = metrics.analyst_scorecard(60)
    assert sc and "Camilo Pérez" in [r["analyst"] for r in sc[:3]]  # top 3 (empates según la hora)
    ins = metrics.coaching_insights(60)
    print("Coaching:", ins)


def test_analyst_tools():
    import json
    assert json.loads(analyst_tools.kpis(30))["total"] > 0
    assert json.loads(analyst_tools.top_solicitudes(30, "requerimiento", 3))[0]["type"] == "requerimiento"
    assert "Banco del Caribe" in analyst_tools.problemas_recurrentes()
    ok = analyst_tools.consulta_sql("SELECT service, COUNT(*) n FROM tickets GROUP BY service")
    assert json.loads(ok)["filas"] > 0
    for bad in ("DELETE FROM tickets", "SELECT 1; DROP TABLE tickets", "UPDATE tickets SET state='x'"):
        assert analyst_tools.consulta_sql(bad).startswith("Rechazado")
    num = json.loads(analyst_tools.tickets_en_riesgo_sla())["tickets"][0]["number"]
    assert "PENDIENTE" in analyst_tools.proponer_accion("reasignar", "t", ticket=num, analista="Valentina")
    assert "No encontré" in analyst_tools.proponer_accion("reasignar", "t", ticket=num, analista="Nadie")
    print("Coaching:", metrics.coaching_insights(60))


def test_table_api_and_dashboard():
    import json
    from app import dashboard, itsm_table
    r = itsm_table.table_get("incident", "priority=P1^state!=cerrado", 5, fields="number,priority,state")
    assert all(x["priority"] == "P1" for x in r["result"])
    assert itsm_table.table_get("sys_user", limit=3)["result"]
    json.dumps(dashboard.dashboard(30), default=str)
    assert dashboard.simulate_mass_incident()["alert"]


def test_telegram_modes_and_proactive_alerts():
    from app import charts, notifier, telegram_bot as T
    from app import config
    sent = []
    send = lambda c, t, b=None: sent.append(t)
    fake = lambda c, t, ch: {"reply": f"{ch}:{t}", "charts": []}
    u = lambda text, cid=42: {"message": {"chat": {"id": cid}, "from": {"first_name": "Oscar"}, "text": text}}
    assert T.handle_update(u("hola"), fake, send) == "telegram:hola"                       # modo cliente
    assert "solo para líderes" in T.handle_update(u("/aprobar 1"), fake, send)
    assert "incorrecta" in T.handle_update(u("/lider 0000"), fake, send)
    sent.clear()
    assert "modo líder" in T.handle_update(u(f"/lider {config.LEADER_ACCESS_CODE}"), fake, send).lower()
    assert any("pendiente" in m for m in sent)                                              # resumen al entrar
    assert T.handle_update(u("¿cómo vamos?"), fake, send) == "lider_tg:¿cómo vamos?"      # va al Analista
    import sys, types
    if "app.agents.orchestrator" not in sys.modules:  # sin LangGraph instalado: orquestador simulado
        try:
            import app.agents.orchestrator  # noqa: F401
        except ImportError:
            sys.modules["app.agents.orchestrator"] = types.SimpleNamespace(reset=lambda c: None)
            import app.agents as _ag
            _ag.orchestrator = sys.modules["app.agents.orchestrator"]
    T.handle_update(u("/reset"), fake, send)
    assert T.handle_update(u("hola"), fake, send) == "telegram:hola"                       # /reset vuelve a cliente
    T.handle_update(u(f"/lider {config.LEADER_ACCESS_CODE}"), fake, send)
    notifier.OUTBOX.clear()
    T.handle_update(u("/simular"), fake, send)
    alert = [m for m in notifier.OUTBOX if m["chat_id"] == "42" and m.get("buttons")]
    assert alert and "INCIDENTE MAYOR" in alert[0]["text"]                                   # el bot escribe solo
    aid = alert[0]["buttons"][0][0][1].split(":")[1]
    res = T.handle_update({"callback_query": {"id": "x", "data": f"act:{aid}:approve",
                                              "message": {"chat": {"id": 42}}}}, send_fn=send)
    assert "Incidente mayor" in res
    for _ in range(6):
        r = T.handle_update(u("/lider mala", cid=77), fake, send)
    assert "Demasiados intentos" in r
    assert len(charts.to_png(charts.build("nps_por_cliente"))) > 5000


def test_insights():
    from app import charts, dashboard, insights
    seed.seed(force=True)
    plans = insights.improvement_plans()
    assert any(p["a_mejorar"] for p in plans)
    laura = [p for p in plans if p["a_mejorar"] and p["a_mejorar"]["categoria"] == "Timeout en validación"]
    assert all("No hay runbook" in p["a_mejorar"]["runbook"] for p in laura)   # brecha real detectada
    health = insights.customer_health()
    assert health[0]["cliente"] == "Banco del Caribe", [(h["cliente"], h["salud"]) for h in health]
    assert insights.team_wellbeing()[0]["analista"] == "Paula Herrera"
    assert not any(r["alerta"] for r in insights.incident_radar())             # sin falsas alarmas
    dashboard.simulate_mass_incident()
    assert insights.incident_radar()[0]["alerta"]                               # detecta la ráfaga
    assert insights.ai_impact()["resueltos_por_ia"] > 0
    for m in charts.METRICS:
        charts.build(m)
    print("Salud:", [(h["cliente"], h["salud"], h["nps"]) for h in health])


def test_live_updates_from_chat():
    """Lo que hacen los agentes desde Telegram cambia la consola sin pasos manuales."""
    from app import dashboard
    before = dashboard.dashboard()
    itsm = LocalITSM()
    client = db.query("SELECT * FROM clients WHERE name='FinPlus'")[0]
    r = itsm.create_ticket(client=client, ttype="incidente", service="API e integraciones",
                           category="Error 429 límite de peticiones", short_description="429", description="x",
                           impact="bajo", urgency="medio", channel="telegram", resolved_in_first_contact=True, actor="rag")
    assert "Se alertó" in itsm.rate_ticket(r["number"], 1, "lento", client["id"], actor="rag")
    assert "No encontré" in itsm.rate_ticket(r["number"], 5, "", client["id"] + 1, actor="rag")  # otro cliente no puede
    after = dashboard.dashboard()
    assert after["ai"]["resueltos_por_ia"] == before["ai"]["resueltos_por_ia"] + 1
    assert after["live"][0]["number"] == r["number"] and after["live"][0]["event"] == "calificacion"
    assert any(a["kind"] == "seguimiento_cliente" for a in after["pending"])


if __name__ == "__main__":
    setup_module()
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("OK", name)
