# Decisiones técnicas y científicas

Cada decisión con su motivo, su alternativa descartada y su fecha. Si una decisión se revierte, se
añade una entrada nueva en lugar de borrar la anterior.

## D-01 · Un solo modelo para simular y para el gemelo
*Diciembre 2026.* El invernadero virtual, las proyecciones y el gemelo ejecutan exactamente las
mismas ecuaciones. **Alternativa descartada:** un modelo «rápido» para el gemelo, que habría hecho
imposible comparar escenarios con el histórico. **Consecuencia:** cualquier error del modelo se ve
en todas partes, que es lo correcto.

## D-02 · Medida y predicción son tipos distintos
*Diciembre 2026.* `Reading` y `Estimate` son clases separadas, con tablas y restricciones propias.
**Alternativa descartada:** un campo `source` en una sola tabla, que tarde o temprano se consulta
sin filtrar y convierte una predicción en un dato.

## D-03 · La API no acciona equipos
*Diciembre 2026.* La API escribe órdenes pendientes; el motor, proceso aparte con cerrojo de aviso
en PostgreSQL, las valida y ejecuta. **Motivo:** si la web se reinicia, el control sigue; y hay un
solo punto por el que pasa todo lo que mueve un equipo. **Coste aceptado:** una orden manual tarda
hasta un ciclo (5 s) en aplicarse.

## D-04 · Sondeo en lugar de SSE
*Diciembre 2026.* El frontend consulta cada 5 s y pausa cuando la pestaña no está visible.
**Motivo:** con un ciclo de motor de 5 s no hay nada que ganar con un flujo abierto, y el sondeo
sobrevive a un reinicio de la API sin lógica de reconexión. **Se revisará** si crece el número de
instalaciones simultáneas.

## D-05 · PostgreSQL con TimescaleDB opcional
*Diciembre 2026.* Un solo almacén para relaciones y series. El esquema funciona sin la extensión; si
está, se crean hipertablas. **Alternativa descartada:** InfluxDB, un segundo almacén sin necesidad a
esta escala.

## D-06 · El paso de integración se comprueba, no se adapta
*Diciembre 2026.* RK4 con paso fijo y rechazo del paso que supere el límite de estabilidad.
**Motivo:** un integrador adaptativo escondería el problema; aquí interesa que un paso imposible
falle. **Se revisará** en la subfase 2.3, donde los sistemas rígidos sí necesitarán métodos
implícitos.

## D-07 · El término latente no es opcional
*Diciembre 2026.* El balance térmico incluye la transpiración. **Evidencia:** omitirla sube el pico
sin control de 45,8 a 50,8 °C en la comprobación numérica. Corrige el planteamiento inicial.

## D-08 · El lux es informativo; los modelos usan PAR
*Diciembre 2026.* La conversión depende de la lámpara (unos 54 lux por µmol/m²/s con sol, unos 83
con sodio), así que mezclarlos produciría errores silenciosos [THIMIJAN-1983].

## D-09 · Aprendizaje automático solo con datos reales
*Diciembre 2026.* Entrenar con el simulador solo enseñaría a imitar nuestras ecuaciones. Lo
entrenado con simulación, si llega a existir, se etiquetará como prueba de software. **Consecuencia
visible:** dos fichas de `/models` aparecen como `pending`, sin versión.

## D-10 · Modo `hardware` bloqueado
*Diciembre 2026.* La aplicación se niega a arrancar en ese modo. Se desbloqueará con supervisor
probado, confirmación de estado desde el dispositivo, parada de emergencia física y activación
explícita de un administrador.

## D-11 · El motor genérico se extrae, no se reescribe
*Diciembre 2026.* `models/dynamics.py` nace sacando el integrador del invernadero, con un test que
exige resultados **idénticos cifra a cifra**. **Alternativa descartada:** diseñar un motor genérico
desde cero, que habría cambiado números sin que nadie supiera si para mejor.

## D-12 · Todo sistema registrado declara sus limitaciones
*Diciembre 2026.* El registro rechaza una ficha sin unidades, sin paso máximo o sin limitaciones.
**Motivo:** un modelo sin límites declarados se acaba usando fuera de su rango.

## D-13 · La bioinformática comparte infraestructura, no modelos
*Diciembre 2026.* Entra en el roadmap como módulo aislado. **Motivo:** no es un sistema dinámico;
unirla al motor de simulación empeoraría las dos partes. Corrige la recomendación anterior de
descartarla por completo: se mantiene, pero sin integración forzada.

## D-14 · El laboratorio experimental va antes que el hardware
*Diciembre 2026.* Cambio de orden respecto al plan propuesto. **Motivo:** el laboratorio virtual no
requiere comprar nada y sirve para diseñar los experimentos que luego justifican el hardware.

## D-15 · La validación es por sistema, no una fase final
*Diciembre 2026.* Cada modelo se valida al terminarlo; la fase 15 queda para plataforma y
despliegue. **Motivo:** un modelo sin validar que alimenta otras cuatro fases propaga su error.

## D-16 · El constructor visual empieza por un formato declarativo
*Diciembre 2026.* Primero un YAML de compartimentos y flujos que compile a sistema ejecutable con
comprobación de unidades; el lienzo nodal, después. **Motivo:** el valor está en el compilador.

## D-17 · Sin integración continua en este repositorio
*Diciembre 2026.* Añadirla tocaría la configuración de otro proyecto que vive en el mismo
repositorio. Se resolverá al mover BIOSPHERE a repositorio propio.

## D-18 · Dos formas de integrar, cada una para lo suyo
*Diciembre 2026.* El motor en tiempo real sigue con RK4 de paso fijo (`dynamics`); los estudios fuera
de línea usan SciPy (`numerics`), con control de error y métodos implícitos. **Alternativa
descartada:** escribir un método implícito propio, trabajo ya resuelto y probado en SciPy. **Coste:**
dos dependencias más, NumPy y SciPy.

## D-19 · Un gemelo se declara en datos, no en código

Cada sistema podría traer su propio código de «qué sensores tiene». Con cuatro sistemas eso son
cuatro asimilaciones de datos distintas que mantener. El descriptor (`models/twin.py`) separa lo que
es físico y vive en código —cómo avanza el sistema, qué magnitudes expone— de lo que es de la
instalación y vive en un YAML: qué sensores hay, con qué ruido y a qué ritmo.

El precio es que cada sistema debe implementar un `SystemDriver`. Es poco: el biorreactor son
cuarenta líneas que ya existían repartidas. A cambio, la asimilación de la 4.2 se escribe una vez.

## D-20 · El paso fijo comprueba la física; el paso variable es para horizontes largos

