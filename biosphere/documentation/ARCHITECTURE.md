# BIOSPHERE: arquitectura

Estado: fases 1 a 4, 7 y 8 construidas; fases 5, 6, 9 y 10 pendientes. Lo que ya existe en código se
indica como **[hecho]**. Para lo que vendría después del invernadero, ver el [informe de
expansión](RESEARCH_EXPANSION.md) y la [alineación académica](ACADEMIC_ALIGNMENT.md).

## 1. Alcance

Un invernadero (varios en el esquema de datos) con diez sensores y ocho actuadores, primero virtuales. El sistema mide, controla, predice, simula escenarios y recomienda. Tres ideas mandan sobre el resto:

1. **Un solo modelo.** El invernadero virtual y el gemelo digital ejecutan las mismas ecuaciones.
2. **Medir no es calcular.** Una predicción no puede guardarse ni mostrarse como lectura.
3. **Nada actúa sin validar.** Toda orden pasa por un supervisor de seguridad, también la manual.

## 2. Correcciones al planteamiento inicial

| Planteamiento | Problema | Decisión |
|---|---|---|
| Balance térmico sin término latente | La transpiración evacua buena parte de la radiación absorbida. En la comprobación numérica, omitirla sube el pico sin control de 45,8 a 50,8 °C | Se añade `−Q_latente` |
| Solo hay balance de calor, agua y biomasa | Se piden humedad y CO2, que necesitan su propio balance de masa | Se añaden balances de vapor y de CO2 |
| Luminosidad (lux) y PAR como sensores equivalentes | El lux pondera la sensibilidad del ojo. La conversión depende de la lámpara: unos 54 lux por µmol/m²/s con sol y unos 83 con sodio de alta presión | Los modelos solo usan PAR; el lux es informativo |
| Dosificar nutrientes para mantener la EC | Si la planta absorbe más agua que sales, la EC sube sola: en la comprobación pasa de 2,5 a 5,1 mS/cm en 7 días de verano sin lixiviar | El riego incluye fracción de drenaje; dosificar solo corrige por defecto |
| Refrigeración como simple `Q_cooling` | La evaporativa añade vapor, gasta agua y pierde eficacia con aire húmedo | Se acopla a los balances de vapor y agua |
| Ventilar para enfriar | Solo enfría si fuera hace menos calor | El control comprueba el signo de `T_int − T_ext` |
| El simulador permite variar CO2, pero no hay actuador de CO2 | Inconsistencia | En el gemelo es un escenario (consigna y coste). No se añade un noveno actuador en v1 |
| Fase 2 (simulador) antes que Fase 5 (modelos) | El simulador necesita los modelos | Ver [plan](ROADMAP.md): la Fase 2 implementa clima, agua y sales; la 5 añade biología y calibración |
| ML entrenado con el simulador | Solo aprendería a imitar nuestras ecuaciones | Se entrena y valida con datos reales públicos [AGC-2019]; lo entrenado con simulación se etiqueta como prueba de software |

**Limitación asumida:** falta una malla de sombreo, habitual en clima mediterráneo. Es la primera ampliación recomendable.

## 3. Tecnologías

| Pieza | Elección | Motivo | Alternativa descartada |
|---|---|---|---|
| Núcleo | Python 3.12, FastAPI, Pydantic | Modelos, control y ML en un solo lenguaje, con API tipada | Node: obligaría a duplicar los modelos |
| Datos | PostgreSQL 16 + TimescaleDB opcional | SQL único para relaciones y series; el esquema funciona sin la extensión | InfluxDB: segundo almacén sin necesidad a esta escala |
| Acceso | SQLAlchemy 2, Alembic | Tipado y migraciones reproducibles | SQL a mano |
| Tiempo real | Sondeo cada 5 s desde el cliente **[hecho]** | Con un ciclo de motor de 5 s no hay nada que ganar con un flujo abierto, y el sondeo sobrevive a reinicios de API sin reconexión. Se revisará si se añaden muchas instalaciones | SSE y WebSocket: complejidad de reconexión sin beneficio a esta escala |
| Frontend | Next.js, TypeScript, Tailwind, Recharts | Preferencia del proyecto. Tipos generados desde OpenAPI | |
| Dispositivos | MQTT (Fase 9 o posterior) | Estándar para ESP32 y Raspberry Pi. Arduino, vía puente serie | HTTP desde el dispositivo |
| Colas | Ninguna: tabla `actuator_command` | Un invernadero genera pocas órdenes y así quedan auditadas | Redis, Celery |

