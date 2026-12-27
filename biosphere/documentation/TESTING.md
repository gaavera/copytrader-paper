# Estrategia de pruebas

Regla de fondo: **un test que solo comprueba que el código no revienta no sirve**. Lo que se prueba
son propiedades que deben cumplirse por física, por matemáticas o por seguridad.

## 1. Niveles

| Nivel | Qué comprueba | Dónde |
|---|---|---|
| Propiedades matemáticas | Cierre de balances, estados estacionarios analíticos, orden de convergencia, estabilidad | `tests/test_models.py`, `tests/test_dynamics.py`, `tests/test_kinetics.py` |
| Comportamiento físico | Calentar sube la temperatura; ventilar no enfría si fuera hace más calor; sustrato seco reduce transpiración | `tests/test_models.py` |
| Seguridad | Un test por interbloqueo; todo actuador queda siempre decidido; equipo deshabilitado nunca recibe orden | `tests/test_automation.py` |
| Control | Histéresis sin oscilación, lazo sin lectura válida no decide, iluminación que respeta la integral diaria | `tests/test_automation.py` |
| Regresión numérica | Una refactorización no cambia ni un dígito, en día seco **y** en noche con condensación | `tests/test_dynamics.py` |
| Integración con base de datos | Esquema, migraciones, siembra, restricciones | `tests/test_database.py` |
| Extremo a extremo del motor | Histórico, reanudación con hueco, órdenes, modos | `tests/test_engine.py` |
| API | Permisos por rol, separación medida/predicción, códigos de error | `tests/test_api.py` |
| Pasarela de dispositivo | Caducidad, enlace, confirmación, tiempo mínimo, parada, modo hardware bloqueado | `tests/test_gateway.py` |
| Calibración | Un punto no da ganancia, deriva solo con dos, vencimiento y error esperado | `tests/test_calibration.py` |
| Cadena completa con equipo | Orden recortada, caducada, válvula que se cierra sola, perro guardián | `tests/test_device.py` |
| Diseño experimental | Bloque completo, sorteo repetible, submuestras que no inflan, potencia de tabla | `tests/test_design.py` |
| Informe de experimento | Se niega a empezar sin potencia, huella reproducible, conclusión fiel al análisis | `tests/test_report.py` |
| Cola de trabajos | Cuatro **procesos** contra veinte trabajos sin solapes, y un ejecutor muerto con SIGKILL cuyo trabajo recoge otro | `tests/test_queue.py` |
| Ejecutor y su API | Barrido con su procedencia, petición inválida que no se reintenta, encolar sin calcular | `tests/test_worker.py` |
| Evaluación de modelos | El reparto aleatorio esconde error (medido), la climatología no mira el futuro, hay que batir todas las referencias, la destreza negativa se publica | `tests/test_evaluation.py` |
| Detección de averías | Pilla cuatro averías que el control por sensor no ve, un pico suelto no dispara, el reajuste mantiene válida la calibración | `tests/test_anomaly.py` |
| Anuncio de cosecha | Una temporada no cae en los dos lados, repartir filas al azar esconde error, el modelo por día necesita más temporadas que coeficientes | `tests/test_harvest_forecast.py` |
| Textos auditados | Ocho formas de inventar una cifra o dar una orden se cazan, cinco textos legítimos pasan, la propia redacción pasa su auditoría | `tests/test_narrative.py` |
| Búsqueda de consignas | Guiarse bate al azar con el mismo presupuesto, se gasta el presupuesto exacto, más de diez dimensiones se rechazan | `tests/test_optimisation.py` |
| Rejilla y ajuste fino | La rejilla mueve la consigna que pesa, el ajuste fino la mejora y publica su historial | `tests/test_projection.py` |
| Formato de la interfaz | Un hueco de datos no se disfraza de medida: ni «— %», ni «−—», ni «Invalid Date»; el menos tipográfico se queda | `frontend/tests/format.test.ts` |
| Errores de la API | Un error sin detalle no enseña «undefined», y la validación de FastAPI se lee como una frase | `frontend/tests/api.test.ts` |
| Motivos de seguridad en pantalla | Se ven todos los límites aplicados, no solo el primero, y el formulario de siembra no admite lo que la API rechaza | `frontend/tests/screens.test.ts` |
| Orden manual en el navegador | Confirmar un equipo pasa por el diálogo que nombra al supervisor y deja exactamente una orden de origen `user` | `frontend/tests/screens.test.ts` |
| Techo de la cosecha proyectada | Más allá de 14 días no se publica cifra sino el motivo con su error medido, y las limitaciones llevan números | `tests/test_projection.py` |
| Aportación de las lámparas | Solo se descuenta si estaban encendidas de verdad, y la cifra sale de la potencia declarada en la ficha del equipo | `tests/test_automation.py` |
| Pulso de ácido | El pulso cuenta lo que se dosificó y no lo que se pidió, así que un corte del supervisor no lo manda a descansar | `tests/test_automation.py` |
| Ventilar para secar | No se abre cuando el aire de fuera tiene más vapor, y la decisión no parpadea cuando dentro y fuera se cruzan | `tests/test_automation.py` |
| Orden peligrosa de extremo a extremo | Un operador pide calefacción a 36 °C: la orden se registra, el equipo no se mueve y el motivo llega a la base de datos | `tests/test_engine.py` |
| Topes del supervisor | El ácido va atado al riego y con tope diario, el calor extremo fuerza ventilación, el viento la recorta, y un contexto incompleto no decide | `tests/test_automation.py` |
| Pantallas en navegador | Las once se dibujan sin errores de consola, ninguna enseña un hueco disfrazado de valor, sin sesión no se ve nada y una respuesta lenta del sondeo no pisa a la posterior | `frontend/tests/screens.test.ts` |
| Cámara de dosel | Recupera la cobertura conocida, avisa de saturación y desenfoque, se niega a dar área foliar con el dosel cerrado, y el alga que no detecta está declarada | `tests/test_vision.py` |
| Oxígeno y balances | Estequiometría deducida, no un intervalo ancho; convergencia del paso, no estabilidad | `tests/test_wastewater.py`, `tests/test_bioreactor.py` |
| Enlace MQTT real | Órdenes sin retener, estado retenido, testamento del equipo, basura descartada | `tests/test_mqtt.py` |
| Gemelo y asimilación | Descriptor validado, mejora medida frente a simular a ciegas, bandas calibradas | `tests/test_twin.py`, `tests/test_assimilation.py`, `tests/test_forecast.py` |
| Arquitectura | Reglas de importación entre módulos y citas existentes en la bibliografía | `tests/test_architecture.py` |
| Diseño numérico | Balances y órdenes de magnitud en 30 días simulados | `documentation/validacion/comprobacion_diseno.py` |