Un paso estable no es un paso exacto. El límite del biorreactor estaba en el borde de estabilidad de
RK4 y devolvía oxígeno por encima de la saturación, o negativo, sin ningún aviso. Dos cambios: el
límite baja a un cuarto de la constante de tiempo del oxígeno, y `step` comprueba el dominio físico
del resultado y lanza un error en lugar de devolverlo.

Los *drivers* de los gemelos usan el integrador de paso variable, no RK4 fijo: es más exacto y más
barato cuando el intervalo pedido es largo. El paso fijo se queda para el motor que avanza al ritmo
del reloj, donde el intervalo lo marca el reloj y no el método.

## D-21 · Filtro de conjunto, no filtro extendido

El filtro de Kalman extendido necesita la derivada del modelo respecto al estado. Hay un jacobiano
numérico en `numerics.py`, así que sería posible, pero habría que calcularlo en cada paso para cada
sistema y la no linealidad de los modelos biológicos lo haría poco fiable justo donde importa (cerca
de las saturaciones, que es donde el cultivo pasa de crecer a no crecer).

El filtro de conjunto usa el modelo como caja negra: lo único que pide es poder avanzarlo. Eso es
exactamente lo que ya promete `SystemDriver`, así que el mismo filtro vale para cualquier sistema
presente o futuro. El precio es el coste (una integración por miembro y paso) y que la covarianza
estimada con pocos miembros se queda corta, lo que se compensa con inflación declarada.

## D-22 · Las órdenes no se retienen; el estado sí

MQTT permite marcar un mensaje como retenido: el intermediario se lo entrega a quien se suscriba
después. Aplicado a una orden, eso significa que un equipo que se reconecta recibe la última orden
que se dio, sin fecha y sin contexto, y la ejecuta. Es el camino más corto a que un riego se dispare
solo de madrugada. Las órdenes van sin retener y con QoS 1.

El estado es justo lo contrario: un programa que arranca necesita saber en qué posición está cada
equipo **antes** de mandar nada, y preguntarlo supondría un protocolo de interrogación que el
retenido ya resuelve. Por eso el estado se retiene y las órdenes no.

Consecuencia aceptada: con QoS 1 una orden puede entregarse dos veces. Lleva identificador para que
el equipo pueda distinguir una repetición de una orden nueva.

## D-23 · Los tests de MQTT usan un intermediario de verdad

Se podría simular el intermediario y probar la pasarela contra un doble. No se hace: el valor de
estos tests está justo en lo que un doble no reproduce (qué sobrevive a una reconexión, qué pasa
cuando un cliente muere sin despedirse, cómo se comporta el retenido entre pruebas). Los tests
levantan mosquitto en un puerto libre; si no está instalado, se saltan y lo dicen.

## D-24 · Un punto de patrón no da una ganancia

Con una sola comparación se puede corregir el cero y nada más. Muchos programas de laboratorio
ajustan igualmente una recta por el origen y publican una ganancia que nadie ha medido. Aquí el tipo
lo impide: `gain` vale 1, `single_point` es verdadero y la API publica `gain: null`, que se lee como
«no hay dato» y no como «vale uno».

## D-25 · Un instrumento vencido avisa, no descarta

Sería más estricto invalidar las lecturas de un sensor cuya calibración ha vencido. No se hace: el
instrumento sigue midiendo, y lo que se ha perdido no es el dato sino la posibilidad de defenderlo.
El aviso dice cuántos días lleva y la cifra de error esperado permite decidir si ese dato sirve para
lo que se quiere usar. Invalidar sería tirar información real por un trámite administrativo.

## D-26 · En modo simulado no se avisa de calibraciones

Un sensor simulado no deriva ni se ensucia. Avisar de que «nunca se ha calibrado» sería un aviso
inventado sobre un instrumento que no existe, y el panel se llenaría de advertencias falsas el primer
día. El aviso solo existe en modo `hardware`; el estado de calibración sí se publica siempre, con
`applies: false`, para que se vea la diferencia en vez de ocultarla.

## D-27 · El agente del equipo se escribe dos veces, en Python y en C++

Un ESP32 no ejecuta Python, así que el firmware tiene que ser C++. Pero un firmware de C++ sin placa
no se puede probar, y escribir solo eso habría dejado el protocolo sin verificar hasta que llegara el
hardware. El agente de Python habla exactamente el mismo protocolo y se prueba contra un intermediario
real: de ahí salen comprobadas las reglas que importan (orden caducada, máximo de la placa, marcha
continua, perro guardián). La duplicación es deliberada y el coste está acotado, porque son unas
doscientas líneas que cambian poco. Lo que no se hace es dar el C++ por bueno: está declarado sin
compilar y sin probar.

## D-28 · No hay botón para activar el modo hardware

Sería fácil añadir un interruptor en la interfaz. No se añade: aparentaría una capacidad que todavía
no existe, que es justo lo que el proyecto prohíbe. El camino está escrito en ARCHITECTURE.md y pasa
por una parada de emergencia física instalada y probada; mientras no exista, `SIMULATED` es el único
modo que el programa admite.

## D-29 · El análisis promedia por unidad experimental antes de comparar

Podría aceptarse una lista plana de medidas y dejar al usuario la responsabilidad de agregar. No se
hace: `analyse` exige saber en qué unidad se tomó cada dato, y promedia dentro de cada unidad antes
de contar nada. La pseudorreplicación es el error más extendido en el trabajo de invernadero, y es
mucho más barato impedirlo en el tipo que detectarlo al revisar un informe. Las dos cifras,
unidades y submuestras, se publican juntas para que la diferencia se vea.

## D-30 · La potencia se calcula con la t no central

La aproximación normal que aparece en casi todos los manuales ($z_{1-\alpha/2}+z_{1-\beta}$) se
queda corta justo donde se usa un invernadero experimental: con pocas unidades. Se resuelve con la t
no central, que es la distribución real del contraste, y el resultado se comprobó contra valores de
tabla conocidos (16 unidades por grupo, $1{,}0\sigma$; 64 unidades, $0{,}5\sigma$).

## D-31 · Revisión de seguridad del enlace con el equipo

La primera versión de 5.2 y 5.4 pasaba sus tests y tenía fallos que solo aparecieron al leer juntos
los dos lados. La parada de emergencia salía sin fecha de caducidad y el agente la descartaba por
incompleta: los tests de la pasarela usaban un equipo de mentira que obedecía todo, y ninguno
probaba la parada contra el agente real. El cierre de una válvula por marcha continua dejaba sin
perro guardián a los demás canales. Un `NaN` llegaba a la placa. Tras una caída del enlace nadie se
resuscribía. Y no había latido, así que un nivel estable habría acabado en apagado.

Regla que queda: **toda orden de seguridad se prueba con el supervisor y el agente reales a la vez**.
Un doble que obedece siempre no puede demostrar que el equipo obedece.

