# Experimentos computacionales

Cómputo científico sin pasar por la interfaz ni por la base de datos: se ejecuta con Python y
escribe CSV.

```bash
uv run python -m biosphere.experiments.greenhouse_sensitivity
```

Cada ejecución deja dos archivos en `experiments/resultados/` (no versionados): los datos en CSV y
la procedencia en JSON, con fecha, semilla, número de casos y duración.

Para un experimento propio:

```python
from pathlib import Path
from biosphere.experiments import Sweep, save


def caso(p):  # función de módulo, no lambda, si se usan varios procesos
    return {"crecimiento": ...}  # salidas numéricas


resultado = Sweep("mi-experimento", caso, {"riego": [4, 6, 8]}).run(workers=4)
save(resultado, Path("experiments/resultados"))
```

## Resultado del ejemplo

36 casos de siete días en 10,6 s con cuatro procesos. Con control automático y sin límite de gasto
en calefacción, el crecimiento **baja** al subir la temperatura exterior: de 71,7 g MS/m² con 14 °C
fuera a 54,6 con 26 °C. El motivo está en los propios datos: a 14 °C el invernadero se calienta
hasta el óptimo gastando 4,2 kWh/m², mientras que a 26 °C acumula 41 h de estrés térmico porque
ventilar no basta para bajar de la temperatura exterior.

Es coherente, pero **no es una recomendación**: el experimento optimiza crecimiento ignorando lo
que cuesta la calefacción. Ese compromiso lo decide la búsqueda de consignas, que sí pondera coste.

## Biorreactor: ¿qué dilución conviene?

```bash
uv run python -m biosphere.experiments.bioreactor_modes
```

Veinticuatro quimiostatos hasta el estacionario. Con alimentación de 20 g/L, la dilución crítica
teórica es 0,381 1/h y la mayor productividad de producto, 2,69 g/L·h con D = 0,141 1/h y un 87 % de
conversión. Operar más rápido lava el cultivo; más despacio desaprovecha el reactor.

## ¿Cuánta incertidumbre hay que declarar?

```bash
uv run python -m biosphere.experiments.forecast_calibration
```

Treinta y seis casos: seis valores de ruido de proceso, con el modelo acertado y con el modelo
sesgado, tres semillas cada uno. Banda del 80 % a una hora vista, sobre la biomasa del fermentador.

| ruido/h | sesgado | cobertura | CRPS g/L | anchura |
|---|---|---|---|---|
| 0,01 | no | 0,21 | 0,230 | 0,078 |
| 0,06 | no | 0,69 | 0,138 | 0,364 |
| **0,10** | no | **0,90** | **0,134** | 0,599 |
| 0,25 | no | 0,98 | 0,234 | 1,636 |
| 0,10 | sí | 0,33 | 0,410 | 0,816 |
| 0,25 | sí | 0,67 | 0,441 | 2,293 |

Dos lecturas. Con el modelo acertado hay un valor que acierta la cobertura prometida **y** minimiza
el error de la distribución: declarar de menos engaña y declarar de más no mejora nada, solo ensancha.
Con el modelo sesgado, en cambio, ni ensanchando hasta el 25 % por hora se llega a la cobertura
prometida, y el CRPS no baja de 0,40: **un sesgo del modelo no se arregla declarando más
incertidumbre**. Eso se arregla corrigiendo el modelo, que es otro trabajo (fase 7).

## Ensayo de CO2: el ejemplo completo

`co2_trial.py` recorre el camino entero de un experimento, sin saltarse ningún paso:

1. **Pregunta.** ¿Enriquecer a 800 ppm aumenta la materia seca frente a los 420 ppm del aire?
2. **Piloto.** Cinco bloques para estimar la dispersión entre unidades: σ = 3,65 g MS/m².
3. **Tamaño.** Con esa σ hacen falta **21 bloques** para detectar 3,36 g MS/m² (el 5 % del testigo)
   con un 80 % de potencia. El ensayo no empieza hasta tener bloques suficientes: con un tope de 16
   se niega a arrancar, que es lo correcto, en vez de dar un resultado sin potencia.
4. **Ejecución y análisis.** 420 ppm → 64,0 g MS/m²; 800 ppm → 92,4. Diferencia **28,4 g MS/m²**
   (IC 95 %: 24,6 a 32,3), p < 0,001.
5. **Informe.** Queda en un Markdown con su huella SHA-256. Dos ejecuciones dan archivos idénticos.

Que la diferencia salga tan por encima del efecto buscado no es mérito del diseño: el modelo
responde al CO2 con una curva fija y sin ruido entre temporadas. **Es una simulación, no una
validación.** Sirve para comprobar que el procedimiento funciona de punta a punta, no para afirmar
nada sobre un invernadero real.

```bash
uv run python -m biosphere.experiments.co2_trial
```

## Primer modelo aprendido: ¿se puede predecir la temperatura?

`temperature_model.py` ajusta una regresión lineal sobre la temperatura interior de ahora, la
exterior, la radiación y la hora del día (en seno y coseno, porque las 23:50 y las 00:10 son
vecinas y un número de 0 a 24 diría que son los extremos opuestos). La compara con repetir la última
lectura y con la media histórica de esa hora.

