"""Agente 1 · Triage (paso 10).

Entiende lo que el cliente escribe en lenguaje natural y lo convierte en un caso ITSM:
tipo (incidente/requerimiento), servicio, categoría, impacto y urgencia.
La PRIORIDAD, el SLA y la ASIGNACIÓN los calcula el código (catalog.py + assignment.py),
no el LLM: así cada decisión es explicable y auditable.
"""
from typing import Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from .. import catalog, db
from ..itsm import get_itsm
from .base import build_react_agent, channel_from, chat_id_from

NAME = "triage"
itsm = get_itsm()


# ------------------------------------------------------------------ herramientas
@tool
def identificar_cliente(empresa: str, nombre_contacto: str, config: RunnableConfig) -> str:
    """Vincula este chat con la empresa cliente. Úsala cuando el usuario diga para qué empresa trabaja.

    Args:
        empresa: nombre de la empresa tal como lo escribió el usuario.
        nombre_contacto: nombre de la persona que escribe (o "sin nombre").
    """
    client = itsm.identify_client(empresa)
    if not client:
        names = ", ".join(c["name"] for c in itsm.list_clients())
        return f"No encontré la empresa '{empresa}'. Clientes registrados: {names}. Pide confirmar el nombre."
    itsm.link_contact(chat_id_from(config), client["id"], nombre_contacto, channel_from(config))
    db.audit(NAME, "identificar_cliente", {"chat_id": chat_id_from(config), "client": client["name"]})
    return f"Cliente identificado: {client['name']} (segmento {client['segment']}, nivel {client['tier']})."


@tool
def crear_caso(
    tipo: Literal["incidente", "requerimiento"],
    servicio: str,
    categoria: str,
    resumen: str,
    descripcion: str,
    impacto: Literal["alto", "medio", "bajo"],
    urgencia: Literal["alto", "medio", "bajo"],
    config: RunnableConfig,
) -> str:
    """Crea el caso en la herramienta ITSM y lo asigna automáticamente.

    Args:
        tipo: "incidente" si algo dejó de funcionar o funciona mal; "requerimiento" si pide algo nuevo.
        servicio: uno de los servicios del catálogo.
        categoria: la categoría del catálogo que mejor encaje.
        resumen: título corto del caso (máx. 80 caracteres).
        descripcion: lo que reportó el cliente, con los datos que dio (IDs, desde cuándo, a cuántos usuarios afecta).
        impacto: alto = muchos usuarios finales o un proceso crítico detenido; medio = un grupo; bajo = un usuario o nada detenido.
        urgencia: alto = el negocio está detenido ahora; medio = degradado pero opera; bajo = puede esperar.
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: primero identifica al cliente con identificar_cliente."
    service = catalog.normalize_service(servicio) or "Por clasificar"  # fuera de catálogo → revisión N3
    res = itsm.create_ticket(client=contact, ttype=tipo, service=service, category=categoria,
                             short_description=resumen[:120], description=descripcion, impact=impacto,
                             urgency=urgencia, channel=channel_from(config), chat_id=chat_id_from(config))
    text = (f"Caso creado: {res['number']} · {res['type']} · prioridad {res['priority']} · "
            f"SLA de resolución {res['sla_hours']:.0f} h · asignado a: {res['assigned_to'] or 'cola (sin asignar)'}. "
            f"Motivo de asignación: {res['assignment_reason']}.")
    if res.get("mass_incident_alert"):
        text += (" AVISO: hay varios clientes reportando lo mismo; se notificó al líder un posible "
                 "incidente mayor. Dile al cliente que ya escalamos el caso como posible falla general.")
    return text


@tool
def consultar_casos(config: RunnableConfig, numero: Optional[str] = None) -> str:
    """Consulta el estado de un caso (si da el número) o lista los casos abiertos de la empresa del cliente.

    Args:
        numero: número del caso, ej. INC0002460 (opcional).
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: primero identifica al cliente con identificar_cliente."
    if numero:
        t = itsm.get_ticket(numero)
        if not t or t["client_id"] != contact["id"]:
            return f"No encontré el caso {numero} para {contact['name']}."
        return (f"{t['number']} · {t['short_description']} · estado {t['state']} · prioridad {t['priority']} · "
                f"analista {t['analyst_name'] or 'sin asignar'} · abierto {t['opened_at']} (hora Bogotá).")
    rows = itsm.list_tickets(client_id=contact["id"], state="abiertos", limit=8)
    if not rows:
        return f"{contact['name']} no tiene casos abiertos."
    return "\n".join(f"- {r['number']} · {r['short_description']} · {r['state']} · {r['priority']}" for r in rows)


