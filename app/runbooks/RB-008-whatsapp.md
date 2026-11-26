# RB-008 · WhatsApp (Truconnect): el bot no responde, el flujo no avanza o la plantilla fue rechazada
Servicio: WhatsApp (Truconnect)
Tipo: incidente
Resoluble en primer contacto: Sí para plantillas rechazadas; No para caídas del bot
Palabras clave: whatsapp, bot, chatbot, plantilla, meta, flujo, no contesta, mensajes, truconnect

## Síntomas
- El bot no contesta, o el usuario queda detenido en un paso del flujo.
- Meta rechaza una plantilla de mensaje.

## Diagnóstico
1. Confirmar el número de WhatsApp Business afectado y desde cuándo.
2. Revisar si la plantilla tiene variables mal formadas o contenido promocional en una categoría de utilidad.

## Pasos para el cliente (N0)
- Plantilla rechazada: ajustar la categoría (utilidad vs. marketing), quitar enlaces acortados y volver a enviarla a aprobación.
- Flujo detenido: verificar que el paso tenga una respuesta configurada para todos los botones.

## Pasos para el analista
- Bot sin respuesta en varios clientes → posible incidente mayor (RB-010).

## Escalamiento
- P1 si el bot de onboarding de un banco está caído en horario laboral.
