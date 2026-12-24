# BIOSPHERE

Plataforma de gestión inteligente de invernaderos: sensores, control, modelos biofísicos, predicción y simulación.

**Estado: Fase 1 de 10.** Hay arquitectura, esquema de datos, tres perfiles de cultivo y una API de consulta. Todavía no hay simulador, control, IA ni interfaz.

## Arrancar

Necesitas Docker.

```bash
cp .env.example .env      # y cambia la contraseña
docker compose up --build
```

- API y documentación interactiva: http://localhost:8000/docs
- Perfil del tomate, con la fuente de cada valor: http://localhost:8000/api/v1/crops/tomato

## Desarrollo

Necesitas [uv](https://docs.astral.sh/uv/). Los tests de base de datos **borran** la base que se les indique, que debe llamarse `*_test`:

```bash
uv sync
docker compose up -d db
docker compose exec db createdb -U biosphere biosphere_test
export BIOSPHERE_TEST_DATABASE_URL=postgresql+psycopg://biosphere:TU_CLAVE@localhost:5432/biosphere_test
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy core/biosphere database/biosphere backend/biosphere
uv run python documentation/validacion/comprobacion_diseno.py
```

Sin esa variable, los tests de base de datos se omiten. Tras cambiar `schema.py`, genera la migración con `uv run alembic revision --autogenerate -m "descripción"`.

## Documentación

1. [Arquitectura](documentation/01-arquitectura.md): módulos, datos, control, seguridad y riesgos
2. [Modelos matemáticos](documentation/02-modelos-matematicos.md): ecuaciones, hipótesis y límites
3. [Plan de fases](documentation/03-plan-de-fases.md): qué está hecho y qué falta
4. [Bibliografía](documentation/bibliografia.md): fuentes y su nivel de comprobación

## Estructura

| Carpeta | Contenido |
|---|---|
| `core/` | Tipos, catálogos y contratos entre módulos |
| `database/` | Esquema, migraciones y datos iniciales |
| `backend/` | API REST |
| `datasets/` | Perfiles de cultivo |
| `infrastructure/` | Imágenes Docker |
| `tests/`, `documentation/` | |

`models/`, `simulation/`, `iot/`, `automation/`, `intelligence/` y `frontend/` se crean en la fase que los llena; su responsabilidad ya está definida en la arquitectura.
