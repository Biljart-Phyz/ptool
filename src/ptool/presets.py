"""Load the table catalog and build engines from its geometry."""

from __future__ import annotations

import sysconfig
import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pooltool.objects import BilliardTableSpecs, PocketTableSpecs, SnookerTableSpecs
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ptool.engine import PyEngine

Family = Literal["carom", "pool", "snooker"]
CUSTOM_TABLE_ID = "custom"
FAMILY_LABELS: dict[Family, str] = {
    "carom": "Carom",
    "pool": "Pool",
    "snooker": "Snooker",
}
_POOLTOOL_SPECS = {
    "carom": BilliardTableSpecs,
    "pool": PocketTableSpecs,
    "snooker": SnookerTableSpecs,
}


class TableSummary(BaseModel):
    table_id: str
    label: str


class PocketGeometry(BaseModel):
    corner_pocket_width: float | None = None
    corner_pocket_angle: float | None = None
    corner_pocket_depth: float | None = None
    corner_pocket_radius: float | None = None
    corner_jaw_radius: float | None = None
    side_pocket_width: float | None = None
    side_pocket_angle: float | None = None
    side_pocket_depth: float | None = None
    side_pocket_radius: float | None = None
    side_jaw_radius: float | None = None


class TableGeometry(PocketGeometry):
    cushion_width: float = Field(gt=0)
    cushion_height: float = Field(gt=0)


class TablePreset(TableGeometry):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: str
    label: str
    family: Family
    width: float = Field(gt=0)
    length: float = Field(gt=0)
    ball_diameter: float = Field(gt=0)

    def geometry(self) -> dict:
        return self.model_dump(include=set(TableGeometry.model_fields), exclude_none=True)

    def engine(self) -> PyEngine:
        spec_class = _POOLTOOL_SPECS[self.family]
        specs = spec_class(w=self.width, l=self.length, **self.geometry())
        return PyEngine._from_specs(specs, self.ball_diameter)


class PresetConfig(TableSummary, TableGeometry):
    family: Family
    width: float
    length: float
    ball_diameter: float
    pockets: int
    ball_mass: float
    u_s: float
    u_r: float
    e_c: float
    f_c: float
    g: float
    x_min: float
    x_max: float
    y_min: float
    y_max: float

    @classmethod
    def from_preset(cls, preset: TablePreset) -> PresetConfig:
        config = preset.engine().table_config().to_plain()
        del config["table_type"], config["ball_radius"]
        return cls(
            table_id=preset.id,
            label=preset.label,
            family=preset.family,
            ball_diameter=preset.ball_diameter,
            **config,
            **preset.geometry(),
        )


Positive = Annotated[float, Field(gt=0)]
Restitution = Annotated[float, Field(ge=0, le=1)]


class CustomGeometry(PocketGeometry):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    width: Positive
    length: Positive
    cushion_width: Positive | None = None
    cushion_height: Positive | None = None
    corner_pocket_width: Positive | None = None
    corner_pocket_depth: Positive | None = None
    corner_pocket_radius: Positive | None = None
    corner_jaw_radius: Positive | None = None
    side_pocket_width: Positive | None = None
    side_pocket_depth: Positive | None = None
    side_pocket_radius: Positive | None = None
    side_jaw_radius: Positive | None = None


class CustomBall(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    diameter: Positive
    mass: Positive | None = None


class CustomPhysics(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, from_attributes=True)

    u_s: Positive | None = None
    u_r: Positive | None = None
    u_sp_proportionality: Positive | None = None
    u_b: Positive | None = None
    e_b: Restitution | None = None
    e_c: Restitution | None = None
    f_c: Positive | None = None
    g: Positive | None = None


class CustomTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    family: Family
    geometry: CustomGeometry
    ball: CustomBall
    physics: CustomPhysics = Field(default_factory=CustomPhysics)

    @model_validator(mode="after")
    def validate_geometry(self) -> CustomTable:
        if self.ball.diameter >= min(self.geometry.width, self.geometry.length):
            raise ValueError("ball.diameter must be smaller than both table dimensions")
        if self.family == "carom":
            pocket_fields = self.geometry.model_dump(
                include=set(PocketGeometry.model_fields), exclude_none=True
            )
            if pocket_fields:
                fields = ", ".join(f"geometry.{name}" for name in pocket_fields)
                raise ValueError(f"Unsupported for carom: {fields}")
        return self

    def build_engine(self) -> tuple[PyEngine, CustomTable]:
        geometry_fields = set(TableGeometry.model_fields)
        geometry = self.geometry.model_dump(include=geometry_fields, exclude_none=True)
        specs = _POOLTOOL_SPECS[self.family](
            w=self.geometry.width, l=self.geometry.length, **geometry
        )
        overrides = self.physics.model_dump(exclude_none=True)
        if self.ball.mass is not None:
            overrides["m"] = self.ball.mass
        engine = PyEngine._from_specs(specs, self.ball.diameter, **overrides)

        resolved_geometry = CustomGeometry(
            width=specs.w,
            length=specs.l,
            **{name: getattr(specs, name) for name in geometry_fields if hasattr(specs, name)},
        )
        resolved = CustomTable(
            family=self.family,
            geometry=resolved_geometry,
            ball=CustomBall(diameter=self.ball.diameter, mass=engine.table_config().ball_mass),
            physics=CustomPhysics.model_validate(engine._ball_params),
        )
        return engine, resolved


def load_presets() -> dict[str, TablePreset]:
    source = Path(__file__).resolve().parents[2] / "config" / "families"
    directory = source if source.is_dir() else Path(sysconfig.get_path("data")) / "families"
    presets: dict[str, TablePreset] = {}
    for path in sorted(directory.glob("*/*.toml")):
        with path.open("rb") as file:
            preset = TablePreset.model_validate(tomllib.load(file))
        if (
            preset.family != path.parent.name
            or preset.id != path.stem
            or preset.id == CUSTOM_TABLE_ID
            or preset.id in presets
        ):
            raise ValueError(f"Invalid or duplicate table ID or family in {path}")
        presets[preset.id] = preset
    if not presets:
        raise ValueError(f"No table presets found in {directory}")
    return presets
