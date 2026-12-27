# Estado real del proyecto

Auditoría honesta de qué funciona, qué es solo interfaz y qué está pendiente. Se actualiza al cerrar
cada subfase. Fecha de la última revisión: 25 de diciembre de 2026.

**Resumen en una línea:** el invernadero funciona de verdad de extremo a extremo con datos
simulados; el motor científico acaba de hacerse genérico; todo lo demás del roadmap maestro está
sin construir y así se declara en la propia aplicación.

## 1. Qué está implementado y verificado

| Área | Qué hay | Cómo se comprueba |
|---|---|---|
| Motor numérico (`models/dynamics.py`) | RK4 genérico con paso acotado, dominio de estados con unidades, registro de sistemas | `tests/test_dynamics.py`: regresión cifra a cifra, orden 4 verificado, fichas incompletas rechazadas |
| Instrumentos (`models/instruments.py`) | Sensores y actuadores virtuales con sus defectos declarados | `tests/test_instruments.py`: cada efecto por separado, con semilla fija |
| Aguas residuales (`models/wastewater.py`) | Fangos activos con decantador, nitrificación y edad del fango | `tests/test_wastewater.py`: balances, lavado selectivo, estabilidad |
| Hidráulica (`models/hydraulics.py`) | Depósito con rebose, bomba con su curva, válvula Kv, tubería y punto de trabajo | `tests/test_hydraulics.py`: Hagen-Poiseuille, semejanza, Blasius |
| Biorreactor (`models/bioreactor.py`) | Discontinuo, semicontinuo y continuo con oxígeno disuelto | `tests/test_bioreactor.py`: quimiostato analítico, lavado, balances |
| Cinética y oxígeno (`models/kinetics.py`) | Monod, Michaelis-Menten, inhibiciones, temperatura, rendimientos, saturación y kLa | `tests/test_kinetics.py`: máximos, límites y pendientes analíticos |
| Experimentos (`experiments/`) | Barridos en paralelo con procedencia guardada en CSV y JSON | `tests/test_experiments.py`; ejemplo ejecutable comprobado a mano |
| Métodos numéricos (`models/numerics.py`) | Sistemas rígidos, estado estacionario y sensibilidad | `tests/test_numerics.py`: problemas con solución exacta |
| Modelo de invernadero (`models/greenhouse.py`) | 9 estados: aire, vapor, CO2, sustrato, agua, sales, pH, biomasa y depósito | `tests/test_models.py`: cierre de balances, convergencia, signos de respuesta |
| Invernadero virtual (`simulation/plant.py`) | Instrumentos con ruido, deriva y averías programables | Usado por el motor y por los tests de extremo a extremo |
| Diseño de experimentos (`experiments/design.py`) | Bloques, sorteo con semilla, unidad experimental y diferencia detectable | `tests/test_design.py`: once reglas, potencia contra valores de tabla |
| Agente del equipo (`iot/device.py`) | Lo que corre en la placa: límites propios, caducidad y perro guardián | `tests/test_device.py`: cadena entera contra mosquitto, parada, latido y reconexión incluidos |
| Calibración (`iot/calibration.py`) | Corrección, deriva y vencimiento a partir del historial de patrones | `tests/test_calibration.py`: quince reglas, con un punto no se afirma ganancia |
| Enlace MQTT (`iot/mqtt.py`) | Temas, QoS, retenido y testamento sobre el mismo contrato | `tests/test_mqtt.py`: nueve reglas contra un mosquitto real |
| Pasarela de dispositivo (`iot/gateway.py`) | Contrato y guardián: caducidad, enlace, confirmación, parada, modo hardware bloqueado | `tests/test_gateway.py`: diez reglas, con pasarela simulada |
| Predicción (`models/forecast.py`) | Bandas del conjunto con comprobación de cobertura y CRPS | `tests/test_forecast.py`: banda honesta y detección de la que no lo es |
| Asimilación (`models/assimilation.py`) | Filtro de conjunto independiente del sistema, con rechazo de lecturas inservibles | `tests/test_assimilation.py`: mejora medida frente a simular a ciegas |
| Descriptor de gemelo (`models/twin.py`) | Sistema, sensores, actuadores y constantes en YAML, validados contra el sistema real | `tests/test_twin.py`: dos sistemas, errores de unidad y de recorrido |
| Escenarios del invernadero (`simulation/scenarios.py`) | Escenarios A/B a 24 h, 7 y 30 días con agua, energía, crecimiento, estrés y coste | `tests/test_api.py`: dos escenarios completos, rechazo de horizontes no admitidos |
| Control (`automation/`) | PI con antisaturación, histéresis, reglas por lazo, consignas por cultivo | `tests/test_automation.py`: 31 casos, incluido uno que exige **una sola conmutación** en 40 pasos alrededor del límite |
| Seguridad (`automation/safety.py`) | Interbloqueos, tiempos mínimos, topes por viento, depósito y dosis | Un test por interbloqueo; todo actuador queda siempre decidido |
| Calidad de dato (`iot/quality.py`) | Rango, salto físicamente imposible y valor congelado | Tests con averías inyectadas |
| Motor de control (`backend/engine.py`) | Proceso único con cerrojo de aviso, reanudación, alertas, consumos horarios | `tests/test_engine.py`: histórico, reanudación con hueco, orden manual, modo asistido |
| API (`backend/app.py`) | Sesión en cookie firmada, tres roles, series, estimaciones, órdenes, exportación | `tests/test_api.py`: 20 casos, incluidos permisos y separación medida/predicción |
| Interfaz (`frontend/`) | Diez secciones conectadas a la API real | Verificada a mano con capturas en escritorio, tableta y móvil |
| Infraestructura | `docker compose up` con db, migraciones, api, motor y web | Probado de extremo a extremo |