## D-32 · Revisión científica de los modelos: cinco errores corregidos

Una lectura de los cuatro modelos buscando errores de física, no de programación, encontró cinco. Los
cinco pasaban todos los tests, y tres de ellos **tenían un test que los daba explícitamente por
buenos**. Se corrigen aquí y se deja constancia de cómo se colaron.

| Dónde | Qué estaba mal | Cuánto |
|---|---|---|
| `wastewater.py` | La biomasa formada se descontaba de la DQO consumida en kilos de sólidos, no en su DQO equivalente (1,42 kg DQO/kg SSV) | Sobreestimaba la demanda de oxígeno un **39 %**, el mayor gasto de una depuradora |
| `greenhouse.py` | La condensación en la cubierta quitaba vapor del aire pero no le devolvía su calor latente | **86 W/m²** en una noche húmeda: la deriva pasaba de −22 a −12 °C/h |
| `bioreactor.py` | El sustrato de mantenimiento se consumía sin pedir oxígeno | La demanda real de un cultivo denso es mayor; se oxida entero a CO₂ |
| `bioreactor.py` | El paso fijo admitido seguía siendo inexacto con poca aireación | **15,8 %** de error en el oxígeno con kLa = 20 1/h |
| `hydraulics.py` | Un depósito lleno daba por rebosado todo el caudal de entrada, no el exceso | Un depósito estable aparecía vaciándose |

**Por qué los tests no los vieron.** Tres patrones, y los tres se repiten en cualquier proyecto:

1. **El test comprobaba el código, no la física.** El del depósito afirmaba el resultado erróneo
   (`rebose = 0,5` cuando lo correcto es 0,3) porque se escribió leyendo la implementación.
2. **El intervalo era tan ancho que cabía el error.** El de estequiometría aceptaba de 1,0 a 1,5 kg
   O₂/kg DQO y el valor equivocado caía dentro, en 1,22. Ahora la cifra se justifica a partir de la
   estequiometría declarada, y no solo contra un intervalo.
3. **El caso que fallaba no estaba cubierto.** El test de regresión «no cambia ni un dígito» usaba un
   día seco, donde no hay condensación, así que un cambio de 86 W/m² lo dejaba intacto. Se añadió el
   caso húmedo.

**Lo que se hace distinto a partir de ahora.** Un test de un modelo no vale si solo comprueba que el
número no se mueve: tiene que poder deducirse de una estequiometría, de un balance o de un resultado
analítico. Y un límite de paso se fija comprobando convergencia, no estabilidad: «no estalla» y «es
correcto» son cosas distintas, y esta es la segunda vez que ese mismo límite se queda corto.

## D-33 · La integral del PI de calefacción se recorta, no se congela

La regla de libro para la saturación del integrador es congelar la integración mientras la salida
está saturada y el error empuja en esa misma dirección. Aquí tenía un efecto perverso, porque la
integral además está recortada a [0, 1], el mismo intervalo que el actuador: un día caluroso la
dejaba clavada en 1,0 y **no había ninguna condición que permitiera descargarla**. Con el
invernadero justo en la consigna el error valía cero, pero la orden salía al 100 %. En lazo cerrado
sobre el modelo, el invernadero se estabilizaba **un grado por encima de la consigna, de forma
permanente**, que es exactamente el error estacionario que un PI existe para eliminar.

Se integra siempre y se recorta la integral a [0, 1]. Ese recorte ya es el antisaturación que hacía
falta —no puede desbordarse— y además la deja bajar. Comprobado en lazo cerrado: la integral
cargada se descarga en media hora, el sobrepaso se queda en 0,8 °C y la temperatura vuelve a la
consigna. El test que lo fija está en `tests/test_automation.py`.

## D-34 · La cola vive en PostgreSQL, no en un servicio de colas

Lo normal para esto es Redis, RabbitMQ o Celery. Aquí la cola es una tabla.

**Por qué.** Ya hay una base de datos transaccional en el camino de todos los datos, y PostgreSQL
trae lo que hace falta: `FOR UPDATE SKIP LOCKED` para repartir sin que dos ejecutores se pisen, y
transacciones para que encolar un trabajo y el cambio que lo motiva se confirmen juntos o no se
confirme ninguno. Un segundo sistema traería su propia disponibilidad, su copia de seguridad, su
despliegue y la posibilidad de que la cola y la base de datos discrepen. A esta escala, decenas de
trabajos al día y cálculos de minutos, eso cuesta más de lo que resuelve.

**Cuándo dejaría de valer.** Con miles de trabajos por segundo, la contención sobre la tabla y el
coste del `vacuum` se notarían, y entonces sí tocaría un sistema dedicado. No es el caso, y
construirlo ahora sería prepararse para un problema que no se tiene.

**Lo que se pierde.** No hay entrega push: los ejecutores preguntan cada dos segundos. Para trabajos
de minutos, dos segundos de latencia no son nada. Si algún día importaran, `LISTEN`/`NOTIFY` lo
resuelve sin cambiar la tabla.

## D-35 · El reclamo se confirma antes de calcular

Se puede reclamar un trabajo y calcularlo dentro de la misma transacción. Tiene un atractivo
evidente: si el proceso muere, PostgreSQL aborta la transacción y el reclamo se deshace solo, sin
arrendamiento ni recuperación ninguna.

No se hace, por dos razones. Una transacción abierta durante todo el cálculo —minutos— bloquea la
limpieza de versiones antiguas de la tabla y mantiene una conexión ocupada sin hacer nada. Y, sobre
todo, un trabajo que se deshace solo no deja rastro: nadie sabría que se intentó, cuántas veces ni
con qué ejecutor, que es justo lo que hace falta cuando un trabajo tumba al ejecutor una y otra vez.
Se confirma el reclamo, se cuenta el intento y el arrendamiento hace su trabajo.

Dos detalles que costaron una vuelta:

- **En JSONB, el `None` de Python no es el NULL de SQL.** Se guarda como el `null` de JSON, que
  satisface `IS NOT NULL`. La restricción «un trabajo hecho tiene resultado» saltaba al fallar un
  trabajo, porque su resultado vacío contaba como presente. Hay que pedir el NULL de SQL
  explícitamente.
- **Terminar exige seguir siendo el dueño.** `finish` y `heartbeat` llevan el nombre del ejecutor en
  el `WHERE`. Sin eso, el caso peor es silencioso: el ejecutor se queda parado, otro recoge el
  trabajo, el primero vuelve en sí y escribe su resultado encima del ajeno.

## D-36 · Lo primero de `intelligence/` no es un modelo, es la forma de juzgarlo

