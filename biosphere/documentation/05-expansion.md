# Expansión: de invernadero a plataforma de sistemas biológicos

Informe de viabilidad, arquitectura, dependencias, hoja de ruta y prioridades para catorce líneas de
expansión. **Nada de esto está implementado.** El invernadero sigue siendo el único sistema real del
producto; aquí se estudia qué haría falta para que deje de ser el límite de la arquitectura.

Criterio que atraviesa el informe: **innovación no es complejidad**. Varias de estas líneas son
ambiciosas y baratas porque reutilizan lo que ya existe; otras son caras y aportan poco sin datos o
hardware que hoy no hay. Se dice cuál es cuál.

---

## 0. Qué hay ya construido y qué se puede reutilizar

| Pieza existente | Qué resuelve hoy | Qué puede sostener mañana |
|---|---|---|
| `models` | Ecuaciones del invernadero, integración RK4 con paso acotado | Núcleo de un motor genérico de sistemas dinámicos |
| `simulation` | Invernadero virtual y gemelo con escenarios A/B | Ejecutor de experimentos computacionales de cualquier sistema |
| `iot` | Instrumentos con ruido, deriva, fallos y control de calidad | Capa de bioinstrumentación reutilizable |
| `automation` | Controladores, supervisor de seguridad, recomendaciones | Control y seguridad de cualquier planta física o biológica |
| `backend` | Motor como proceso único, API, proyección, optimización por rejilla | Orquestación de simulaciones y experimentos |
| `database` | Series temporales con procedencia, órdenes auditadas, consumos | Registro científico común a todos los sistemas |

La conclusión que ordena todo lo demás: **lo específico del invernadero son las ecuaciones, las
variables y los equipos; el resto ya es genérico sin saberlo**. La expansión consiste, sobre todo, en
hacer explícita esa frontera.

---

## 1. Motor universal de gemelos digitales

- **Base científica.** Sistemas dinámicos: ecuaciones diferenciales ordinarias, integración
  numérica, estabilidad y rigidez. El modelo de invernadero ya es un sistema de 9 estados con RK4.
- **Tecnología.** NumPy y SciPy (`solve_ivp`, con `Radau` o `BDF` para sistemas rígidos). Alternativa
  a estudiar: `diffrax` o `casadi` si hace falta derivada automática para control óptimo.
- **Arquitectura.** Un protocolo `DynamicSystem` con: vector de estado nombrado, derivadas,
  invariantes (balances que deben cerrar), restricciones de dominio y metadatos de unidades. El
  integrador deja de ser código del invernadero y pasa a ser un servicio.
- **Datos.** Ninguno nuevo: funciona con parámetros.
- **Complejidad.** Media. El riesgo no es técnico sino de diseño: una abstracción prematura que
  obligue a retorcer el modelo actual.
- **Simulado / real.** Totalmente simulable.
- **MVP.** Extraer el integrador y la comprobación de invariantes a `models/dynamics.py` y reescribir
  el invernadero sobre él sin cambiar un solo resultado numérico (test de regresión bit a bit).
- **Evolución.** Eventos (apertura de válvula), sistemas rígidos, sensibilidad local, linealización
  automática para control.
- **Veredicto.** Es la pieza que habilita casi todas las demás. Primera candidata.

## 2. Laboratorio biológico virtual

- **Base científica.** Cinética microbiana y enzimática, balances de materia y energía.
- **Tecnología.** La misma del motor; nada exótico.
- **Arquitectura.** Catálogo de sistemas (invernadero, quimiostato, digestor, humedal) implementados
  contra el mismo protocolo, cada uno con su ficha de supuestos y validez.
- **Datos.** Parámetros publicados, con su fuente y su dispersión: en cinética microbiana la
  dispersión entre valores de μmax y Ks publicados es enorme [KOVAROVA-1998].
