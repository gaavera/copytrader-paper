"""Perfil biológico de un cultivo, con la evidencia que respalda cada parámetro."""

from enum import StrEnum
from pathlib import Path
from typing import Self

import yaml
from pydantic import BaseModel, ConfigDict, model_validator


class Evidence(StrEnum):
    REFERENCE = "reference"  # valor tomado de la fuente citada
    DEMO = "demo"  # parámetro inicial de demostración, pendiente de contrastar


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _Sourced(_Strict):
    unit: str
    evidence: Evidence
    source: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def _reference_needs_source(self) -> Self:
        if (self.evidence is Evidence.REFERENCE) != (self.source is not None):
            raise ValueError("'source' es obligatorio con evidence=reference y se omite con demo")
        return self


class Range(_Sourced):
    min: float
    max: float

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.min >= self.max:
            raise ValueError("min debe ser menor que max")
        return self


class Scalar(_Sourced):
    value: float


class ClimateNeeds(_Strict):
    temperature_day: Range
    temperature_night: Range
    relative_humidity: Range
    daily_light_integral: Range


class RootZoneNeeds(_Strict):
    ph: Range
    ec: Range
    depletion_fraction: Scalar
    reference_kcb_mid: Scalar


class GrowthParameters(_Strict):
    cycle_days: Range
    dry_matter_yield: Scalar
    maintenance_respiration: Scalar
    leaf_area_per_dry_matter: Scalar
    max_leaf_area_index: Scalar
    harvest_index: Scalar
    product_dry_matter: Scalar


class CropProfile(_Strict):
    slug: str
    name: str
    scientific_name: str
    version: int
    climate: ClimateNeeds
    root_zone: RootZoneNeeds
    growth: GrowthParameters

    def parameters(self) -> dict[str, Range | Scalar]:
        """Todos los parámetros con ruta completa, para auditar su evidencia."""
        return {
            f"{group}.{name}": getattr(getattr(self, group), name)
            for group in ("climate", "root_zone", "growth")
            for name in type(getattr(self, group)).model_fields
        }


def load_crops(directory: Path) -> list[CropProfile]:
    files = sorted(directory.glob("*.yaml"))
    if not files:
        raise FileNotFoundError(f"No hay perfiles de cultivo en {directory}")
    return [CropProfile.model_validate(yaml.safe_load(f.read_text("utf-8"))) for f in files]
