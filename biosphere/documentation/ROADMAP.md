# Roadmap maestro

Orden único de desarrollo para todo BIOSPHERE: lo construido, lo acordado y las expansiones. El
orden lo fijan las dependencias técnicas y científicas, no el atractivo de cada módulo.

**Reglas de este roadmap**

1. Una fase no empieza hasta que sus dependencias están construidas y verificadas.
2. Cada subfase termina con tests que comprueban **propiedades**, no solo que el código corre.
3. Ninguna interfaz muestra una capacidad que no existe; lo pendiente se declara en la aplicación.
4. Ninguna simulación se presenta como validación experimental.
5. Un cambio de orden se justifica por escrito en [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md).

El estado real está en [PROGRESS.md](PROGRESS.md). Lo que ya se investigó para decidir prioridades
está en [RESEARCH_RND.md](RESEARCH_RND.md) y [RESEARCH_EXPANSION.md](RESEARCH_EXPANSION.md).

## Cambios de orden respecto al plan propuesto, con su motivo

| Cambio | Motivo |
|---|---|
| El laboratorio experimental (fase 6) se adelanta a la bioinstrumentación física (fase 5) | El laboratorio virtual no necesita comprar nada y sirve para diseñar los experimentos que después se harán con hardware. Comprar sensores antes de saber qué experimento se quiere hacer es el orden inverso |
| La validación (fase 15) no se deja para el final | Cada sistema se valida al terminarlo: un modelo sin validar que se usa en otras cuatro fases propaga su error. La fase 15 queda para la validación de plataforma y el despliegue |
| La IA en el borde sale de la fase 5 y pasa a la 7 | Necesita modelos entrenados, que no existen hasta la fase 7 |
| La bioinformática (fase 9) se mantiene, pero aislada | Comparte infraestructura (datos, experimentos, interfaz) y **no** comparte modelos ni motor de simulación. Forzar esa unión empeoraría las dos partes |
| El constructor visual (fase 8) empieza por un formato declarativo, no por el editor | El valor está en compilar una descripción a ecuaciones comprobables; el lienzo es la capa fácil y se añade después |

## Fases

### Fase 1 — Arquitectura e infraestructura · **completa**

Estructura del proyecto, esquema de datos con procedencia, migraciones, API, usuarios y roles,
Docker, tests y documentación. Detalle histórico al final de este documento.

### Fase 2 — Motor científico y matemático · **completa**

| Subfase | Contenido | Estado |
|---|---|---|
| 2.1 | Integrador genérico con paso acotado, dominio de estados con unidades, registro de sistemas | **Hecha**: `models/dynamics.py` y `models/registry.py`, con regresión cifra a cifra del invernadero |
| 2.2 | Cinética: Monod, Michaelis-Menten, inhibición, Arrhenius, temperaturas cardinales, rendimientos, kLa | **Hecha**: `models/kinetics.py` |
| 2.3 | Métodos numéricos: sistemas rígidos, búsqueda de estado estacionario, análisis de sensibilidad local | **Hecha**: `models/numerics.py` |
| 2.4 | Paquete `experiments/` para barridos y análisis sin pasar por la interfaz | **Hecha** |

Criterio de salida: cada función con su explicación física, su rango de validez y un test de
propiedad matemática.

### Fase 3 — Simulación de sistemas biológicos

| Subfase | Contenido | Depende de |
|---|---|---|
| 3.1 | Invernadero y cultivo | — · **hecha** |
| 3.2 | Biorreactor: discontinuo, semicontinuo y continuo, con oxígeno disuelto | 2.2 · **hecha** |
| 3.3 | Hidráulica: depósitos, bombas, válvulas y circuitos como componentes reutilizables | 2.1 · **hecha** |
| 3.4 | Tratamiento biológico de aguas: reactor de mezcla completa, fangos activos simplificado | 2.2, 3.3 · **hecha** |
| 3.5 | Sensores y actuadores virtuales genéricos, independientes del invernadero | 2.1 · **hecha: cierra la fase 3** |

Criterio de salida por sistema: balances cerrados, estado estacionario analítico comprobado donde
exista, y ficha con limitaciones.

### Fase 4 — Gemelo digital universal

| Subfase | Contenido | Estado |
|---|---|---|
| 4.1 | Descriptor declarativo: driver de sistema, sensores, actuadores y validación | **hecha** |
| 4.2 | Asimilación de datos: filtro de Kalman de conjunto sobre el descriptor | **hecha** |
| 4.3 | Predicción con incertidumbre y comprobación de su calibración | **hecha** |
| 4.4 | Contrato de pasarela de dispositivo, antes de que exista hardware | **hecha: cierra la fase 4** |


Generalizar lo que hoy hace el gemelo del invernadero: escenarios, comparación real contra simulado,
visualización por sistema y predicción con incertidumbre. Incluye la asimilación de datos (filtro de
Kalman de conjunto), que es lo que de verdad convierte un simulador en un gemelo.
Depende de 3.2 como segundo sistema de prueba: un «gemelo universal» con un solo sistema no se
puede verificar.

### Fase 5 — Bioinstrumentación, IoT y hardware

| Subfase | Contenido | Estado |
|---|---|---|
| 5.1 | Encaminar el motor por la pasarela, también en modo simulado | **hecha** |
| 5.2 | Adaptador MQTT, probado contra un intermediario real | **hecha** |
| 5.3 | Calibración y mantenimiento de instrumentos | **hecha** |
| 5.4 | Agente del equipo probado; firmware ESP32 escrito y declarado sin probar | **hecha**, el modo hardware sigue bloqueado |