La carpeta de ML lleva seis fases vacía. Lo primero que se mete en ella no es un predictor: es el
módulo que decide si un predictor sirve. El orden no es casual.

Un modelo es fácil de ajustar y fácil de presentar bien. Dos decisiones bastan para que un modelo
inútil parezca bueno, y las dos son las que se toman antes de mirar ningún resultado: cómo se parten
los datos y contra qué se compara. Si el marco de evaluación se escribe **después** del modelo, se
escribe sabiendo qué números salen, y entonces ya no es un juez.

Por eso `evaluation.py` impone tres cosas y no se puede esquivar ninguna:

1. **La división es temporal y con hueco.** No hay opción de reparto aleatorio: no está
   implementada. Medido en este invernadero, a 24 h vista el reparto aleatorio invierte el veredicto
   (SCIENTIFIC_MODELS.md, apartado 23).
2. **Sin referencia no hay veredicto.** `evaluate` falla si no se le dan referencias triviales. No
   emite un veredicto optimista por defecto: no emite ninguno.
3. **Hay que batirlas todas.** `useful` exige superar por un 5 % a cada referencia. Ganar a la floja
   y callar la dura es la forma más común de publicar un modelo que no sirve.

El módulo recibe **las predicciones ya calculadas**, nunca el modelo. Así no puede tocar el
entrenamiento ni mirar el tramo de prueba antes de tiempo, ni aunque alguien se lo pida.

**Primer resultado, publicado aunque sea desigual.** Una regresión lineal sobre la temperatura
interior, la exterior, la radiación y la hora del día: a 1 h quita el 53 % del error de la
persistencia, a 6 h el 33 % del de la climatología, y a 24 h es un **17 % peor que repetir la última
lectura**. Ese último número es la prueba de que el marco funciona: un modelo que no sirve sale
marcado como que no sirve, y la ficha lo dice en su veredicto.

## D-37 · El detector de averías se calibra y se reajusta, y las dos cosas se miden

La detección de anomalías es el sitio donde más fácil es publicar algo que no funciona, porque el
fallo no se ve: un detector mal calibrado da alarmas que nadie mira, y uno demasiado prudente no da
ninguna y parece que todo va bien. Las dos cosas se ven igual desde fuera: una pantalla tranquila.

Por eso el módulo obliga a medir dos números antes de usarlo, y la ficha los publica juntos:

- **Falsas alarmas al mes**, medidas en un tramo sano **distinto** del de calibración. La del tramo de
  calibración es el ajuste, no el comportamiento.
- **Retardo de detección** para cada avería inyectada. Detectarlo todo tarde no es detectar.

`Audit.usable` exige las dos cosas a la vez: no más de diez falsas alarmas al mes y al menos una
avería detectada en menos de un día. Un detector que cumpla solo una mitad no sirve.

**Por qué no un modelo más complicado.** La reconstrucción es una regresión lineal de seis
coeficientes. Con ella, el residuo es de 0,79 °C sobre una variable que oscila 9 °C, y el detector
pilla las cuatro averías que el control por sensor no ve. Un modelo con más capacidad bajaría el
residuo, pero el cuello de botella no es ese: es la autocorrelación del residuo, que obliga a un
umbral veinte veces mayor que el de libro. Mientras eso mande, afinar el modelo no mejora la
detección. Si algún día se cambia, la comparación ya está: hay que batir estos retardos con la misma
tasa de falsas alarmas.

**Lo que no cubre.** No dice *qué* sensor miente cuando hay varios implicados: dice que la relación
se ha roto. Aislar el culpable pide reconstruir cada variable desde las demás y comparar residuos, y
eso no se publica hasta poder medir con qué acierto lo hace.

## D-38 · La predicción de cosecha se construye, se mide y no se publica

La fase pedía predicción de cosecha. Lo que se entrega es el **procedimiento** de evaluarla, no un
predictor en la aplicación, y la razón está medida: con el manejo fijo, dos temporadas simuladas con
tiempo distinto difieren un 1,7 %. Dentro del simulador la cosecha es casi una función del estado y
del manejo, así que una regresión la recupera y el error sale pequeño por construcción. Enseñar ese
número en una pantalla, al lado de una cifra de cosecha, sería dar por validado lo que no lo está.

Lo que sí se publica, porque sirve el día que haya cosechas reales:

- `group_split`, que reparte temporadas enteras. El coste de no hacerlo está medido: 26 % de error
  escondido.
- Las dos referencias que hay que batir: la media de las temporadas anteriores y la regla de tres
  sobre la biomasa del día. La segunda es dura al final del ciclo y ninguna de las dos es gratis.
- El aviso de filas por coeficiente, para que un ajuste sin datos suficientes no pase por bueno.

**Por qué no se entrena con las temporadas que el motor ya simula.** Sería fácil y daría una pantalla
con un número. Pero el motor simula con el mismo modelo que generaría los datos de entrenamiento, así
que el predictor aprendería a reproducir el simulador y la aplicación mostraría dos veces la misma
cuenta, una de ellas disfrazada de predicción. Mientras la procedencia sea `simulated`, la proyección
mecanicista ya da esa cifra, y la da con su modelo a la vista.

**Qué desbloquea esto.** El día que una instalación registre cosechas reales, la evaluación no hay que
inventarla: se cambian los datos y el veredicto sale solo. Si el modelo no bate a la regla de tres, se
dice.

## D-39 · El verificador se escribe antes que el redactor

La especificación dice que la IA generativa puede explicar resultados pero no inventar mediciones ni
decidir control. Confiar en que no lo haga no es una medida de seguridad: es una esperanza. La 7.4
convierte esa regla en una comprobación, y la comprobación se escribe **antes** que el redactor, no
después, porque un verificador hecho para aprobar los textos que ya existen no verifica nada.

La pieza separa **qué se puede decir** de **cómo se dice**:

- Un `Brief` es el conjunto cerrado de hechos afirmables. Cada uno trae valor, unidad, procedencia y
  origen —«sensor TA-01», «modelo de invernadero»—, porque una cifra sin origen no se puede discutir.
- `narrate()` redacta con plantillas: es lo que se usa hoy, y no tiene nada que inventar.
- `audit()` lee un texto **venga de donde venga** y señala cada cifra sin respaldo y cada orden.
- `publish()` es la puerta: sin auditoría limpia, el texto no sale. La redacción con plantillas pasa
  también por ella, para que la puerta se ejercite en cada ejecución en vez de quedarse como código
  muerto a la espera del día en que haya un modelo de lenguaje.

**Dos cosas se aprendieron construyéndolo, y las dos cambiaron el diseño.**

*Comparar solo el número deja pasar el cambio de unidad.* «0,42 L/m²/día» es una transpiración
razonable y «0,42 mm/h» es otra cosa, sin tocar un dígito. Ahora una cifra seguida de unidad conocida
tiene que coincidir en valor **y** en unidad, y el aviso distingue los dos casos.

