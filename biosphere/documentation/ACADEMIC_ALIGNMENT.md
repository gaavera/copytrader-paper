# Alineación académica: Grau en Enginyeria de Sistemes Biològics (UPC, EEABB)

Propuesta de cómo orientar BIOSPHERE hacia el grado que vas a cursar **sin reescribir lo ya
construido**. El invernadero no se toca: se convierte en el primer caso de aplicación de una
arquitectura que admite otros sistemas biológicos.

## 0. Aviso sobre el plan de estudios

Las asignaturas citadas proceden de la ficha oficial del grado y de la web de la EEABB
[UPC-GESB]. Se han comprobado los cuatrimestres 3.º, 4.º y 5.º; la ficha oficial incluye además
asignaturas más recientes (por ejemplo análisis y visualización de datos, o modelización y
simulación de sistemas biológicos) que no se han podido contrastar con la guía docente de cada una.
**Antes de usar esta tabla como referencia definitiva, confírmala con el plan vigente de tu año de
acceso**: los planes se revisan y los nombres cambian.

Del mismo modo, este documento **no presupone que domines ninguna asignatura que no hayas cursado**.
Cada módulo se plantea por niveles: el nivel 1 solo necesita física, química y matemáticas de primer
curso.

## 1. Qué parte del proyecto corresponde a cada materia

| Materia del grado | Dónde aparece ya en BIOSPHERE | Dónde aparecerá |
|---|---|---|
| Matemáticas I y II | Integración numérica RK4, derivadas del modelo | Álgebra lineal del filtro de Kalman |
| Física I y II | Balances de energía y de masa, radiación, convección | Mecánica de fluidos en reactores |
| Química I y II | pH, conductividad eléctrica, disoluciones nutritivas | Equilibrios ácido-base y especiación |
| Biología vegetal | Transpiración, fotosíntesis, crecimiento | Fenología y reparto de biomasa |
| Estadística | Ruido de instrumentos, control de calidad | Diseño de experimentos y modelos mixtos |
| Hidráulica | Riego, drenaje, depósito; **componentes construidos**: bombas, válvulas, tuberías y punto de trabajo | Transitorios, cavitación, redes |
| Sistemas y componentes energéticos | Consumos de calefacción, lámparas y ventilación | Rendimiento de equipos, bomba de calor |
| Transferencia de calor | Pérdidas por cubierta, calor latente y sensible | Camisas de reactor, intercambiadores |
| Transferencia de materia | Vapor de agua y CO₂ entre aire y cultivo; kLa y oxígeno en el biorreactor | Correlaciones de escalado |
| Circuitos y sistemas electrónicos | Catálogo de sensores con rango, ruido y deriva | Acondicionamiento de señal, ADC, muestreo |
| Bioinstrumentación y control | Controlador PI, histéresis, interbloqueos, supervisor | Calibración, control avanzado, MPC |
| Microbiología y metabolismo microbiano | Monod, Andrews, temperaturas cardinales, rendimientos y mantenimiento | Varias poblaciones, muerte celular |
| Bioquímica | — | Cinética enzimática, Michaelis-Menten |
| Bioreactores | **Módulo A construido**: discontinuo, semicontinuo y continuo con oxígeno | Niveles 3 y 4: inhibiciones, lote alimentado optimizado, escalado |
| Bioremediación ambiental | — | Módulo C: eliminación de contaminantes |
| Tratamiento biológico de residuos | — | Módulo C: digestión anaerobia, fangos activos |
| Ecología | Índice de riesgo fúngico (muy simplificado) | Dinámica de poblaciones |
| Programación en bioingeniería | Todo el código, tests y documentación | Biblioteca de modelos reutilizable |
| Geomática | Coordenadas de la instalación, radiación según latitud | Posible integración de datos climáticos |
| Economía y gestión | Coste de operación, tarifas, ahorro estimado | Coste por kilogramo producido |