| Horizonte | Modelo | Persistencia | Climatología | Veredicto |
|---|---|---|---|---|
| 1 h | 1,34 °C | 2,85 °C | 6,26 °C | aporta: −53 % del error |
| 6 h | 4,20 °C | 14,6 °C | 6,28 °C | aporta: −33 % del error |
| 24 h | 4,34 °C | **3,70 °C** | 6,28 °C | **no aporta: 17 % peor** |

La fila de 24 h es la importante: el modelo pierde contra repetir la lectura de ayer a la misma hora,
porque el ciclo diario devuelve la temperatura a un valor parecido y la regresión no tiene de dónde
sacar nada mejor. Se publica igualmente, con su ficha y su veredicto, que es la norma de la fase 7.

**Son datos del invernadero virtual.** El informe mide el acuerdo con el modelo mecanicista, no con
una instalación real, y cada ficha lo dice en su primera línea.

```bash
uv run python -m biosphere.experiments.temperature_model
```

## Vigilancia de sensores: pillar al que miente

`sensor_watch.py` compara el control de calidad por sensor con la vigilancia por reconstrucción,
sobre las mismas averías y los mismos 90 días. Las cuatro averías dan valores dentro del rango del
instrumento y sin saltos bruscos, así que el control por sensor **no ve ninguna**.

| Avería | Control por sensor | Reconstrucción |
|---|---|---|
| Sesgo de +1 °C | no la ve | 32,2 h |
| Sesgo de +3 °C | no la ve | 6,5 h |
| Deriva de 4 °C en 30 días | no la ve | 129,3 h |
| Atascado en 21 °C con ruido | no la ve | 3,3 h |

Calibrado para una falsa alarma al mes, la tasa medida en un tramo sano distinto es de 0,0 al mes.
La deriva lenta tarda cinco días y medio: para esa avería la herramienta es calibrar el sensor contra
un patrón, no la estadística. El porqué de cada número está en SCIENTIFIC_MODELS.md, apartado 24.

```bash
uv run python -m biosphere.experiments.sensor_watch
```

## ¿Desde qué día se puede anunciar la cosecha?

`harvest_forecast.py` no contesta «cuánto va a cosechar esta finca»: para eso harían falta cosechas
reales. Mide **cuánta información del ciclo hace falta** para que la predicción valga más que la
media histórica, que es una propiedad del procedimiento.

Empieza comprobando que hay algo que predecir: con el manejo fijo la cosecha simulada varía un 1,7 %
entre temporadas, y con el manejo sorteado un 14 %. Luego mide lo que cuesta repartir mal —por
temporadas enteras, 0,116 kg/m²; con las mismas filas al azar, 0,086, un 26 % más bajo y mentira— y
compara cuatro predictores en cuatro días del ciclo.

El error del día 40 ronda el 1 % de la cosecha media, y eso **no es una promesa de precisión**: mide
que dentro del simulador la cosecha es casi una función del estado y del manejo. Por eso no hay
predictor de cosecha en la aplicación. El porqué está en SCIENTIFIC_MODELS.md, apartado 25, y la
decisión en TECHNICAL_DECISIONS.md, D-38.

```bash
uv run python -m biosphere.experiments.harvest_forecast   # unos 55 s
```

## ¿Hace falta algo más que una rejilla para elegir consignas?

`setpoint_search.py` contesta antes de construir, porque una optimización que no gana a una rejilla
es complejidad disfrazada de innovación. Mide el recorrido del objetivo al mover cada consigna sola
—en tres climas, porque cuál manda cambia con el tiempo que haga— y compara cuatro formas de buscar.

Tres resultados, y ninguno era el esperado: la rejilla que había no miraba la ventilación; afinarla
de 12 a 150 puntos no mejora nada, porque el óptimo cae entre los nodos; y la ventaja de guiarse es
el coste, no la calidad, porque llega con 12 simulaciones a donde el azar llega con 40.

El porqué está en SCIENTIFIC_MODELS.md, apartado 27, y la decisión en TECHNICAL_DECISIONS.md, D-40.

```bash
uv run python -m biosphere.experiments.setpoint_search   # unos 4 min
```

## ¿Qué puede medir una cámara cenital, y dónde deja de poder?

`canopy_camera.py` genera doseles con la cobertura conocida por construcción y comprueba si el
algoritmo la recupera. Mide el algoritmo, no una instalación: **no se ha probado con una sola
fotografía real**.

Lo interesante es dónde falla, porque las tres formas de fallar dan un número creíble: un alga en el
sustrato (+9 %, y no se detecta en la imagen), el desenfoque (+28 %) y el sol directo saturando
(+14 %). Y el límite que no depende del algoritmo: invertir la exponencial de la ley de extinción
amplifica el error por 1/(k·(1−cobertura)), así que por encima del 94 % de cobertura no se publica
índice de área foliar. La cámara cenital se queda ciega justo cuando el cultivo está en su mejor
momento.

El porqué está en SCIENTIFIC_MODELS.md, apartado 28, y la decisión en TECHNICAL_DECISIONS.md, D-41.

```bash
uv run python -m biosphere.experiments.canopy_camera
```