- **Complejidad.** Media por sistema, baja por infraestructura.
- **Simulado / real.** Simulable; la validación exige datos experimentales.
- **MVP.** Dos sistemas además del invernadero: quimiostato de Monod y reactor discontinuo.
- **Evolución.** Sistemas acoplados (un digestor que alimenta un invernadero).
- **Veredicto.** Alto valor académico, coste bajo una vez hecho el punto 1.

## 3. Experimentación científica asistida por IA

- **Base científica.** Diseño de experimentos, análisis de la varianza, modelos mixtos, diseño
  secuencial y optimización bayesiana.
- **Tecnología.** `statsmodels` o `pymc` para el análisis; `scikit-optimize` o `botorch` para la
  propuesta de siguientes ensayos.
- **Arquitectura.** Entidad experimento (tratamientos, unidades, bloques, aleatorización) → ejecución
  (simulada o real) → análisis → informe reproducible con semilla y versión de modelo.
- **Datos.** Propios.
- **Complejidad.** Baja en código, alta en rigor: el error típico es tratar plantas del mismo
  compartimento como repeticiones independientes [HURLBERT-1984], [CAMARAS-2015].
- **Simulado / real.** Totalmente simulable, y ahí está su mayor virtud: permite estudiar el poder
  estadístico de un diseño antes de gastar una campaña real.
- **MVP.** Experimento factorial sobre el gemelo con análisis correcto y declaración explícita de lo
  que el diseño no permite concluir.
- **Evolución.** Diseño secuencial: el sistema propone el siguiente ensayo con mayor información
  esperada. La IA propone y explica; **nunca concluye sola ni ejecuta el experimento sin permiso**.
- **Veredicto.** Diferenciador real. Segunda candidata.

## 4. Simulación de bioprocesos

- **Base científica.** Monod, μ = μmax·S/(Ks+S) [MONOD-1949]; balances de biomasa, sustrato y
  producto; rendimientos Yx/s e Yp/s; transferencia de oxígeno OTR = kLa·(C* − C), con correlaciones
  del tipo kLa = C·(P/V)^a·Us^b [VANTRIET-1979], [GARCIAOCHOA-2010].
- **Tecnología.** La del motor. Nada más.
- **Arquitectura.** Tres modos del mismo sistema: discontinuo, semicontinuo y continuo, cambiando
  solo los términos de entrada y salida.
- **Datos.** Parámetros cinéticos de literatura para empezar; curvas de fermentación reales para
  calibrar.
- **Complejidad.** Media. La trampa: tomar una correlación de kLa fuera de su rango de validez.
- **Simulado / real.** Simulable por completo; la validación necesita datos de fermentación.
- **MVP.** Quimiostato con balance cerrado, estado estacionario analítico comprobado por test y
  cálculo de la tasa de dilución crítica.
- **Evolución.** Inhibición por sustrato y producto, cultivo por lotes alimentados con perfil
  optimizado, limitación por oxígeno, escalado.
- **Veredicto.** Alta utilidad académica y profesional (véase [alineación académica](06-alineacion-academica.md)).

## 5. Constructor visual de sistemas biológicos

- **Base científica.** Representación de sistemas como grafo de compartimentos y flujos; es la forma
  normal de escribir balances de materia.
- **Tecnología.** En el navegador, React Flow o un lienzo SVG propio; en el servidor, generación del
  sistema de ecuaciones a partir del grafo.
- **Arquitectura.** Grafo (nodos = compartimentos con estados; aristas = flujos con expresiones) →
  compilación a un `DynamicSystem` → comprobación automática de unidades y de cierre de balances →
  simulación.
- **Datos.** Ninguno.
- **Complejidad.** Alta, y es la línea donde más fácil es confundir innovación con complejidad. Un
  editor visual que solo permita construir lo que ya se podría escribir en 20 líneas de Python no
  aporta.
- **Simulado / real.** Simulado.
- **MVP.** No un editor: un **formato declarativo** (YAML) de compartimentos y flujos que se compile
  a un sistema ejecutable, con validación de unidades. El editor visual, después, encima de ese
  formato.
