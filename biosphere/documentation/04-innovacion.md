# Investigación de I+D: doce oportunidades

Informe de investigación, no de implementación. Ninguna de estas doce líneas está construida ni
prometida: se estudian para decidir cuáles merecen entrar en versiones futuras.

**Cómo se ha investigado.** Búsquedas bibliográficas desde este entorno, que bloquea la mayoría de
sitios académicos: se han leído extractos, no artículos completos. Cada cifra que aparece aquí lleva
su fuente en [bibliografía](bibliografia.md) con el nivel de comprobación. Donde no se ha encontrado
una cifra fiable, se dice; no se sustituye por una estimación propia presentada como dato.

Para cada línea: utilidad, viabilidad, datos necesarios, complejidad, arquitectura, dependencias,
producto mínimo y forma de validarlo.

---

## 1. Detección de enfermedades por visión artificial

- **Utilidad.** Alta si funciona: hoy el sistema solo calcula un índice de condiciones favorables a
  hongos, que no es un diagnóstico.
- **Viabilidad.** Baja con conjuntos públicos de laboratorio. Un modelo entrenado con PlantVillage
  cayó del 99 % al 31 % al cambiar de conjunto, y con solo 8 píxeles de fondo se alcanza un 49 %
  frente a un 2,6 % por azar: la red aprende el fondo, no la lesión [NOYAN-2022]. Mezclar imágenes
  de campo y recortar el fondo sube la generalización hasta un 77-82 % en maíz [AHMAD-2023].
- **Datos.** Imágenes propias del invernadero, con la enfermedad confirmada por alguien que sepa
  diagnosticarla. Sin esa etiqueta no hay proyecto.
- **Complejidad.** Media en software, alta en obtención de datos.
- **Arquitectura.** Cámara fija por nave → cola de imágenes → inferencia en lote → `estimate` con
  procedencia `estimated` y confianza → alerta solo como sospecha, nunca como diagnóstico.
- **Dependencias.** Cámaras, almacenamiento de imágenes, etiquetado experto.
- **MVP honesto.** No clasificar enfermedades: registrar una serie temporal de imágenes del dosel y
  detectar cambios bruscos de color o textura, que sí es medible sin etiquetas.
- **Validación.** Partición por fecha y por planta, nunca aleatoria sobre imágenes de la misma
  planta; informar de la caída al evaluar con imágenes de otra campaña.

## 2. Área foliar y biomasa a partir de imagen

- **Utilidad.** Muy alta: hoy el área foliar es una salida del modelo que nadie contrasta. Medirla
  cierra el lazo entre modelo y realidad.
- **Viabilidad.** Alta en lechuga, donde existe un conjunto público con 388 imágenes RGB y 388 de
  profundidad con verdad de campo [AGC-LETTUCE-2021], ampliado con series temporales
  [AGC-LETTUCE-2022]. Media en tomate por la arquitectura de la planta.
- **Datos.** Esos conjuntos para empezar; después, imágenes propias con pesadas reales.
- **Complejidad.** Media. Una cámara RGB-D y regresión sobre descriptores simples ya da señal.
- **Arquitectura.** Cámara cenital → segmentación → descriptores (área proyectada, altura) →
  regresión → `estimate` de biomasa fresca e índice de área foliar.
- **Dependencias.** Cámara con profundidad; báscula para la verdad de campo.
- **MVP.** Estimador de peso fresco de lechuga entrenado y validado con el conjunto público, sin
  cámara propia, publicado con su error.
- **Validación.** Error cuadrático medio frente a las pesadas, separando por cultivo y fecha.

## 3. Control predictivo económico (MPC)

- **Utilidad.** Alta: el controlador actual es reactivo; un MPC decide mirando la previsión y el
  precio de la energía.
- **Viabilidad.** Alta en software, porque el modelo mecanicista ya existe y es derivable paso a
  paso. Lo que no se ha podido verificar es cuánto ahorra: la literatura revisada da cifras sin
  base comparable (un 29 % de reducción de coste sin que el extracto indique frente a qué
  [REN-2022]) o no publica porcentaje en el extracto [BERSANI-2021].
- **Datos.** Previsión meteorológica real, tarifa horaria, y el modelo calibrado.
- **Complejidad.** Alta: optimización con restricciones en tiempo acotado y, sobre todo, el riesgo
  de que un modelo mal calibrado mande sobre el invernadero.
