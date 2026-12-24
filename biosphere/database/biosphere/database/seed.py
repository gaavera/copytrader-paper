"""Datos iniciales. Idempotente: ejecutarlo dos veces no cambia nada."""

import os
from pathlib import Path

from biosphere.core.actuators import ACTUATORS, ActuatorType
from biosphere.core.crops import load_crops
from biosphere.core.variables import VARIABLES, Variable
from biosphere.database.schema import Actuator, Crop, Greenhouse, Sensor
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

DEMO_NAME = "Invernadero de demostración"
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

    if session.scalar(select(Greenhouse).where(Greenhouse.name == DEMO_NAME)) is not None:
        return
    greenhouse = Greenhouse(
        name=DEMO_NAME,
        latitude=36.84,  # Almería
        longitude=-2.46,
        timezone="Europe/Madrid",
        floor_area_m2=200,
        height_m=4,
    )
    session.add(greenhouse)
    session.flush()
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
                rated_power_w=actuator.electric_w_m2 * greenhouse.floor_area_m2,
            )
        )


def main() -> None:
    engine = create_engine(os.environ["BIOSPHERE_DATABASE_URL"])
    crops_directory = Path(os.environ.get("BIOSPHERE_CROPS_DIR", "datasets/crops"))
    with Session(engine) as session, session.begin():
        seed(session, crops_directory)
    print("Datos iniciales listos")


if __name__ == "__main__":
    main()