## 4. Módulos y procesos

```mermaid
flowchart LR
  UI[frontend] -->|REST / SSE| API[backend]
  API <--> DB[(PostgreSQL)]
  subgraph ENG[Motor: proceso único]
    CTRL[automation: controladores] --> SAFE[automation: supervisor de seguridad]
    SAFE --> GW{iot: pasarela}
  end
  DB <--> ENG
  GW -->|SIMULATED| SIM[simulation: invernadero virtual]
  GW -.->|HARDWARE, futuro| MQTT[MQTT: ESP32, Raspberry Pi]
  SIM --> MOD[models: ecuaciones]
  API --> TWIN[simulation: gemelo digital] --> MOD
  API --> INT[intelligence: ML y anomalías]
  API -->|encola| JOBS[(tabla job)]
  JOBS <--> W1[ejecutor 1]
  JOBS <--> W2[ejecutor N]
  W1 --> TWIN
```

**Tres clases de proceso, y una se escala.** El motor es único por instalación: es el que mide,
decide y actúa, y dos motores sobre la misma instalación se contradirían (lo impide un bloqueo
consultivo de PostgreSQL). La API se puede replicar porque no guarda estado entre peticiones. Los
**ejecutores de la cola** también, y es lo interesante: `docker compose up --scale worker=3` triplica
la capacidad de cálculo sin coordinación ninguna, porque la cola reparte con `FOR UPDATE SKIP
LOCKED`. Ninguno de los tres tiene por qué estar en la misma máquina.

**API y motor son procesos distintos.** Si la web cae o se reinicia, el control sigue. El motor es el único que habla con los dispositivos: la API solo escribe una orden en la base de datos y el motor la valida y ejecuta.

| Carpeta | Responsabilidad | Puede importar | Fase |
|---|---|---|---|
| `core/` | Tipos, unidades, catálogos y puertos | nada | 1 **[hecho]** |
| `database/` | Esquema, migraciones, datos iniciales | core | 1 **[hecho]** |
| `backend/` | API REST, permisos, motor de control | todos | 1, 2, 7 y 8 **[hecho]** |
| `models/` | Integrador, registro de sistemas, cinética, métodos numéricos y ecuaciones biofísicas | core | 2 **[hecho]**, biología ampliada en 5 |
| `experiments/` | Barridos de parámetros reproducibles desde Python | core, models, simulation, automation, intelligence, iot | 2 **[hecho]** |
| `simulation/` | Integrador, tiempo sintético, sensores virtuales, gemelo | core, models, automation | 2 y 7 **[hecho]** |
| `iot/` | Pasarelas a dispositivos y control de calidad | core | 2 **[hecho]**; MQTT en 9 |
| `automation/` | Controladores, consignas, seguridad, recomendaciones | core | 4 **[hecho]** |
| `intelligence/` | Evaluación de modelos aprendidos; ML con datos reales | core, models | 7 **[evaluación hecha]**, ML pendiente |
| `frontend/` | Interfaz | API | 3 **[hecho]** |

`core/` e `intelligence/` no estaban en la lista original. El primero evita dependencias circulares; el segundo separa el ML de las ecuaciones de `models/`, que se confundirían. Un test comprueba estas reglas de importación **[hecho]**. Los contratos están en [`ports.py`](../core/biosphere/core/ports.py).

La simulación importa `automation` para que el escenario B del gemelo use el controlador real y no una imitación. `iot` no importa `simulation`: el motor inyecta el invernadero virtual como una `DeviceGateway` más.

## 5. Modelo de datos

```mermaid
erDiagram
  greenhouse ||--o{ sensor : contiene
  greenhouse ||--o{ actuator : contiene
  greenhouse ||--o{ crop_cycle : aloja
  greenhouse ||--o{ weather_observation : registra
  greenhouse |o--o{ event : genera
  crop ||--o{ crop_cycle : define
  sensor ||--o{ sensor_reading : produce
  actuator ||--o{ actuator_state : recorre
  actuator ||--o{ actuator_command : recibe
```

