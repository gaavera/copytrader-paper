"""Esquema de la base de datos necesario para la Fase 2.

Alertas, recomendaciones, predicciones, simulaciones y usuarios se añaden con su propia
migración en la fase que los usa (ver documentation/ARCHITECTURE.md, apartado 5).
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from biosphere.core.actuators import ActuatorType, ControlMode, DeviceMode
from biosphere.core.ports import CommandOrigin
from biosphere.core.provenance import OBSERVATIONAL, Provenance, Quality
from biosphere.core.variables import Variable
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class CommandStatus(StrEnum):
    PROPOSED = "proposed"  # modo asistido: espera aprobación
    PENDING = "pending"  # espera al motor
    APPLIED = "applied"
    REJECTED = "rejected"
    EXPIRED = "expired"


def _one_of(column: str, values: type[StrEnum] | frozenset[Provenance]) -> str:
    return f"{column} IN ({', '.join(sorted(f"'{v.value}'" for v in values))})"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), dict[str, Any]: JSONB}  # noqa: RUF012


class Greenhouse(Base):
    __tablename__ = "greenhouse"
    __table_args__ = (
        CheckConstraint("floor_area_m2 > 0 AND height_m > 0", name="positive_size"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="position"),
        CheckConstraint(_one_of("control_mode", ControlMode), name="control_mode"),
        CheckConstraint(_one_of("device_mode", DeviceMode), name="device_mode"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    latitude: Mapped[float]
    longitude: Mapped[float]
    timezone: Mapped[str]
    floor_area_m2: Mapped[float]
    height_m: Mapped[float]
    control_mode: Mapped[str] = mapped_column(server_default=ControlMode.MANUAL.value)
    device_mode: Mapped[str] = mapped_column(server_default=DeviceMode.SIMULATED.value)
    #: ControlSettings: ajustes del usuario sobre las consignas del cultivo.
    control_settings: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class Crop(Base):
    __tablename__ = "crop"
    __table_args__ = (UniqueConstraint("slug", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str]
    version: Mapped[int]
    name: Mapped[str]
    #: Documento CropProfile validado. Una versión publicada no se modifica, para que un
    #: ciclo antiguo conserve los parámetros con los que se gestionó.
    profile: Mapped[dict[str, Any]]


class CropCycle(Base):
    __tablename__ = "crop_cycle"
    __table_args__ = (
        CheckConstraint("ended_on IS NULL OR ended_on >= planted_on", name="dates"),
        Index(
            "uq_crop_cycle_active", "greenhouse_id", unique=True, postgresql_where=text("ended_on IS NULL")
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"))
    crop_id: Mapped[int] = mapped_column(ForeignKey("crop.id"))
    planted_on: Mapped[date]
    ended_on: Mapped[date | None]
    plants_per_m2: Mapped[float]
    #: Cosecha real pesada por el usuario; nunca la rellena un modelo.
    measured_yield_kg_m2: Mapped[float | None]


class Sensor(Base):
    __tablename__ = "sensor"
    __table_args__ = (
        CheckConstraint(_one_of("variable", Variable), name="variable"),
        CheckConstraint("operating_min < operating_max", name="operating_range"),
        CheckConstraint("sampling_seconds > 0", name="sampling"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"))
    variable: Mapped[str]
    unit: Mapped[str]
    location: Mapped[str]
    sampling_seconds: Mapped[int]
    operating_min: Mapped[float]
    operating_max: Mapped[float]
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))


class SensorCalibration(Base):
    """Cada comparación de un sensor contra un patrón. Es el historial que hace defendible un dato.

    No se borra ni se corrige: si una calibración estuvo mal hecha, se añade la siguiente. Por eso
    no hay columna de «válida»: lo que hubo, hubo.
    """

    __tablename__ = "sensor_calibration"
    __table_args__ = (
        CheckConstraint("interval_days > 0", name="interval_days"),
        Index("ix_sensor_calibration_sensor", "sensor_id", "ts"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    sensor_id: Mapped[str] = mapped_column(ForeignKey("sensor.id"))
    ts: Mapped[datetime]
    reference: Mapped[float]  # valor del patrón
    measured: Mapped[float]  # lo que leyó el sensor
    standard: Mapped[str]  # qué patrón se usó: sin esto no hay trazabilidad
    operator: Mapped[str]  # quién la hizo
    interval_days: Mapped[int] = mapped_column(server_default=text("90"))
    note: Mapped[str | None]


class SensorReading(Base):
    """Serie temporal (hypertable si TimescaleDB está disponible)."""

    __tablename__ = "sensor_reading"
    __table_args__ = (
        # La base de datos rechaza cualquier intento de guardar una predicción como lectura.
        CheckConstraint(_one_of("source", OBSERVATIONAL), name="observational"),
        CheckConstraint(_one_of("quality", Quality), name="quality"),
        CheckConstraint("value IS NOT NULL OR quality = 'bad'", name="missing_is_bad"),
        # PostgreSQL ordena NaN por encima de Infinity: esta condición excluye ambos.
        CheckConstraint("value > '-Infinity' AND value < 'Infinity'", name="finite"),
    )
    sensor_id: Mapped[str] = mapped_column(ForeignKey("sensor.id"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    value: Mapped[float | None]
    quality: Mapped[str]
    source: Mapped[str]


class Actuator(Base):
    __tablename__ = "actuator"
    __table_args__ = (
        CheckConstraint(_one_of("type", ActuatorType), name="type"),
        CheckConstraint("max_level > 0 AND max_level <= 1", name="max_level"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"))
    type: Mapped[str]
    location: Mapped[str]
    rated_power_w: Mapped[float]
    max_level: Mapped[float] = mapped_column(server_default=text("1"))
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))


class ActuatorState(Base):
    """Serie temporal del estado aplicado. Horas de marcha y kWh se derivan de aquí."""

    __tablename__ = "actuator_state"
    __table_args__ = (CheckConstraint("level BETWEEN 0 AND 1", name="level"),)
    actuator_id: Mapped[str] = mapped_column(ForeignKey("actuator.id"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    level: Mapped[float]
    power_w: Mapped[float]
    fault: Mapped[bool] = mapped_column(server_default=text("false"))


class ActuatorCommand(Base):
    """Registro completo de decisiones: también las rechazadas, con su motivo."""

    __tablename__ = "actuator_command"
    __table_args__ = (
        CheckConstraint("requested_level BETWEEN 0 AND 1", name="requested_level"),
        CheckConstraint("applied_level BETWEEN 0 AND 1", name="applied_level"),
        CheckConstraint("(status = 'applied') = (applied_level IS NOT NULL)", name="applied_has_level"),
        CheckConstraint("expires_at > issued_at", name="expiry"),
        CheckConstraint(_one_of("origin", CommandOrigin), name="origin"),
        CheckConstraint(_one_of("status", CommandStatus), name="status"),
        Index("ix_actuator_command_queue", "issued_at", postgresql_where=text("status = 'pending'")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    actuator_id: Mapped[str] = mapped_column(ForeignKey("actuator.id"), index=True)
    origin: Mapped[str]
    status: Mapped[str]
    requested_level: Mapped[float]
    applied_level: Mapped[float | None]
    reason: Mapped[str]
    #: Usuario que la ordenó o la aprobó; nulo si la decidió el controlador.
    username: Mapped[str | None]
    #: Lecturas que justificaron la decisión y límites que la modificaron.
    evidence: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))
    issued_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]


class WeatherObservation(Base):
    """Tiempo exterior. Los pronósticos tendrán su propia tabla (Fase 9)."""

    __tablename__ = "weather_observation"
    __table_args__ = (CheckConstraint(_one_of("source", OBSERVATIONAL), name="observational"),)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    provider: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str]
    temperature_c: Mapped[float]
    relative_humidity_pct: Mapped[float]
    solar_radiation_w_m2: Mapped[float]
    wind_speed_m_s: Mapped[float]


class Event(Base):
    __tablename__ = "event"
    __table_args__ = (CheckConstraint("severity IN ('info', 'warning', 'critical')", name="severity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    greenhouse_id: Mapped[int | None] = mapped_column(ForeignKey("greenhouse.id"))
    kind: Mapped[str]
    severity: Mapped[str]
    message: Mapped[str]
    data: Mapped[dict[str, Any]] = mapped_column(server_default=text("'{}'::jsonb"))


class User(Base):
    __tablename__ = "app_user"
    __table_args__ = (CheckConstraint("role IN ('viewer', 'operator', 'admin')", name="role"),)
    username: Mapped[str] = mapped_column(primary_key=True)
    password_hash: Mapped[str]
    role: Mapped[str]


class EngineState(Base):
    """Estado del motor. `ts` es también su latido: si envejece, el motor está parado."""

    __tablename__ = "engine_state"
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"), primary_key=True)
    ts: Mapped[datetime]
    cycle_id: Mapped[int | None]
    data: Mapped[dict[str, Any]]


class Alert(Base):
    __tablename__ = "alert"
    __table_args__ = (
        CheckConstraint("severity IN ('info', 'warning', 'critical')", name="severity"),
        # Una condición activa produce una sola alerta abierta.
        Index(
            "uq_alert_open", "greenhouse_id", "key", unique=True, postgresql_where=text("closed_at IS NULL")
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"))
    key: Mapped[str]
    severity: Mapped[str]
    message: Mapped[str]
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]
    acknowledged_by: Mapped[str | None]


class Estimate(Base):
    """Salidas de modelos sobre el estado actual. Separadas de las lecturas a propósito."""

    __tablename__ = "estimate"
    __table_args__ = (CheckConstraint("source IN ('estimated', 'predicted')", name="model_output"),)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"), primary_key=True)
    quantity: Mapped[str] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(primary_key=True)
    value: Mapped[float]
    source: Mapped[str]
    model_version: Mapped[str]


class ResourceUsage(Base):
    """Consumo por hora de todo el invernadero, según los contadores virtuales."""

    __tablename__ = "resource_usage"
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouse.id"), primary_key=True)
    hour: Mapped[datetime] = mapped_column(primary_key=True)
    irrigation_l: Mapped[float]
    cooling_l: Mapped[float]
    drainage_l: Mapped[float]
    heat_kwh: Mapped[float]
    fertiliser_g: Mapped[float]
    #: kWh eléctricos por tipo de actuador.
    electricity_kwh: Mapped[dict[str, Any]]


#: Tablas que se convierten en hypertable cuando TimescaleDB está disponible.
TIME_SERIES = ("sensor_reading", "actuator_state", "weather_observation", "estimate")