*Buscar verbos sueltos da falsos positivos, y un verificador que molesta se apaga.* El texto que la
aplicación genera hoy contiene «la regla se activa cuando...», y la primera versión lo marcaba como
orden. En español muchas formas imperativas son también adjetivos, sustantivos o preposiciones
—«ventilación activa», «la humedad baja», «para evitar»—. La detección pasó a mirar la forma de la
frase: la primera palabra de cada oración y las construcciones de obligación («conviene que...»).

**Lo que esto no hace.** No comprueba que el texto sea cierto, sino que sus cifras salgan del brief y
que no mande nada. Un texto puede estar lleno de cifras correctas y decir una tontería: contra eso
están las reglas que arman el brief. Y no hay ningún modelo de lenguaje enchufado; cuando lo haya,
entrará por esta puerta o no entrará.

## D-40 · Primero se mira si falta una variable, y luego si hace falta un algoritmo

La fase pedía optimización bayesiana. Antes de escribirla se midió si ganaba a lo que ya había, y el
resultado reordenó el trabajo.

**Lo primero que apareció no fue un problema de algoritmo.** La rejilla de `projection.optimise`
movía el agotamiento de riego y **no miraba la ventilación**. Con el clima sintético del sitio en
abril, el recorrido del objetivo es de 0,138 al mover la ventilación y de 0,009 al mover el
agotamiento: quince veces menos. Cambiar una por otra mejora el mejor objetivo sin costar una
simulación más. Ningún algoritmo compensa una dimensión ausente, y buscar mejor en el espacio
equivocado es trabajar para nada.

**Lo segundo fue que afinar la rejilla no sirve.** De doce puntos a ciento cincuenta, el mejor
objetivo no se mueve (0,1355 los dos): el óptimo cae *entre* los nodos. Cualquier búsqueda sobre el
espacio continuo la supera, incluso la aleatoria con cuarenta simulaciones (0,1221).

**Y lo tercero, que la ventaja de guiarse es el coste, no la calidad.** La búsqueda guiada llega con
doce simulaciones (0,1232) a donde la aleatoria llega con cuarenta: un tercio del trabajo. Como cada
evaluación es una simulación de tres días, eso es la diferencia entre un trabajo de segundos y uno de
minutos. Y lo que decide a la larga es cómo crece cada método: una rejilla crece como una potencia
del número de consignas; la búsqueda guiada, con el presupuesto que se le dé.

**Qué se quedó y qué no.**

- La rejilla **no se sustituye**: da doce estrategias con nombre, comparables de un vistazo, y eso
  es lo que se enseña. Solo se cambió qué consigna mueve.
- La búsqueda fina vive en la cola de trabajos, no en la API: son veinte simulaciones más, y en la
  cola hay tiempo.
- No entra ninguna dependencia nueva. El proceso gaussiano son unas líneas de numpy y `scipy.stats`,
  que ya estaban.
- El objetivo se fija contra una referencia de crecimiento **constante**, la de las consignas
  actuales. Con la referencia móvil que usaba la rejilla, el valor de un punto dependía de con quién
  se le comparase, y entonces no es una función: dos búsquedas del mismo espacio daban valores
  distintos para el mismo punto, y comparar métodos dejaba de significar nada.

**Lo que no se hizo, y por qué.** Control predictivo, que iba en la misma línea del plan. Un
controlador predictivo resuelve esta misma optimización **en cada paso de control**, con el modelo
como restricción, y eso solo tiene sentido cuando el modelo acierta a ese horizonte. La 7.1 midió
que a 24 h el modelo aprendido es un 17 % peor que repetir la lectura de ayer. Mientras eso siga así,
un controlador predictivo optimizaría sobre una predicción que no se sostiene.

## D-41 · Visión: se construye la cadena de medida, no un clasificador

El plan ponía aquí visión artificial, «biomasa y área foliar antes que enfermedades». Ese orden es
deliberado y se respeta: una enfermedad mal diagnosticada por una foto hace más daño que no
diagnosticarla, y un clasificador de enfermedades entrenado con imágenes sintéticas aprendería a
reconocer el generador. Lo mismo que pasó con la cosecha en la 7.3.

Lo que sí se puede construir y validar sin una cámara es la **cadena de medida**: de píxeles a
cobertura, y de cobertura a área foliar. Generar imágenes con la cobertura conocida por construcción
y comprobar si el algoritmo la recupera es una comprobación legítima del algoritmo —la pregunta es si
cuenta bien lo que hay en la imagen—, y la segunda mitad, la inversión de la ley de extinción, es
física que no depende de ninguna imagen.

**Tres decisiones que salieron de medir.**

*El techo del índice de área foliar no es una advertencia, es un `None`.* Por encima del 94 % de
cobertura la inversión amplifica tanto que la cifra hablaría del umbral de segmentación y no del
cultivo. Documentarlo y devolver el número igualmente sería confiar en que alguien lea la
documentación en el momento justo.

*La incertidumbre sale del parámetro que nadie puede justificar.* El umbral que separa hoja de suelo
es arbitrario y mueve el resultado un 17 % entre extremos razonables. En vez de elegir uno y callar,
se mide con el umbral desplazado y la diferencia se publica como incertidumbre.

*Un umbral puesto a ojo no detecta nada.* El aviso de desenfoque se escribió con un valor inventado
y no saltaba con una imagen que sobreestimaba la cobertura un 28 %. Midiendo: las fotos nítidas dan
entre 0,079 y 0,097 de gradiente medio, y basta un desenfoque de un píxel para bajar a 0,023. El
umbral quedó en 0,05, y **depende de la cámara**: cuenta bordes por píxel, así que hay que
recalibrarlo con fotos nítidas de la instalación.

**Lo que no cubre, y está en un test para que nadie lo suponga.** Un alga en el sustrato sube la
cobertura un 9 % y no deja ninguna huella en la imagen. Los avisos detectan lo que se puede ver en
la foto; lo que exige saber qué hay en el sustrato, no.

**Qué haría falta para que esto entrase en la aplicación.** Una cámara, y una calibración destructiva
contra planímetro para saber el error de verdad. Hasta entonces no hay endpoint ni pantalla: la
pieza existe, está medida en lo que se puede medir, y lo dice.

## D-42 · El frontend empieza a tener tests, y aparecieron seis defectos

3.398 líneas de interfaz sin un solo test eran la deuda más grande del proyecto, y estaba declarada
en PROGRESS.md desde hace varias fases. Al revisar las dos piezas con lógica de verdad —el formato de
cifras y el cliente de la API— salieron seis defectos, todos del mismo tipo: **dar por supuesto que
el dato que llega es el que se esperaba**.