**Cifras actuales:** 477 tests en verde, ruff y mypy estricto limpios, comprobación numérica de
diseño con balances cerrados a error de redondeo.

## 2. Qué parece existir pero no es lo que aparenta

Esta sección existe para que nadie se engañe leyendo la interfaz.

| Lo que se ve | Lo que realmente es |
|---|---|
| «Anomalías» | Reglas de calidad de dato (rango, salto, congelado), no aprendizaje automático |
| «Inteligencia» → proyección a 7 días | Seis simulaciones del modelo mecanicista con parámetros perturbados, etiquetadas `predicted`. No hay modelo entrenado |
| «Recomendaciones» | Reglas con evidencia explícita, no un sistema de IA |
| «Búsqueda de consignas» | Rejilla de 12 combinaciones simuladas 3 días y ordenadas por coste, estrés y crecimiento perdido |
| Fichas de modelo en `/models` | Dos aparecen como `pending` y sin versión, precisamente porque no existen |
| Datos de sensores | Todos simulados. Ningún sensor físico, y el modo `hardware` se niega a arrancar |
| Meteorología | Sintética y determinista por semilla. `forecast()` lanza `NotImplementedError` a propósito |
| Parámetros de cultivo | De literatura, con fuente por parámetro, **sin calibrar** contra una instalación real |

## 3. Deuda técnica detectada

| # | Problema | Riesgo | Propuesta |
|---|---|---|---|
| 1 | ~~`iot/` solo contiene control de calidad y el motor habla directamente con el invernadero virtual~~ **resuelto** en las subfases 4.4 y 5.1 | Al añadir hardware habría que modificar el motor | Hecho: contrato antes del hardware, y el motor ya acciona a través de él |
| 2 | `backend/engine.py` tiene 661 líneas y mezcla ciclo, alertas, contabilidad y persistencia | Difícil de extender a varios tipos de sistema | Separar en ciclo, alertas y contabilidad al empezar la fase 4 |
| 3 | `backend/app.py` tiene 1104 líneas con todos los esquemas y rutas | Crecerá con cada módulo nuevo | Dividir por áreas (sesión, instalación, operación, modelos) |
| 4 | El frontend no tiene tests automáticos | Una regresión visual o de flujo solo se detecta a ojo | Añadir pruebas de extremo a extremo (Playwright) en la fase de validación, y antes si el frontend crece |
| 5 | No hay integración continua | Los tests dependen de que alguien los ejecute | No se añade aquí: este repositorio pertenece a otro proyecto. Se resolverá al mover BIOSPHERE a repositorio propio |
| 6 | `registry.load_plugins()` existe pero todavía no se llama | Código sin uso | Se conecta al registrar el segundo sistema (biorreactor) |
| 7 | Proyección y optimización se calculan de forma síncrona con un semáforo de dos | Suficiente hoy; no escala a miles de escenarios | Cola de trabajos cuando llegue el laboratorio de experimentación |
| 8 | Un solo nodo de aire, sin malla de sombreo | Limitación física declarada en la ficha del sistema | Ampliación conocida, no urgente |