- **Evolución.** Edición visual, biblioteca de bloques, exportación a SBML.
- **Veredicto.** Valiosa, pero solo después del formato declarativo. El editor es la parte
  prescindible; el compilador es la parte interesante.

## 6. Bioinformática y ómicas

- **Base científica.** Genómica, transcriptómica, análisis de expresión diferencial.
- **Tecnología.** Biopython, scanpy, nf-core.
- **Arquitectura.** Completamente aparte: son lotes de cómputo sobre ficheros, no sistemas dinámicos
  en tiempo real.
- **Datos.** Conjuntos públicos (GEO, SRA); nada propio.
- **Complejidad.** Alta y ajena al resto.
- **Simulado / real.** Requiere datos reales por definición; simularlos no tendría sentido.
- **MVP.** Ninguno que encaje. Lo honesto: **no integrar ómicas en BIOSPHERE**.
- **Veredicto.** **Descartada.** No comparte infraestructura, no comparte modelo mental y no mejora
  ninguna otra línea. Es un proyecto distinto; mezclarlo diluiría el producto.

## 7. Visión artificial biológica

- Ya analizada en el [informe de I+D](04-innovacion.md), líneas 1, 2, 4 y 5. Resumen: la estimación
  de biomasa y área foliar es viable con datos públicos [AGC-LETTUCE-2021]; la clasificación de
  enfermedades con conjuntos públicos de laboratorio no generaliza [NOYAN-2022].
- **Encaje en la expansión.** La visión es una **fuente de observaciones** más: debe entrar por la
  misma interfaz que un sensor, con su incertidumbre, y alimentar la asimilación de datos.
- **Veredicto.** Útil como sensor virtual, no como módulo aparte.

## 8. Robótica y automatización de laboratorio

- **Base científica.** Planificación de tareas, protocolos de laboratorio.
- **Tecnología.** ROS 2, o APIs de manipuladores de líquidos (Opentrons).
- **Arquitectura.** Igual que los actuadores actuales: orden → validación → supervisor → ejecución,
  con interbloqueos mucho más estrictos.
- **Datos.** Ninguno simulable con valor; el interés está en el hardware.
- **Complejidad.** Muy alta, y con riesgo físico real.
- **Simulado / real.** Requiere hardware para aportar algo.
- **MVP.** Simular un protocolo de muestreo programado (cuándo tomar muestra, qué registrar) sin
  robot: ya ordena el trabajo experimental.
- **Veredicto.** **Aplazada.** Sin laboratorio, un simulador de robot es una maqueta.

## 9. Mantenimiento predictivo

- **Base científica.** Fiabilidad, análisis de supervivencia, detección de deriva.
- **Tecnología.** `lifelines` o modelos propios; los residuos del filtro de la línea 11 ya sirven.
- **Arquitectura.** Horas de funcionamiento y ciclos por equipo (ya registrables desde
  `actuator_state`) + residuos del modelo → estimación de degradación → aviso de calibración o
  revisión.
- **Datos.** Histórico propio; para fallos reales harían falta años.
- **Complejidad.** Baja si se limita a lo medible: horas de uso, deriva de sensor, lentitud de
  respuesta.
- **Simulado / real.** El simulador ya inyecta deriva y averías, así que se puede validar el detector
  contra fallos conocidos.
- **MVP.** Panel de salud por equipo y sensor: horas, ciclos, deriva estimada, fecha de calibración.
- **Veredicto.** Barata y útil. Buen acompañamiento, no un pilar.

## 10. Simulación de ecosistemas

- **Base científica.** Dinámica de poblaciones (Lotka-Volterra, competencia), redes tróficas, ciclos
  de nutrientes.
- **Tecnología.** La del motor.
- **Arquitectura.** Otro sistema dinámico más en el catálogo; también permite modelos basados en
  agentes, que ya no encajan en el protocolo de EDO y necesitarían un segundo tipo de ejecutor.