Estas diez tablas existen y están migradas **[hecho]**. La segunda migración añade cinco más
**[hecho]**: `app_user` (con rol), `alert` (con índice único parcial que impide dos alertas abiertas
iguales), `engine_state` (latido y estado del motor, que permite reanudar sin recalcular),
`estimate` (salidas de modelo, con `source` limitado a `estimated` o `predicted`) y `resource_usage`
(consumos por hora). El resto llega con la fase que lo use:

| Fase | Tablas |
|---|---|
| 6 | `model_version`, `anomaly` persistida |
| 9 | `weather_forecast`, `satellite_observation` |

Las recomendaciones y los escenarios del gemelo **no** se persisten: se calculan al vuelo desde el
estado actual, así que guardarlos solo serviría para que envejecieran.

Garantías impuestas por la propia base de datos **[hecho]**:

- `sensor_reading.source` solo admite `measured` o `simulated`; no admite NaN ni infinitos.
- Una lectura sin valor debe tener calidad `bad`.
- Toda orden caduca, y una orden aplicada debe registrar el nivel realmente aplicado.
- Un solo ciclo de cultivo activo por invernadero.

Los datos iniciales añaden otra: un perfil de cultivo publicado no cambia; se publica una versión nueva.

El último valor, la última actualización y el estado de un sensor **se calculan** a partir de las lecturas. Un sensor es obsoleto si su última lectura supera tres intervalos de medición. Las horas de marcha y los kWh se integran desde `actuator_state`.

**Volumen:** con el muestreo actual (15 s en las variables rápidas, 60 s en las lentas) diez sensores
generan unas 50.000 lecturas al día por invernadero. PostgreSQL lo asume; TimescaleDB aporta
compresión y agregados cuando crezca. Las consultas de serie agregan por intervalo según el periodo
pedido, nunca devuelven el crudo de 30 días.

## 6. Procedencia

| Etiqueta | Significado | Dónde vive | En la interfaz |
|---|---|---|---|
| `measured` | Sensor físico | `sensor_reading` | Línea continua |
| `simulated` | Sensor virtual | `sensor_reading` | Línea continua y aviso permanente «SIMULADO» |
| `estimated` | Estado actual según un modelo | tablas de modelos | Línea discontinua |
| `predicted` | Futuro según un modelo | tablas de modelos | Línea discontinua con banda de incertidumbre |

`Reading` y `Estimate` son tipos distintos, no uno con etiqueta **[hecho]**.

## 7. Control

Ciclo del motor cada 5 s **[hecho]**: clima → avanzar el invernadero virtual → medir → validar
calidad → decidir → supervisar → aplicar → registrar. Al arrancar por primera vez calcula el
histórico configurado (14 días por omisión) con paso de 60 s; si se reanuda, continúa desde
`engine_state` y rellena solo el hueco.

**Un único proceso actúa.** El motor toma un cerrojo de aviso de PostgreSQL, de modo que dos motores
no pueden mandar sobre el mismo invernadero. La API nunca acciona un equipo: escribe la orden como
pendiente y responde 202; si el motor lleva más de 30 s sin latido, responde 503.

| Variable | Método | Por qué |
|---|---|---|
| Calefacción | PI con antisaturación | Actuador modulante, proceso lento de primer orden (τ ≈ 50 min cerrado), ruido que desaconseja la derivada |
| Ventanas y ventiladores | Banda proporcional por etapas | La ganancia depende de `T_int − T_ext`: se anula e incluso cambia de signo, y un PID de ganancia fija se vuelve inestable |
| Refrigeración evaporativa | Histéresis y límite de humedad | Última etapa, con eficacia variable |
| Riego | Regla: agotamiento permitido, radiación acumulada y fracción de drenaje | Válvula todo o nada; el sustrato integra. Candidato a control predictivo |
| EC y pH | Pulsos proporcionales con espera de mezcla | Hay tiempo muerto; el pH es logarítmico y su ganancia cambia con el tampón |
| Iluminación | Regla por déficit de integral diaria de luz | El objetivo es diario, no instantáneo |

**Modos.** MANUAL: órdenes del usuario. ASSISTED: el controlador propone (`proposed`) y el usuario aprueba. AUTOMATIC: se aplican sin aprobación. Los tres pasan por el supervisor.

**Prioridad:** seguridad > manual > automático > optimizador.

**Interbloqueos mínimos:**

