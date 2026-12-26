import csv
import io
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from biosphere.automation.advice import Recommendation, recommend
from biosphere.automation.controller import Outside
from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.backend import projection
from biosphere.backend.config import Settings
from biosphere.backend.explanation import brief_for
from biosphere.backend.queries import (
    bucket_seconds,
    current_cycle,
    engine_state,
    get_greenhouse,
    is_online,
    latest_readings,
    published_crop,
    sensor_status,
    setpoints,
    targets,
)
from biosphere.backend.security import (
    COOKIE,
    SESSION_HOURS,
    AdminDep,
    Identity,
    LoginGuard,
    OperatorDep,
    Role,
    SessionDep,
    UserDep,
    authenticate,
    issue_token,
)
from biosphere.backend.worker import PAYLOADS
from biosphere.core.actuators import ACTUATORS, ActuatorType, ControlMode, DeviceMode
from biosphere.core.crops import CropProfile
from biosphere.core.ports import CommandOrigin
from biosphere.core.provenance import Provenance
from biosphere.core.variables import VARIABLES, Variable
from biosphere.database.passwords import hash_password
from biosphere.database.queue import Counts, counts, enqueue
from biosphere.database.schema import (
    Actuator,
    ActuatorCommand,
    Alert,
    CommandStatus,
    Crop,
    CropCycle,
    Estimate,
    Event,
    Greenhouse,
    Job,
    ResourceUsage,
    Sensor,
    SensorCalibration,
    SensorReading,
    User,
    WeatherObservation,
)
from biosphere.intelligence.narrative import narrate, publish
from biosphere.iot import calibration as metrology
from biosphere.models.greenhouse import MODEL_VERSION
from biosphere.models.psychrometrics import vapour_pressure_deficit
from biosphere.simulation.scenarios import Result, Scenario, Tariffs, run_scenario
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

# --- esquemas -----------------------------------------------------------------------------


class Health(BaseModel):
    status: str
    device_mode: DeviceMode


class Readiness(BaseModel):
    status: str
    schema_revision: str


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[\w.@-]+$")
    password: str = Field(min_length=10, max_length=200)
    role: Role


class VariableOut(BaseModel):
    id: Variable
    label: str
    unit: str
    minimum: float
    maximum: float
    sampling_seconds: int


class ActuatorKindOut(BaseModel):
    id: ActuatorType
    label: str
    electric_w_m2: float
    modulating: bool


class CropSummary(BaseModel):
    slug: str
    name: str
    version: int


class GreenhouseOut(BaseModel):
    id: int
    name: str
    floor_area_m2: float
    timezone: str
    crop: str
    control_mode: ControlMode
    device_mode: DeviceMode


class CalibrationIn(BaseModel):
    """Una comparación contra un patrón. El patrón es obligatorio: sin él no hay trazabilidad."""

    ts: datetime
    reference: float
    measured: float
    standard: str = Field(min_length=1, max_length=120)
    interval_days: int = Field(default=90, ge=1, le=3650)
    note: str | None = Field(default=None, max_length=500)


class CalibrationOut(BaseModel):
    id: int
    sensor_id: str
    ts: datetime
    reference: float
    measured: float
    standard: str
    operator: str
    interval_days: int
    note: str | None


class CalibrationStatus(BaseModel):
    """Lo que se puede afirmar hoy de un instrumento a partir de su historial."""

    sensor_id: str
    label: str
    unit: str
    applies: bool  # en modo simulado no hay instrumento que calibrar, y se dice en vez de avisar
    calibrations: int
    last: datetime | None
    days_since: float | None
    interval_days: float
    due_in_days: float | None
    overdue: bool
    offset: float | None  # corrección del cero de la última calibración
    gain: float | None  # None si solo hubo un patrón: con un punto no se afirma ganancia
    drift_per_day: float | None
    expected_error: float | None  # error de cero que cabe esperar hoy


class SensorOut(BaseModel):
    id: str
    variable: Variable
    label: str
    unit: str
    location: str
    sampling_seconds: int
    operating_min: float
    operating_max: float
    enabled: bool
    status: str
    value: float | None  # última lectura buena
    value_ts: datetime | None
    last_ts: datetime | None
    source: str | None
    target: tuple[float, float] | None
    in_target: bool | None
    change_1h: float | None


class ActuatorOut(BaseModel):
    id: str
    type: ActuatorType
    label: str
    location: str
    modulating: bool
    enabled: bool
    level: float
    power_w: float
    rated_power_w: float
    notes: list[str]
    hours_today: float


class AlertOut(BaseModel):
    id: int
    key: str
    severity: str
    message: str
    opened_at: datetime
    closed_at: datetime | None
    acknowledged_by: str | None


class CycleOut(BaseModel):
    id: int
    crop: str
    slug: str
    planted_on: date
    ended_on: date | None
    day: int
    expected_days: tuple[float, float]
    plants_per_m2: float
    measured_yield_kg_m2: float | None


class WeatherOut(BaseModel):
    ts: datetime
    provider: str
    source: str
    temperature_c: float
    relative_humidity_pct: float
    solar_radiation_w_m2: float
    wind_speed_m_s: float


class Snapshot(BaseModel):
    greenhouse: GreenhouseOut
    server_time: datetime
    engine_ts: datetime
    online: bool
    is_day: bool
    cycle: CycleOut
    sensors: list[SensorOut]
    actuators: list[ActuatorOut]
    alerts: list[AlertOut]
    pending_approvals: int
    weather: WeatherOut | None
    vpd_kpa: float | None  # derivado de temperatura y humedad
    estimates: dict[str, float]
    model_version: str


class Point(BaseModel):
    ts: datetime
    avg: float | None
    min: float | None
    max: float | None


class Series(BaseModel):
    variable: str
    unit: str
    source: str
    bucket_seconds: int
    points: list[Point]


class CommandIn(BaseModel):
    actuator_id: str
    level: float = Field(ge=0, le=1)
    reason: str = Field("Orden manual", min_length=1, max_length=200)


class CommandOut(BaseModel):
    id: int
    actuator_id: str
    label: str
    origin: CommandOrigin
    status: CommandStatus
    requested_level: float
    applied_level: float | None
    reason: str
    notes: list[str]
    username: str | None
    issued_at: datetime
    expires_at: datetime
    resolved_at: datetime | None


class ModeIn(BaseModel):
    mode: ControlMode


class DeviceIn(BaseModel):
    enabled: bool


class ControlOut(BaseModel):
    mode: ControlMode
    settings: ControlSettings
    setpoints: Setpoints


class Activity(BaseModel):
    ts: datetime
    kind: str
    title: str
    detail: str
    severity: str


class CycleIn(BaseModel):
    crop: str
    plants_per_m2: float = Field(gt=0, le=60)


class CycleEnd(BaseModel):
    measured_yield_kg_m2: float | None = Field(None, ge=0, le=200)


class UsageDay(BaseModel):
    day: date
    irrigation_l: float
    cooling_l: float
    drainage_l: float
    heat_kwh: float
    fertiliser_g: float
    electricity_kwh: dict[str, float]
    cost: float