- **Datos.** Literatura.
- **Complejidad.** Baja para poblaciones; alta y de valor dudoso para agentes.
- **MVP.** Depredador-presa y competencia entre dos especies, con análisis de puntos de equilibrio y
  estabilidad.
- **Veredicto.** Excelente valor didáctico por muy poco coste. Entra con el catálogo de sistemas.

## 11. Inteligencia de sostenibilidad

- Analizada en el [informe de I+D](04-innovacion.md), línea 12.
- **Arquitectura.** Agregación por ciclo sobre lo ya registrado: litros, kWh y gramos de fertilizante
  por kilogramo cosechado.
- **Veredicto.** Barata, honesta mientras no se conviertan los consumos en CO₂ equivalente sin
  factores citables.

## 12. IA en el borde y sistemas embebidos

- **Base científica.** Sistemas de tiempo real, cuantización de modelos.
- **Tecnología.** ESP32 o Raspberry Pi; TensorFlow Lite Micro; MQTT.
- **Arquitectura.** El modo `HARDWARE` ya está previsto y hoy bloqueado a propósito. Lo que el borde
  debe hacer es lo crítico: lectura, seguridad y respaldo ante pérdida de red. El modelo pesado se
  queda en el servidor.
- **Datos.** Ninguno nuevo.
- **Complejidad.** Media en software, alta en garantías de seguridad física.
- **Simulado / real.** Requiere hardware.
- **MVP.** Adaptador MQTT contra un dispositivo simulado, con reloj propio, cola local y degradación
  segura (si se pierde la red, el dispositivo cierra a estado seguro).
- **Veredicto.** Necesaria el día que haya un invernadero real; antes, no.

## 13. Laboratorio virtual académico

- **Base científica.** La de cada sistema simulado.
- **Tecnología.** La existente, más un modo de práctica guiada.
- **Arquitectura.** Práctica = escenario + objetivo + rúbrica + registro de lo que hizo el alumno.
  Reutiliza el gemelo y el sistema de experimentos sin añadir motor nuevo.
- **Datos.** Ninguno.
- **Complejidad.** Baja.
- **MVP.** Tres prácticas: balance de energía del invernadero, quimiostato y diseño de un experimento
  con su análisis.
- **Veredicto.** Mucho valor por muy poco coste, y encaja con el uso académico del proyecto.

## 14. Plataforma multiinstalación de investigación

- **Base científica.** Ninguna propia; es ingeniería de datos y de permisos.
- **Tecnología.** La actual. El esquema ya es multiinstalación y ya hay roles.
- **Arquitectura.** Lo que falta no es técnico sino de método: comparar instalaciones sin caer en
  conclusiones inválidas (dos naves no son dos repeticiones de un tratamiento).
- **Complejidad.** Media.
- **MVP.** Comparación entre instalaciones con advertencia metodológica automática cuando el diseño
  no soporta la conclusión.
- **Veredicto.** Útil cuando existan varias instalaciones reales. Hoy, prematura.

---

## Arquitectura de expansión

### Infraestructura compartida

Cinco de los catorce módulos (1, 2, 4, 5, 10, 13) son **el mismo problema**: integrar un sistema
dinámico y mostrarlo. Tres más (3, 9, 11) son **el mismo problema**: agregar series y analizarlas con
estadística. Esa coincidencia es la que justifica una arquitectura de complementos en lugar de catorce
proyectos.

```mermaid
flowchart TB
  subgraph NUCLEO[Núcleo estable: no cambia al añadir sistemas]
    DYN[dynamics: integrador, invariantes, unidades]
    REG[registro de complementos]
    OBS[observación: lecturas, calidad, incertidumbre]
    SAFE[seguridad: validación y supervisión de órdenes]
    STORE[(persistencia con procedencia)]
    EXP[experimentos y análisis]
    OPT[optimización multiobjetivo]
  end
  subgraph PLUG[Complementos]
    GH[sistema: invernadero]
    CH[sistema: quimiostato]
    WW[sistema: tratamiento de aguas]
    ECO[sistema: poblaciones]
    SENS[sensores: térmico, imagen, ISE]
    ALG[algoritmos: EnKF, MPC, bayesiano]
  end
  PLUG --> REG --> DYN
  DYN --> STORE
  OBS --> STORE
  SENS --> OBS
  ALG --> EXP
  ALG --> OPT
  EXP --> STORE
  OPT --> SAFE
```

