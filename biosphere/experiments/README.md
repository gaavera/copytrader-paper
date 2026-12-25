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