- Calefacción y refrigeración nunca a la vez; calefacción con ventanas abiertas solo para deshumidificar y con tope.
- Ventanas limitadas con viento fuerte.
- Riego bloqueado con depósito bajo, y tope de litros por hora y día.
- Ácido y nutrientes nunca a la vez; dosis máxima por hora; dosificar exige una lectura reciente y válida.
- Tiempo mínimo entre cambios para cada equipo.

**Fallo de sensor.** Lectura mala u obsoleta: se congela el lazo afectado, se pasa a un valor seguro por actuador (riego, dosificación y calefacción a 0; ventilación a un mínimo) y se genera una alerta. Si el motor se detiene, los equipos físicos deberán volver por sí mismos a posición segura (perro guardián en el microcontrolador).

**Paso a HARDWARE.** Hoy la aplicación se niega a arrancar en ese modo **[hecho]**. Se habilitará cuando existan supervisor probado, confirmación de estado por el dispositivo, parada de emergencia física y activación explícita de un administrador.

## 8. API

Prefijo `/api/v1`, documentación automática en `/docs`. Abiertos: `/health` y `/ready`. Todo lo
demás exige sesión **[hecho]**.

| Grupo | Recursos |
|---|---|
| Sesión | `/auth/login`, `/auth/logout`, `/auth/me` |
| Catálogo | `/catalog/variables`, `/catalog/actuators`, `/crops`, `/crops/{slug}` |
| Instalación | `/greenhouses`, `/greenhouses/{id}`, `/snapshot`, `/series`, `/estimates`, `/activity`, `/usage`, `/statistics`, `/export.csv` |
| Operación | `/commands`, `/commands/{id}/approve`, `/reject`, `/control`, `/control/mode`, `/control/settings`, `/alerts`, `/alerts/{id}/acknowledge` |
| Modelos | `/models`, `/projection`, `/anomalies`, `/recommendations`, `/twin`, `/optimise` |
| Administración | `/users`, `/sensors/{id}`, `/actuators/{id}`, `/cycles` |

La sesión viaja en una cookie `HttpOnly` con `SameSite=Strict` y firma HS256 de 12 h; el frontend
reexpone la API en su propio origen para que la cookie no cruce dominios. Cinco intentos fallidos de
contraseña por usuario y minuto devuelven 429. Las operaciones costosas (proyección, optimización,
gemelo) comparten un semáforo de dos ejecuciones simultáneas.

**Acceso:** tres roles **[hecho]**. `viewer` lee, `operator` da órdenes y aprueba, `admin` configura.
El rol se relee de la base de datos en cada petición, no se confía al contenido del testigo. Compose
solo expone los puertos en `127.0.0.1`.

## 9. Flujos de usuario

1. **Vigilar:** Overview → alerta → variable en Live Monitoring → evidencia → acción.
2. **Actuar en asistido:** recomendación con evidencia → aprobar o rechazar con motivo → resultado registrado.
3. **Experimentar:** Digital Twin → partir del estado actual o de uno propio → escenarios A y B → comparar agua, kWh, crecimiento, estrés y coste.
4. **Cambiar de cultivo:** cerrar ciclo (con cosecha pesada) → elegir perfil → reglas y modelos adoptan sus rangos.
5. **Analizar:** Analytics → periodo → estadísticas → exportar.

**Diseño visual **[hecho]**.** Fondo claro, texto casi negro, verde funcional y ámbar o rojo apagado
para avisos; densidad de instrumento, tablas antes que tarjetas, tipografía editorial para los
títulos y cifras tabulares. El color saturado se reserva a las alarmas, como en los SCADA de alto
rendimiento. La procedencia es visible siempre: línea discontinua para las estimaciones y aviso
permanente de instalación simulada.

## 10. Riesgos

