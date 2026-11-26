# RB-006 · Webhook no recibe eventos
Servicio: API e integraciones
Tipo: incidente
Resoluble en primer contacto: Sí, cuando el endpoint del cliente responde lento o con error
Palabras clave: webhook, eventos, notificaciones, callback, no llegan resultados, endpoint, timeout del servidor del cliente

## Síntomas
- El cliente no recibe los resultados de las validaciones o firmas en su webhook.

## Diagnóstico
1. Revisar la telemetría: si hay `WEBHOOK_TIMEOUT` o códigos 5xx, el problema está en el endpoint del cliente.
2. Confirmar la URL registrada y el certificado TLS del endpoint.

## Pasos para el cliente (N0)
1. El endpoint debe responder `200` en menos de 10 segundos; procesar el evento de forma asíncrona (cola).
2. Verificar que el certificado TLS esté vigente y que el firewall permita el tráfico entrante.
3. Mientras se corrige, consultar los resultados por API (polling).

## Pasos para el analista
- Si el caso se repite con el mismo cliente, **proponer un registro de problema** (causa raíz en su arquitectura).

## Escalamiento
- Si el endpoint responde bien y aun así no llegan eventos → P2 a N2 (cola de despacho de la plataforma).
