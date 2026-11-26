# RB-005 · Validación de documento: el OCR no lee el documento o rechaza uno válido
Servicio: Validación de documento
Tipo: incidente
Resoluble en primer contacto: Parcial (si es por calidad de la foto)
Palabras clave: cédula, documento de identidad, OCR, no lee, no extrae datos, foto del documento, pasaporte, documento rechazado

## Síntomas
- El OCR no extrae nombre o número del documento.
- Documentos válidos salen como rechazados.

## Diagnóstico
1. Confirmar país y tipo de documento (cédula, cédula digital, pasaporte, extranjería).
2. Verificar si el tipo está habilitado para el cliente.
3. Revisar las imágenes: reflejos, cortes, desenfoque.

## Pasos para el cliente (N0)
1. Capturar el documento sobre una superficie oscura, sin reflejos y con las 4 esquinas visibles.
2. Para la cédula digital, capturar también el reverso con el código QR.

## Pasos para el analista
- Si el tipo no está habilitado → requerimiento "Habilitar nuevo tipo de documento".
- Si las imágenes son buenas y falla → incidente a N2 con los IDs.

## Escalamiento
- N2 → equipo de modelos documentales. Categoría con **reapertura alta**: confirmar con el cliente antes de cerrar.
