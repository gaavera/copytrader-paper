"""Datos iniciales. Idempotente: ejecutarlo dos veces no cambia nada."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from biosphere.core.actuators import ACTUATORS, ActuatorType, ControlMode
from biosphere.core.crops import load_crops
from biosphere.core.variables import VARIABLES, Variable
from biosphere.database.passwords import hash_password
from biosphere.database.schema import Actuator, Crop, CropCycle, Greenhouse, Sensor, User
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

#: Nombre, cultivo, superficie, días desde la plantación y plantas/m².
DEMO_GREENHOUSES = (
    ("Nave Norte", "tomato", 200.0, 45, 2.5),
    ("Nave Sur", "lettuce", 120.0, 16, 16.0),
)
_ROOT_ZONE = {Variable.PH, Variable.EC, Variable.SUBSTRATE_MOISTURE, Variable.ROOT_TEMPERATURE}


def _sensor_location(variable: Variable) -> str:
    if variable is Variable.TANK_LEVEL:
        return "Depósito de riego"
    return "Sustrato, línea central" if variable in _ROOT_ZONE else "Centro, altura de dosel"


def seed(session: Session, crops_directory: Path) -> None:
    for profile in load_crops(crops_directory):
        document = profile.model_dump(mode="json")
        existing = session.scalar(
            select(Crop).where(Crop.slug == profile.slug, Crop.version == profile.version)
        )
        if existing is None:
            session.add(Crop(slug=profile.slug, version=profile.version, name=profile.name, profile=document))
        elif existing.profile != document:
            raise ValueError(
                f"El perfil '{profile.slug}' v{profile.version} ya está publicado con otros valores: "
                "sube su número de versión"
            )

    session.flush()
    if session.scalar(select(Greenhouse.id).limit(1)) is None:
        for name, crop, area, age, density in DEMO_GREENHOUSES:
            _add_greenhouse(session, name, crop, area, age, density)


def _add_greenhouse(session: Session, name: str, crop: str, area: float, age: int, density: float) -> None:
    greenhouse = Greenhouse(
        name=name,
        latitude=36.84,  # Almería
        longitude=-2.46,
        timezone="Europe/Madrid",
        floor_area_m2=area,
        height_m=4,
        control_mode=ControlMode.AUTOMATIC.value,
    )
    session.add(greenhouse)
    session.flush()
    crop_id = session.scalar(select(Crop.id).where(Crop.slug == crop).order_by(Crop.version.desc()).limit(1))
    session.add(
        CropCycle(
            greenhouse_id=greenhouse.id,
            crop_id=crop_id,
            planted_on=datetime.now(UTC).date() - timedelta(days=age),
            plants_per_m2=density,
        )
    )
    for variable, spec in VARIABLES.items():
        session.add(
            Sensor(
                id=f"gh{greenhouse.id}-{variable.value}-1",
                greenhouse_id=greenhouse.id,
                variable=variable.value,
                unit=spec.unit,
                location=_sensor_location(variable),
                sampling_seconds=spec.sampling_seconds,
                operating_min=spec.minimum,
                operating_max=spec.maximum,
            )
        )
    for kind, actuator in ACTUATORS.items():
        session.add(
            Actuator(
                id=f"gh{greenhouse.id}-{kind.value}-1",
                greenhouse_id=greenhouse.id,
                type=kind.value,
                location="Cubierta" if kind is ActuatorType.WINDOW else "General",
                rated_power_w=actuator.electric_w_m2 * area,
            )
        )


def ensure_admin(session: Session, username: str, password: str) -> None:
    """Crea el primer administrador. No cambia la contraseña de un usuario existente."""
    if len(password) < 10:
        raise ValueError("La contraseña del administrador debe tener al menos 10 caracteres")
    if session.get(User, username) is None:
        session.add(User(username=username, password_hash=hash_password(password), role="admin"))


def main() -> None:
    engine = create_engine(os.environ["BIOSPHERE_DATABASE_URL"])
    crops_directory = Path(os.environ.get("BIOSPHERE_CROPS_DIR", "datasets/crops"))
    with Session(engine) as session, session.begin():
        seed(session, crops_directory)
        ensure_admin(session, os.environ["BIOSPHERE_ADMIN_USER"], os.environ["BIOSPHERE_ADMIN_PASSWORD"])
    print("Datos iniciales listos")


if __name__ == "__main__":
    main()