### Los cuatro puntos de extensión

Un complemento es un paquete Python que se registra en el arranque y declara una o varias de estas
cuatro cosas. **Nada de esto obliga a tocar el núcleo.**

| Punto | Contrato | Ejemplo |
|---|---|---|
| Sistema | estados con unidades, derivadas, invariantes, parámetros con fuente | invernadero, quimiostato, humedal |
| Instrumento | variable medida, rango, incertidumbre, deriva, calibración | sonda de O₂ disuelto, cámara térmica |
| Algoritmo | entradas, salidas, coste computacional, declaración de lo que **no** garantiza | EnKF, MPC, optimizador bayesiano |
| Vista | sección de interfaz asociada a un sistema | panel del biorreactor |

Reglas que el núcleo impone a todo complemento, y que no son negociables porque son las mismas que ya
rigen el invernadero:

1. Una salida de modelo nunca se guarda como medida: la procedencia es obligatoria.
2. Ninguna orden llega a un equipo sin pasar por el supervisor de seguridad.
3. Todo sistema declara sus invariantes y el núcleo los comprueba en los tests.
4. Todo parámetro lleva fuente o la marca de valor de demostración.
5. Un complemento que no declare sus límites no se carga.

### Mecanismo

Puntos de entrada de Python (`project.entry-points."biosphere.systems"`) y un registro que valida el
contrato al arrancar. Sin reflexión mágica ni descubrimiento por rutas: si un complemento falla, debe
fallar en el arranque y con un mensaje claro.

---

## Mapa de dependencias

```mermaid
flowchart LR
  M1[1. Motor dinámico] --> M2[2. Laboratorio virtual]
  M1 --> M4[4. Bioprocesos]
  M1 --> M10[10. Ecosistemas]
  M1 --> M5[5. Formato declarativo y editor]
  M2 --> M13[13. Laboratorio académico]
  ASIM[Asimilación de datos] --> M9[9. Mantenimiento predictivo]
  ASIM --> MPC[Control predictivo]
  M1 --> ASIM
  M3[3. Experimentación] --> M13
  M3 --> M14[14. Multiinstalación]
  OPT[Optimización multiobjetivo] --> MPC
  M7[7. Visión] --> ASIM
  M12[12. Borde y embebidos] --> M8[8. Robótica]
  M11[11. Sostenibilidad]
```

Dependencias duras: 2, 4, 5, 10 y 13 **no se deben empezar antes** del motor genérico, porque cada una
que se construya antes multiplicará el trabajo de refactorización. 9 y el control predictivo ganan
mucho si la asimilación de datos va primero. 11 es independiente y casi gratuita. 6 queda fuera y 8
espera a tener laboratorio.

---

## Hoja de ruta

| Etapa | Contenido | Resultado comprobable |
|---|---|---|
| **A. Consolidación** (tras la fase 10 del invernadero) | Calibración con [AGC-2019], predicción de cosecha validada, sostenibilidad por ciclo | Error publicado frente a datos reales, aunque sea malo |
| **B. Núcleo genérico** | Extraer `dynamics`, registro de complementos, invernadero convertido en el primer complemento | Resultados numéricos idénticos a los actuales, test de regresión |
| **C. Segundo sistema** | Quimiostato y reactor discontinuo como complementos; bioprocesos nivel 1 | Estado estacionario analítico verificado por test |
| **D. Método científico** | Experimentos, diseño, análisis estadístico, informes reproducibles | El análisis recupera un efecto conocido en datos sintéticos y no inventa efectos donde no los hay |
| **E. Estado corregido** | Asimilación de datos (EnKF), incertidumbre, mantenimiento predictivo | El estado asimilado predice mejor una variable excluida que el modelo libre |
| **F. Decisión** | Optimización multiobjetivo con frente de Pareto, control predictivo económico | Mejora medida en el gemelo y en A/B temporal, publicando también los casos peores |
| **G. Apertura** | Formato declarativo de sistemas, laboratorio académico, tratamiento de aguas | Un sistema nuevo añadido sin tocar el núcleo |
| **H. Mundo físico** | MQTT, borde, calibración real, multiinstalación | Un dispositivo real funcionando con todas las validaciones |