| Riesgo | Efecto | Respuesta |
|---|---|---|
| Parámetros sin calibrar | Cifras plausibles pero no exactas | Evidencia por parámetro; calibración con [AGC-2019] en la Fase 5; mostrar la limitación |
| Circularidad del ML | Métricas brillantes y falsas | Datos reales, separación por compartimento y tiempo, comparación con un modelo trivial |
| El conjunto real solo cubre tomate cherry en Países Bajos | No generaliza a pimiento, lechuga ni Almería | Declararlo en la ficha de cada modelo; lechuga y pimiento quedan en modelo mecanicista |
| Rigidez numérica con mucha ventilación | Inestabilidad | RK4 a 60 s, con límite de estabilidad ≈ 140 s a 70 renovaciones/h; test de convergencia |
| Coste de simular | Optimización lenta | 30 días tardan unos 2 s en Python puro; si la búsqueda lo exige, se compila con Numba |
| Confundir simulación y realidad | Decisiones peligrosas | Apartados 6 y 7 |
| Alcance muy grande | Fases a medias | Criterio de salida ejecutable por fase |
| Satélite | Un píxel de 10 m no resuelve un invernadero de 200 m², y la cubierta altera la señal | Módulo opcional para el entorno, no para el cultivo interior |

## Contrato de pasarela de dispositivo

En [`iot/gateway.py`](../iot/biosphere/iot/gateway.py), con una pasarela simulada al lado en [`iot/simulated.py`](../iot/biosphere/iot/simulated.py), escrito antes de que exista hardware para
que la fase 5 implemente una interfaz ya probada y no una inventada con la placa delante.

**La regla que da forma al módulo:** `apply` no acepta una orden, acepta una `AuthorisedCommand`, y
ese tipo solo lo puede construir el guardián. Quien tenga una orden en la mano no puede mandarla a
un equipo: le falta el tipo. «Ninguna orden llega a un dispositivo sin validar» deja de ser una
norma que recordar y pasa a ser algo que el programa no sabe hacer.

| Capa | Qué sabe | Qué comprueba |
|---|---|---|
| Supervisor (`automation/safety.py`) | El proceso | Interbloqueos, límites de riego, incompatibilidades |
| Guardián (`iot/gateway.py`) | El dispositivo | Caducidad, enlace vivo, tiempo mínimo entre órdenes, confirmación, parada |

La segunda capa no se fía de la primera a propósito: una pasarela que confía en quien la llama
falla el día que alguien escribe otro programa que la llama.

Lo que el guardián rechaza: órdenes caducadas o fechadas en el futuro, enlace caído, equipo en
parada, órdenes que no sean la posición segura cuando el enlace no confirma estado, y cambios de
estado antes del tiempo mínimo del equipo. Los equipos que no modulan reciben 0 o 1, nunca un valor
intermedio interpretado por cada pasarela a su manera. Una orden aceptada **no** está ejecutada
hasta que el equipo lo confirma; las que no confirman a tiempo salen en `overdue()` y quien llama
debe llevarlas a posición segura.

**El modo hardware sigue bloqueado por construcción:** el guardián en modo `hardware` no se
construye sin las tres condiciones de la especificación (confirmación de estado por el dispositivo,
parada de emergencia física y activación explícita de un administrador), y dice cuáles faltan.

**El motor pasa por aquí** desde la subfase 5.1, también en modo simulado: `_set_level` construye
una orden, la manda por el guardián y solo da el nivel por aplicado cuando la pasarela lo confirma.
Lo que recibe el invernadero virtual es lo confirmado, no lo pedido.

El orden importa: **primero el equipo, después el registro**. Si la pasarela rechaza la orden de un
usuario, en la base de datos queda como rechazada, con el motivo entre sus notas, y el motivo
aparece en la actividad de la aplicación. Al revés se anotaría como aplicada una orden que nunca
llegó a mover nada, que es exactamente la clase de mentira que este proyecto no admite.

### Enlace MQTT

En [`iot/mqtt.py`](../iot/biosphere/iot/mqtt.py). No es un camino nuevo: es otra implementación del
mismo contrato, así que el guardián comprueba lo mismo que antes. Cuatro temas por instalación y
ninguno más:

```
biosphere/<instalación>/actuador/<id>/orden     el programa manda aquí
biosphere/<instalación>/actuador/<id>/estado    el equipo dice qué ha hecho (retenido)
biosphere/<instalación>/estado                  el equipo dice si está vivo (retenido, con testamento)
biosphere/<instalación>/supervisor              el lazo de control dice que sigue vivo (latido)
```

