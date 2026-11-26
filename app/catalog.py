"""Catálogo de servicios y reglas ITIL (matriz de prioridad y SLA).

Los servicios replican las líneas de producto públicas de Truora. Las categorías,
runbooks y SLA son ilustrativos para la prueba técnica.
"""

SERVICES = {
    "Validación facial": {
        "incidente": ["Liveness falla", "Rostro no coincide (falso rechazo)", "Timeout en validación"],
        "requerimiento": ["Ajuste de umbral de similitud", "Reporte de evidencias de validación"],
    },
    "Validación de documento": {
        "incidente": ["OCR no lee el documento", "Documento válido rechazado", "Tipo de documento no soportado"],
        "requerimiento": ["Habilitar nuevo tipo de documento", "Reporte de evidencias de validación"],
    },
    "Firma electrónica": {
        "incidente": ["Firma no se completa", "Documento no llega al firmante", "Evidencia o certificado faltante"],
        "requerimiento": ["Nueva plantilla de documento", "Certificado de evidencias para auditoría"],
    },
    "Background checks": {
        "incidente": ["Consulta demorada", "Resultado inconsistente"],
        "requerimiento": ["Agregar fuente o país de consulta", "Exportar resultados"],
    },
    "WhatsApp (Truconnect)": {
        "incidente": ["Bot no responde", "Plantilla rechazada por Meta", "Flujo no avanza"],
        "requerimiento": ["Configurar nuevo flujo", "Nueva plantilla de mensaje"],
    },
    "API e integraciones": {
        "incidente": ["Error 401 token inválido", "Error 429 límite de peticiones", "Webhook no recibe eventos"],
        "requerimiento": ["Nuevo token o API key", "Aumento de cuota", "Alta de usuario en plataforma", "Capacitación de integración"],
    },
}

SERVICE_NAMES = list(SERVICES.keys())

LEVELS = ("alto", "medio", "bajo")

# Matriz ITIL impacto x urgencia -> prioridad
PRIORITY_MATRIX = {
    ("alto", "alto"): "P1", ("alto", "medio"): "P2", ("alto", "bajo"): "P3",
    ("medio", "alto"): "P2", ("medio", "medio"): "P3", ("medio", "bajo"): "P4",
    ("bajo", "alto"): "P3", ("bajo", "medio"): "P4", ("bajo", "bajo"): "P4",
}

# Horas objetivo de resolución por prioridad y nivel de cliente
SLA_HOURS = {
    "premium": {"P1": 2, "P2": 6, "P3": 16, "P4": 40},
    "estandar": {"P1": 4, "P2": 8, "P3": 24, "P4": 72},
}


def priority_for(impact: str, urgency: str) -> str:
    impact = (impact or "medio").lower()
    urgency = (urgency or "medio").lower()
    return PRIORITY_MATRIX.get((impact, urgency), "P3")


def sla_for(tier: str, priority: str) -> float:
    return float(SLA_HOURS.get(tier, SLA_HOURS["estandar"]).get(priority, 24))


def normalize_service(name: str) -> str | None:
    """Empareja un nombre aproximado con el catálogo (el LLM puede variar la escritura)."""
    if not name:
        return None
    low = name.lower()
    for s in SERVICE_NAMES:
        if s.lower() == low:
            return s
    keys = {
        "facial": "Validación facial", "rostro": "Validación facial", "liveness": "Validación facial",
        "documento": "Validación de documento", "ocr": "Validación de documento", "cédula": "Validación de documento",
        "firma": "Firma electrónica", "background": "Background checks", "antecedente": "Background checks",
        "whatsapp": "WhatsApp (Truconnect)", "truconnect": "WhatsApp (Truconnect)", "bot": "WhatsApp (Truconnect)",
        "api": "API e integraciones", "token": "API e integraciones", "webhook": "API e integraciones",
    }
    for k, v in keys.items():
        if k in low:
            return v
    return None


# Runbook que corresponde a cada categoría de incidente (None = no existe: brecha de conocimiento)
CATEGORY_RUNBOOK = {
    "Liveness falla": "RB-003", "Rostro no coincide (falso rechazo)": "RB-004", "Timeout en validación": None,
    "OCR no lee el documento": "RB-005", "Documento válido rechazado": "RB-005", "Tipo de documento no soportado": "RB-005",
    "Firma no se completa": "RB-007", "Documento no llega al firmante": "RB-007", "Evidencia o certificado faltante": "RB-007",
    "Consulta demorada": "RB-009", "Resultado inconsistente": "RB-009",
    "Bot no responde": "RB-008", "Plantilla rechazada por Meta": "RB-008", "Flujo no avanza": "RB-008",
    "Error 401 token inválido": "RB-001", "Error 429 límite de peticiones": "RB-002", "Webhook no recibe eventos": "RB-006",
}