- **Arquitectura.** Horizonte deslizante de 24 h, paso de 15 min, optimizador sobre el mismo modelo;
  salida = consignas para el controlador actual, no órdenes directas al equipo. El supervisor de
  seguridad sigue siendo la última palabra.
- **Dependencias.** Integración meteorológica (línea 10) y calibración (línea 7).
- **MVP.** MPC solo sobre calefacción nocturna, comparado en el gemelo contra el control por reglas.
- **Validación.** A/B en simulación con el mismo tiempo, y después alternando días en la instalación
  real; publicar también los casos en los que no mejora.

## 4. Detección temprana de estrés hídrico por termografía

- **Utilidad.** Alta: la temperatura del dosel sube antes de que la humedad del sustrato delate el
  problema.
- **Viabilidad.** Media. Hay evidencia de que los índices tipo CWSI detectan estrés temprano en
  tomate hidropónico y correlacionan con la conductancia estomática [PALMITESSA-2021], pero no se ha
  encontrado una validación con cámaras de bajo coste, cuyos microbolómetros sin refrigerar derivan.
- **Datos.** Termografías del dosel, temperatura y humedad del aire, y una referencia de planta bien
  regada y planta seca para normalizar.
- **Complejidad.** Media-alta por la calibración térmica.
- **Arquitectura.** Cámara térmica fija → segmentación del dosel → CWSI → `estimate` comparable con
  el estrés hídrico que ya calcula el modelo.
- **Dependencias.** Cámara térmica; sombra y referencias en escena.
- **MVP.** Comparar el CWSI medido con el coeficiente de estrés Ks del modelo, como contraste, sin
  usarlo todavía para regar.
- **Validación.** Correlación con pesadas de transpiración o con lisímetro; sensibilidad a la deriva
  del sensor documentada.

## 5. Imagen multiespectral y estado nutricional

- **Utilidad.** Media. El NDVI mezcla estructura, clorofila y nitrógeno, así que rara vez da un
  diagnóstico limpio.
- **Viabilidad.** Media: hay cámaras de 70-85 dólares validadas frente a una hiperespectral en maíz
  [NDVI-LOWCOST], pero la calibración radiométrica con patrones de reflectancia es imprescindible
  [NDVI-CALIBRACION], y bajo lámparas LED o de sodio no se ha encontrado evidencia.
- **Datos.** Imágenes con patrón de reflectancia en escena y análisis foliar de laboratorio.
- **Complejidad.** Alta por la calibración, baja en software.
- **Arquitectura.** Igual que la línea 2, con una etapa previa de corrección radiométrica.
- **Dependencias.** Análisis foliares, que son caros.
- **MVP.** No perseguir el nitrógeno: publicar un índice de verdor calibrado como indicador de
  tendencia, no de concentración.
- **Validación.** Frente a análisis foliares; informar del efecto del espectro de la lámpara.

## 6. Predicción de cosecha con aprendizaje automático

- **Utilidad.** Muy alta: es la pregunta económica del invernadero.
- **Viabilidad.** Alta con datos reales. Un bosque aleatorio sobre fotosíntesis y transpiración de
  planta entera alcanzó un nRMSE cercano al 9,8 % semanal en tomate cherry [ECB-CHERRY]; la fusión
  de un modelo mecanicista con redes mejora a cada parte por separado [GONG-2022], [GONG-2021].
- **Datos.** [AGC-2019] para empezar; después, cosechas propias pesadas por fecha.
- **Complejidad.** Media.
- **Arquitectura.** Extracción de características del histórico → modelo entrenado fuera de línea →
  predicción semanal con intervalo → `estimate` con procedencia `predicted`.
- **Dependencias.** Registro disciplinado de cosechas; el proyecto ya guarda la cosecha medida por
  ciclo.
- **MVP.** Entrenar con [AGC-2019] y comparar contra dos referencias triviales: la cosecha de la
  semana anterior y la media del cultivo.
- **Validación.** Validación temporal, nunca aleatoria; si no supera a la referencia trivial, se
  publica que no la supera.

## 7. Gemelo digital biológico con asimilación de datos

- **Utilidad.** Muy alta: corrige la deriva del modelo con lo que miden los sensores, y de paso
  estima parámetros que nadie puede medir a diario.
