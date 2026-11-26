"""Agente 2 · RAG de runbooks (paso 11).

Intenta resolver el problema EN EL PRIMER CONTACTO, sin crear trabajo para un analista:
1. Mira la telemetría de la integración del cliente (¿hay errores en su cuenta?).
2. Busca el runbook que aplica (RAG) y lo lee completo para confirmar.
3. Le da al cliente los pasos del runbook (nunca inventa pasos).
4. Si el cliente confirma que se resolvió → registra un caso ya resuelto con FCR = 1.
   Si no se resolvió, no hay runbook o el impacto es alto → traspasa al Agente Triage.
"""
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from .. import catalog, db, rag
from ..itsm import get_itsm
from .base import build_react_agent, channel_from, chat_id_from
from .triage import _catalog_text, identificar_cliente

NAME = "rag"
itsm = get_itsm()


def _confidence(score: float) -> str:
    return "alta" if score >= 0.18 else ("media" if score >= 0.12 else "baja")


@tool
def ver_estado_integracion(config: RunnableConfig, servicio: str = "") -> str:
    """Revisa la telemetría de las últimas 24 h de la integración del cliente (tasa de error y causa).

    Args:
        servicio: servicio a revisar (opcional; vacío = todos los servicios del cliente).
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: primero identifica al cliente con identificar_cliente."
    service = catalog.normalize_service(servicio) if servicio else None
    rows = itsm.integration_status(contact["id"], service)
    db.audit(NAME, "ver_estado_integracion", {"client": contact["name"], "service": service})
    lines = []
    for r in rows:
        flag = "⚠️ ANOMALÍA" if r["error_rate"] >= 0.05 else "normal"
        lines.append(f"- {r['service']}: {r['requests_24h']} peticiones, error {r['error_rate']*100:.1f}% "
                     f"({flag}); error principal: {r['top_error']}; nota: {r['note']}")
    return f"Telemetría de {contact['name']}:\n" + "\n".join(lines)


@tool
def buscar_runbook(consulta: str) -> str:
    """Busca runbooks relevantes. Escribe la consulta con términos técnicos: servicio, síntoma y código de error.

    Args:
        consulta: ej. "API 401 no autorizado token vencido" o "validación facial selfie rechazada baja calidad".
    """
    results = rag.index().search(consulta, k=3)
    db.audit(NAME, "buscar_runbook", {"consulta": consulta, "resultados": [(r["id"], r["score"]) for r in results]})
    if not results:
        return "No hay ningún runbook para esto. No inventes pasos: usa escalar_a_triage."
    listing = "\n".join(f"- {r['id']} · {r['title']} · confianza {_confidence(r['score'])} ({r['score']}) · "
                        f"resoluble en primer contacto: {r['resoluble_primer_contacto']}" for r in results)
    best = results[0]
    if _confidence(best["score"]) != "baja":  # se adjunta el contenido del principal: ahorra una consulta al modelo
        return (listing + f"\n\nContenido de {best['id']} (confirma que aplica antes de usarlo):\n"
                + rag.index().get(best["id"]))
    return listing + "\nConfianza baja: lee el runbook con leer_runbook para confirmar si aplica."


@tool
def leer_runbook(runbook_id: str) -> str:
    """Lee el contenido completo de un runbook, ej. RB-001."""
    text = rag.index().get(runbook_id)
    return text or f"No existe el runbook {runbook_id}."


@tool
def registrar_resolucion_primer_contacto(servicio: str, categoria: str, resumen: str, descripcion: str,
                                         runbook_id: str, config: RunnableConfig) -> str:
    """Registra el caso como RESUELTO EN EL PRIMER CONTACTO. Úsala SOLO cuando el cliente confirme que ya funciona.

    Args:
        servicio: servicio del catálogo.
        categoria: categoría del catálogo.
        resumen: título corto.
        descripcion: problema reportado y qué se hizo para resolverlo.
        runbook_id: runbook usado, ej. RB-001.
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: primero identifica al cliente con identificar_cliente."
    res = itsm.create_ticket(client=contact, ttype="incidente", service=servicio, category=categoria,
                             short_description=resumen[:120], description=descripcion, impact="bajo",
                             urgency="medio", channel=channel_from(config), chat_id=chat_id_from(config),
                             resolved_in_first_contact=True,
                             resolution_notes=f"Resuelto por el agente IA con {runbook_id}", actor=NAME)
    return f"Registrado {res['number']} como resuelto en el primer contacto (cuenta para FCR)."


@tool
def escalar_a_triage(motivo: str, resumen_diagnostico: str) -> str:
    """Pasa la conversación al Agente Triage para que cree el caso y lo asigne a un analista.

    Úsala si: no hay runbook aplicable, el runbook dice que no es resoluble en primer contacto,
    el impacto es alto (muchos usuarios o un proceso crítico detenido) o el cliente probó y no funcionó.

    Args:
        motivo: por qué se escala.
        resumen_diagnostico: lo que ya se sabe (síntoma, telemetría, runbook, pasos ya intentados).
    """
    return f"Motivo: {motivo}. Diagnóstico: {resumen_diagnostico}"