class Statistic(BaseModel):
    variable: Variable
    label: str
    unit: str
    mean: float | None
    minimum: float | None
    maximum: float | None
    deviation: float | None
    in_target: float | None  # fracción de lecturas buenas dentro del rango
    availability: float  # fracción de lecturas buenas
    count: int


class ModelCard(BaseModel):
    name: str
    kind: str
    status: Literal["active", "pending"]
    version: str | None
    inputs: str
    target: str
    validation: str
    limitations: str


class TwinIn(BaseModel):
    crop: str
    days: Literal[1, 7, 30]
    scenarios: list[Scenario] = Field(min_length=1, max_length=2)
    tariffs: Tariffs = Tariffs()


class JobIn(BaseModel):
    """Petición de encolado. El contenido lo valida el ejecutor, que es quien sabe hacerlo."""

    kind: Literal["barrido", "optimizacion"]
    payload: dict[str, Any]


class FactOut(BaseModel):
    """Un hecho del brief: lo que se puede afirmar, con su valor, su procedencia y su origen."""

    text: str
    value: float
    unit: str
    provenance: Provenance
    source: str


class ExplanationOut(BaseModel):
    """Texto auditado del estado. `available` en falso: no hay hechos, y entonces no se dice nada."""

    text: str
    facts: list[FactOut]
    warning: str
    available: bool


class JobOut(BaseModel):
    """Estado de un trabajo. `result` solo viene cuando está hecho; `error`, cuando ha fallado."""

    id: int
    kind: str
    status: Literal["pending", "running", "done", "failed"]
    progress: float
    attempts: int
    max_attempts: int
    username: str | None
    greenhouse_id: int | None
    created_at: datetime
    claimed_at: datetime | None
    finished_at: datetime | None
    #: Hasta cuándo vale el arrendamiento del ejecutor que lo tiene. Vencido, otro puede recogerlo.
    lease_until: datetime | None
    result: dict[str, Any] | None
    error: str | None


class OptimiseIn(BaseModel):
    tariffs: Tariffs = Tariffs()
    weights: projection.Weights = projection.Weights()


MODELS = [
    ModelCard(
        name="Invernadero y cultivo", kind="Mecanicista (ecuaciones diferenciales)", status="active",
        version=MODEL_VERSION, inputs="Tiempo exterior, actuadores, perfil del cultivo",
        target="Clima, agua, sales y biomasa", validation="Cierre de balances y convergencia. Sin datos reales",
        limitations="Parámetros de demostración; crecimiento transferido de lechuga a tomate y pimiento",
    ),
    ModelCard(
        name="Anomalías en sensores", kind="Reglas: rango, velocidad de cambio, valor congelado", status="active",
        version="calidad-1.0", inputs="Lecturas de cada sensor", target="Calidad: buena, sospechosa o mala",
        validation="Tests con averías inyectadas", limitations="No detecta derivas lentas",
    ),
    ModelCard(
        name="Riesgo ambiental de hongos", kind="Índice por horas de humedad y temperatura", status="active",
        version="riesgo-1.0", inputs="Temperatura, humedad relativa", target="Índice de 0 a 1",
        validation="Sin calibrar", limitations="Condiciones favorables, no diagnóstico de enfermedad",
    ),
    ModelCard(
        name="Rendimiento por aprendizaje automático", kind="Regresión, por comparar", status="pending",
        version=None, inputs="Clima, riego y mediciones de cultivo reales", target="Cosecha semanal",
        validation="Pendiente: necesita el conjunto AGC-2019", limitations="No se entrena con datos simulados",
    ),
    ModelCard(
        name="Anomalías multivariable", kind="Isolation Forest", status="pending", version=None,
        inputs="Todas las variables a la vez", target="Comportamiento inusual",
        validation="Pendiente de datos reales", limitations="Detecta rarezas, no sus causas",
    ),
]  # fmt: skip


def _cycle(session: Session, greenhouse: Greenhouse) -> tuple[CycleOut, CropProfile]:
    cycle, crop = current_cycle(session, greenhouse.id)
    return _cycle_out(cycle, crop, greenhouse), crop


def _cycle_out(cycle: CropCycle, crop: CropProfile, greenhouse: Greenhouse) -> CycleOut:
    today = cycle.ended_on or datetime.now(ZoneInfo(greenhouse.timezone)).date()
    days = crop.growth.cycle_days
    return CycleOut(
        id=cycle.id,
        crop=crop.name,
        slug=crop.slug,
        planted_on=cycle.planted_on,
        ended_on=cycle.ended_on,
        day=max(0, (today - cycle.planted_on).days),
        expected_days=(days.min, days.max),
        plants_per_m2=cycle.plants_per_m2,
        measured_yield_kg_m2=cycle.measured_yield_kg_m2,
    )


def _command_out(command: ActuatorCommand, kind: str) -> CommandOut:
    return CommandOut(
        id=command.id,
        actuator_id=command.actuator_id,
        label=ACTUATORS[ActuatorType(kind)].label,
        origin=CommandOrigin(command.origin),
        status=CommandStatus(command.status),
        requested_level=command.requested_level,
        applied_level=command.applied_level,
        reason=command.reason,
        notes=command.evidence.get("notes", []),
        username=command.username,
        issued_at=command.issued_at,
        expires_at=command.expires_at,
        resolved_at=command.resolved_at,
    )


def _audit(session: Session, user: Identity, greenhouse_id: int | None, message: str) -> None:
    session.add(
        Event(
            greenhouse_id=greenhouse_id, kind="user", severity="info", message=message,
            data={"username": user.username},
        )
    )  # fmt: skip


