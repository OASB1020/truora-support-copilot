# RB-004 · Rostro no coincide (falso rechazo)
Servicio: Validación facial
Tipo: incidente
Resoluble en primer contacto: No (requiere revisión de evidencias por N2)
Palabras clave: rostro no coincide, similitud, falso rechazo, usuario real rechazado, match facial, cara distinta al documento

## Síntomas
- Usuarios reales son rechazados porque la similitud rostro-documento queda bajo el umbral.

## Diagnóstico
1. Pedir IDs de validación afectados (mínimo 3).
2. Revisar el umbral de similitud configurado para el cliente.
3. Revisar si las fotos del documento son antiguas o de baja calidad.

## Pasos para el cliente (N0)
- Pedir al usuario final que repita con su documento físico original (no fotocopia) y buena luz.

## Pasos para el analista
- Crear incidente y asignar a N2 con los IDs.
- Si el umbral es más estricto que el recomendado, sugerir un **requerimiento** de ajuste de umbral (lo aprueba el oficial de riesgo del cliente).

## Escalamiento
- N2 → equipo de modelos si el falso rechazo supera el 5% sostenido.
- Nota: esta categoría tiene **alta reapertura**; no cerrar sin confirmar con 2 validaciones exitosas.
