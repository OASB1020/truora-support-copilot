"""Orquestador (paso 10): el grafo principal que conecta los 3 agentes.

    mensaje ─► orquestador ─┬─► rag ──(¿escaló?)──► triage ─► FIN
                            ├─► triage ─► FIN
                            └─► analista ─► FIN

El orquestador usa "salida estructurada": el LLM no responde texto libre sino un objeto
con la intención y el motivo, que el código usa para decidir la ruta.
"""
import logging
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from .. import db
from . import analyst, rag_agent, triage
from .base import LimitReached, SupportState, get_llm, guard_budget

log = logging.getLogger("orchestrator")

Intent = Literal["problema", "requerimiento", "estado_caso", "calificacion", "continuacion", "saludo_otro"]


class Route(BaseModel):
    intent: Intent = Field(description="Intención del ÚLTIMO mensaje del cliente")
    motivo: str = Field(description="Explicación corta de por qué")


ROUTER_PROMPT = """Clasifica el ÚLTIMO mensaje de un cliente de una mesa de ayuda de identidad digital.
- problema: reporta que algo falla, da error o no funciona.
- requerimiento: pide algo nuevo o un cambio (usuario, token, plantilla, reporte, cuota, capacitación).
- estado_caso: pregunta por un caso existente o dice que un problema resuelto volvió.
- calificacion: da una calificación de la atención (un número del 1 al 5, con o sin comentario).
- continuacion: responde a lo que le preguntó el agente (datos, "sí", "no", "ya lo probé", el nombre de su empresa).
- saludo_otro: saludo, agradecimiento u otra cosa.
Agente que atendió el mensaje anterior: {active}."""

AGENT_FOR = {"problema": "rag", "requerimiento": "triage", "estado_caso": "triage", "calificacion": "rag",
             "saludo_otro": "triage"}


def orchestrator_node(state: SupportState):
    if str(state.get("channel", "")).startswith("lider"):  # lider (web) o lider_tg (Telegram)
        return {"intent": "analitica", "active_agent": "analista"}
    guard_budget()
    active = state.get("active_agent") or "ninguno"
    last = state["messages"][-1].content
    recent = [m for m in state["messages"][-6:-1] if isinstance(m, (HumanMessage, AIMessage)) and m.content]
    context = "\n".join(f"{'Cliente' if isinstance(m, HumanMessage) else 'Agente'}: {m.content[:300]}" for m in recent)
    route: Route = get_llm().with_structured_output(Route).invoke([
        SystemMessage(content=ROUTER_PROMPT.format(active=active)),
        HumanMessage(content=f"Conversación reciente:\n{context or '(inicio)'}\n\nÚLTIMO mensaje: {last}"),
    ])
    target = state.get("active_agent") if route.intent == "continuacion" and state.get("active_agent") else \
        AGENT_FOR.get(route.intent, "triage")
    db.audit("orquestador", "enrutar", {"chat_id": state.get("chat_id"), "intent": route.intent,
                                        "motivo": route.motivo, "agente": target})
    return {"intent": route.intent, "active_agent": target}


def route_from_orchestrator(state: SupportState) -> str:
    return state.get("active_agent") or "triage"


def escalated_to_triage(state: SupportState) -> str:
    """Si el agente RAG llamó a la herramienta escalar_a_triage en este turno, pasa a Triage."""
    for m in reversed(state["messages"]):
        if isinstance(m, HumanMessage):
            break
        if isinstance(m, ToolMessage) and m.name == "escalar_a_triage":
            return "triage"
    return END



def build_graph():
    g = StateGraph(SupportState)
    g.add_node("orquestador", orchestrator_node)
    g.add_node("rag", rag_agent.graph)
    g.add_node("triage", triage.graph)
    g.add_node("analista", analyst.graph)
    g.add_edge(START, "orquestador")
    g.add_conditional_edges("orquestador", route_from_orchestrator,
                            {"rag": "rag", "triage": "triage", "analista": "analista"})
    g.add_conditional_edges("rag", escalated_to_triage, {"triage": "triage", END: END})
    g.add_edge("triage", END)
    g.add_edge("analista", END)
    return g.compile(checkpointer=MemorySaver())  # memoria por conversación (thread_id)


GRAPH = build_graph()
_threads: dict[str, int] = {}  # para /reset: cambia el thread y empieza conversación nueva


def reset(chat_id: str) -> None:
    _threads[chat_id] = _threads.get(chat_id, 0) + 1


def chat(chat_id: str, text: str, channel: str = "web") -> str:
    """Punto de entrada único: Telegram, el simulador web y la consola del líder llaman aquí."""
    return chat_full(chat_id, text, channel)["reply"]


def chat_full(chat_id: str, text: str, channel: str = "web") -> dict:
    """Igual que chat() pero devuelve también las gráficas generadas por el Analista."""
    from .. import charts
    charts.pop(chat_id)
    reply = _run(chat_id, text, channel)
    return {"reply": reply, "charts": charts.pop(chat_id)}


def _run(chat_id: str, text: str, channel: str) -> str:
    thread = f"{channel}:{chat_id}:{_threads.get(chat_id, 0)}"
    cfg = {"configurable": {"thread_id": thread, "chat_id": chat_id, "channel": channel}, "recursion_limit": 30}
    try:
        before = len(GRAPH.get_state(cfg).values.get("messages", []))
        out = GRAPH.invoke({"messages": [HumanMessage(content=text)], "chat_id": chat_id, "channel": channel}, cfg)
    except LimitReached as e:
        return f"⚠️ {e} Intenta de nuevo mañana."
    except Exception as e:  # el demo nunca debe dejar al cliente sin respuesta
        log.exception("Error en el grafo")
        db.audit("orquestador", "error", str(e))
        return "Tuve un problema técnico procesando tu mensaje. ¿Puedes intentarlo de nuevo en un momento?"
    new = out["messages"][before + 1:]
    replies = [m.content for m in new if isinstance(m, AIMessage) and m.content and not m.tool_calls]
    return "\n\n".join(replies) or "¿Me cuentas un poco más para ayudarte?"