Lectura honesta de esta tabla: hoy el proyecto cubre con solidez física, matemáticas, control e
instrumentación, toca química y biología vegetal, y **no toca nada de microbiología, bioquímica ni
bioprocesos**. Ahí está el hueco que cierran los cuatro módulos siguientes.

## 2. Cómo encaja sin romper lo existente

La regla de oro: **ningún módulo nuevo modifica el núcleo del invernadero**. Lo que se hace es
reconocer que parte del código ya es genérico y sacarlo a su sitio, con un test de regresión que
exija resultados numéricos idénticos.

```
models/
  dynamics.py        ← NUEVO: integrador, invariantes, unidades (extraído, no inventado)
  greenhouse.py      ← queda igual, ahora apoyado en dynamics
  psychrometrics.py  ← queda igual
  bioreactor.py      ← NUEVO (módulo A)
  wastewater.py      ← NUEVO (módulo C)
instrumentation/     ← NUEVO: lo reutilizable de iot, independiente del invernadero
simulation/
  environments/      ← el invernadero pasa a ser un entorno más, sin cambiar su código
```

El detalle de la arquitectura de complementos está en el [informe de expansión](RESEARCH_EXPANSION.md).
Aquí basta con la consecuencia: **la agricultura es el primer caso, no el límite**.

## 3. Módulo A: gemelo digital de biorreactor

**Qué es.** Un reactor con un cultivo microbiano, en tres modos de operación: discontinuo,
semicontinuo y continuo.

**Ecuaciones de partida** (nivel 1, entendibles con matemáticas de primer curso):

```
μ(S) = μmax · S / (Ks + S)                 crecimiento limitado por sustrato [MONOD-1949]
dX/dt = μ·X − D·X                          biomasa; D = F/V es la tasa de dilución
dS/dt = D·(S0 − S) − (μ/Yx/s)·X            sustrato
dP/dt = (α·μ + β)·X − D·P                  producto (modelo de Luedeking-Piret)
dO/dt = kLa·(O* − O) − qO2·X               oxígeno disuelto
```

**Por qué cada término.** μ crece con el sustrato y se satura: a concentraciones altas la enzima de
transporte está saturada y añadir más sustrato no acelera nada. Yx/s es cuántos gramos de biomasa
salen por gramo de sustrato consumido; el resto va a CO₂ y a mantenimiento. kLa mide lo deprisa que
el oxígeno pasa del aire a la disolución: con frecuencia es lo que limita la producción, porque el
oxígeno es poco soluble en agua.

**Propiedades que los tests deben comprobar**, no solo que el código corre:

- En continuo y estado estacionario, μ = D. De ahí sale S\* = Ks·D/(μmax − D), que tiene solución
  analítica: el test compara la simulación con esa fórmula.
- Existe una tasa de dilución crítica D_crit = μmax·S0/(Ks + S0) por encima de la cual el cultivo se
  lava. El test debe ver desaparecer la biomasa.
- Cierre del balance de carbono y del balance de materia total.
- Convergencia del integrador: el resultado no debe depender del paso.

**Honestidad sobre los parámetros.** Los valores de μmax y Ks publicados para una misma especie
varían enormemente según el medio y el método [KOVAROVA-1998]; y la correlación habitual de kLa tiene
un error declarado del orden del 40 % y un rango de validez limitado [VANTRIET-1979],
[GARCIAOCHOA-2010]. Cada parámetro llevará su fuente, su rango y la marca de demostración cuando no
haya fuente.

**Niveles.**
1. Discontinuo con Monod y rendimiento constante. Solo necesita balances y EDO.
2. Continuo, estado estacionario, lavado, productividad. Necesita microbiología básica.
3. Oxígeno con kLa, limitación por O₂, calor metabólico. Necesita transferencia de materia y calor.
4. Inhibición por producto, lotes alimentados con perfil optimizado, estimación de parámetros a
   partir de datos, escalado. Necesita bioreactores y optimización.

## 4. Módulo B: analítica de bioprocesos

Herramientas de cálculo sobre los datos de cualquier cultivo, propios o de laboratorio:

- Ajuste de la curva de crecimiento y obtención de μ en fase exponencial por regresión sobre ln(X).
- Rendimientos Yx/s, Yp/s y Yp/x por regresión, no por diferencia de dos puntos.
- Productividad volumétrica y específica; tiempo de duplicación.
- Balances de materia y energía con comprobación de cierre y reparto del error.
- Detección de anomalías en la curva (contaminación, limitación inesperada).

Es el módulo con mejor relación entre utilidad y esfuerzo: son funciones puras, fáciles de probar y
directamente aplicables a datos de prácticas de laboratorio.

## 5. Módulo C: agua y biotecnología ambiental

**Qué es.** Tratamiento biológico de agua: fangos activos, digestión anaerobia y eliminación de
contaminantes.

**Punto de partida razonable.** Un modelo de fangos activos simplificado, con biomasa heterótrofa,
sustrato orgánico medido como DQO y oxígeno, con la misma estructura de Monod del módulo A. El
modelo de referencia del sector, ASM1, tiene 13 componentes y 8 procesos: es un objetivo de nivel 4,
no de partida, y conviene decirlo desde el principio en lugar de prometerlo.

**Niveles.**
1. Balance de un reactor de mezcla completa: carga, tiempo de retención, eliminación.
2. Fangos activos simplificado con recirculación y edad del fango.
3. Nitrificación y desnitrificación (dos poblaciones y oxígeno).
4. ASM1 completo o digestión anaerobia; valorización de residuos.

**Conexión con el invernadero**, que es lo que hace interesante el módulo: el agua de drenaje del
invernadero tiene nitratos. Un sistema acoplado invernadero-tratamiento-reutilización es un caso de
estudio completo, con balance de nutrientes cerrado, y usa los dos sistemas a la vez.

## 6. Módulo D: arquitectura de bioinstrumentación reutilizable

Ya existe la mitad: el catálogo de sensores con rango, ruido, deriva y fallos, y el control de
calidad que marca lecturas fuera de rango, saltos imposibles y valores congelados. Lo que falta para
que sea una capa reutilizable y no una parte del invernadero:

| Pieza | Estado | Qué añade |
|---|---|---|
| Sensor con incertidumbre declarada | Hecho | — |
| Ruido, deriva y avería simulados | Hecho | — |
| Control de calidad de la lectura | Hecho | — |
| Cadena de señal explícita | Pendiente | Magnitud física → señal analógica → acondicionamiento → ADC → unidades |
| Calibración | Pendiente | Recta de calibrado, registro de calibraciones, caducidad |
| Muestreo y filtrado | Parcial | Frecuencia, antialiasing, media móvil, filtro de primer orden |
| Actuadores con dinámica | Parcial | Tiempo de respuesta, zona muerta, histéresis mecánica |
| Alarmas e interbloqueos | Hecho | — |
| Historial y trazabilidad | Hecho | — |

Con la cadena de señal y la calibración, esta capa sirve igual para un invernadero, un biorreactor o
una planta de tratamiento, que es exactamente lo que pide una asignatura de bioinstrumentación y
control.

## 7. Matemáticas: qué se usa y para qué

| Herramienta | Dónde | Nivel |
|---|---|---|
| Ecuaciones diferenciales ordinarias | Todos los modelos | 1 |
| Integración numérica (RK4, métodos implícitos) | Motor de simulación | 1-3 |
| Balances de materia y energía | Todos los modelos | 1 |
| Cinética de reacción (Monod, Michaelis-Menten) | Biorreactor, aguas | 2 |
| Transferencia de calor y de materia | Invernadero, kLa | 2-3 |
| Estadística descriptiva e inferencial | Calidad de datos, experimentos | 2 |
| Regresión lineal y no lineal | Ajuste de parámetros, rendimientos | 2 |
| Álgebra lineal | Filtro de Kalman, análisis de estabilidad | 3 |
| Optimización (rejilla, gradiente, multiobjetivo) | Consignas, perfiles de alimentación | 3-4 |
| Sistemas dinámicos (equilibrio, estabilidad, bifurcación) | Lavado del quimiostato, poblaciones | 3-4 |
| Métodos numéricos (rigidez, condicionamiento) | Reactores con escalas de tiempo dispares | 4 |