El número de tests vigente está en [PROGRESS.md](PROGRESS.md).

## 2. Cómo se ejecuta

```bash
export BIOSPHERE_TEST_DATABASE_URL=postgresql+psycopg://usuario:clave@localhost:5432/biosphere_test
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy core models simulation iot automation database backend
uv run python documentation/validacion/comprobacion_diseno.py
cd frontend && npx tsc --noEmit && npx eslint . && npx next build
```

Los tests de base de datos **borran** el esquema de la base indicada, que debe terminar en `_test`.
Sin la variable, se omiten en lugar de fallar.

Los tests de MQTT levantan un **mosquitto de verdad** en un puerto libre (`sudo apt install mosquitto`)
y hablan por la red local con un equipo de mentira. No hay intermediario simulado: si mosquitto no
está instalado, los tests se saltan y lo dicen, en lugar de fingir una conexión que no existe.

## 3. Criterios de aceptación por tipo de módulo

**Antes de escribir un test de un modelo**, conviene saber cómo fallan: la revisión documentada en
D-32 encontró cinco errores de física que pasaban los tests, tres de ellos con un test que los daba
por buenos. Los tres motivos fueron: afirmar el resultado del código en vez del de la física, poner
un intervalo tan ancho que el error cabía dentro, y no cubrir el caso donde el término ausente
actúa. Un número en un test debe poder deducirse de una estequiometría, un balance o una solución
analítica; si no, no comprueba nada.

**Un modelo nuevo no se da por terminado sin:**

1. Balance de materia y de energía cerrado a error de redondeo.
2. Un resultado analítico reproducido por la simulación (estado estacionario, solución exacta de un
   caso límite) o, si no existe, un caso publicado con su cita.
3. Convergencia verificada: el resultado no cambia al reducir el paso.
4. Rango de validez declarado y comprobado: fuera de él, el modelo falla o avisa, no devuelve un
   número cualquiera.
5. Ficha con limitaciones y origen de los parámetros.

**Un controlador no se da por terminado sin:**

1. Test de no oscilación alrededor de su umbral.
2. Comportamiento definido cuando falta la lectura que necesita.
3. Un test por interbloqueo que lo afecte.

**Un modelo de aprendizaje automático no se dará por terminado sin:**

1. Partición temporal o por compartimento, nunca aleatoria sobre muestras correlacionadas.
2. Comparación contra una referencia trivial, publicada aunque salga perdiendo.
3. Ficha con datos de entrenamiento, fecha, métrica y limitaciones.

## 4. Lo que todavía no se prueba automáticamente

| Hueco | Consecuencia | Plan |
|---|---|---|
| Frontend sin tests | Las regresiones visuales y de flujo se detectan a ojo | Pruebas de extremo a extremo con Playwright en la fase de validación |
| Sin integración continua | Los tests dependen de ejecutarlos a mano | Se resuelve al mover el proyecto a repositorio propio |
| Migraciones sin test de reversión | Una bajada podría fallar sin avisar | Añadir `downgrade` en el test de base de datos |
| Rendimiento sin medir formalmente | Solo hay tiempos anotados a mano | Medición reproducible en la fase 15 |
