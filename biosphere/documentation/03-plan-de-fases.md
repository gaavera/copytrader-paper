# Plan de fases

Cada fase termina con `docker compose up` funcionando, tests en verde y esta lista al día.

**Cambio respecto al plan original:** clima, agua y sales pasan de la Fase 5 a la 2, porque sin ellos el simulador generaría datos sin física. La seguridad básica de órdenes entra en la 2 y no en la 4: ninguna versión debe ejecutar órdenes sin validar.

| Fase | Entrega | Criterio de salida |
|---|---|---|
| 1. Arquitectura | Documentos, contratos, esquema, API de catálogo | Lista de abajo |
| 2. Backend y simulación | `models` (clima, agua, sales), `simulation`, `iot` simulado, motor, usuarios, sensores con ruido, deriva y fallos | 7 días simulados con balances cerrados; abrir la ventana baja la temperatura si fuera hace menos calor; las lecturas quedan guardadas |
| 3. Frontend | Las once secciones; las que dependen de fases posteriores indican que están pendientes | Ningún dato fijo en el código; prueba de extremo a extremo |
| 4. Automatización | PI, reglas, modos, supervisor completo, alertas | Tests de cada interbloqueo y de fallo de sensor; sin oscilación con histéresis |
| 5. Biología | Crecimiento, nutrientes, estrés; calibración y análisis de sensibilidad | Error frente a [AGC-2019] publicado, sea bueno o malo |
| 6. Inteligencia artificial | Rendimiento, estrés hídrico, anomalías, recomendaciones | Ficha por modelo; mejora frente a un modelo trivial o se declara que no la hay |
| 7. Gemelo digital | Escenarios de 24 h, 7 y 30 días, comparación A/B | Mismo resultado que el motor con las mismas entradas |
| 8. Optimización | Búsqueda de consignas con función de coste | Explica cada elección; muestra el equilibrio entre objetivos |
| 9. Integraciones | Open-Meteo y Sentinel-2 opcionales; adaptador MQTT | Sin conexión, cae a simulado e informa |
| 10. Validación | Rendimiento, seguridad, documentación final | Instalación limpia desde el README |

**Orden real de ejecución.** Las fases 2, 3, 4, 7 y 8 están construidas; la 5 (calibración con datos
reales), la 6 (aprendizaje automático entrenado con datos reales), la 9 (integraciones externas y
MQTT) y la 10 (validación final) siguen pendientes. El gemelo y la optimización se adelantaron
porque reutilizan el mismo modelo e integrador que ya existían: construirlos no añadió motor nuevo.

## Fases 2, 3, 4, 7 y 8: comprobación

- [x] Modelos de clima, agua, sales, pH y biomasa con balances cerrados y test de convergencia
- [x] Invernadero virtual con ruido, deriva, fallos programados y control de calidad de lectura
- [x] Motor como proceso único, con cerrojo, reanudación desde `engine_state` y relleno de huecos
- [x] Usuarios, roles, sesión en cookie firmada y límite de intentos
- [x] Controlador PI con antisaturación, histéresis sin oscilación (test de conmutaciones) y reglas por lazo
- [x] Supervisor de seguridad con todos los interbloqueos y un test por interbloqueo
- [x] Modos manual, asistido y automático; la API nunca acciona: escribe órdenes pendientes
- [x] Alertas con duración mínima, histéresis y cierre automático
- [x] Interfaz completa en diez secciones, conectada a la API, sin datos fijos en el código
- [x] Gemelo digital a 24 h, 7 y 30 días con escenarios A y B y comparación de agua, energía, crecimiento, estrés y coste
- [x] Búsqueda de consignas que ordena por coste, estrés y crecimiento perdido y explica su elección
- [x] Recomendaciones con problema, variable, evidencia, acción, prioridad, impacto, confianza y ahorro
- [x] Proyección a 7 días marcada como `predicted`, con banda y limitaciones declaradas
- [x] 98 tests en verde, ruff y mypy estricto limpios, comprobación numérica de diseño

**Pendiente y declarado en la propia aplicación:**

- [ ] Fase 5: calibración y análisis de sensibilidad contra [AGC-2019]; hoy los parámetros son de literatura
- [ ] Fase 6: los modelos de aprendizaje automático aparecen en `/models` como `pending`, sin versión
- [ ] Fase 9: meteorología real (hoy es sintética), MQTT y modo `hardware`, que está bloqueado a propósito
- [ ] Fase 10: validación de rendimiento y revisión de seguridad final
- [ ] Integración continua: no se añade porque este repositorio es de otro proyecto

## Fase 1: comprobación

- [x] Arquitectura, tecnologías justificadas y reglas de dependencia (con test)
- [x] Modelo de datos y migración reversible
- [x] Contratos entre módulos
- [x] Modelos matemáticos diseñados y comprobados numéricamente
- [x] Riesgos y flujos de usuario
- [x] Tres cultivos con evidencia por parámetro
- [x] API de catálogo conectada a la base de datos y arranque con Docker

**Pendiente, sin bloquear la Fase 2:**

- [ ] Leer íntegras las fuentes agronómicas: la red de este entorno bloqueó el acceso y los valores proceden de extractos (ver [bibliografía](bibliografia.md))
- [ ] Integración continua