Cada modelo que se añada debe llevar, en la documentación: la ecuación, **la explicación física o
biológica de cada término**, el rango de validez, la fuente de cada parámetro y un test que compruebe
una propiedad matemática (cierre de balance, estado estacionario analítico, convergencia o
estabilidad). Sin eso, es código que corre pero no es un modelo.

## 8. Cómputo científico sin depender de la interfaz

Requisito tuyo y ya cumplido en parte: los modelos son funciones puras de Python, sin base de datos
ni API, y hay un script de comprobación numérica que se ejecuta solo. Lo que falta para que puedas
hacer experimentos computacionales con comodidad:

- Un paquete `experiments/` con guiones ejecutables (barridos de parámetros, análisis de
  sensibilidad, comparaciones) que escriban resultados en CSV y figuras.
- Cuadernos opcionales, nunca como fuente de verdad: el código vive en el paquete y el cuaderno lo
  llama.
- Semilla y versión de modelo registradas en cada resultado, para que sea reproducible.

Pila: Python, NumPy, SciPy, Pandas, scikit-learn cuando haga falta aprendizaje, Matplotlib para
figuras de informe, y la API solo como una forma más de llamar a lo mismo.

## 9. Orden recomendado por curso

Esto es una sugerencia de ritmo, no un compromiso; depende de tu matrícula real.

> **Nota de diciembre de 2026.** El orden real ha ido por delante de esta tabla: los modelos de los
> módulos A (biorreactor) y C (aguas) ya están construidos, en su nivel 1-2, porque el motor genérico
> los hacía baratos. Lo que queda pendiente de cursar es la interpretación fina y la calibración, no
> la implementación. Construir el modelo antes de ver la asignatura sirve para llegar con las
> preguntas hechas; no sustituye a la asignatura.

| Momento | Qué construir | Qué asignatura lo respalda |
|---|---|---|
| Ahora (1.º) | Terminar el invernadero: calibración, validación, documentación | Física, matemáticas, química, biología vegetal |
| 2.º | Analítica de bioprocesos (módulo B) y diseño de experimentos | Estadística, bioquímica, microbiología |
| 2.º-3.º | ~~Extraer el motor genérico y añadir el biorreactor nivel 1-2 (módulo A)~~ **hecho**; subir a nivel 3: inhibiciones, lote alimentado óptimo, escalado | Transferencia de calor y materia, bioreactores |
| 3.º | Bioinstrumentación completa (módulo D) y control avanzado | Bioinstrumentación y control, circuitos |
| 3.º-4.º | Tratamiento de aguas (módulo C, **modelo ya construido**: falta calibrar y acoplar) y sistema acoplado | Bioremediación, tratamiento de residuos |
| TFG | Asimilación de datos, optimización multiobjetivo o validación experimental | El que elijas |

## 10. Competencias transferibles

Lo que esto demuestra fuera de la agricultura, que es el objetivo que planteaste:

- **Biotecnología y farmacia:** cinética, rendimientos, modos de operación de reactor, transferencia
  de oxígeno, balances.
- **Automatización industrial:** control PI, interbloqueos, supervisión de seguridad, modos manual,
  asistido y automático, trazabilidad de órdenes.
- **Bioinstrumentación:** cadena de señal, incertidumbre, calibración, control de calidad de datos.
- **Ingeniería de procesos:** balances, optimización con restricciones, análisis económico.
- **Ciencia de datos de sistemas biológicos:** series temporales, asimilación, validación honesta de
  modelos, separación entre medida y predicción.
- **Ingeniería de software:** tipado, tests, migraciones, documentación y arquitectura que admite
  extensiones sin reescribirse.

La última es la que suele faltar en los proyectos académicos y la que más se nota en una entrevista.
