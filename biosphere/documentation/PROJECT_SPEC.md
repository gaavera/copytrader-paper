# Especificación del proyecto

Qué es BIOSPHERE, para quién, qué promete y qué se niega a hacer. Es el documento que manda: si otro
texto o una implementación lo contradice, gana este.

## 1. Qué es

Una plataforma de ingeniería de sistemas biológicos: simula, mide, controla, analiza y explica. El
invernadero es el primer sistema implementado, **no el límite de la arquitectura**: el mismo motor
debe sostener biorreactores, tratamiento de aguas y dinámica de poblaciones.

## 2. Para quién

1. Quien opera una instalación y necesita ver qué pasa, por qué y qué hacer.
2. Quien estudia o investiga sistemas biológicos y necesita experimentar con modelos sin montar el
   experimento físico.
3. Quien revisa el proyecto como muestra de trabajo de ingeniería.

## 3. Reglas que no se negocian

Estas reglas están implementadas, no solo escritas, y hay tests que las hacen cumplir.

1. **Una predicción nunca se guarda ni se muestra como una medida.** `Reading` y `Estimate` son
   tipos distintos, viven en tablas distintas y se dibujan distinto (continua frente a discontinua).
   Desde la subfase 3.5, además, todo sensor virtual produce lecturas con `Provenance.SIMULATED`
   y el tipo rechaza cualquier otra procedencia; el hardware de la fase 5 producirá `MEASURED`. La
   distinción deja de depender de recordarla.
2. **Ninguna orden llega a un equipo sin validación.** Toda orden, también la manual, pasa por el
   supervisor de seguridad con sus interbloqueos. La API no acciona: encola.
3. **El modo `hardware` está bloqueado.** La aplicación se niega a arrancar con él hasta que existan
   confirmación de estado por el dispositivo, parada de emergencia física y activación explícita de
   un administrador.
4. **No se inventan datos.** Ni mediciones, ni conexiones externas exitosas, ni referencias
   científicas. Lo que no se ha comprobado se marca como no comprobado.
5. **Todo parámetro lleva fuente** o la marca explícita de valor de demostración.
6. **Una simulación no es una validación.** Comparar el modelo consigo mismo no demuestra nada y así
   se dice en cada ficha.
7. **La IA explica, no decide.** Puede proponer y argumentar; no ejecuta acciones físicas ni cierra
   conclusiones científicas por su cuenta.
8. **Lo pendiente se declara en la aplicación**, no solo en la documentación.

## 4. Alcance de la versión actual

Dentro: invernadero simulado completo (clima, agua, sales, pH, biomasa), control con seguridad,
gemelo digital, búsqueda de consignas, recomendaciones con evidencia, histórico, consumos y
exportación.

Fuera, y declarado como tal: hardware real, aprendizaje automático entrenado, meteorología externa,
bioinformática, robótica, visión artificial y todo lo demás del roadmap.

## 5. Requisitos de calidad

| Requisito | Cómo se comprueba |
|---|---|
| Corrección científica antes que cantidad de funciones | Tests de propiedades: balances, estados estacionarios, convergencia |
| Tipado y estilo | `ruff` y `mypy --strict` sin excepciones silenciadas |
| Reproducibilidad | Semilla y versión de modelo en todo resultado |
| Trazabilidad | Toda orden queda registrada con su origen, su usuario y su resultado |
| Arranque de una pieza | `docker compose up` deja la plataforma funcionando |
| Idioma | Toda la aplicación y la documentación, en español |

## 6. Diseño

Densidad de instrumento, no de panel decorativo: tablas antes que tarjetas, verde funcional, el
color saturado reservado a las alarmas, cifras tabulares y procedencia siempre visible. Sin emojis,
degradados, cristales ni iconos decorativos.

## 7. Documentos

| Documento | Contenido |
|---|---|
| [PROJECT_SPEC.md](PROJECT_SPEC.md) | Este |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Módulos, datos, control, seguridad, API |
| [ROADMAP.md](ROADMAP.md) | Orden de desarrollo y dependencias |
| [PROGRESS.md](PROGRESS.md) | Estado real, deuda técnica y siguiente tarea |
| [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) | Decisiones con su motivo y su alternativa descartada |
| [SCIENTIFIC_MODELS.md](SCIENTIFIC_MODELS.md) | Ecuaciones, hipótesis y límites |
| [TESTING.md](TESTING.md) | Estrategia de pruebas y criterios de aceptación |
| [RESEARCH_RND.md](RESEARCH_RND.md) | Doce líneas de I+D investigadas |
| [RESEARCH_EXPANSION.md](RESEARCH_EXPANSION.md) | Catorce expansiones y arquitectura de complementos |
| [ACADEMIC_ALIGNMENT.md](ACADEMIC_ALIGNMENT.md) | Correspondencia con el grado y módulos futuros |
| [REFERENCES.md](REFERENCES.md) | Fuentes con su nivel de comprobación |
