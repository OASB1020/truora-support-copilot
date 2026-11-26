# RB-003 · Validación facial: liveness falla o hay muchos rechazos por calidad
Servicio: Validación facial
Tipo: incidente
Resoluble en primer contacto: Sí, cuando la causa es la calidad de captura
Palabras clave: selfie, prueba de vida, liveness, cámara, foto del rostro, no pasan la validación facial, baja calidad, luz, rechazos

## Síntomas
- Usuarios no pasan la prueba de vida; aumentan los rechazos `LIVENESS_LOW_QUALITY`.
- Afecta más a dispositivos de gama baja o a capturas con poca luz.

## Diagnóstico
1. Revisar la telemetría: porcentaje de rechazos y código predominante.
2. Pedir al cliente 2 o 3 IDs de validación de ejemplo.
3. Si el código es de calidad de imagen, no es falla de la plataforma.

## Pasos para el cliente (N0)
1. Mostrar al usuario final instrucciones antes de la captura: buena luz, sin gafas ni gorra, rostro dentro del óvalo.
2. Verificar que la app/webview pide permisos de cámara y usa la cámara frontal.
3. Activar el reintento guiado en el flujo (hasta 3 intentos).

## Pasos para el analista
- Si el cliente comparte IDs, revisar las evidencias y confirmar la causa.
- Si la tasa supera el 25% sin causa de calidad → escalar.

## Escalamiento
- Incidente P2 a N2 con los IDs de validación y la versión del SDK.