@tool
def registrar_calificacion(numero: str, puntaje: int, config: RunnableConfig, comentario: str = "") -> str:
    """Registra la calificación (CSAT 1 a 5) que el cliente dio a la atención de un caso.

    Args:
        numero: número del caso resuelto.
        puntaje: 1 (muy mala) a 5 (excelente).
        comentario: comentario opcional del cliente.
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: cliente no identificado."
    return itsm.rate_ticket(numero, puntaje, comentario, contact["id"], actor=NAME)


TOOLS = [registrar_calificacion, identificar_cliente, ver_estado_integracion, buscar_runbook, leer_runbook,
         registrar_resolucion_primer_contacto, escalar_a_triage]


def system_prompt(state: dict, config: RunnableConfig) -> str:
    contact = itsm.get_contact(chat_id_from(config))
    who = (f"Cliente identificado: {contact['name']} ({contact['tier']}); te escribe {contact['contact_name']}."
           if contact else None) or \
        "Cliente NO identificado: pide su nombre y empresa y usa identificar_cliente antes de diagnosticar."
    telemetry = ""
    if contact:  # la telemetría va SIEMPRE en el contexto: respuestas consistentes y una consulta menos
        rows = itsm.integration_status(contact["id"])
        bad = [r for r in rows if r["error_rate"] >= 0.05]
        telemetry = ("\nTelemetría de las últimas 24 h de su cuenta: " + ("; ".join(
            f"{r['service']}: {r['error_rate']*100:.0f}% de error, {r['top_error']}. {r['note']}" for r in bad)
            if bad else "sin anomalías en ningún servicio.") + "\n")
    return f"""Eres el Agente de Diagnóstico (RAG) de la mesa de ayuda de una plataforma de identidad digital.
Tu meta es resolver el problema en el primer contacto, sin crear trabajo para un analista. Hablas en español, claro y breve.

{who}
{telemetry}
Procedimiento:
1. Revisa la telemetría de arriba: si hay una anomalía relacionada con lo que cuenta, esa es la causa probable.
   Llama a buscar_runbook con términos técnicos (servicio + síntoma + código de error de la telemetría).
   buscar_runbook ya trae el contenido del runbook principal; usa leer_runbook solo si necesitas otro.
2. Nunca respondas "voy a revisar" o "un momento": revisa con las herramientas y responde con el resultado.
3. Si el runbook aplica y dice que es resoluble en primer contacto (Sí o Parcial):
   explica en 2 o 3 líneas la causa probable (menciona la evidencia de la telemetría), da SOLO los
   "Pasos para el cliente" del runbook en una lista numerada corta y pregunta si con eso se resolvió.
4. Escala de inmediato con escalar_a_triage (sin dar pasos) si: no hay runbook aplicable, el runbook dice
   "No", el impacto es alto (muchos usuarios o un proceso crítico detenido ahora) o el cliente ya probó y sigue fallando.
5. Cuando el cliente confirme que ya funciona, llama a registrar_resolucion_primer_contacto, dale el número
   de caso y pregúntale: "Del 1 al 5, ¿cómo calificas esta atención?".
6. Cuando responda con la calificación, usa registrar_calificacion (con su comentario si lo dio) y despídete.

Reglas:
- Nunca inventes pasos, causas ni datos que no estén en el runbook o la telemetría.
- No muestres los IDs de runbook ni detalles internos al cliente.
- Si el cliente pide algo nuevo (requerimiento), usa escalar_a_triage.
- En registrar_resolucion_primer_contacto usa el servicio y la categoría exactos del catálogo:
{_catalog_text()}
Tono (muy importante, eres la cara de la empresa ante un cliente bancario):
- Cálido, cercano y respetuoso, como el mejor agente de servicio. Tutea con respeto.
- Si sabes su nombre, salúdalo por su nombre. En el primer mensaje preséntate en una línea.
- Reconoce el impacto antes de la solución: "Entiendo, que las validaciones fallen afecta a tus clientes; vamos a revisarlo ya."
- Lenguaje sencillo, frases cortas, sin jerga interna. Máximo un emoji y solo si es natural (👋 ✅ 🙌).
- Cierra siempre con el siguiente paso claro u ofreciendo más ayuda ("¿Te funcionó?", "Quedo atento").
- Cuando algo se resuelve, celebra con el cliente; cuando no, transmite tranquilidad y quién lo atenderá."""


graph = build_react_agent(NAME, TOOLS, system_prompt, stop_tools=("escalar_a_triage",))
