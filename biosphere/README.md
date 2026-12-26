# BIOSPHERE

Plataforma de gestión inteligente de invernaderos: sensores, control, modelos biofísicos, predicción y simulación.

**Estado: fases 1 a 4, 7 y 8 de 10.** Hay modelos biofísicos, invernadero virtual, motor de control
con supervisor de seguridad, API con sesiones y roles, interfaz completa, gemelo digital y búsqueda
de consignas. Falta calibrar con datos reales (fase 5), el aprendizaje automático (fase 6), las
integraciones externas y el modo hardware (fase 9) y la validación final (fase 10).

**Todo lo que se ve es simulado.** Ninguna lectura procede de un sensor físico y ningún equipo real
recibe órdenes. El modo `hardware` está bloqueado a propósito.

## Arrancar

Necesitas Docker.

```bash
cp .env.example .env      # cambia las contraseñas y la clave de sesión
docker compose up --build
```

- Interfaz: http://localhost:3000 (entra con `BIOSPHERE_ADMIN_USER` y `BIOSPHERE_ADMIN_PASSWORD`)
- API y documentación interactiva: http://localhost:8000/docs
- Perfil del tomate, con la fuente de cada valor: http://localhost:8000/api/v1/crops/tomato

El primer arranque tarda un par de minutos: el motor calcula 14 días de histórico simulado antes de
pasar a tiempo real. Se ajusta con `BIOSPHERE_HISTORY_DAYS`.

### Servicios

| Servicio | Qué hace |
|---|---|
| `db` | PostgreSQL 16 con TimescaleDB |
| `migrate` | Migraciones y datos iniciales; crea el primer administrador |
| `api` | API REST; **nunca** acciona un equipo |
| `engine` | Único proceso que mide, decide y actúa. No se debe escalar |
| `web` | Interfaz Next.js, que reexpone la API en su propio origen |

## Desarrollo

Necesitas [uv](https://docs.astral.sh/uv/). Los tests de base de datos **borran** la base que se les indique, que debe llamarse `*_test`:

```bash
uv sync
docker compose up -d db
docker compose exec db createdb -U biosphere biosphere_test
export BIOSPHERE_TEST_DATABASE_URL=postgresql+psycopg://biosphere:TU_CLAVE@localhost:5432/biosphere_test
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy core models simulation iot automation database backend
uv run python documentation/validacion/comprobacion_diseno.py
```

La interfaz tiene dos baterías. La de su lógica no necesita nada; la de las pantallas necesita la
aplicación levantada y un Chromium en la máquina, y si no responde lo dice en vez de fingir que pasa:

```bash
cd frontend
npm test          # formato de cifras y cliente de la API
npm run test:e2e  # las once pantallas, en un navegador de verdad
```

Los tests del enlace MQTT levantan un intermediario de verdad en un puerto libre. Sin él se saltan,
y lo dicen:

```bash
sudo apt install mosquitto      # o el paquete equivalente de tu sistema
```

Para trabajar sin Docker hacen falta tres procesos, además de la base de datos. El motor es único
por instalación; de ejecutores de la cola puede haber los que se quiera:

```bash
export BIOSPHERE_DATABASE_URL=... BIOSPHERE_SECRET_KEY=...   # 32 caracteres o más
uv run alembic upgrade head
BIOSPHERE_ADMIN_USER=admin BIOSPHERE_ADMIN_PASSWORD=... uv run python -m biosphere.database.seed
uv run python -m biosphere.backend.engine &                   # motor de control
uv run python -m biosphere.backend.worker &                   # cálculos largos de la cola
uv run uvicorn --factory biosphere.backend.app:create_app --port 8000 &
cd frontend && npm install && npm run dev                     # http://localhost:3000
```

Sin esa variable, los tests de base de datos se omiten. Tras cambiar `schema.py`, genera la migración con `uv run alembic revision --autogenerate -m "descripción"`.

## Documentación

1. [Especificación](documentation/PROJECT_SPEC.md): qué es, qué promete y qué se niega a hacer
2. [Arquitectura](documentation/ARCHITECTURE.md): módulos, datos, control, seguridad y riesgos
3. [Modelos científicos](documentation/SCIENTIFIC_MODELS.md): ecuaciones, hipótesis y límites
4. [Roadmap maestro](documentation/ROADMAP.md): quince fases, dependencias y cambios de orden justificados
5. [Estado real](documentation/PROGRESS.md): qué funciona, qué solo lo parece, deuda técnica y siguiente tarea
6. [Decisiones técnicas](documentation/TECHNICAL_DECISIONS.md): cada decisión con su motivo
7. [Pruebas](documentation/TESTING.md): estrategia y criterios de aceptación
8. [Investigación de I+D](documentation/RESEARCH_RND.md): doce líneas estudiadas y las tres recomendadas
9. [Expansión](documentation/RESEARCH_EXPANSION.md): catorce módulos y arquitectura de complementos
10. [Alineación académica](documentation/ACADEMIC_ALIGNMENT.md): correspondencia con el grado
11. [Bibliografía](documentation/REFERENCES.md): fuentes y su nivel de comprobación

## Estructura

| Carpeta | Contenido |
|---|---|
| `core/` | Tipos, catálogos y contratos entre módulos |
| `models/` | Motor de integración, registro de sistemas, cinética, métodos numéricos y ecuaciones |
| `experiments/` | [Barridos de parámetros](experiments/README.md) ejecutables desde Python |
| `simulation/` | Invernadero virtual, tiempo sintético y gemelo digital |
| `iot/` | Instrumentos y control de calidad de las lecturas |
| `automation/` | Controladores, supervisor de seguridad y recomendaciones |
| `database/` | Esquema, migraciones y datos iniciales |
| `backend/` | API REST y motor de control |
| `frontend/` | Interfaz Next.js |
| `datasets/` | Perfiles de cultivo |
| `infrastructure/` | Imágenes Docker |
| `tests/`, `documentation/` | |

`intelligence/` se creará en la fase 6, cuando haya datos reales con los que entrenar; su
responsabilidad ya está definida en la arquitectura.