Ningún punto de esta lista invalida lo construido: son fronteras que conviene mover antes de que
estorben, no errores.

## 4. Correspondencia con el roadmap maestro

| Fase del roadmap | Estado |
|---|---|
| 1. Arquitectura e infraestructura | **Completa** |
| 2. Motor científico y matemático | **Parcial**: integrador genérico, balances y transferencia de calor y masa del invernadero hechos; cinética y transferencia de oxígeno y métodos numéricos hechos; falta el paquete de experimentos |
| 3. Simulación de sistemas biológicos | **Completa**: invernadero, biorreactor, hidráulica, aguas e instrumentos virtuales |
| 4. Gemelo digital universal | **Completa**: descriptor, asimilación, predicción y contrato de pasarela |
| 5. Bioinstrumentación y hardware | **Construida salvo el hardware**: contrato (4.4), motor encaminado (5.1), MQTT (5.2), calibración (5.3) y agente del equipo (5.4). El modo hardware sigue bloqueado a propósito |
| 6. Laboratorio experimental | Pendiente |
| 7. IA y aprendizaje automático | Pendiente; hoy solo hay reglas declaradas como tales |
| 8. Constructor visual | Pendiente |
| 9. Bioinformática | Pendiente, y aislado del resto por decisión técnica |
| 10. Agente científico | Pendiente |
| 11. Automatización avanzada y robótica | Pendiente |
| 12. Ecosistemas y sostenibilidad | **Parcial**: contabilidad de agua y energía hecha; falta por kilogramo y el resto |
| 13. Geoespacial y satélite | Pendiente, con utilidad limitada ya documentada |
| 14. Multi-laboratorio y academia | **Parcial**: el esquema ya es multiinstalación con roles |
| 15. Validación y producción | Pendiente como fase final; la validación por sistema se hace dentro de cada fase |

## 5. Siguiente tarea concreta

**La fase 7 está terminada.** Lo que queda de ella no se puede hacer sin datos o sin hardware, y
está dicho en cada sitio: predictor de cosecha (7.3), control predictivo (7.5) y visión en la
aplicación (7.6).

**Lo siguiente que de verdad falta es la interfaz.** Cuatro piezas de las fases 6 y 7 tienen endpoint
o resultado en la cola y ninguna pantalla: la cola de trabajos (6.3), la vigilancia de sensores
(7.2), el texto explicado (7.4) y el historial de la búsqueda fina (7.5).

**El frontend ya tiene tests.** 23 de lógica con `npm test`, que no necesitan nada, y 13 de pantalla
con `npm run test:e2e`, que necesitan la aplicación levantada y usan el Chromium de la máquina.
Entre unos y otros salieron siete defectos (D-42 y D-43), y un test que pasaba sin probar nada.

**El supervisor de seguridad ya está revisado** (D-44): tenía tres huecos, el peor una bomba de ácido
sin tope ni atadura al riego. De la revisión científica pendiente quedan los demás lazos de control y
la capa de proyección.

**El camino de una orden peligrosa ya está probado entero** (D-45): se pide, se registra, el equipo
no se mueve y el motivo llega a la base de datos.

**Lo que las pruebas de pantalla cubren ya:** que las once se dibujan sin huecos disfrazados, que
sin sesión no se ve nada, que el sondeo no deja datos viejos, que **se ven todos los motivos de
seguridad** y que **sembrar un ciclo** funciona y rechaza una densidad fuera de rango (D-46).

**Lo que sigue sin prueba de navegador:** cambiar una consigna de control, y aprobar o rechazar una
propuesta desde la pantalla. Esta última necesita que el controlador proponga algo, y en el
invernadero de pruebas no propone nada porque todo está en consigna; hacerlo pediría provocar la
situación a propósito. Registrar una calibración tampoco se prueba, pero por otro motivo: esa
pantalla no existe todavía. Sí está probado ordenar un equipo a mano (D-51), que es el camino más
delicado.

**Lo que está construido y no enganchado:** la vigilancia de sensores vive en un experimento que se
ejecuta a mano. Engancharla al motor exige decidir antes qué se hace con una alarma, y eso toca al
supervisor de seguridad, no al ML.