- **Viabilidad.** Alta con filtro de Kalman de conjunto. Hay trabajos sobre TOMGRO reducido en tomate
  de invernadero [ENKF-TOMGRO] y sobre filtros extendido y sin perfume para el clima [WUR-KALMAN].
  Aviso importante: si el modelo está sesgado, asimilar puede empeorar el resultado [ENKF-TOMGRO].
- **Datos.** Las series que el sistema ya genera, más mediciones puntuales de biomasa o área foliar.
- **Complejidad.** Media-alta, pero toda en software y sobre código propio.
- **Arquitectura.** Conjunto de N copias del estado con parámetros perturbados → paso de predicción
  con el modelo → actualización con cada lectura y su incertidumbre → estado corregido y bandas.
- **Dependencias.** Incertidumbre declarada de cada sensor, que ya está en el catálogo.
- **MVP.** Conjunto de 30 miembros asimilando temperatura, humedad y humedad del sustrato,
  mostrando el estado corregido frente al libre.
- **Validación.** Dejar fuera una variable y comprobar si el filtro la predice mejor que el modelo
  sin asimilar; informar del sesgo.

## 8. Sistema de experimentación científica

- **Utilidad.** Alta y poco habitual en productos de invernadero: comparar tratamientos con
  estadística correcta.
- **Viabilidad.** Alta: es software y método, sin hardware nuevo.
- **Datos.** Los del propio sistema, más el diseño del experimento.
- **Complejidad.** Baja en código, alta en rigor. La trampa clásica: el compartimento es la unidad
  experimental y las plantas de su interior son seudorréplicas [HURLBERT-1984], [CAMARAS-2015]. Con
  un solo invernadero por tratamiento no hay grados de libertad para el contraste. Bloquear en
  posición fija resultó más eficiente que recolocar macetas [PLANTMETHODS-2019].
- **Arquitectura.** Entidad «experimento» con tratamientos, unidades, bloques y fechas → asignación
  → recogida automática de las series → análisis (modelo mixto con el compartimento como efecto
  aleatorio) → informe reproducible.
- **Dependencias.** Ninguna externa.
- **MVP.** Comparar dos ciclos consecutivos o dos naves con el mismo cultivo, diciendo explícitamente
  qué no se puede concluir con ese diseño.
- **Validación.** Datos sintéticos con efecto conocido: el análisis debe recuperarlo y no debe
  encontrar efecto donde no lo hay.

## 9. Optimización de la solución nutritiva

- **Utilidad.** Media-alta: hoy solo se controlan EC y pH, que no dicen qué nutriente falta.
- **Viabilidad.** Media. Los electrodos selectivos de iones miden nitrato y potasio con errores
  menores de 10 mg/L si se calibran a menudo, pero derivan, sufren interferencias y dependen de la
  temperatura [ISE-REVIEW]; la adición estándar mejora la fiabilidad [ISE-STANDARD].
- **Datos.** Lecturas de los electrodos y análisis de laboratorio de contraste.
- **Complejidad.** Alta en hardware y mantenimiento, baja en modelo.
- **Arquitectura.** Electrodos → compensación por temperatura y calibración programada → balance de
  masa por ion → dosificación por nutriente en lugar de por EC.
- **Dependencias.** Depósitos separados por fertilizante, análisis periódicos.
- **MVP.** Balance de masa por nutriente a partir de la receta aportada y la absorción estimada, sin
  electrodos: ya detecta desequilibrios acumulados.
- **Validación.** Comparar el balance calculado con un análisis de laboratorio de la disolución.

## 10. Meteorología externa y teledetección

- **Utilidad.** Alta como entrada del control predictivo; sin él, moderada.
- **Viabilidad.** Alta para la previsión: Open-Meteo publica con licencia CC BY 4.0 y capa gratuita
  no comercial [OPEN-METEO]. Nula para Sentinel-2 en una nave de 200 m²: 10 m de píxel no resuelven
  nada dentro de un invernadero [SENTINEL-2].
- **Datos.** Previsión horaria por coordenadas.
- **Complejidad.** Baja.
- **Arquitectura.** Adaptador con la misma interfaz que el tiempo sintético, caché local y caída a
  sintético cuando no hay red, siempre marcando la procedencia.
