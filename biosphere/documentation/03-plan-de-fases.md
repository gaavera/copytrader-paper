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
