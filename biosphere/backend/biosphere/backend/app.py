from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from biosphere.backend.config import Settings
from biosphere.core.actuators import ACTUATORS, ActuatorType, DeviceMode
from biosphere.core.crops import CropProfile
from biosphere.core.variables import VARIABLES, Variable
from biosphere.database.schema import Crop
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import create_engine, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


class Health(BaseModel):
    status: str
    device_mode: DeviceMode


class Readiness(BaseModel):
    status: str
    schema_revision: str


class VariableOut(BaseModel):
    id: Variable
    label: str
    unit: str
    minimum: float
    maximum: float
    sampling_seconds: int


class ActuatorOut(BaseModel):
    id: ActuatorType
    label: str
    electric_w_m2: float
    modulating: bool


class CropSummary(BaseModel):
    slug: str
    name: str
    version: int


def get_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = create_engine(
            str(config.database_url), pool_pre_ping=True, connect_args={"connect_timeout": 3}
        )
        yield
        app.state.engine.dispose()

    app = FastAPI(title="BIOSPHERE", version="0.1.0", lifespan=lifespan)

    @app.get("/health", tags=["sistema"], summary="El proceso está vivo")
    def health() -> Health:
        return Health(status="ok", device_mode=config.device_mode)

    @app.get("/ready", tags=["sistema"], summary="La base de datos responde y está migrada")
    def ready(session: SessionDep) -> Readiness:
        try:
            revision = session.scalar(text("SELECT version_num FROM alembic_version"))
        except SQLAlchemyError:
            revision = None
        if revision is None:
            raise HTTPException(503, "Base de datos no disponible o sin migrar")
        return Readiness(status="ready", schema_revision=revision)

    @app.get("/api/v1/catalog/variables", tags=["catálogo"])
    def variables() -> list[VariableOut]:
        return [
            VariableOut(
                id=v,
                label=s.label,
                unit=s.unit,
                minimum=s.minimum,
                maximum=s.maximum,
                sampling_seconds=s.sampling_seconds,
            )
            for v, s in VARIABLES.items()
        ]

    @app.get("/api/v1/catalog/actuators", tags=["catálogo"])
    def actuators() -> list[ActuatorOut]:
        return [
            ActuatorOut(id=a, label=s.label, electric_w_m2=s.electric_w_m2, modulating=s.modulating)
            for a, s in ACTUATORS.items()
        ]

    @app.get("/api/v1/crops", tags=["cultivos"], summary="Última versión de cada cultivo")
    def crops(session: SessionDep) -> list[CropSummary]:
        latest = select(Crop).ext(distinct_on(Crop.slug)).order_by(Crop.slug, Crop.version.desc())
        return [CropSummary(slug=c.slug, name=c.name, version=c.version) for c in session.scalars(latest)]

    @app.get("/api/v1/crops/{slug}", tags=["cultivos"], summary="Perfil con la evidencia de cada valor")
    def crop(slug: str, session: SessionDep) -> CropProfile:
        profile: dict[str, Any] | None = session.scalar(
            select(Crop.profile).where(Crop.slug == slug).order_by(Crop.version.desc()).limit(1)
        )
        if profile is None:
            raise HTTPException(404, f"No existe el cultivo '{slug}'")
        return CropProfile.model_validate(profile)

    return app