| Qué se escribía | Qué se ve | Por qué importa |
|---|---|---|
| `percent(NaN)` | `— %` | Parece una medida, con su unidad y todo |
| `signed(NaN)` | `−—` | Parece un número negativo sin valor |
| `time("basura")` | `Invalid Date` | Ni es una hora ni está en español |
| Error sin `detail` | `undefined` | La palabra, literal, en pantalla |
| Error de validación | JSON crudo con `loc` y `type` | Ilegible para una persona |
| Sondeo solapado | Datos viejos | Una respuesta lenta pisaba a una posterior |

Los tres primeros son la misma regla de siempre vista en la interfaz: **un hueco de datos no se
disfraza de medida**. Los dos de error son parte de la interfaz tanto como una gráfica, y el último
es una condición de carrera real: `useResource` solo descartaba la respuesta al desmontar el
componente, así que con dos sondeos en vuelo mandaba el que contestase último y no el que se pidió
después. Se arregla con un número de orden por petición.

**Sin dependencias nuevas.** Node 22 ejecuta TypeScript quitando los tipos, y trae `node --test`, así
que los tests corren con `npm test` sin instalar nada. Eso obligó a un cambio pequeño: `ApiError`
declara su campo a mano en vez de usar un parámetro de constructor con modificador, que es sintaxis
que Node no puede borrar. El fichero queda siendo TypeScript «borrable», que además es lo portable.

**Una sospecha que resultó falsa, y se comprueba sola.** Pensé que mezclar el más ASCII con el menos
tipográfico desalineaba las columnas de cifras. Lo medí renderizando Inter en Chromium: los dos
miden exactamente 23,36 px a 40 px de cuerpo, y el que desalinearía es el guion ASCII, con 13,33. La
elección original era correcta, y ahora hay un test que lo fija para que nadie «lo arregle».

**Lo que sigue sin test.** El arreglo de la carrera del sondeo no lo cubre ninguna prueba: es un hook
de React y probarlo exige montarlo. Y las once pantallas siguen sin tocar. Las dos cosas van juntas
en la siguiente tanda, con el navegador contra la aplicación de verdad.

## D-43 · Las pantallas, en un navegador de verdad, y un test que casi no probaba nada

Las once pantallas no tenían ninguna prueba. Ahora hay trece, con Chromium contra la API de verdad,
y no comprueban que «la página carga», que no dice nada. Comprueban tres cosas:

- **Que ninguna pantalla revienta al dibujarse.** Cualquier error de consola o excepción de React
  hace fallar el test, en las once.
- **Que ninguna enseña un hueco de datos disfrazado de valor.** La lista de prohibidos es
  `undefined`, `NaN`, `Invalid Date`, `[object Object]`, `— %` y `−—`: los mismos defectos de D-42,
  vistos desde el otro lado, por si vuelven por otro camino.
- **Que sin sesión no se ve nada**, pantalla por pantalla, y que una contraseña equivocada lo dice.

**Un defecto encontrado al escribirlos.** Los campos del formulario de acceso no tenían atributo
`name`, lo que estropea el autorrellenado y los gestores de contraseñas. Se añadió. Los tests buscan
los campos **por su etiqueta** y no por el selector, así que si un campo deja de ser alcanzable por
su nombre visible —que es un problema de accesibilidad real— la prueba se entera.

**Y un error propio, del tipo peor.** El test de la carrera del sondeo, que es justo lo que D-42
dejó sin cubrir, pasaba. También pasaba **con el arreglo quitado**: no probaba nada. El motivo es
que el sondeo vuelve a pedir a los diez segundos, y esa tercera respuesta corregía el estado un
instante antes de que el test mirase la pantalla. Se arregló dejando sin contestar de la tercera
petición en adelante y mirando en el segundo ocho, entre que vuelve la vieja y nada más la tapa.
Comprobado en los dos sentidos: **falla sin el arreglo y pasa con él**, que es la única forma de
saber que una prueba sirve para algo.

Esto vale como aviso general: una prueba en verde no demuestra nada hasta que se la ha visto fallar
por el motivo que dice vigilar.

**Playwright y su navegador vienen con la máquina**, no se instalan aquí; se declaran en
`devDependencies` porque el test los necesita, y se cargan con `createRequire` porque Node los
encuentra por la vía de CommonJS y no por la de módulos. Los tests de lógica (`npm test`) no
necesitan nada y corren siempre; los de pantalla (`npm run test:e2e`) necesitan la aplicación
levantada, y si no responde lo dicen en vez de fingir que pasan.

## D-44 · Tres huecos del supervisor de seguridad, medidos antes de taparlos

El supervisor es la última palabra sobre cualquier orden y estaba en la lista de pendientes de
revisar. Revisándolo con las reglas del proyecto en la mano —ninguna orden peligrosa sin
validaciones, límites e interbloqueos— salieron tres cosas, de muy distinta gravedad.

**1. La bomba de ácido no tenía ni tope ni atadura, y la de nutrientes sí.** Medido: con un pH leído
de 8,5 el supervisor autorizaba dosificar ácido a tope, **también con el riego parado**. Los
nutrientes llevaban desde el principio la regla «solo se dosifica mientras se riega», que además les
daba de rebote el tope diario del riego; el ácido no tenía ninguna de las dos.

Importa porque un pH de 8,5 en agua dura no llama la atención: mirando solo la lectura, el supervisor
no puede distinguir una sonda atascada de un agua que de verdad hay que corregir. Lo que sí puede es
contar cuánto lleva dosificando. Ahora las dos bombas van atadas al riego —sin circulación se
dosifica a ciegas, porque lo que mide la sonda no es lo que hay donde cae el ácido— y las dos llevan
tope diario.

**El tope no es un número nuevo.** Son los 8.400 s que tarda el riego en gastar su propio tope de
14 L/m² al caudal nominal de goteo: como solo se dosifica regando, ese es el tiempo máximo que el
sistema puede estar dosificando en un día si todo funciona. Se cuenta en tiempo de bomba y no en
litros a propósito: la ficha de los dosificadores declara su potencia eléctrica, no su caudal, y
poner un caudal aquí sería inventárselo.

**2. No se forzaba ventilación con calor extremo, y sí sin lectura.** El supervisor abría al 20 %
cuando no sabía la temperatura, y con 45 °C medidos y la ventana cerrada no hacía nada. La
justificación de diseño sería que el supervisor limita y no manda, pero ya mandaba en un caso: la
incoherencia era esa, no lo otro. Por encima de 40 °C se fuerza un 30 % de apertura. Los límites de
viento se aplican después y lo recortan al 10 % con rachas de más de 15 m/s, porque una racha fuerte
con la ventana abierta rompe la estructura y eso también es una pérdida; está comprobado con un test.