Contrato de pasarela de dispositivo, MQTT, ESP32 y Raspberry Pi, calibración, cadena de señal,
bombas peristálticas y electroválvulas, y el paso a modo `hardware` con parada de emergencia física.
Requisito previo: el contrato de pasarela se introduce en la fase 4, antes de que haya hardware.

### Fase 6 — Laboratorio experimental y analítica

| Subfase | Qué incluye | Estado |
|---|---|---|
| 6.1 | Diseño en bloques, aleatorización, unidad experimental y potencia | **hecha** |
| 6.2 | Informe reproducible del experimento, con diseño, análisis y procedencia | **hecha** |
| 6.3 | Cola de trabajos para escenarios masivos | **hecha** |


Diseño de experimentos, bloques y aleatorización, análisis con el compartimento como unidad
experimental, informes reproducibles con semilla y versión de modelo, y ejecución masiva de
escenarios con cola de trabajos.

### Fase 7 — Inteligencia artificial

| Subfase | Qué incluye | Estado |
|---|---|---|
| 7.1 | Evaluación honesta: división temporal con hueco, referencias triviales, destreza y ficha | **hecha** |
| 7.2 | Detección de anomalías multivariable en la cadena de sensores | **hecha** |
| 7.3 | Predicción de cosecha y de estrés, con datos reales cuando los haya | **hecha** (el procedimiento; el predictor espera datos reales) |
| 7.4 | Explicaciones auditadas: ningún texto afirma una cifra sin respaldo ni da una orden | **hecha** |
| 7.5 | Búsqueda guiada de consignas | **hecha** (el control predictivo espera a que el modelo acierte a su horizonte) |
| 7.6 | Visión artificial como un sensor más: biomasa y área foliar antes que enfermedades | **hecha** (la cadena de medida; sin cámara no hay pantalla) |

La 7.4 no era esta: el orden original ponía aquí la optimización bayesiana. Se adelantó la pieza de
explicaciones porque la regla que impone —ningún texto afirma una cifra que no salga de una lectura o
de un modelo— afecta a todo lo que la aplicación muestre, y conviene tener la puerta puesta antes de
añadir más cosas que enseñar. Lo que estaba numerado como 7.4 y 7.5 pasa a 7.5 y 7.6.

Cada modelo con ficha, comparación contra una referencia trivial y publicación del resultado aunque
sea peor. La 7.1 va primero a propósito: un marco de evaluación escrito después del modelo se escribe
sabiendo qué números salen, y entonces ya no juzga nada (D-36).

### Fase 8 — Constructor de procesos

Formato declarativo de compartimentos y flujos con comprobación de unidades, compilador a sistema
ejecutable y, encima, el editor visual nodal.

### Fase 9 — Bioinformática

Lectura de FASTA y FASTQ, alineamiento, variantes y expresión, con Biopython y pipelines
reproducibles. Módulo aislado: comparte interfaz, almacenamiento y gestión de experimentos, no
modelos ni motor.

### Fase 10 — Inteligencia científica y agentes

Agente conectado a los datos y modelos propios: interpreta experimentos, detecta patrones, propone
hipótesis y siguientes ensayos. Propone y explica; **no** concluye solo ni ejecuta nada sin
autorización.

### Fase 11 — Automatización avanzada y robótica

Control autónomo con supervisión humana, mantenimiento predictivo y, solo si hay laboratorio,
robótica de manipulación. Depende por completo de la fase 5.

### Fase 12 — Ecosistemas y sostenibilidad

Dinámica de poblaciones, interacción planta-microorganismo, biorremediación e indicadores de
sostenibilidad por kilogramo producido. El análisis de ciclo de vida completo queda condicionado a
disponer de factores citables.

### Fase 13 — Geoespacial

Meteorología real y datos satelitales. Ya documentado: un píxel de 10 m no resuelve el interior de un
invernadero, así que su uso es el entorno, no el cultivo.

### Fase 14 — Multi-instalación y academia

Comparación entre instalaciones con advertencia metodológica automática, y laboratorio virtual
educativo con prácticas y rúbricas.

### Fase 15 — Validación de plataforma y producción

Rendimiento, seguridad, documentación final y despliegue. La validación científica de cada modelo
se hace en su propia fase, no aquí.

## Dependencias en una imagen

```mermaid
flowchart LR
  F1[1 Infraestructura] --> F2[2 Motor científico]
  F2 --> F3[3 Sistemas biológicos]
  F3 --> F4[4 Gemelo universal]
  F4 --> F5[5 Hardware]
  F4 --> F6[6 Laboratorio experimental]
  F6 --> F7[7 IA]
  F2 --> F8[8 Constructor de procesos]
  F5 --> F11[11 Robótica]
  F7 --> F11
  F3 --> F12[12 Ecosistemas]
  F6 --> F10[10 Agente científico]
  F7 --> F10
  F1 --> F9[9 Bioinformática]
  F6 --> F14[14 Multi-instalación]
  F13[13 Geoespacial] --> F7
  F4 --> F15[15 Validación de plataforma]
```

---

## Anexo: plan original de diez fases del invernadero

Se conserva porque las fases 1 a 4, 7 y 8 de ese plan están construidas y sus criterios de salida
siguen siendo los que se comprueban hoy.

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

- [ ] Leer íntegras las fuentes agronómicas: la red de este entorno bloqueó el acceso y los valores proceden de extractos (ver [bibliografía](REFERENCES.md))
- [ ] Integración continua
