# BIOSPHERE: arquitectura (Fase 1)

Estado: propuesta de diseño, pendiente de tu revisión. Lo que ya existe en código se indica como **[hecho]**.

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
| Fase 2 (simulador) antes que Fase 5 (modelos) | El simulador necesita los modelos | Ver [plan](03-plan-de-fases.md): la Fase 2 implementa clima, agua y sales; la 5 añade biología y calibración |
| ML entrenado con el simulador | Solo aprendería a imitar nuestras ecuaciones | Se entrena y valida con datos reales públicos [AGC-2019]; lo entrenado con simulación se etiqueta como prueba de software |

**Limitación asumida:** falta una malla de sombreo, habitual en clima mediterráneo. Es la primera ampliación recomendable.

## 3. Tecnologías

| Pieza | Elección | Motivo | Alternativa descartada |
|---|---|---|---|
| Núcleo | Python 3.12, FastAPI, Pydantic | Modelos, control y ML en un solo lenguaje, con API tipada | Node: obligaría a duplicar los modelos |
| Datos | PostgreSQL 16 + TimescaleDB opcional | SQL único para relaciones y series; el esquema funciona sin la extensión | InfluxDB: segundo almacén sin necesidad a esta escala |
| Acceso | SQLAlchemy 2, Alembic | Tipado y migraciones reproducibles | SQL a mano |
| Tiempo real | SSE | El flujo es servidor → cliente; las órdenes van por REST | WebSocket: bidireccional sin necesitarlo |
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
```

**API y motor son procesos distintos.** Si la web cae o se reinicia, el control sigue. El motor es el único que habla con los dispositivos: la API solo escribe una orden en la base de datos y el motor la valida y ejecuta.

| Carpeta | Responsabilidad | Puede importar | Fase |
|---|---|---|---|
| `core/` | Tipos, unidades, catálogos y puertos | nada | 1 **[hecho]** |
| `database/` | Esquema, migraciones, datos iniciales | core | 1 **[hecho]** |
| `backend/` | API REST, permisos, SSE | todos | 1 **[base hecha]** |
| `models/` | Ecuaciones biofísicas puras | core | 2 y 5 |
| `simulation/` | Integrador, tiempo sintético, sensores virtuales, gemelo | core, models, automation | 2 y 7 |
| `iot/` | Pasarelas a dispositivos | core | 2 |
| `automation/` | Controladores, reglas, seguridad | core | 4 |
| `intelligence/` | ML, anomalías, riesgos | core, models | 6 |
| `frontend/` | Interfaz | API | 3 |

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

Estas diez tablas existen y están migradas **[hecho]**. El resto llega con la fase que lo usa:

| Fase | Tablas |
|---|---|
| 2 | `app_user` |
| 4 | `automation_rule`, `alert` |
| 6 | `model_version`, `prediction`, `anomaly`, `recommendation` |
| 7 | `scenario`, `simulation_run`, `simulation_point` |
| 9 | `weather_forecast`, `satellite_observation` |

Garantías impuestas por la propia base de datos **[hecho]**:

- `sensor_reading.source` solo admite `measured` o `simulated`; no admite NaN ni infinitos.
- Una lectura sin valor debe tener calidad `bad`.
- Toda orden caduca, y una orden aplicada debe registrar el nivel realmente aplicado.
- Un solo ciclo de cultivo activo por invernadero.

Los datos iniciales añaden otra: un perfil de cultivo publicado no cambia; se publica una versión nueva.

El último valor, la última actualización y el estado de un sensor **se calculan** a partir de las lecturas. Un sensor es obsoleto si su última lectura supera tres intervalos de medición. Las horas de marcha y los kWh se integran desde `actuator_state`.

**Volumen:** diez sensores generan unas 8.600 lecturas al día (3,2 millones al año). PostgreSQL lo asume; TimescaleDB aporta compresión y agregados cuando crezca.

## 6. Procedencia

| Etiqueta | Significado | Dónde vive | En la interfaz |
|---|---|---|---|
| `measured` | Sensor físico | `sensor_reading` | Línea continua |
| `simulated` | Sensor virtual | `sensor_reading` | Línea continua y aviso permanente «SIMULADO» |
| `estimated` | Estado actual según un modelo | tablas de modelos | Línea discontinua |
| `predicted` | Futuro según un modelo | tablas de modelos | Línea discontinua con banda de incertidumbre |

`Reading` y `Estimate` son tipos distintos, no uno con etiqueta **[hecho]**.

## 7. Control

Ciclo del motor cada 60 s: leer → validar calidad → decidir → supervisar → aplicar → registrar.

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

Prefijo `/api/v1`, documentación automática en `/docs`. Disponible **[hecho]**: `/health`, `/ready`, `/catalog/variables`, `/catalog/actuators`, `/crops`, `/crops/{slug}`.

| Fase | Recursos previstos |
|---|---|
| 2 | `/auth/token`, `/greenhouses/{id}`, `/sensors`, `/sensors/{id}/readings`, `/actuators`, `/stream` |
| 4 | `/commands`, `/commands/{id}/approval`, `/control-mode`, `/rules`, `/alerts` |
| 6 | `/models`, `/predictions`, `/anomalies`, `/recommendations` |
| 7 y 8 | `/scenarios`, `/simulations`, `/simulations/compare`, `/optimizations` |

**Acceso:** tres roles. `viewer` lee, `operator` da órdenes y aprueba, `admin` configura. Entra en la Fase 2, antes del primer endpoint de escritura. Los actuales son de solo lectura y Compose solo los expone en `127.0.0.1`.

## 9. Flujos de usuario

1. **Vigilar:** Overview → alerta → variable en Live Monitoring → evidencia → acción.
2. **Actuar en asistido:** recomendación con evidencia → aprobar o rechazar con motivo → resultado registrado.
3. **Experimentar:** Digital Twin → partir del estado actual o de uno propio → escenarios A y B → comparar agua, kWh, crecimiento, estrés y coste.
4. **Cambiar de cultivo:** cerrar ciclo (con cosecha pesada) → elegir perfil → reglas y modelos adoptan sus rangos.
5. **Analizar:** Analytics → periodo → estadísticas → exportar.

**Diseño visual (Fase 3).** Fondo claro, azul oscuro y verde científico, densidad de instrumento, sin tarjetas decorativas. El color saturado se reserva a las alarmas, como en los SCADA de alto rendimiento.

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