def _weather(session: Session, greenhouse_id: int) -> WeatherObservation | None:
    return session.scalar(
        select(WeatherObservation)
        .where(WeatherObservation.greenhouse_id == greenhouse_id)
        .order_by(WeatherObservation.ts.desc())
        .limit(1)
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = create_engine(
            str(config.database_url), pool_pre_ping=True, connect_args={"connect_timeout": 3}
        )
        yield
        app.state.engine.dispose()

    app = FastAPI(title="BIOSPHERE", version="0.3.0", lifespan=lifespan)
    app.state.settings = config
    guard = LoginGuard()
    heavy = threading.Semaphore(2)  # cálculos largos simultáneos
    projections: dict[int, tuple[tuple[int, str], projection.Projection]] = {}

    # --- sistema ----------------------------------------------------------------------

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

    # --- sesión y usuarios ------------------------------------------------------------

    @app.post("/api/v1/auth/login", tags=["sesión"])
    def login(body: Login, response: Response, session: SessionDep) -> Identity:
        user = authenticate(session, guard, body.username, body.password)
        response.set_cookie(
            COOKIE, issue_token(user, config), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict",
            secure=config.secure_cookies,
        )  # fmt: skip
        return Identity.model_validate({"username": user.username, "role": user.role})

    @app.post("/api/v1/auth/logout", tags=["sesión"], status_code=204)
    def logout(response: Response) -> None:
        response.delete_cookie(COOKIE)

    @app.get("/api/v1/auth/me", tags=["sesión"])
    def me(user: UserDep) -> Identity:
        return user

    @app.get("/api/v1/users", tags=["sesión"])
    def users(_: AdminDep, session: SessionDep) -> list[Identity]:
        rows = session.scalars(select(User).order_by(User.username))
        return [Identity.model_validate({"username": u.username, "role": u.role}) for u in rows]

    @app.post("/api/v1/users", tags=["sesión"], status_code=201)
    def create_user(body: NewUser, admin: AdminDep, session: SessionDep) -> Identity:
        session.add(User(username=body.username, password_hash=hash_password(body.password), role=body.role))
        _audit(session, admin, None, f"Usuario «{body.username}» creado con rol {body.role}")
        try:
            session.commit()
        except IntegrityError:
            raise HTTPException(409, "Ese usuario ya existe") from None
        return Identity(username=body.username, role=body.role)

    @app.delete("/api/v1/users/{username}", tags=["sesión"], status_code=204)
    def delete_user(username: str, admin: AdminDep, session: SessionDep) -> None:
        if username == admin.username:
            raise HTTPException(409, "No puedes eliminar tu propio usuario")
        user = session.get(User, username)
        if user is None:
            raise HTTPException(404, "No existe ese usuario")
        session.delete(user)
        _audit(session, admin, None, f"Usuario «{username}» eliminado")
        session.commit()

    # --- catálogo ---------------------------------------------------------------------

    @app.get("/api/v1/catalog/variables", tags=["catálogo"], summary="Variables y su instrumentación")
    def variables(_: UserDep) -> list[VariableOut]:
        return [
            VariableOut(
                id=v, label=s.label, unit=s.unit, minimum=s.minimum, maximum=s.maximum,
                sampling_seconds=s.sampling_seconds,
            )
            for v, s in VARIABLES.items()
        ]  # fmt: skip

    @app.get("/api/v1/catalog/actuators", tags=["catálogo"], summary="Tipos de actuador")
    def actuator_kinds(_: UserDep) -> list[ActuatorKindOut]:
        return [
            ActuatorKindOut(id=a, label=s.label, electric_w_m2=s.electric_w_m2, modulating=s.modulating)
            for a, s in ACTUATORS.items()
        ]

    # --- cultivos ---------------------------------------------------------------------

    @app.get("/api/v1/crops", tags=["cultivos"], summary="Última versión de cada cultivo")
    def crops(_: UserDep, session: SessionDep) -> list[CropSummary]:
        latest = select(Crop).ext(distinct_on(Crop.slug)).order_by(Crop.slug, Crop.version.desc())
        return [CropSummary(slug=c.slug, name=c.name, version=c.version) for c in session.scalars(latest)]

    @app.get("/api/v1/crops/{slug}", tags=["cultivos"], summary="Perfil con la evidencia de cada valor")
    def crop(slug: str, _: UserDep, session: SessionDep) -> CropProfile:
        return CropProfile.model_validate(published_crop(session, slug).profile)

    # --- invernaderos -----------------------------------------------------------------

    def _greenhouse_out(session: Session, g: Greenhouse) -> GreenhouseOut:
        return GreenhouseOut(
            id=g.id, name=g.name, floor_area_m2=g.floor_area_m2, timezone=g.timezone,
            crop=current_cycle(session, g.id)[1].name, control_mode=ControlMode(g.control_mode),
            device_mode=DeviceMode(g.device_mode),
        )  # fmt: skip

    @app.get("/api/v1/greenhouses", tags=["invernadero"])
    def greenhouses(_: UserDep, session: SessionDep) -> list[GreenhouseOut]:
        return [
            _greenhouse_out(session, g) for g in session.scalars(select(Greenhouse).order_by(Greenhouse.id))
        ]

    @app.get("/api/v1/greenhouses/{gid}/snapshot", tags=["invernadero"], summary="Estado completo actual")
    def snapshot(gid: int, _: UserDep, session: SessionDep) -> Snapshot:
        g, now = get_greenhouse(session, gid), datetime.now(UTC)
        state, (cycle, crop) = engine_state(session, gid), _cycle(session, g)
        local = now.astimezone(ZoneInfo(g.timezone))
        is_day = 8 <= local.hour < 20
        limits, rows = targets(crop, setpoints(g, crop), is_day), latest_readings(session, gid)
        sensors = []
        for s in session.scalars(select(Sensor).where(Sensor.greenhouse_id == gid)):
            variable, row = Variable(s.variable), rows.get(s.id)
            value = row.good_value if row else None
            limit = limits.get(variable)
            sensors.append(
                SensorOut(
                    id=s.id, variable=variable, label=VARIABLES[variable].label, unit=s.unit, location=s.location,
                    sampling_seconds=s.sampling_seconds, operating_min=s.operating_min,
                    operating_max=s.operating_max, enabled=s.enabled, status=sensor_status(s, row, now),
                    value=value, value_ts=row.good_ts if row else None, last_ts=row.ts if row else None,
                    source=row.source if row else None, target=limit,
                    in_target=limit[0] <= value <= limit[1] if limit and value is not None else None,
                    change_1h=value - row.past_value if row and value is not None and row.past_value is not None else None,
                )
            )  # fmt: skip
        order = list(Variable)
        sensors.sort(key=lambda s: order.index(s.variable))
        midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
        hours = _running_hours(session, gid, midnight, now)
        actuators = [
            ActuatorOut(
                id=a.id, type=ActuatorType(a.type), label=ACTUATORS[ActuatorType(a.type)].label, location=a.location,
                modulating=ACTUATORS[ActuatorType(a.type)].modulating, enabled=a.enabled,
                level=state.data["levels"][a.type], power_w=state.data["levels"][a.type] * a.rated_power_w,
                rated_power_w=a.rated_power_w, notes=state.data.get("notes", {}).get(a.type, []),
                hours_today=hours.get(a.id, 0.0),
            )
            for a in session.scalars(select(Actuator).where(Actuator.greenhouse_id == gid))
        ]  # fmt: skip
        kinds = list(ActuatorType)
        actuators.sort(key=lambda a: kinds.index(a.type))
        alerts = session.scalars(
            select(Alert)
            .where(Alert.greenhouse_id == gid, Alert.closed_at.is_(None))
            .order_by(Alert.opened_at.desc())
        )
        estimates = session.execute(
            select(Estimate.quantity, Estimate.value)
            .ext(distinct_on(Estimate.quantity))
            .where(Estimate.greenhouse_id == gid)
            .order_by(Estimate.quantity, Estimate.ts.desc())
        )
        proposals = session.scalar(
            select(func.count())
            .select_from(ActuatorCommand)
            .join(Actuator)
            .where(
                Actuator.greenhouse_id == gid,
                ActuatorCommand.status == CommandStatus.PROPOSED.value,
                ActuatorCommand.expires_at > now,
            )
        )
        by_variable = {s.variable: s.value for s in sensors}
        t, rh = by_variable.get(Variable.AIR_TEMPERATURE), by_variable.get(Variable.RELATIVE_HUMIDITY)
        weather = _weather(session, gid)
        return Snapshot(
            greenhouse=_greenhouse_out(session, g), server_time=now, engine_ts=state.ts, online=is_online(state),
            is_day=is_day, cycle=cycle, sensors=sensors, actuators=actuators,
            alerts=[AlertOut.model_validate(a, from_attributes=True) for a in alerts],
            pending_approvals=proposals or 0,
            weather=WeatherOut.model_validate(weather, from_attributes=True) if weather else None,
            vpd_kpa=vapour_pressure_deficit(t, rh) if t is not None and rh is not None else None,
            estimates={q: v for q, v in estimates}, model_version=MODEL_VERSION,
        )  # fmt: skip

    def _running_hours(session: Session, gid: int, start: datetime, end: datetime) -> dict[str, float]:
        """Horas con nivel > 0 desde `start`, incluyendo el nivel que ya traía cada equipo."""
        rows = session.execute(
            text("""
            WITH changes AS (
                SELECT actuator_id, greatest(ts, :start) AS ts, level FROM actuator_state
                JOIN actuator a ON a.id = actuator_id WHERE a.greenhouse_id = :gh AND ts >= :start
                UNION ALL
                SELECT a.id, :start, p.level FROM actuator a CROSS JOIN LATERAL (
                    SELECT level FROM actuator_state s WHERE s.actuator_id = a.id AND s.ts < :start
                    ORDER BY ts DESC LIMIT 1) p WHERE a.greenhouse_id = :gh),
            spans AS (SELECT actuator_id, level, ts,
                lead(ts, 1, :end) OVER (PARTITION BY actuator_id ORDER BY ts) AS until FROM changes)
            SELECT actuator_id, sum(extract(epoch FROM until - ts)) / 3600 AS hours
            FROM spans WHERE level > 0 GROUP BY actuator_id"""),
            {"gh": gid, "start": start, "end": end},
        )
        return {r.actuator_id: float(r.hours) for r in rows}

    @app.get("/api/v1/greenhouses/{gid}/series", tags=["invernadero"], summary="Histórico agregado")
    def series(
        gid: int,
        _: UserDep,
        session: SessionDep,
        variable: Variable,
        hours: Annotated[int, Query(ge=1, le=24 * 60)] = 24,
    ) -> Series:
        get_greenhouse(session, gid)
        span = timedelta(hours=hours)
        width = bucket_seconds(span)
        rows = session.execute(
            text("""
            SELECT date_bin(make_interval(secs => :width), r.ts, 'epoch') AS ts, avg(r.value) AS avg,
                   min(r.value) AS min, max(r.value) AS max
            FROM sensor_reading r JOIN sensor s ON s.id = r.sensor_id
            WHERE s.greenhouse_id = :gh AND s.variable = :variable AND r.quality = 'good' AND r.ts > :start
            GROUP BY 1 ORDER BY 1"""),
            {"width": width, "gh": gid, "variable": variable.value, "start": datetime.now(UTC) - span},
        ).all()
        return Series(
            variable=variable, unit=VARIABLES[variable].unit, source="simulated", bucket_seconds=width,
            points=[Point(ts=r.ts, avg=r.avg, min=r.min, max=r.max) for r in rows],
        )  # fmt: skip

    ESTIMATES = {
        "biomass": "g MS/m²", "leaf_area_index": "m²/m²", "transpiration": "L/m²·h", "growth_rate": "g MS/m²·h",
        "water_stress": "0-1", "fungal_risk": "0-1",
    }  # fmt: skip

    @app.get("/api/v1/greenhouses/{gid}/estimates", tags=["invernadero"], summary="Series de los modelos")
    def estimates(
        gid: int,
        _: UserDep,
        session: SessionDep,
        quantity: str,
        hours: Annotated[int, Query(ge=1, le=24 * 60)] = 168,
    ) -> Series:
        if quantity not in ESTIMATES:
            raise HTTPException(404, "Magnitud desconocida")
        span = timedelta(hours=hours)
        width = max(600, bucket_seconds(span))
        rows = session.execute(
            text("""
            SELECT date_bin(make_interval(secs => :width), ts, 'epoch') AS ts, avg(value) AS avg,
                   min(value) AS min, max(value) AS max FROM estimate
            WHERE greenhouse_id = :gh AND quantity = :q AND ts > :start GROUP BY 1 ORDER BY 1"""),
            {"width": width, "gh": gid, "q": quantity, "start": datetime.now(UTC) - span},
        ).all()
        return Series(
            variable=quantity, unit=ESTIMATES[quantity], source="estimated", bucket_seconds=width,
            points=[Point(ts=r.ts, avg=r.avg, min=r.min, max=r.max) for r in rows],
        )  # fmt: skip

    @app.get("/api/v1/greenhouses/{gid}/activity", tags=["invernadero"])
    def activity(
        gid: int, _: UserDep, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 40
    ) -> list[Activity]:
        commands = (
            select(
                ActuatorCommand.issued_at.label("ts"), Actuator.type.label("kind"),
                ActuatorCommand.applied_level.label("level"), ActuatorCommand.reason.label("detail"),
                ActuatorCommand.origin.label("severity"),
            )
            .join(Actuator)
            .where(Actuator.greenhouse_id == gid, ActuatorCommand.status == CommandStatus.APPLIED.value)
            .order_by(ActuatorCommand.issued_at.desc())
            .limit(limit)
        )  # fmt: skip
        out = []
        for row in session.execute(commands):
            label = ACTUATORS[ActuatorType(row.kind)].label
            action = "apagado" if not row.level else f"al {100 * row.level:.0f} %"
            out.append(
                Activity(
                    ts=row.ts, kind=row.kind, title=f"{label}: {action}", detail=row.detail,
                    severity="warning" if row.severity == CommandOrigin.SAFETY.value else "info",
                )
            )  # fmt: skip
        alerts = (
            select(Alert.opened_at.label("ts"), Alert.message, Alert.severity)
            .where(Alert.greenhouse_id == gid)
            .order_by(Alert.opened_at.desc())
            .limit(limit)
        )
        events = (
            select(Event.ts, Event.message, Event.severity)
            .where(Event.greenhouse_id == gid)
            .order_by(Event.ts.desc())
            .limit(limit)
        )
        for kind, query in (("alert", alerts), ("event", events)):
            out += [
                Activity(ts=r.ts, kind=kind, title=r.message, detail="", severity=r.severity)
                for r in session.execute(query)
            ]
        return sorted(out, key=lambda a: a.ts, reverse=True)[:limit]

    @app.get("/api/v1/greenhouses/{gid}/alerts", tags=["invernadero"])
    def alerts(
        gid: int, _: UserDep, session: SessionDep, limit: Annotated[int, Query(ge=1, le=200)] = 50
    ) -> list[AlertOut]:
        rows = session.scalars(
            select(Alert).where(Alert.greenhouse_id == gid).order_by(Alert.opened_at.desc()).limit(limit)
        )
        return [AlertOut.model_validate(a, from_attributes=True) for a in rows]

    @app.post("/api/v1/alerts/{alert_id}/acknowledge", tags=["invernadero"])
    def acknowledge(alert_id: int, user: OperatorDep, session: SessionDep) -> AlertOut:
        alert = session.get(Alert, alert_id)
        if alert is None:
            raise HTTPException(404, "No existe esa alerta")
        alert.acknowledged_by = alert.acknowledged_by or user.username
        session.commit()
        return AlertOut.model_validate(alert, from_attributes=True)

    @app.get("/api/v1/greenhouses/{gid}/anomalies", tags=["inteligencia"])
    def anomalies(gid: int, _: UserDep, session: SessionDep) -> list[Activity]:
        rows = session.scalars(
            select(Event)
            .where(Event.greenhouse_id == gid, Event.kind == "anomaly")
            .order_by(Event.ts.desc())
            .limit(50)
        )
        return [
            Activity(
                ts=e.ts, kind="anomaly", title=e.message, severity=e.severity,
                detail=f"Valor leído: {e.data['value']}" if e.data.get("value") is not None else "Sin valor",
            )
            for e in rows
        ]  # fmt: skip

    def _assistant_inputs(
        session: Session, gid: int
    ) -> (
        tuple[
            dict[Variable, float | None],
            dict[Variable, str],
            dict[Variable, Provenance],
            list[Recommendation],
        ]
        | None
    ):
        """Lo que el asistente sabe del invernadero: lecturas al día, su sensor y las propuestas.

        Devuelve `None` con el motor parado, que es cuando no hay base para decir nada. Lo comparten
        el endpoint de recomendaciones y el de explicación, para que los dos cuenten lo mismo.
        """
        g, state, now = get_greenhouse(session, gid), engine_state(session, gid), datetime.now(UTC)
        crop = current_cycle(session, gid)[1]
        weather = _weather(session, gid)
        if weather is None or not is_online(state):
            return None
        rows = latest_readings(session, gid)
        values: dict[Variable, float | None] = dict.fromkeys(Variable)
        sources: dict[Variable, str] = {}
        origins: dict[Variable, Provenance] = {}
        for s in session.scalars(select(Sensor).where(Sensor.greenhouse_id == gid)):
            row = rows.get(s.id)
            if row and row.good_ts and (now - row.good_ts).total_seconds() <= max(60, 3 * s.sampling_seconds):
                values[Variable(s.variable)] = row.good_value if s.enabled else None
                if s.enabled:
                    sources[Variable(s.variable)] = f"sensor {s.id} ({s.location})"
                    # La procedencia la trae la lectura, no se presupone: si algún día el sensor es
                    # físico, el texto lo dirá sin tocar una línea de aquí.
                    origins[Variable(s.variable)] = Provenance(row.source)
        stress = session.scalar(
            select(Estimate.value)
            .where(Estimate.greenhouse_id == gid, Estimate.quantity == "water_stress")
            .order_by(Estimate.ts.desc())
            .limit(1)
        )
        advice = recommend(
            values,
            Outside(
                weather.temperature_c, weather.relative_humidity_pct, weather.solar_radiation_w_m2,
                weather.wind_speed_m_s,
            ),
            {ActuatorType(k): v for k, v in state.data["levels"].items()},
            crop,
            setpoints(g, crop),
            fungal_index=state.data["fungal"],
            water_stress=1 - (stress or 0.0),
            area_m2=g.floor_area_m2,
            is_day=8 <= now.astimezone(ZoneInfo(g.timezone)).hour < 20,
        )  # fmt: skip
        return values, sources, origins, advice

    @app.get("/api/v1/greenhouses/{gid}/recommendations", tags=["asistente"])
    def recommendations(gid: int, _: UserDep, session: SessionDep) -> list[Recommendation]:
        ready = _assistant_inputs(session, gid)
        return [] if ready is None else ready[3]  # con el motor parado no hay base para recomendar

    @app.get("/api/v1/greenhouses/{gid}/explanation", tags=["asistente"])
    def explanation(gid: int, _: UserDep, session: SessionDep) -> ExplanationOut:
        """Explicación en texto del estado, con cada cifra atada al hecho del que sale.

        El texto se redacta con plantillas y pasa por la misma auditoría que tendría que pasar un
        redactor generativo: si afirmara una cifra sin respaldo o diera una orden, no se publicaría.
        """
        ready = _assistant_inputs(session, gid)
        if ready is None:
            return ExplanationOut(text="", facts=[], warning="", available=False)
        values, sources, origins, advice = ready
        g = get_greenhouse(session, gid)
        rows = session.execute(
            select(Estimate.quantity, Estimate.value)
            .where(Estimate.greenhouse_id == gid)
            .order_by(Estimate.ts.desc())
            .limit(40)
        ).all()
        latest: dict[str, float] = {}
        for quantity, value in rows:
            latest.setdefault(quantity, value)
        brief = brief_for(g.name, values, origins, sources, latest, advice)
        if brief is None:
            return ExplanationOut(text="", facts=[], warning="", available=False)
        return ExplanationOut(
            text=publish(narrate(brief), brief),
            facts=[
                FactOut(
                    text=fact.text,
                    value=fact.value,
                    unit=fact.unit,
                    provenance=fact.provenance,
                    source=fact.source,
                )
                for fact in brief.facts
            ],
            warning=brief.warning,
            available=True,
        )

    # --- control ----------------------------------------------------------------------

    @app.get("/api/v1/greenhouses/{gid}/control", tags=["control"])
    def control(gid: int, _: UserDep, session: SessionDep) -> ControlOut:
        g = get_greenhouse(session, gid)
        return ControlOut(
            mode=ControlMode(g.control_mode), settings=ControlSettings.model_validate(g.control_settings),
            setpoints=setpoints(g, current_cycle(session, gid)[1]),
        )  # fmt: skip

    @app.put("/api/v1/greenhouses/{gid}/control/mode", tags=["control"])
    def set_mode(gid: int, body: ModeIn, user: OperatorDep, session: SessionDep) -> ControlOut:
        g = get_greenhouse(session, gid)
        if g.control_mode != body.mode.value:
            _audit(session, user, gid, f"Modo de control: {g.control_mode} → {body.mode.value}")
            g.control_mode = body.mode.value
            session.commit()
        return control(gid, user, session)

    @app.put("/api/v1/greenhouses/{gid}/control/settings", tags=["control"])
    def set_settings(gid: int, body: ControlSettings, user: OperatorDep, session: SessionDep) -> ControlOut:
        g = get_greenhouse(session, gid)
        g.control_settings = body.model_dump()
        _audit(session, user, gid, "Reglas de automatización modificadas")
        session.commit()
        return control(gid, user, session)

    @app.get("/api/v1/greenhouses/{gid}/commands", tags=["control"])
    def commands(
        gid: int, _: UserDep, session: SessionDep, status: CommandStatus | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[CommandOut]:  # fmt: skip
        query = select(ActuatorCommand, Actuator.type).join(Actuator).where(Actuator.greenhouse_id == gid)
        if status is not None:
            query = query.where(ActuatorCommand.status == status.value)
        if status is CommandStatus.PROPOSED:
            query = query.where(ActuatorCommand.expires_at > datetime.now(UTC))
        rows = session.execute(query.order_by(ActuatorCommand.issued_at.desc()).limit(limit))
        return [_command_out(c, kind) for c, kind in rows]

    @app.post("/api/v1/commands", tags=["control"], status_code=202, summary="La ejecuta el motor, no la API")
    def create_command(body: CommandIn, user: OperatorDep, session: SessionDep) -> CommandOut:
        actuator = session.get(Actuator, body.actuator_id)
        if actuator is None:
            raise HTTPException(404, "No existe ese actuador")
        g = get_greenhouse(session, actuator.greenhouse_id)
        if g.control_mode == ControlMode.AUTOMATIC.value:
            raise HTTPException(409, "En modo automático no se admiten órdenes manuales: cambia de modo")
        if not is_online(engine_state(session, g.id)):
            raise HTTPException(503, "El motor está parado: la orden no se ejecutaría")
        now = datetime.now(UTC)
        command = ActuatorCommand(
            actuator_id=actuator.id, origin=CommandOrigin.USER.value, status=CommandStatus.PENDING.value,
            requested_level=body.level, reason=body.reason, username=user.username, evidence={}, issued_at=now,
            expires_at=now + timedelta(minutes=1),
        )  # fmt: skip
        session.add(command)
        session.commit()
        return _command_out(command, actuator.type)

    @app.get("/api/v1/commands/{command_id}", tags=["control"])
    def command(command_id: int, _: UserDep, session: SessionDep) -> CommandOut:
        found = session.get(ActuatorCommand, command_id)
        if found is None:
            raise HTTPException(404, "No existe esa orden")
        return _command_out(found, session.get_one(Actuator, found.actuator_id).type)

    def _decide(command_id: int, user: Identity, session: Session, approve: bool) -> CommandOut:
        found = session.get(ActuatorCommand, command_id, with_for_update=True)
        if found is None:
            raise HTTPException(404, "No existe esa propuesta")
        now = datetime.now(UTC)
        if found.status != CommandStatus.PROPOSED.value or found.expires_at <= now:
            raise HTTPException(409, "La propuesta ya no está pendiente")
        found.username = user.username
        if approve:
            found.status, found.expires_at = CommandStatus.PENDING.value, now + timedelta(minutes=1)
        else:
            found.status, found.resolved_at = CommandStatus.REJECTED.value, now
            found.evidence = found.evidence | {"notes": ["Rechazada por el usuario"]}
        session.commit()
        return _command_out(found, session.get_one(Actuator, found.actuator_id).type)

    @app.post("/api/v1/commands/{command_id}/approve", tags=["control"])
    def approve(command_id: int, user: OperatorDep, session: SessionDep) -> CommandOut:
        return _decide(command_id, user, session, approve=True)

    @app.post("/api/v1/commands/{command_id}/reject", tags=["control"])
    def reject(command_id: int, user: OperatorDep, session: SessionDep) -> CommandOut:
        return _decide(command_id, user, session, approve=False)

    # --- calibración ------------------------------------------------------------------

    def _points(session: Session, sensor_id: str) -> list[metrology.Point]:
        rows = session.scalars(
            select(SensorCalibration)
            .where(SensorCalibration.sensor_id == sensor_id)
            .order_by(SensorCalibration.ts)
        )
        return [metrology.Point(r.ts, r.reference, r.measured, r.standard) for r in rows]

    def _history(points: Sequence[metrology.Point]) -> list[metrology.Fit]:
        """Una calibración por sesión: los puntos del mismo día son una sola comparación."""
        by_day: dict[date, list[metrology.Point]] = {}
        for point in points:
            by_day.setdefault(point.ts.date(), []).append(point)
        return [metrology.fit(session_points) for _, session_points in sorted(by_day.items())]

    @app.get("/api/v1/sensors/{sensor_id}/calibrations", tags=["dispositivos"])
    def calibrations(sensor_id: str, _: UserDep, session: SessionDep) -> list[CalibrationOut]:
        if session.get(Sensor, sensor_id) is None:
            raise HTTPException(404, "No existe ese sensor")
        rows = session.scalars(
            select(SensorCalibration)
            .where(SensorCalibration.sensor_id == sensor_id)
            .order_by(SensorCalibration.ts.desc())
        )
        return [CalibrationOut.model_validate(r, from_attributes=True) for r in rows]

    @app.post("/api/v1/sensors/{sensor_id}/calibrations", tags=["dispositivos"], status_code=201)
    def add_calibration(
        sensor_id: str, body: CalibrationIn, user: OperatorDep, session: SessionDep
    ) -> CalibrationOut:
        sensor = session.get(Sensor, sensor_id)
        if sensor is None:
            raise HTTPException(404, "No existe ese sensor")
        if body.ts > datetime.now(UTC):
            raise HTTPException(422, "Una calibración no puede estar fechada en el futuro")
        record = SensorCalibration(
            sensor_id=sensor_id, ts=body.ts, reference=body.reference, measured=body.measured,
            standard=body.standard, operator=user.username, interval_days=body.interval_days,
            note=body.note,
        )  # fmt: skip
        session.add(record)
        error = body.measured - body.reference
        _audit(
            session, user, sensor.greenhouse_id,
            f"Calibración de {sensor_id} con {body.standard}: error {error:+.4g} {sensor.unit}",
        )  # fmt: skip
        session.commit()
        return CalibrationOut.model_validate(record, from_attributes=True)

    @app.get("/api/v1/greenhouses/{gid}/calibration", tags=["dispositivos"])
    def calibration_status(gid: int, _: UserDep, session: SessionDep) -> list[CalibrationStatus]:
        """Estado de calibración de todos los sensores del invernadero, los que faltan incluidos."""
        greenhouse = get_greenhouse(session, gid)
        now = datetime.now(UTC)
        # Un sensor simulado no deriva ni se ensucia: la calibración de instrumento no le aplica.
        applies = DeviceMode(greenhouse.device_mode) is DeviceMode.HARDWARE
        out = []
        for sensor in session.scalars(select(Sensor).where(Sensor.greenhouse_id == gid)):
            points = _points(session, sensor.id)
            history = _history(points)
            interval = next(
                (
                    row.interval_days
                    for row in session.scalars(
                        select(SensorCalibration)
                        .where(SensorCalibration.sensor_id == sensor.id)
                        .order_by(SensorCalibration.ts.desc())
                        .limit(1)
                    )
                ),
                90,
            )
            state = metrology.status(history, now, interval_days=interval)
            latest = history[-1] if history else None
            out.append(
                CalibrationStatus(
                    sensor_id=sensor.id, label=VARIABLES[Variable(sensor.variable)].label, unit=sensor.unit,
                    applies=applies, calibrations=len(history), last=state.last, days_since=state.days_since,
                    interval_days=state.interval_days, due_in_days=state.due_in_days,
                    overdue=state.overdue, offset=latest.offset if latest else None,
                    gain=None if latest is None or latest.single_point else latest.gain,
                    drift_per_day=state.drift_per_day, expected_error=state.expected_error,
                )
            )  # fmt: skip
        return out

    @app.patch("/api/v1/sensors/{sensor_id}", tags=["dispositivos"], status_code=204)
    def patch_sensor(sensor_id: str, body: DeviceIn, user: AdminDep, session: SessionDep) -> None:
        _toggle(session.get(Sensor, sensor_id), body.enabled, user, session)

    @app.patch("/api/v1/actuators/{actuator_id}", tags=["dispositivos"], status_code=204)
    def patch_actuator(actuator_id: str, body: DeviceIn, user: AdminDep, session: SessionDep) -> None:
        _toggle(session.get(Actuator, actuator_id), body.enabled, user, session)

    def _toggle(device: Sensor | Actuator | None, enabled: bool, user: Identity, session: Session) -> None:
        if device is None:
            raise HTTPException(404, "No existe ese dispositivo")
        device.enabled = enabled
        _audit(session, user, device.greenhouse_id, f"{device.id} {'activado' if enabled else 'desactivado'}")
        session.commit()

    # --- ciclos -----------------------------------------------------------------------

    @app.get("/api/v1/greenhouses/{gid}/cycles", tags=["cultivos"])
    def cycles(gid: int, _: UserDep, session: SessionDep) -> list[CycleOut]:
        g = get_greenhouse(session, gid)
        rows = session.execute(
            select(CropCycle, Crop.profile)
            .join(Crop)
            .where(CropCycle.greenhouse_id == gid)
            .order_by(CropCycle.id.desc())
        )
        return [_cycle_out(c, CropProfile.model_validate(p), g) for c, p in rows]

    @app.post("/api/v1/greenhouses/{gid}/cycles", tags=["cultivos"], status_code=201)
    def start_cycle(gid: int, body: CycleIn, user: OperatorDep, session: SessionDep) -> CycleOut:
        g, new = get_greenhouse(session, gid), published_crop(session, body.crop)
        today = datetime.now(ZoneInfo(g.timezone)).date()
        cycle = CropCycle(
            greenhouse_id=gid, crop_id=new.id, planted_on=today, plants_per_m2=body.plants_per_m2
        )
        session.add(cycle)
        _audit(session, user, gid, f"Ciclo iniciado: {new.name}")
        try:
            session.commit()
        except IntegrityError:
            raise HTTPException(409, "Ya hay un ciclo activo: ciérralo antes") from None
        return _cycle_out(cycle, CropProfile.model_validate(new.profile), g)

    @app.post("/api/v1/greenhouses/{gid}/cycles/close", tags=["cultivos"])
    def close_cycle(gid: int, body: CycleEnd, user: OperatorDep, session: SessionDep) -> CycleOut:
        g = get_greenhouse(session, gid)
        cycle, crop = current_cycle(session, gid)
        if cycle.ended_on is not None:
            raise HTTPException(409, "No hay ningún ciclo activo")
        cycle.ended_on = max(cycle.planted_on, datetime.now(ZoneInfo(g.timezone)).date())
        cycle.measured_yield_kg_m2 = body.measured_yield_kg_m2
        _audit(session, user, gid, f"Ciclo cerrado: {crop.name}")
        session.commit()
        return _cycle_out(cycle, crop, g)

    # --- análisis ---------------------------------------------------------------------

    @app.get("/api/v1/greenhouses/{gid}/usage", tags=["análisis"], summary="Consumo por día")
    def usage(
        gid: int, _: UserDep, session: SessionDep, days: Annotated[int, Query(ge=1, le=60)] = 14
    ) -> list[UsageDay]:
        g = get_greenhouse(session, gid)
        zone, tariffs = ZoneInfo(g.timezone), Tariffs()
        today = datetime.now(zone).replace(hour=0, minute=0, second=0, microsecond=0)
        rows = session.scalars(
            select(ResourceUsage)
            .where(ResourceUsage.greenhouse_id == gid, ResourceUsage.hour >= today - timedelta(days=days - 1))
            .order_by(ResourceUsage.hour)
        )
        out: dict[date, UsageDay] = {}
        for r in rows:
            day = r.hour.astimezone(zone).date()
            entry = out.setdefault(
                day,
                UsageDay(
                    day=day, irrigation_l=0, cooling_l=0, drainage_l=0, heat_kwh=0, fertiliser_g=0,
                    electricity_kwh=dict.fromkeys((a.value for a in ActuatorType), 0.0), cost=0,
                ),
            )  # fmt: skip
            for name in ("irrigation_l", "cooling_l", "drainage_l", "heat_kwh", "fertiliser_g"):
                setattr(entry, name, getattr(entry, name) + getattr(r, name))
            for name, value in r.electricity_kwh.items():
                entry.electricity_kwh[name] += value
        for entry in out.values():
            entry.cost = (
                sum(entry.electricity_kwh.values()) * tariffs.electricity_kwh
                + entry.heat_kwh * tariffs.heat_kwh
                + (entry.irrigation_l + entry.cooling_l) / 1000 * tariffs.water_m3
                + entry.fertiliser_g / 1000 * tariffs.fertiliser_kg
            )
        return list(out.values())

    @app.get("/api/v1/greenhouses/{gid}/statistics", tags=["análisis"])
    def statistics(
        gid: int, _: UserDep, session: SessionDep, days: Annotated[int, Query(ge=1, le=60)] = 7
    ) -> list[Statistic]:
        g = get_greenhouse(session, gid)
        crop = current_cycle(session, gid)[1]
        sp = setpoints(g, crop)
        by_day, by_night = targets(crop, sp, True), targets(crop, sp, False)
        out = []
        for variable, spec in VARIABLES.items():
            day_range, night_range = by_day.get(variable), by_night.get(variable)
            row = session.execute(
                text("""
                SELECT avg(value) FILTER (WHERE good) AS mean, min(value) FILTER (WHERE good) AS low,
                    max(value) FILTER (WHERE good) AS high, stddev_samp(value) FILTER (WHERE good) AS deviation,
                    avg((value BETWEEN CASE WHEN day THEN :dl ELSE :nl END AND CASE WHEN day THEN :dh ELSE :nh END)
                        ::int) FILTER (WHERE good) AS inside,
                    avg(good::int) AS availability, count(*) AS n
                FROM (SELECT value, r.quality = 'good' AS good,
                        extract(hour FROM r.ts AT TIME ZONE :zone) BETWEEN 8 AND 19 AS day
                    FROM (SELECT DISTINCT ON (date_bin('5 minutes', r.ts, 'epoch')) r.ts, r.value, r.quality
                        FROM sensor_reading r JOIN sensor s ON s.id = r.sensor_id
                        WHERE s.greenhouse_id = :gh AND s.variable = :variable AND r.ts > :start
                        ORDER BY date_bin('5 minutes', r.ts, 'epoch'), r.ts) r) q"""),
                {
                    "gh": gid, "variable": variable.value, "start": datetime.now(UTC) - timedelta(days=days),
                    "zone": g.timezone,
                    "dl": float(day_range[0]) if day_range else 0.0, "dh": float(day_range[1]) if day_range else 0.0,
                    "nl": float(night_range[0]) if night_range else 0.0,
                    "nh": float(night_range[1]) if night_range else 0.0,
                },
            ).one()  # fmt: skip
            out.append(
                Statistic(
                    variable=variable, label=spec.label, unit=spec.unit, mean=row.mean, minimum=row.low,
                    maximum=row.high, deviation=row.deviation, in_target=row.inside if day_range else None,
                    availability=row.availability or 0, count=row.n,
                )
            )  # fmt: skip
        return out

    @app.get("/api/v1/greenhouses/{gid}/export.csv", tags=["análisis"])
    def export(
        gid: int, _: UserDep, request: Request, days: Annotated[int, Query(ge=1, le=60)] = 7
    ) -> StreamingResponse:
        def rows() -> Iterator[str]:
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(["ts_utc", "sensor", "variable", "unidad", "valor", "calidad", "procedencia"])
            query = (
                select(
                    SensorReading.ts, Sensor.id, Sensor.variable, Sensor.unit, SensorReading.value,
                    SensorReading.quality, SensorReading.source,
                )
                .join(Sensor)
                .where(Sensor.greenhouse_id == gid, SensorReading.ts > datetime.now(UTC) - timedelta(days=days))
                .order_by(SensorReading.ts)
            )  # fmt: skip
            with Session(request.app.state.engine) as session:
                for r in session.execute(query.execution_options(yield_per=2000)):
                    writer.writerow([r.ts.astimezone(UTC).isoformat(), *r[1:]])
                    if buffer.tell() > 64_000:
                        yield buffer.getvalue()
                        buffer.seek(0)
                        buffer.truncate()
            yield buffer.getvalue()

        return StreamingResponse(
            rows(), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="biosphere-{gid}-{days}d.csv"'},
        )  # fmt: skip

    # --- modelos, gemelo y optimización -----------------------------------------------

    @app.get("/api/v1/models", tags=["inteligencia"])
    def models(_: UserDep) -> list[ModelCard]:
        return MODELS

    @app.get("/api/v1/greenhouses/{gid}/projection", tags=["inteligencia"], summary="Proyección a 7 días")
    def get_projection(gid: int, _: UserDep, session: SessionDep) -> projection.Projection:
        g, state = get_greenhouse(session, gid), engine_state(session, gid)
        cycle, crop = current_cycle(session, gid)
        settings = ControlSettings.model_validate(g.control_settings)
        key = (cycle.id, settings.model_dump_json())
        cached = projections.get(gid)
        if cached and cached[0] == key and datetime.now(UTC) - cached[1].issued_at < timedelta(hours=1):
            return cached[1]
        days = crop.growth.cycle_days
        harvest = datetime.combine(
            cycle.planted_on + timedelta(days=(days.min + days.max) / 2),
            datetime.min.time(),
            ZoneInfo(g.timezone),
        )
        with heavy:
            result = projection.project(
                projection.current_state(state),
                state.data["fungal"],
                crop,
                projection.site(g),
                settings,
                state.ts,
                harvest,
            )
        projections[gid] = (key, result)
        return result

    @app.post("/api/v1/twin", tags=["gemelo digital"], summary="Simula uno o dos escenarios")
    def twin(body: TwinIn, _: UserDep, session: SessionDep) -> list[Result]:
        crop = CropProfile.model_validate(published_crop(session, body.crop).profile)
        with heavy:
            return [run_scenario(s, crop, body.days, body.tariffs) for s in body.scenarios]

    @app.post("/api/v1/greenhouses/{gid}/optimise", tags=["gemelo digital"], summary="Búsqueda de consignas")
    def optimise(gid: int, body: OptimiseIn, _: UserDep, session: SessionDep) -> list[projection.Strategy]:
        g, state = get_greenhouse(session, gid), engine_state(session, gid)
        with heavy:
            return projection.optimise(
                projection.current_state(state), current_cycle(session, gid)[1], projection.site(g),
                ControlSettings.model_validate(g.control_settings), state.ts, body.tariffs, body.weights,
            )  # fmt: skip

    # --- cola de trabajos -------------------------------------------------------------

    def _job_out(job: Job) -> JobOut:
        return JobOut.model_validate(job, from_attributes=True)

    @app.post(
        "/api/v1/jobs",
        tags=["cola"],
        status_code=202,
        summary="Encola un cálculo largo; lo ejecuta el ejecutor, no la API",
    )
    def create_job(body: JobIn, user: OperatorDep, session: SessionDep) -> JobOut:
        """Devuelve el trabajo recién encolado, no su resultado: para eso está la consulta.

        La API no calcula nada aquí a propósito. Un barrido de doscientos escenarios tarda minutos,
        y mantener abierta una petición durante minutos es lo que esta subfase viene a quitar.
        """
        try:
            PAYLOADS[body.kind].model_validate(body.payload)
        except ValidationError as bad:
            raise RequestValidationError(bad.errors()) from bad
        greenhouse_id = body.payload.get("greenhouse_id")
        if isinstance(greenhouse_id, int):
            get_greenhouse(session, greenhouse_id)  # 404 ahora y no dentro de media hora
        job = enqueue(
            session,
            body.kind,
            body.payload,
            now=datetime.now(UTC),
            greenhouse_id=greenhouse_id if isinstance(greenhouse_id, int) else None,
            username=user.username,
        )
        session.commit()
        return _job_out(job)

    @app.get("/api/v1/jobs", tags=["cola"], summary="Trabajos recientes")
    def jobs(
        _: UserDep,
        session: SessionDep,
        status: Literal["pending", "running", "done", "failed"] | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> list[JobOut]:
        query = select(Job)
        if status is not None:
            query = query.where(Job.status == status)
        rows = session.scalars(query.order_by(Job.created_at.desc(), Job.id.desc()).limit(limit))
        return [_job_out(job) for job in rows]

    @app.get("/api/v1/jobs/{job_id}", tags=["cola"], summary="Estado y resultado de un trabajo")
    def job(job_id: int, _: UserDep, session: SessionDep) -> JobOut:
        found = session.get(Job, job_id)
        if found is None:
            raise HTTPException(404, "No existe ese trabajo")
        return _job_out(found)

    @app.get("/api/v1/queue", tags=["cola"], summary="Cuántos trabajos hay en cada estado")
    def queue_counts(_: UserDep, session: SessionDep) -> Counts:
        return counts(session)

    return app
