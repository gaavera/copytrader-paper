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

Para trabajar sin Docker hacen falta dos procesos, además de la base de datos:

```bash
export BIOSPHERE_DATABASE_URL=... BIOSPHERE_SECRET_KEY=...   # 32 caracteres o más
uv run alembic upgrade head
BIOSPHERE_ADMIN_USER=admin BIOSPHERE_ADMIN_PASSWORD=... uv run python -m biosphere.database.seed
uv run python -m biosphere.backend.engine &                   # motor de control
uv run uvicorn --factory biosphere.backend.app:create_app --port 8000 &
cd frontend && npm install && npm run dev                     # http://localhost:3000
```

Sin esa variable, los tests de base de datos se omiten. Tras cambiar `schema.py`, genera la migración con `uv run alembic revision --autogenerate -m "descripción"`.

## Documentación

1. [Arquitectura](documentation/01-arquitectura.md): módulos, datos, control, seguridad y riesgos
2. [Modelos matemáticos](documentation/02-modelos-matematicos.md): ecuaciones, hipótesis y límites
3. [Plan de fases](documentation/03-plan-de-fases.md): qué está hecho y qué falta
4. [Investigación de I+D](documentation/04-innovacion.md): doce líneas estudiadas y las tres recomendadas
5. [Expansión](documentation/05-expansion.md): de invernadero a plataforma de sistemas biológicos
6. [Alineación académica](documentation/06-alineacion-academica.md): correspondencia con el grado y módulos futuros
7. [Bibliografía](documentation/bibliografia.md): fuentes y su nivel de comprobación

## Estructura

| Carpeta | Contenido |
|---|---|
| `core/` | Tipos, catálogos y contratos entre módulos |
| `models/` | Ecuaciones biofísicas puras, sin base de datos ni API |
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