**Pendiente de la 6.3, declarado:** la cola no tiene interfaz. Se encola y se consulta por la API, y
el frontend todavía no la muestra. No se ha hecho una pantalla porque no habría nada que enseñar
hasta que un barrido sirva para algo concreto en la aplicación; cuando lo haya, la pantalla va con
él.

**Lo que queda pendiente y declarado** de la fase 5: el firmware de ESP32 está escrito pero sin
compilar ni probar en una placa, y el modo `hardware` sigue bloqueado a propósito. El motor aún no
elige pasarela ni manda latido: usa siempre la simulada. El frontend todavía no muestra el estado de
calibración ni permite registrar una.

**Revisión científica pendiente.** D-32 cubrió los cuatro modelos de proceso, D-33 el lazo de
calefacción, D-44 el supervisor de seguridad (tres huecos), D-47 el lazo de humedad —que decidía
con la humedad relativa cuando lo que gobierna el intercambio es el vapor absoluto— y D-48 el de pH,
que contaba su pulso con lo que pedía en vez de con lo que se aplicaba, y D-49 el de luz, con ese
mismo fallo. El de riego se revisó sin encontrar nada: la histéresis, el lavado de sales y la
restricción nocturna están bien planteados. D-50 cerró la capa de proyección, que extrapolaba la
cosecha a 119 días vista. **La revisión científica queda cerrada.**

## 6. Registro de avance