- **Dependencias.** Acceso a internet y respeto de la licencia.
- **MVP.** Sustituir el proveedor sintético por el real en una instalación con coordenadas.
- **Validación.** Error de la previsión frente a lo observado por la propia estación, publicado.

## 11. Anomalías multivariable y salud de la instrumentación

- **Utilidad.** Alta: el control de calidad actual mira cada sensor por separado y no ve
  incoherencias entre variables.
- **Viabilidad.** Alta. Isolation Forest es un buen punto de partida [LIU-2008], y los filtros de
  Kalman de la línea 7 dan además residuos que son, en sí mismos, un detector.
- **Datos.** Histórico propio, ya disponible.
- **Complejidad.** Baja-media.
- **Arquitectura.** Ventanas de todas las variables → detector no supervisado → señal de anomalía
  con las variables que más contribuyen.
- **Dependencias.** Ninguna.
- **MVP.** Residuo del modelo frente a la medida como detector, que es interpretable, antes que
  cualquier modelo no supervisado.
- **Validación.** Averías inyectadas en el simulador: deriva lenta, sensor congelado y descalibrado.

## 12. Huella ambiental por kilogramo producido

- **Utilidad.** Alta para un portafolio profesional y para la conversación real del sector.
- **Viabilidad.** Alta con los contadores que ya existen; media si se quiere un análisis de ciclo de
  vida completo, que necesita factores de fondo de bases de datos de pago.
- **Datos.** Consumos (ya registrados) y cosecha pesada (ya registrable).
- **Complejidad.** Baja en cálculo, media en honestidad metodológica.
- **Arquitectura.** Agregación por ciclo → litros por kilogramo, kWh por kilogramo, gramos de
  fertilizante por kilogramo → comparación entre ciclos.
- **Dependencias.** Cerrar ciclos con cosecha anotada.
- **MVP.** Indicadores por ciclo, sin convertir a CO₂ equivalente mientras no haya factores citables.
- **Validación.** Cierre de balances: lo que entra debe aparecer en el reparto.

---

## Clasificación

Impacto: cuánto cambia lo que el sistema puede afirmar. Viabilidad: con lo que hay hoy.

| Línea | Impacto | Viabilidad | Necesita hardware | Necesita datos reales |
|---|---|---|---|---|
| 7. Asimilación de datos | Muy alto | Alta | No | Deseable |
| 8. Experimentación científica | Alto | Alta | No | No |
| 6. Predicción de cosecha | Muy alto | Alta | No | Sí |
| 2. Biomasa por imagen | Alto | Alta (lechuga) | Cámara RGB-D | Públicos disponibles |
| 11. Anomalías multivariable | Alto | Alta | No | No |
| 12. Huella por kilogramo | Medio-alto | Alta | No | Cosecha pesada |
| 3. Control predictivo | Alto | Media | No | Previsión |
| 10. Meteorología externa | Medio | Alta | No | Sí |
| 4. Estrés por termografía | Alto | Media | Cámara térmica | Sí |
| 9. Nutrición por iones | Medio-alto | Media | Electrodos | Análisis |
| 5. Multiespectral | Medio | Media | Cámara y patrones | Análisis foliares |
| 1. Enfermedades por imagen | Alto si funciona | Baja | Cámaras | Etiquetado experto |

## Las tres recomendadas

1. **Asimilación de datos (línea 7).** Es la que más cambia el producto: convierte un simulador en un
   gemelo que se corrige con la realidad, y arrastra consigo la estimación de parámetros, las bandas
   de incertidumbre honestas y un detector de anomalías por residuos. No necesita comprar nada.
2. **Sistema de experimentación científica (línea 8).** Diferencia de verdad frente a cualquier panel
   comercial y demuestra criterio de ingeniería: diseño, unidad experimental, estadística y un
   informe reproducible. Barato de construir, difícil de hacer bien.
3. **Predicción de cosecha validada (línea 6).** Es la pregunta que importa económicamente y hay
   datos públicos para hacerlo con rigor. Condición: compararse siempre con una referencia trivial y
   publicar el resultado aunque sea peor.

Las líneas 11 y 12 son casi gratuitas una vez hecha la 7 y se recomiendan como acompañamiento. La 1
se desaconseja hasta tener imágenes propias etiquetadas: con conjuntos públicos de laboratorio solo
produciría una cifra bonita y falsa.
