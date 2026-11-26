"""Genera docs/ANEXO_PRUEBAS.md desde el código y la base de datos (siempre coincide con el sistema).

Uso:  python scripts/generar_anexo.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "anexo.db"))

from app import catalog, config, db, insights, rag, seed  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCENARIO = {  # qué probar con cada cliente según su telemetría sembrada
    "Banco Andino": "Token de API vencido ayer → error 401. **Ideal para probar la resolución en el primer contacto.**",
    "FinPlus": "Supera su cuota de 50 peticiones/s en hora pico → error 429. Resoluble en el primer contacto.",
    "Credi Rápido": "18% de rechazos de selfie por baja calidad → liveness. Resoluble en el primer contacto (pasos de captura).",
    "Banco del Caribe": "Webhook con timeout desde hace 3 días + problema recurrente (14 incidentes) + NPS negativo. "
                        "**Ideal para probar problema recurrente y salud del cliente.**",
}


def main():
    seed.seed(force=True)
    L = []
    w = L.append
    w("# Anexo A · Datos de prueba y guía de pruebas\n")
    w("Todos los clientes, analistas, tickets y encuestas son **ficticios** (generados por `app/seed.py`). "
      "Este anexo se genera automáticamente desde el código con `python scripts/generar_anexo.py`.\n")

    w("## A.1 Accesos para la prueba\n")
    w("| Qué | Dónde / cómo |\n|---|---|")
    w("| Página de inicio | `https://<URL-PUBLICA>/` |")
    w("| Simulador de cliente (sin Telegram) | `https://<URL-PUBLICA>/cliente` |")
    w("| Consola del líder | `https://<URL-PUBLICA>/lider` |")
    w("| API tipo ServiceNow (Swagger) | `https://<URL-PUBLICA>/docs` |")
    w("| Bot de Telegram | `@<NOMBRE_DEL_BOT>` |")
    w(f"| Clave del modo líder en Telegram | `/lider {config.LEADER_ACCESS_CODE}` (variable `LEADER_ACCESS_CODE`) |")
    w("| Reiniciar los datos del demo | `POST /api/demo/reset` con el encabezado `X-Admin-Token` (lo tiene el autor) |\n")

    w("## A.2 Catálogo de servicios\n")
    w("Basado en las líneas de producto públicas de Truora. Las categorías y los runbooks son ilustrativos.\n")
    for s, kinds in catalog.SERVICES.items():
        w(f"### {s}\n")
        w("| Tipo | Categoría | Runbook | ¿Resoluble en 1er contacto? |\n|---|---|---|---|")
        for c in kinds["incidente"]:
            rb = catalog.CATEGORY_RUNBOOK.get(c)
            doc = rag.index().docs.get(rb) if rb else None
            w(f"| Incidente | {c} | {rb or '— (brecha: sin runbook)'} | {doc.get('Resoluble en primer contacto', '-') if doc else 'No'} |")
        for c in kinds["requerimiento"]:
            w(f"| Requerimiento | {c} | RB-011 | Según el requerimiento |")
        w("")

    w("## A.3 Prioridad (ITIL) y SLA de resolución\n")
    w("| Impacto \\ Urgencia | alto | medio | bajo |\n|---|---|---|---|")
    for i in catalog.LEVELS:
        w(f"| **{i}** | " + " | ".join(catalog.PRIORITY_MATRIX[(i, u)] for u in catalog.LEVELS) + " |")
    w("\nUn requerimiento nunca queda por encima de P3.\n")
    w("| Prioridad | Cliente premium | Cliente estándar |\n|---|---|---|")
    for pr in ("P1", "P2", "P3", "P4"):
        w(f"| {pr} | {catalog.SLA_HOURS['premium'][pr]} h | {catalog.SLA_HOURS['estandar'][pr]} h |")
    w("")

    w("## A.4 Clientes registrados\n")
    w("Para probar como cliente, preséntese con un nombre y una de estas empresas (ej.: *«Hola, soy Marta del Banco Andino»*).\n")
    health = {h["cliente"]: h for h in insights.customer_health()}
    w("| Cliente | Segmento | Nivel | NPS (90 d) | Salud | Qué probar |\n|---|---|---|---|---|---|")
    for c in db.query("SELECT * FROM clients ORDER BY id"):
        h = health.get(c["name"], {})
        w(f"| **{c['name']}** | {c['segment']} | {c['tier']} | {h.get('nps', '-')} | {h.get('salud', '-')} ({h.get('riesgo', '-')}) "
          f"| {SCENARIO.get(c['name'], 'Operación normal: sirve para requerimientos y otros incidentes.')} |")
    w("")

    w("## A.5 Equipo de soporte (analistas ficticios)\n")
    w(f"Líder de soporte: **{config.LEADER_NAME}**.\n")
    w("| Analista | Nivel | Skills | Turno |\n|---|---|---|---|")
    for a in db.query("SELECT * FROM analysts ORDER BY level DESC, name"):
        w(f"| {a['name']} | {a['level']} | {a['skills'].replace('|', ', ')} | {a['shift'].replace('manana', 'mañana')} |")
    w("\nTurnos (hora Bogotá): mañana 06–14 · tarde 14–22 · noche 22–06. Asignación: skill → nivel según prioridad → en turno → menor carga.\n")

    w("## A.6 Runbooks disponibles\n")
    for d in rag.index().docs.values():
        w(f"- **{d['title']}** · resoluble en 1er contacto: {d.get('Resoluble en primer contacto', '-')}")
    w("")

    w("## A.7 Escenarios de prueba\n")
    w("### Como cliente (Telegram o `/cliente`)\n")
    w("| # | Escriba | Resultado esperado |\n|---|---|---|")
    rows = [
        ("C1", "«Hola, soy Marta del Banco Andino»", "El agente identifica a la empresa."),
        ("C2", "«Desde ayer la integración nos rechaza todo y dice no autorizado»",
         "Agente RAG: revisa la telemetría, detecta el token vencido y da los pasos del RB-001."),
        ("C3", "«Listo, ya generé la key nueva y funciona»",
         "Registra el caso resuelto en el primer contacto y pide calificación de 1 a 5."),
        ("C4", "«2, tardaron en entenderme»", "Registra CSAT 2/5 → alerta «Cliente insatisfecho» al líder."),
        ("C5", "/reset · «Soy Pedro de FinPlus. Usuarios reales salen rechazados porque el rostro no coincide con la cédula, van 40 hoy»",
         "No es resoluble en primer contacto (RB-004) → pasa a Triage: incidente P1/P2 asignado a un N2/N3 de Validación facial, con el motivo."),
        ("C6", "«Necesito dar de alta un usuario para el área de riesgo»", "Triage: requerimiento P3/P4 asignado a un N1/N2."),
        ("C7", "«¿Cómo van mis casos?»", "Lista los casos abiertos de la empresa."),
        ("C8", "«El portal de facturación no me deja descargar la factura»",
         "Fuera del catálogo: no inventa pasos; crea el caso «Por clasificar» asignado a N3."),
    ]
    for r in rows:
        w(f"| {r[0]} | {r[1]} | {r[2]} |")
    w("\n### Como líder por Telegram\n")
    w("| # | Escriba | Resultado esperado |\n|---|---|---|")
    rows = [
        ("L1", f"/lider {config.LEADER_ACCESS_CODE}", "Activa el modo líder y suscribe el chat a las alertas."),
        ("L2", "/simular", "En segundos, el bot ENVÍA por iniciativa propia «🚨 POSIBLE INCIDENTE MAYOR» con clientes, tickets y botones."),
        ("L3", "Botón «✅ Aprobar»", "Crea el incidente mayor P1 y vincula los tickets; queda en la auditoría."),
        ("L4", "«¿Cómo vamos este mes?»", "Mini informe con FCR, reapertura, MTTR, SLA y CSAT."),
        ("L5", "«Muéstrame en una gráfica la salud de los clientes»", "Respuesta con la imagen de la gráfica y su fuente."),
        ("L6", "«Prepárame el 1:1 con Paula Herrera»", "Fortalezas, tema a mejorar con su cifra, mentor sugerido y señales de desgaste."),
        ("L7", "/cliente → probar C1–C8 → /lider CLAVE", "Cambia de rol sin perder las alertas de líder."),
        ("L8", "/pendientes · /aprobar N · /rechazar N", "Gestiona las aprobaciones desde Telegram."),
    ]
    for r in rows:
        w(f"| {r[0]} | {r[1]} | {r[2]} |")
    w("\n### En la consola del líder (`/lider`)\n")
    w("- **Simular incidente masivo** → el radar marca 🚨, aparece la acción pendiente y llega la alerta por Telegram.\n"
      "- Hacer C1–C4 desde Telegram con la consola abierta → la Actividad en vivo y los indicadores ▲/▼ cambian solos.\n"
      "- Chat: *«Muéstrame en una gráfica el SLA incumplido por cliente este mes»* → gráfica con su fuente.\n")
    w("### Por API (Entrada 2)\n")
    w("- `GET /api/now/table/incident?sysparm_query=priority=P1^companyLIKEAndino&sysparm_limit=5`\n"
      "- `GET /api/now/table/sys_user` (analistas) · `GET /api/now/table/core_company` (clientes)\n")

    w("## A.8 Patrones sembrados en los datos (lo que el sistema debería descubrir)\n")
    w("- Incidente masivo de *Timeout en validación* hace 12 días (varios clientes a la vez).\n"
      "- Problema recurrente: webhooks del **Banco del Caribe**.\n"
      "- Reapertura alta en *Rostro no coincide* y *OCR*; la categoría *Timeout en validación* **no tiene runbook** (brecha).\n"
      "- **Paula Herrera** con sobrecarga de P1/P2 y caída de CSAT (riesgo de desgaste).\n"
      "- Piloto del agente IA en los últimos 14 días (casos resueltos por IA).\n"
      "- Backlog con tickets cerca de vencer el SLA.\n")
    path = os.path.join(ROOT, "docs", "ANEXO_PRUEBAS.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("Generado:", path)


if __name__ == "__main__":
    main()