| Fecha | Subfase | Resultado |
|---|---|---|
| 2026-12 | 1 completa | Arquitectura, esquema, catálogo, Docker |
| 2026-12 | 2.1, 3.1 invernadero, 4.x gemelo, control y seguridad, interfaz | Aplicación completa con datos simulados; 98 tests |
| 2026-12 | 2.1 motor genérico | `dynamics.py` y registro de sistemas; invernadero reescrito encima **con resultados idénticos cifra a cifra**; 109 tests |
| 2026-12 | 2.2 cinética | `kinetics.py`: doce funciones contrastadas con resultados analíticos; 134 tests |
| 2026-12 | 2.3 métodos numéricos | `numerics.py`: sistemas rígidos, estado estacionario con estabilidad y sensibilidad; 140 tests |
| 2026-12 | 2.4 experimentos | Paquete `experiments/` y barrido de ejemplo: 36 casos en 10,6 s; fase 2 completa; 144 tests |
| 2026-12 | 3.2 biorreactor | Segundo sistema del motor: tres modos, oxígeno y estado estacionario analítico verificado; 157 tests |
| 2026-12 | 3.3 hidráulica | Depósitos, bombas, válvulas, tuberías y punto de trabajo; laminar verificado contra Hagen-Poiseuille; 173 tests |
| 2026-12 | 3.4 aguas | Fangos activos con nitrificación y edad del fango; balances de DQO y nitrógeno cerrados; 188 tests |
| 2026-12 | 3.5 instrumentos | Sensores con ruido, deriva, retardo, resolución, saturación y avería; actuadores con banda muerta y límite de velocidad; **fase 3 cerrada**; 212 tests |
| 2026-12 | 4.1 descriptor | Gemelo declarativo con driver, sensores y actuadores validados; dos sistemas sobre el mismo código; paso del biorreactor corregido; 231 tests |
| 2026-12 | 4.2 asimilación | Filtro de Kalman de conjunto sobre el descriptor: 59 % menos de error con el modelo sesgado; lecturas inservibles rechazadas; 243 tests |
| 2026-12 | 4.3 predicción | Bandas del conjunto, cobertura y CRPS; medido que un sesgo no se arregla ensanchando la banda; 252 tests |
| 2026-12 | 4.4 pasarela | Contrato de dispositivo con autorización por tipo, confirmación y parada de emergencia; modo hardware bloqueado por construcción; **fase 4 cerrada**; 262 tests |
| 2026-12 | 5.1 motor por la pasarela | Toda la actuación pasa por el guardián; una orden rechazada no se anota como aplicada; 263 tests |
| 2026-12 | 5.2 MQTT | Pasarela MQTT con temas declarados, órdenes sin retener, estado retenido y testamento; probada contra mosquitto real; 272 tests |
| 2026-12 | 5.3 Calibración | Historial de calibraciones por sensor, deriva y error esperado, avisos solo con equipo real; 293 tests |
| 2026-12 | 5.4 Equipo | Agente de la placa con interbloqueos propios probado contra mosquitto; firmware ESP32 escrito y declarado sin probar; 300 tests |
| 2026-12 | 6.1 Diseño | Bloques al azar, unidad experimental frente a submuestra y diferencia detectable con la t no central; 311 tests |
| 2026-12 | Revisión de 5.2-5.4 | La parada llega al agente real, latido, reconexión, perro guardián por separado y rearme; 321 tests |
| 2026-12 | Orden manual probada | Confirmar un equipo en el navegador, con el aviso del supervisor; la primera versión del test pasaba sin comprobar nada |
| 2026-12 | Techo de la cosecha | La proyección extrapolaba a 119 días una recta ajustada con siete, con un error medido de hasta el −64 %; ahora no publica cifra más allá de 14 días |
| 2026-12 | Lazo de luz | Mismo fallo que el de pH, y el descuento de las lámparas estaba escrito a mano en vez de salir de su potencia declarada |
| 2026-12 | Pulso de ácido | El lazo de pH agotaba su pulso contra una bomba que el supervisor tenía parada y descansaba media hora sin haber dosificado |
| 2026-12 | Ventilar para secar | El lazo de humedad decidía con humedad relativa: en un día cálido y húmedo abría y metía 4 g/m³ de agua en vez de sacarlos. psychrometrics pasa a core |
| 2026-12 | Motivos visibles | La pantalla enseñaba solo el primer límite de seguridad de cada equipo; el formulario de siembra admitía densidades que la API rechaza |
| 2026-12 | Orden peligrosa probada entera | Calefacción pedida a 36 °C: registrada, no aplicada y con el motivo en la base de datos; comprobado puenteando el supervisor |
| 2026-12 | Supervisor revisado | Tres huecos medidos y tapados: ácido sin tope ni atadura al riego, sin ventilación forzada con calor extremo, y el tope de riego acotado y medido |
| 2026-12 | Pantallas en navegador | Las once pantallas probadas con Chromium contra la API real; un defecto de accesibilidad en el formulario de acceso y un test propio que no probaba nada |
| 2026-12 | Tests del frontend | Primeras 23 pruebas de la interfaz, sin dependencias nuevas; seis defectos encontrados y corregidos, entre ellos una carrera del sondeo que dejaba datos viejos en pantalla |
| 2026-12 | 7.6 Cámara de dosel | Cadena de medida de píxeles a área foliar, con la incertidumbre sacada del umbral arbitrario y un techo duro al 94 % de cobertura; sin cámara, no entra en la aplicación |
| 2026-12 | 7.5 Búsqueda de consignas | La rejilla no miraba la ventilación, que pesa quince veces más que el riego; afinarla no sirve porque el óptimo cae entre los nodos; guiarse llega con 12 simulaciones a donde el azar llega con 40 |
| 2026-12 | 7.4 Textos auditados | Ningún texto puede afirmar una cifra sin respaldo ni dar una orden; endpoint de explicación con cada cifra atada a su hecho y su origen |
| 2026-12 | 7.3 Anuncio de cosecha | Procedimiento de evaluación con reparto por temporada entera: 26 % de error escondido si se reparte mal; sin predictor en la aplicación, por honradez con los datos simulados |
| 2026-12 | 7.2 Detección de averías | Reconstrucción multivariable con CUSUM calibrado: pilla cuatro averías que el control por sensor no ve, con 0 falsas alarmas al mes medidas; 400 tests |
| 2026-12 | 7.1 Evaluación de modelos | División temporal con hueco, referencias triviales y ficha con veredicto; primer modelo publicado, peor que la persistencia a 24 h; 383 tests |
| 2026-12 | 6.3 Cola de trabajos | Cola en PostgreSQL con reclamo atómico y arrendamiento; ejecutor con barrido y optimización; 366 tests |
| 2026-12 | Revisión del control | Integral del PI que no se descargaba: un grado de error estacionario permanente; 341 tests |
| 2026-12 | Revisión científica | Cinco errores de física corregidos (oxígeno de la depuradora un 39 % alto, condensación de 86 W/m² ausente, oxígeno de mantenimiento, paso fijo inexacto, rebose del depósito); 340 tests |