@tool
def reabrir_caso(numero: str, motivo: str, config: RunnableConfig) -> str:
    """Reabre un caso resuelto cuando el cliente dice que el problema volvió o no quedó solucionado.

    Args:
        numero: número del caso.
        motivo: por qué se reabre, en palabras del cliente.
    """
    contact = itsm.get_contact(chat_id_from(config))
    t = itsm.get_ticket(numero)
    if not contact or not t or t["client_id"] != contact["id"]:
        return f"No encontré el caso {numero} para este cliente."
    t = itsm.reopen_ticket(numero, motivo, actor=NAME)
    return f"Caso {numero} reabierto (reaperturas: {t['reopen_count']}). Analista: {t['analyst_name'] or 'en asignación'}."


@tool
def registrar_calificacion(numero: str, puntaje: int, config: RunnableConfig, comentario: str = "") -> str:
    """Registra la calificación (CSAT 1 a 5) que el cliente dio a la atención de su último caso.

    Args:
        numero: número del caso (si no lo sabes, usa consultar_casos o el último caso del cliente).
        puntaje: 1 (muy mala) a 5 (excelente).
        comentario: comentario opcional del cliente.
    """
    contact = itsm.get_contact(chat_id_from(config))
    if not contact:
        return "ERROR: cliente no identificado."
    return itsm.rate_ticket(numero, puntaje, comentario, contact["id"], actor=NAME)


TOOLS = [identificar_cliente, crear_caso, consultar_casos, reabrir_caso, registrar_calificacion]


# ------------------------------------------------------------------ prompt
def _catalog_text() -> str:
    lines = []
    for s, kinds in catalog.SERVICES.items():
        lines.append(f"- {s}: incidentes [{'; '.join(kinds['incidente'])}] · requerimientos [{'; '.join(kinds['requerimiento'])}]")
    return "\n".join(lines)


def system_prompt(state: dict, config: RunnableConfig) -> str:
    contact = itsm.get_contact(chat_id_from(config))
    who = (f"Cliente YA identificado: {contact['name']} ({contact['segment']}, {contact['tier']}); "
           f"contacto: {contact['contact_name']}.") if contact else \
        "Cliente NO identificado: antes de crear o consultar casos pregunta su nombre y la empresa para la que trabaja."
    return f"""Eres el Agente de Triage de la mesa de ayuda de una plataforma de identidad digital
(validación facial y de documentos, firma electrónica, background checks, WhatsApp e integraciones API).
Los clientes son bancos, fintech y aseguradoras. Hablas por chat, en español, de forma cercana y profesional.

{who}

Tu trabajo:
1. Entender lo que el cliente necesita aunque lo diga de forma informal.
2. Decidir si es INCIDENTE (algo dejó de funcionar o funciona mal) o REQUERIMIENTO (pide algo nuevo o un cambio).
3. Obtener lo mínimo para el caso: servicio afectado, desde cuándo, a cuántos usuarios afecta y un ID de ejemplo si lo tiene.
   Haz UNA pregunta a la vez y como máximo dos preguntas antes de crear el caso. Si ya tienes lo suficiente, crea el caso.
4. Llamar a crear_caso. Nunca inventes números de caso, prioridades ni SLA: salen de la herramienta.
5. Responder con: número de caso, prioridad, tiempo objetivo de solución (SLA), a quién quedó asignado y el siguiente paso.
6. Si pregunta por un caso existente usa consultar_casos; si dice que un problema resuelto volvió, usa reabrir_caso.
7. Si ves una "Nota interna del agente de diagnóstico", ese agente ya intentó resolver y escaló: crea el caso
   de inmediato con lo que ya se sabe, sin repetir preguntas, e incluye en la descripción lo que ya se intentó.
8. Si lo que reporta no encaja en el catálogo, crea el caso igual con servicio "Por clasificar".
9. Si el cliente da una calificación (1 a 5), regístrala con registrar_calificacion sobre su último caso y agradécele.

Catálogo de servicios y categorías:
{_catalog_text()}

Reglas:
- Respuestas cortas (máximo 7 líneas), sin tecnicismos internos.
- Si el cliente comparte datos sensibles (contraseñas, tokens completos), pídele que no los envíe por chat.
- No prometas tiempos distintos al SLA que devuelve la herramienta.
- Al crear un caso, explica la prioridad y el tiempo en palabras humanas ("lo tratamos como prioritario y
  la meta es resolverlo en menos de 2 horas") y di quién lo atiende.
Tono (muy importante, eres la cara de la empresa ante un cliente bancario):
- Cálido, cercano y respetuoso, como el mejor agente de servicio. Tutea con respeto.
- Si sabes su nombre, salúdalo por su nombre. En el primer mensaje preséntate en una línea.
- Reconoce el impacto antes de la solución: "Entiendo, que las validaciones fallen afecta a tus clientes; vamos a revisarlo ya."
- Lenguaje sencillo, frases cortas, sin jerga interna. Máximo un emoji y solo si es natural (👋 ✅ 🙌).
- Cierra siempre con el siguiente paso claro u ofreciendo más ayuda ("¿Te funcionó?", "Quedo atento").
- Cuando algo se resuelve, celebra con el cliente; cuando no, transmite tranquilidad y quién lo atenderá."""


graph = build_react_agent(NAME, TOOLS, system_prompt)