**3. El tope diario de riego solo impide empezar, no recorta lo que está en curso.** Medido antes de
tocar nada: con el paso de 60 s del motor y el caudal nominal, el exceso máximo es **0,1 L/m², el
0,7 % del tope**. No merece arreglo, merece quedar medido y con test, para que no crezca sin que
nadie se entere si algún día cambia el paso del motor.

**Y algo que estaba bien y se queda.** Si al contexto le falta el estado actual de un actuador, el
supervisor levanta `KeyError` en vez de suponer que está parado. Suponerlo sería decidir con un dato
inventado. Ahora hay un test que lo fija como decisión y no como accidente.

**Los cinco tests nuevos se comprobaron en los dos sentidos:** fallan con los arreglos quitados y
pasan con ellos. Después de la prueba decorativa de D-43, esto pasa a ser el procedimiento.

## D-45 · La promesa central, probada de extremo a extremo

«Nunca ejecutes órdenes físicas sin autorización y validaciones de seguridad» es la regla que manda
sobre todas las demás, y hasta ahora se comprobaba por partes: que el supervisor sabe recortar una
orden, y que la API deja la orden pendiente sin actuar. Faltaba el camino entero.

Ahora hay un test en el que un operador pide calefacción a tope en un invernadero que está a 36 °C,
y se comprueba que la orden **queda registrada tal como se pidió**, que **el equipo no se mueve**, y
que el motivo —«Temperatura interior de 35 °C o más»— **llega hasta la base de datos**, que es lo
que después lee una persona. Comprobado con el supervisor puenteado en el motor: el test se entera.

**Dos cosas que se aprendieron escribiéndolo.**

*Un rechazo no es un cero.* En una orden rechazada `applied_level` queda en `None` y no en `0.0`.
No se movió nada, que no es lo mismo que haberlo movido a cero, y la diferencia importa para quien
lea el registro después.

*El simulador no se deja forzar, y eso está bien.* Puesto el aire a 36 °C y dejado correr veinte
minutos, el invernadero se enfría solo hasta 29 °C. Es lo que debe hacer, así que el test mantiene
la condición paso a paso en vez de fingir que el calor se queda quieto. El primer intento, además,
no probaba lo que decía: sin lecturas frescas el supervisor bloquea la calefacción igual, pero por
no saber la temperatura, y el test habría pasado por el motivo equivocado.

**Y el tope de dosificación, al reiniciar.** Un tope diario que se olvida cuando el proceso se cae y
vuelve no es un tope. Hay test de que el contador va y vuelve del estado guardado, y de que un
estado escrito por una versión anterior, sin ese campo, se reanuda en vez de romperse.

## D-47 · Ventilar para secar miraba la humedad equivocada

Siguiendo con la revisión de los lazos de control: la regla de deshumidificación abría la ventana
cuando la humedad relativa de dentro pasaba de la consigna, **sin mirar el aire de fuera**, aunque
el dato ya le llegaba al controlador y no lo usaba.

La humedad relativa no sirve para decidir esto. Lo que se intercambia al abrir es vapor, y el vapor
va de donde hay más a donde hay menos en términos absolutos:

| Dentro | Fuera | Vapor dentro | Vapor fuera | Abrir |
|---|---|---|---|---|
| 25 °C, 88 % | 12 °C, 70 % | 20,2 g/m³ | 7,5 g/m³ | seca |
| 25 °C, 88 % | 30 °C, 80 % | 20,2 g/m³ | 24,2 g/m³ | **moja más** |
| 25 °C, 88 % | 28 °C, 95 % | 20,2 g/m³ | 25,8 g/m³ | **moja más** |
| 25 °C, 88 % | 35 °C, 40 % | 20,2 g/m³ | 15,8 g/m³ | seca |

En un día cálido y húmedo abría igual y metía cuatro gramos de agua por metro cúbico en lugar de
sacarlos.

**El sesgo del margen es deliberado, y va a favor de abrir.** Solo se renuncia a ventilar cuando
fuera hay *claramente* más vapor, no cuando la diferencia cabe en el error de la sonda —con ±3 % de
humedad relativa a 25 °C son 0,69 g/m³—. Dejar la humedad alta alimenta el hongo, mientras que
meter unas décimas de gramo no le hace nada al cultivo: ante la duda se ventila.

**Un test que ya existía hizo su trabajo.** El primer intento no tenía histéresis en esa comparación
y `test_humid_night_opens_window_without_chattering` cazó el parpadeo al instante: en su escenario
el vapor de dentro (10,90 g/m³) y el de fuera (10,68) casi coinciden, y la ventana se abría y se
cerraba 39 veces en 40 pasos. El segundo intento, con el margen al revés, dejaba de ventilar en ese
mismo caso dudoso, y el test lo cazó también.

**`psychrometrics` se mueve de `models` a `core`.** Es física pura, sin más dependencia que `math`,
y `automation` solo puede importar `core`. Antes que debilitar las reglas de dependencia o duplicar
la fórmula —dos copias de una ecuación se desincronizan—, el módulo pasa a donde le corresponde:
junto a las variables y los actuadores, que también son vocabulario común. Siete ficheros actualizan
el import; los tests dicen que el movimiento no cambió nada más.

## D-46 · La interfaz escondía la mitad del motivo

(Publicado en el commit anterior; la ficha se escribe aquí.)

La pantalla de automatización enseñaba **solo la primera nota** de cada equipo. El supervisor
encadena límites y el que manda suele ser el último: con 45 °C y una racha de 18 m/s apunta
«Ventilación forzada: 40 °C o más» y «Viento superior a 15 m/s», y la ventana acaba al 10 %. Se
leía que la ventilación estaba forzada mientras se veía la ventana casi cerrada, y **el motivo que
explica la contradicción era justo el que no se veía**. Ahora se enseñan todas.

El test inyecta los dos motivos en la respuesta en vez de provocarlos en el simulador: lo que se
comprueba es que la interfaz no esconde lo que la API sí le da, y eso no depende de la física.

**El formulario de siembra admitía lo que la API rechaza:** una densidad de 0 o de 99 plantas por
m². La API valida el rango y contesta 422, así que nunca llegó a crearse nada incorrecto, pero el
usuario recibía el mensaje de Pydantic, en inglés y con el nombre interno del campo, en una
aplicación que está entera en español. Comprobar el mismo rango en el cliente **no sustituye a la
validación del servidor: la evita.**

## D-48 · El controlador creía haber dosificado lo que el supervisor le cortó

Siguiendo con los lazos: el de pH dosifica ácido en pulsos de hasta cinco minutos separados por
media hora, para que la solución se mezcle antes de volver a medir. El contador del pulso avanzaba
con lo que el controlador **pedía**, no con lo que llegaba a la bomba.