| Decisión | Por qué |
|---|---|
| Las órdenes van con QoS 1 y **sin retener** | Una orden retenida se reentregaría al reconectar el equipo, que ejecutaría una orden vieja creyéndola nueva: así es como un riego se dispara a las tres de la mañana |
| El estado **sí** se retiene | Un programa que arranca necesita saber en qué posición está cada equipo antes de tocar nada |
| QoS 1, no 0 | Con 0 la orden «llega si llega». A cambio, una orden puede llegar dos veces: por eso lleva identificador y el equipo debe ser idempotente |
| El equipo deja testamento (*last will*) | La muerte del enlace la anuncia el intermediario, no la adivina el programa por el silencio |
| El latido lo manda el lazo de control, no un hilo aparte | Las órdenes solo salen cuando cambia un nivel: sin latido, la placa apagaría un equipo sano. Y un hilo aparte seguiría latiendo con el control colgado, que es lo que hay que detectar |
| Ir a la posición segura no caduca | Pararse no es actuar con información vieja: la parada se obedece aunque llegue tarde o sin fecha |
| Suscripción y «conectado» en **cada** conexión | El intermediario olvida la sesión, y el testamento deja «desconectado» retenido hasta que alguien lo desmiente |
| Por omisión, modo `hardware` | Una pasarela de red no puede saber qué hay al otro lado, así que supone que hay equipo real. Declarar `simulated` es un acto consciente de quien monta un banco de pruebas |

Lo que llega del equipo no se cree sin mirar: un mensaje que no es JSON, sin la clave esperada o con
un nivel imposible se **cuenta** en `discarded` y se descarta, y el último estado bueno sigue siendo
el bueno. Un contador que sube es un equipo que falla.

**Lo que esta pasarela no puede hacer.** `halt` publica la posición segura, pero con el enlace caído
el mensaje no llega: lo declara con un error en lugar de dar la parada por hecha. Una parada de
emergencia de verdad es un cable, no un mensaje, y por eso el modo hardware exige una parada física.

**Todavía no se usa en la aplicación:** el motor crea una pasarela simulada. Elegir la pasarela por
configuración, con su autorización, está **pendiente**. Ese día el motor tendrá que llamar a
`heartbeat()` en cada vuelta y comparar sus niveles con los que confirma el equipo, porque la placa
puede haberse puesto segura por su cuenta.

### Historial de calibración

La tabla `sensor_calibration` guarda cada comparación contra un patrón: fecha, valor del patrón, lo
que leyó el sensor, **qué patrón se usó**, quién la hizo y con qué intervalo. No se borra ni se
corrige: si una calibración estuvo mal hecha, se añade la siguiente. Por eso no hay columna de
«válida»; lo que hubo, hubo.

| Endpoint | Quién | Qué da |
|---|---|---|
| `GET /api/v1/sensors/{id}/calibrations` | cualquier usuario | El historial completo, el más reciente primero |
| `POST /api/v1/sensors/{id}/calibrations` | operador | Añade una comparación; queda registrada con su nombre en la actividad |
| `GET /api/v1/greenhouses/{gid}/calibration` | cualquier usuario | Estado de todos los sensores: última, días transcurridos, vencimiento, corrección, deriva y error esperado |

Los puntos del mismo día cuentan como **una sola** calibración, porque eso es lo que son: una sesión
con varios patrones. El estado publica `gain: null` cuando solo hubo un patrón, y `applies: false`
cuando el invernadero está en modo simulado.

**Todavía no se usa en el frontend:** la pantalla de dispositivos no muestra el estado de calibración
ni permite registrar una. Queda declarado como pendiente.

### El lado del equipo, y el camino al modo hardware

En [`iot/device.py`](../iot/biosphere/iot/device.py) está el programa que corre en la placa: escucha
órdenes, mueve el equipo y publica lo que ha hecho. Está en Python para poder probarlo contra un
intermediario real; [`firmware/`](../firmware/) tiene el mismo programa en C++ para ESP32, **sin
compilar y sin probar**, y así lo declara su README.

Los interbloqueos del equipo no son los del servidor, y existen porque son los únicos que siguen
funcionando cuando el servidor ya no está:

| Interbloqueo local | Qué evita |
|---|---|
| Nivel recortado al máximo declarado del equipo | Que una orden de 1,0 queme una bomba que solo admite 0,6 |
| Orden caducada rechazada | Que una orden atascada en la red llegue media hora tarde y se ejecute |
| Tiempo máximo de marcha continua | Que un fallo del supervisor deje una válvula abierta indefinidamente |
| Perro guardián del enlace | Que el equipo siga como estaba cuando ya no hay nadie al otro lado |