---

## Priorización

Valor científico (¿permite afirmar algo que antes no se podía?), utilidad profesional (¿es
competencia transferible a biotecnología, farma, automatización o datos?) y dificultad.

| Línea | Valor científico | Utilidad profesional | Dificultad | Veredicto |
|---|---|---|---|---|
| 1. Motor dinámico universal | Alto | Muy alta | Media | **Hacer primero** |
| 3. Experimentación científica | Muy alto | Muy alta | Media | **Hacer** |
| 4. Bioprocesos | Alto | Muy alta | Media | **Hacer** |
| Asimilación de datos (I+D 7) | Muy alto | Alta | Media-alta | Hacer tras el motor |
| 2. Laboratorio virtual | Medio-alto | Alta | Baja | Consecuencia de 1 |
| 10. Ecosistemas | Medio | Media | Baja | Barato, entra con 2 |
| 13. Laboratorio académico | Medio | Media-alta | Baja | Barato, alto retorno |
| 11. Sostenibilidad | Medio | Alta | Baja | Acompañamiento |
| 9. Mantenimiento predictivo | Medio | Alta | Baja-media | Acompañamiento |
| 5. Constructor visual | Medio-alto | Media | Alta | Solo el formato declarativo |
| 7. Visión artificial | Alto | Alta | Alta | Como sensor, no como módulo |
| 14. Multiinstalación | Bajo hoy | Media | Media | Esperar |
| 12. Borde y embebidos | Bajo | Alta | Alta | Esperar a hardware |
| 8. Robótica | Bajo sin laboratorio | Alta | Muy alta | Aplazar |
| 6. Ómicas | Alto en su campo | Alta | Alta | **Descartar aquí** |

---

## Las tres grandes expansiones recomendadas

**1. Motor universal de sistemas dinámicos con arquitectura de complementos.**
Es la condición de todo lo demás y la única que cambia la naturaleza del proyecto: deja de ser un
invernadero con código reutilizable y pasa a ser una plataforma donde el invernadero es el primer
caso. Se mide con un criterio severo: el invernadero reescrito sobre el motor debe dar exactamente
los mismos números que hoy.

**2. Laboratorio de experimentación y diseño experimental, con asimilación de datos.**
Juntas porque responden a la misma pregunta: *¿cómo sé que lo que afirmo es cierto?* Una aporta
método (unidad experimental, bloques, potencia, análisis correcto); la otra aporta corrección
continua del modelo con lo que miden los sensores y una incertidumbre que se puede enseñar. Es lo que
separa un panel bonito de un instrumento científico.

**3. Simulación de bioprocesos.**
Es la expansión que saca el producto de la agricultura con el menor coste marginal: el mismo motor,
otras ecuaciones. Monod, rendimientos, transferencia de oxígeno y modos de operación son el lenguaje
de la biotecnología industrial, y conectan directamente con la formación y la salida profesional
descritas en la [alineación académica](06-alineacion-academica.md).

Quedan fuera, con razón explícita: **ómicas** (otro proyecto), **robótica** (sin laboratorio es una
maqueta), **borde y embebidos** (sin hardware no hay nada que demostrar) y el **editor visual** más
allá de su formato declarativo (la parte vistosa es la que menos aporta).