Esos dos números no son el mismo. El supervisor puede cortar la dosificación —sin riego no se
dosifica, y desde D-44 hay tope diario—, y entonces el controlador agotaba su pulso contra una
bomba parada y se iba a descansar media hora convencido de haber corregido un pH que seguía alto.

**Medido con el sustrato empapado**, que es cuando no se riega: en cuarenta minutos el controlador
dio diez órdenes de dosificar, **se aplicaron cero**, y se quedaron 29 minutos de descanso
pendientes. El pH no se movió y el lazo estaba esperando a que hiciera efecto algo que nunca
ocurrió.

El arreglo es pequeño porque el dato ya estaba a mano: `decide` recibe los niveles actuales de los
actuadores, que son justamente lo aplicado. El pulso ahora cuenta esos. Si el supervisor mantiene
cortada la bomba, el controlador sigue pidiendo en vez de callarse, que es lo correcto: el pH
sigue alto y hay que corregirlo en cuanto se pueda.

Vale como patrón general: **un lazo que lleva estado interno no puede medirlo con sus propias
intenciones cuando hay alguien por encima que puede decir que no.**

## D-49 · El mismo fallo en el lazo de luz, y un número mágico de propina

Buscando en el lazo de iluminación el patrón de D-48 —estado interno medido con las propias
intenciones— estaba allí, igual. Para saber cuánta luz natural hay, el controlador resta de la
lectura lo que aportan sus lámparas; decidía ese descuento por lo que había ordenado, no por lo que
estaba encendido. Un corte del supervisor —el equipo desactivado, o los diez minutos mínimos entre
arranques que tiene la iluminación— le hacía restar una luz que no estaba ahí y creer el día más
oscuro de lo que era.

El test que lo vigila usa una lectura de 480 µmol/m²/s, elegida en la frontera: entera pasa del
umbral de 350 y no hacen falta lámparas; descontando los 150 que aportan, quedan 330 y sí hacen
falta. Así la decisión depende solo de si se descuenta o no.

**El 150 estaba escrito a mano.** Cuadra con los 60 W/m² eléctricos que declara la ficha del equipo
a 2,5 µmol/J, que es la eficacia típica de un LED hortícola, pero esa correspondencia no estaba en
ningún sitio: era una coincidencia documental. Ahora la aportación se calcula desde la potencia
declarada, con la eficacia como constante nombrada, y hay un test que ata las dos cifras. Si alguien
cambia las lámparas en la ficha, la estimación de luz natural se mueve con ellas en vez de quedarse
desfasada en silencio.

**Con esto se cierra la revisión de los lazos de control.** Resumen de lo que encontró: el de
calefacción ya estaba revisado (D-33), el de riego está bien planteado —histéresis, lavado de sales
por exceso de EC y restricción nocturna—, el de humedad decidía con la magnitud equivocada (D-47), y
el de pH y el de luz medían su estado interno con lo que pedían en vez de con lo que se aplicaba
(D-48 y este). Dos de los cinco tenían el mismo fallo de fondo, lo que sugiere mirarlo en cualquier
lazo que se añada: **si hay alguien por encima que puede decir que no, el estado se mide por lo
aplicado.**

## D-50 · La cosecha proyectada se extrapolaba a 119 días vista

Último punto de la revisión científica: la capa de proyección. Sus tres limitaciones estaban
declaradas y eran ciertas —la banda recoge solo la variación del tiempo, el tiempo es sintético, la
cosecha extrapola—, pero **ninguna decía cuánto**. «Extrapola» describe el método, no el error.

Medido contra simular el plazo entero con el mismo modelo: a 14 días el error va del −20 % en una
planta joven al +3 % en una hecha; a 30 días, del −38 % al +11 %; a 60, **del −64 % al +18 %**. El
signo cambia porque el crecimiento es sigmoide, así que no es un sesgo que se pueda corregir con un
factor. El apartado 30 de SCIENTIFIC_MODELS.md lo desarrolla.

**No era un caso teórico.** El invernadero de los datos iniciales tiene la cosecha a 119 días, y la
pantalla enseñaba una cifra extrapolada a ese plazo como «cosecha estimada». Lo descubrió el test de
la API al dejar de pasar: ese caso cae de lleno en la zona mala.

Ahora el campo es opcional y por encima de 14 días vale `None`, con el motivo y su cifra al lado. En
pantalla se lee «—» y debajo «Quedan 119 días y solo se extrapolan 14: ya a 30 días el error medido
va del −38 % al +11 %, y crece con el plazo». El primer texto que escribí decía «a ese plazo», que
se podía leer como si el −38 % fuera el error a 119 días; se corrigió al verlo en pantalla.

Es la misma decisión que en D-41 con el área foliar y la misma que llevó a no publicar el predictor
de cosecha de la 7.3: **el techo no es una advertencia en la documentación, es un hueco en la
interfaz con su motivo.** Un número con un 60 % de error se lee como una predicción.

**Con esto se cierra la revisión científica entera**: los cuatro modelos de proceso (D-32), el lazo
de calefacción (D-33), el supervisor de seguridad (D-44), los lazos de humedad, pH y luz (D-47 a
D-49) y la capa de proyección.

## D-51 · Ordenar un equipo a mano, probado en el navegador

Quedaba sin prueba de navegador el camino más delicado de la aplicación: que una persona ordene algo
a un equipo físico. Ahora hay un test que inicia sesión, pone el modo manual, pulsa el botón de un
equipo, lee el diálogo de confirmación y confirma.

Comprueba dos cosas que no son decoración. La primera, que el diálogo dice que la orden queda
registrada con el usuario y que **el supervisor de seguridad puede modificarla**: un operador que no
lee eso no entiende por qué su orden sale recortada, y es la advertencia que conecta la interfaz con
los límites de seguridad. La segunda, que la orden llega de verdad.

**La primera versión de esa segunda comprobación no probaba nada.** Buscaba la palabra «admin» en la
pantalla, y la cabecera lleva el usuario de la sesión siempre: pasaba igual sin haber ordenado nada.
Se vio comparando la pantalla antes y después de pulsar. Ahora cuenta las órdenes de origen
`user` antes y después, y exige exactamente una más.

Verificado en los dos sentidos, como manda el procedimiento: quitando el aviso del supervisor del
diálogo el test falla, y haciendo que «Confirmar» cierre el diálogo sin mandar la orden, también.

Es la segunda vez en esta revisión que un test que escribí pasaba sin comprobar nada (la otra fue la
carrera del sondeo, D-42). Las dos veces el fallo fue el mismo: **comprobar algo que ya era cierto
antes de la acción.**
