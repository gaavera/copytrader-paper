"""Consultas de lectura compartidas por los endpoints."""

from datetime import UTC, datetime, timedelta
from typing import Any

from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.core.crops import CropProfile
from biosphere.core.provenance import Quality
from biosphere.core.variables import Variable
from biosphere.database.schema import Crop, CropCycle, EngineState, Greenhouse, Sensor
from biosphere.models.greenhouse import Structure
from fastapi import HTTPException
from sqlalchemy import Row, select, text
from sqlalchemy.orm import Session

ENGINE_TIMEOUT = 30.0


def get_greenhouse(session: Session, greenhouse_id: int) -> Greenhouse:
    greenhouse = session.get(Greenhouse, greenhouse_id)
    if greenhouse is None:
        raise HTTPException(404, "No existe ese invernadero")
    return greenhouse


def published_crop(session: Session, slug: str) -> Crop:
    """Última versión publicada de un cultivo. La comparten la API y el ejecutor de la cola.

    La clave de `crop` es un entero y el cultivo se pide por su nombre corto, así que buscarlo por
    la clave primaria falla con un error de tipo en vez de con un «no existe».
    """
    found = session.scalar(select(Crop).where(Crop.slug == slug).order_by(Crop.version.desc()).limit(1))
    if found is None:
        raise HTTPException(404, f"No existe el cultivo '{slug}'")
    return found


def current_cycle(session: Session, greenhouse_id: int) -> tuple[CropCycle, CropProfile]:
    """Ciclo activo o, si no hay, el último."""
    row = session.execute(
        select(CropCycle, Crop.profile)
        .join(Crop, Crop.id == CropCycle.crop_id)
        .where(CropCycle.greenhouse_id == greenhouse_id)
        .order_by(CropCycle.ended_on.is_not(None), CropCycle.id.desc())
        .limit(1)
    ).one_or_none()
    if row is None:
        raise HTTPException(409, "El invernadero no tiene ningún ciclo de cultivo")
    return row.CropCycle, CropProfile.model_validate(row.profile)


def setpoints(greenhouse: Greenhouse, crop: CropProfile) -> Setpoints:
    s = Structure()
    settings = ControlSettings.model_validate(greenhouse.control_settings)
    return Setpoints.derive(crop, settings, s.container_capacity, s.wilting_point)


def engine_state(session: Session, greenhouse_id: int) -> EngineState:
    state = session.get(EngineState, greenhouse_id)
    if state is None:
        raise HTTPException(503, "El motor todavía no ha generado datos")
    return state


def is_online(state: EngineState) -> bool:
    return (datetime.now(UTC) - state.ts).total_seconds() < ENGINE_TIMEOUT


def targets(crop: CropProfile, sp: Setpoints, is_day: bool) -> dict[Variable, tuple[float, float]]:
    temperature = crop.climate.temperature_day if is_day else crop.climate.temperature_night
    humidity = crop.climate.relative_humidity
    return {
        Variable.AIR_TEMPERATURE: (temperature.min, temperature.max),
        Variable.RELATIVE_HUMIDITY: (humidity.min, humidity.max),
        Variable.SUBSTRATE_MOISTURE: (sp.moisture_start, sp.moisture_stop),
        Variable.PH: sp.ph,
        Variable.EC: sp.ec,
        Variable.TANK_LEVEL: (20, 100),
    }


def latest_readings(session: Session, greenhouse_id: int) -> dict[str, Row[Any]]:
    """Última lectura, última lectura buena y valor bueno de hace una hora, por sensor."""
    rows = session.execute(
        text("""
        SELECT s.id, last.ts, last.value, last.quality, last.source,
               good.ts AS good_ts, good.value AS good_value, past.value AS past_value
        FROM sensor s
        LEFT JOIN LATERAL (SELECT ts, value, quality, source FROM sensor_reading r
            WHERE r.sensor_id = s.id ORDER BY ts DESC LIMIT 1) last ON true
        LEFT JOIN LATERAL (SELECT ts, value FROM sensor_reading r WHERE r.sensor_id = s.id
            AND quality = 'good' AND ts > last.ts - interval '1 day' ORDER BY ts DESC LIMIT 1) good ON true
        LEFT JOIN LATERAL (SELECT value FROM sensor_reading r WHERE r.sensor_id = s.id AND quality = 'good'
            AND ts BETWEEN last.ts - interval '70 minutes' AND last.ts - interval '55 minutes'
            ORDER BY ts DESC LIMIT 1) past ON true
        WHERE s.greenhouse_id = :gh"""),
        {"gh": greenhouse_id},
    )
    return {row.id: row for row in rows}


def sensor_status(sensor: Sensor, row: Row[Any] | None, now: datetime) -> str:
    """disabled | offline | stale | fault | suspect | ok"""
    if not sensor.enabled:
        return "disabled"
    if row is None or row.ts is None:
        return "offline"
    # Tras una parada el histórico se recalcula cada 5 min; un minuto de margen evita parpadeos
    if (now - row.ts).total_seconds() > max(60.0, 3 * sensor.sampling_seconds):
        return "stale"
    return {Quality.BAD.value: "fault", Quality.SUSPECT.value: "suspect"}.get(row.quality, "ok")


def bucket_seconds(span: timedelta, points: int = 300) -> int:
    """Anchura de agregación: redonda y con unos `points` puntos como máximo."""
    raw = span.total_seconds() / points
    return next((s for s in (15, 60, 300, 600, 900, 1800, 3600, 7200, 14400) if s >= raw), 21600)
