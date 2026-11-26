# RB-009 · Background checks: consulta demorada o resultado inconsistente
Servicio: Background checks
Tipo: incidente
Resoluble en primer contacto: No (depende de fuentes externas)
Palabras clave: antecedentes, background check, listas, consulta judicial, demora, resultado inconsistente

## Síntomas
- La consulta de antecedentes tarda más de lo normal o queda en estado pendiente.
- El resultado no coincide con la información que tiene el cliente.

## Diagnóstico
1. Pedir el ID del check y el país.
2. Verificar si alguna fuente gubernamental está intermitente (las demoras suelen venir de la fuente).

## Pasos para el cliente (N0)
- Esperar el reintento automático; consultar el estado por API antes de volver a lanzar el check.

## Pasos para el analista
- Resultado inconsistente → incidente a N2 con el ID y la evidencia del cliente.

## Escalamiento
- Fuente caída por más de 4 horas → comunicado proactivo a los clientes afectados.
