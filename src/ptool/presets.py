"""Load the table catalog and build engines from its geometry."""

from __future__ import annotations

import sysconfig
import tomllib
from pathlib import Path
from typing import Literal

from pooltool.objects import BilliardTableSpecs, PocketTableSpecs, SnookerTableSpecs
from pydantic import BaseModel, ConfigDict, Field

from ptool.engine import PyEngine

Family = Literal["carom", "pool", "snooker"]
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


class TableGeometry(BaseModel):
    cushion_width: float = Field(gt=0)
    cushion_height: float = Field(gt=0)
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


def load_presets() -> dict[str, TablePreset]:
    source = Path(__file__).resolve().parents[2] / "config" / "families"
    directory = source if source.is_dir() else Path(sysconfig.get_path("data")) / "families"
    presets: dict[str, TablePreset] = {}
    for path in sorted(directory.glob("*/*.toml")):
        with path.open("rb") as file:
            preset = TablePreset.model_validate(tomllib.load(file))
        if preset.family != path.parent.name or preset.id != path.stem or preset.id in presets:
            raise ValueError(f"Invalid or duplicate table ID or family in {path}")
        presets[preset.id] = preset
    if not presets:
        raise ValueError(f"No table presets found in {directory}")
    return presets
