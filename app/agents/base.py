"""Piezas comunes de los agentes (paso 10).

- SupportState: el estado que viaja por el grafo (mensajes + datos de la conversación).
- get_llm(): el modelo de OpenAI.
- build_react_agent(): arma un agente "ReAct" = el LLM razona, pide herramientas,
  ve el resultado y vuelve a razonar hasta responder.
"""
from typing import Callable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from .. import config, db


class SupportState(MessagesState):
    """MessagesState ya trae la lista `messages`; agregamos datos de contexto."""
    chat_id: str
    channel: str          # telegram | web | lider
    active_agent: str     # último agente que atendió (para continuar la conversación)
    intent: str           # intención detectada por el orquestador


class LimitReached(Exception):
    pass


STALL_PHRASES = ("un momento", "voy a revisar", "déjame revisar", "dejame revisar", "permíteme revisar",
                 "voy a verificar", "dame un momento", "estoy revisando", "voy a consultar", "ya lo reviso")


def _is_stall(text) -> bool:
    """¿El modelo anunció que va a revisar pero no llamó ninguna herramienta?"""
    return isinstance(text, str) and any(p in text.lower() for p in STALL_PHRASES)


def _used_tools_this_turn(messages) -> bool:
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            return False
        if isinstance(m, ToolMessage):
            return True
    return False


def get_llm(temperature: float = 0) -> ChatOpenAI:
    return ChatOpenAI(model=config.OPENAI_MODEL, temperature=temperature, api_key=config.OPENAI_API_KEY,
                      timeout=60, max_retries=2)


def guard_budget() -> None:
    """Protección de costos: tope diario de llamadas al LLM (la URL es pública)."""
    if not db.count_llm_call():
        raise LimitReached("Se alcanzó el límite diario de uso del demo.")


def view_for(agent: str, messages: list[BaseMessage], max_msgs: int = 24) -> list[BaseMessage]:
    """Historial que ve cada agente.

    - Ve todo lo que dijo el cliente y el texto que respondieron los otros agentes.
    - Solo ve SUS propias llamadas a herramientas (las de otros agentes se ocultan,
      porque no tiene esas herramientas y confundirían al modelo).
    - Se recorta a los últimos mensajes para controlar costo, empezando en un mensaje humano.
    """
    out, my_calls = [], set()
    for m in messages:
        if isinstance(m, HumanMessage):
            out.append(m)
        elif isinstance(m, AIMessage):
            if m.name == agent:
                out.append(m)
                my_calls |= {tc["id"] for tc in (m.tool_calls or [])}
            elif m.content:
                out.append(AIMessage(content=m.content))
        elif isinstance(m, ToolMessage) and m.tool_call_id in my_calls:
            out.append(m)
        elif isinstance(m, ToolMessage) and m.name == "escalar_a_triage":
            # el traspaso de RAG a Triage se muestra como nota interna para no repetir preguntas
            out.append(AIMessage(content=f"(Nota interna del agente de diagnóstico: {m.content})"))
    if len(out) > max_msgs:
        cut = len(out) - max_msgs
        while cut < len(out) and not isinstance(out[cut], HumanMessage):
            cut += 1
        out = out[cut:]
    return out


def build_react_agent(name: str, tools: list, system_prompt: Callable[[dict, RunnableConfig], str],
                      stop_tools: tuple[str, ...] = ()):
    """Subgrafo:  agent ──(¿pidió herramienta?)──► tools ──► agent ... ──► FIN

    `system_prompt` es una función: así cada turno se arma con datos frescos
    (por ejemplo, qué cliente está identificado).
    `stop_tools`: herramientas que terminan el agente apenas se ejecutan (traspaso a otro agente).
    """
    llm = get_llm().bind_tools(tools)
    llm_forced = get_llm().bind_tools(tools, tool_choice="required")  # obliga a llamar una herramienta

    def agent_node(state: SupportState, config: RunnableConfig):
        guard_budget()
        msgs = [SystemMessage(content=system_prompt(state, config))] + view_for(name, state["messages"])
        response = llm.invoke(msgs, config)
        if not response.tool_calls and _is_stall(response.content) and not _used_tools_this_turn(state["messages"]):
            # anunció "voy a revisar" sin hacerlo: se repite obligándolo a usar las herramientas ya
            guard_budget()
            db.audit(name, "reintento_por_anuncio", {"texto": str(response.content)[:120]})
            response = llm_forced.invoke(msgs + [SystemMessage(
                content="No anuncies que vas a revisar: usa ahora las herramientas necesarias y responde con el resultado.")], config)
        response.name = name  # marca qué agente habló (para view_for y la auditoría)
        return {"messages": [response], "active_agent": name}

    g = StateGraph(SupportState)
    g.add_node("agent", agent_node)
    g.add_node("tools", ToolNode(tools))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", tools_condition, {"tools": "tools", END: END})

    def after_tools(state: SupportState) -> str:
        for m in reversed(state["messages"]):
            if not isinstance(m, ToolMessage):
                break
            if m.name in stop_tools:
                return END
        return "agent"

    g.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
    return g.compile()


def chat_id_from(config: RunnableConfig) -> str:
    return str(config.get("configurable", {}).get("chat_id", ""))


def channel_from(config: RunnableConfig) -> str:
    return str(config.get("configurable", {}).get("channel", "web"))