**El modo hardware sigue bloqueado, y no hay botón para activarlo.** El guardián exige tres cosas
para dejarse construir en ese modo, y la aplicación no las ofrece a propósito: un interruptor en la
interfaz aparentaría una capacidad que todavía no existe. Para activarlo cuando haya equipo:

1. Parada de emergencia **física**, en serie con la alimentación de los equipos, probada
   desconectándolos de verdad. Es un cable; ningún mensaje la sustituye.
2. Firmware compilado y cargado, con los tres interbloqueos comprobados sobre un LED antes de tocar
   un relé (el procedimiento está en [`firmware/README.md`](../firmware/README.md)).
3. Confirmación de estado funcionando: el equipo publica lo que hace y el supervisor solo da por
   aplicado lo que el equipo confirma.
4. Calibración de cada instrumento registrada, porque en modo hardware un sensor sin calibrar genera
   aviso y sus datos no son defendibles.
5. Activación explícita de un administrador, registrada, con el invernadero en modo manual y una
   persona delante.

Hasta que los cinco puntos existan, `DeviceMode.SIMULATED` es el único modo que el programa admite.

## Cola de trabajos

Un barrido de doscientos escenarios tarda minutos: no cabe en el tiempo de una petición web, y por
eso el gemelo admite dos escenarios como máximo. La cola quita ese techo. La API escribe una fila en
la tabla `job` y responde con su identificador; el navegador consulta el estado cuando quiere.

| Pieza | Dónde | Qué hace |
|---|---|---|
| Tabla `job` | `database/schema.py` | La cola. Estado, intentos, arrendamiento, resultado y error |
| Primitivas | `database/queue.py` | Encolar, reclamar, latir, terminar, fallar, recuperar |
| Ejecutor | `backend/worker.py` | Proceso que coge trabajos y los calcula. Se pueden tener varios |
| API | `POST /api/v1/jobs`, `GET /api/v1/jobs/{id}`, `GET /api/v1/queue` | Encolar y consultar |

**Las dos garantías, y de dónde salen.**

1. *No se ejecuta dos veces a la vez.* El reclamo es un `UPDATE` cuya subconsulta selecciona con
   `FOR UPDATE SKIP LOCKED`: el primer ejecutor bloquea la fila y el segundo la **salta** en lugar de
   esperarla, así que coge la siguiente y nadie se queda parado. Lo da PostgreSQL, no el cuidado del
   programador.
2. *Sobrevive a la caída de su ejecutor.* El reclamo deja un arrendamiento de 120 s que el ejecutor
   renueva cada 30 mientras trabaja. Si el proceso muere, nadie lo renueva, vence, y
   `recover_expired` devuelve el trabajo a la cola. Un trabajo que ya agotó sus intentos no vuelve:
   si cada reclamo mata al ejecutor, repetirlo sin fin solo multiplica el daño.

**Lo que no garantiza.** Que un trabajo se ejecute una sola vez *en total*. Un ejecutor puede
terminar el cálculo y morir antes de guardarlo, y entonces el trabajo se repite. Que repetirlo sea
inofensivo es responsabilidad de cada tipo de trabajo: los dos que hay son cálculos deterministas que
escriben su resultado de una vez.

**El ejecutor no manda sobre la instalación.** Solo calcula y escribe en `job`. Un trabajo que
necesitara mover un equipo tendría que pasar por el motor y por el supervisor de seguridad, como
cualquier otra orden; no hay atajo.

## La puerta de los textos

Cualquier texto que la aplicación muestre sobre el estado de una instalación pasa por
`biosphere.intelligence.narrative`. El módulo no redacta: define qué se puede afirmar (un `Brief` de
hechos con valor, unidad, procedencia y origen) y comprueba que un texto no diga nada más
(`audit`) antes de dejarlo salir (`publish`).

Quien llena el brief con lo que hay en la base de datos es `biosphere.backend.explanation`, que vive
en el backend porque necesita sensores, estimaciones y recomendaciones, y la capa de inteligencia no
conoce ninguna de las tres.

El endpoint `GET /api/v1/greenhouses/{id}/explanation` devuelve el texto, los hechos que lo respaldan
y el aviso de procedencia. Con el motor parado devuelve `available: false` y ningún texto: un brief
sin hechos no autoriza a decir nada.
