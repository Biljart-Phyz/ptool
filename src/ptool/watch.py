"""Watch shots — simulate + open the pooltool viewer."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pooltool as pt

from ptool.engine import PyEngine
from ptool.types import BallState, Spin, Strike, TableConfig, TableState


def example_shot(cfg: TableConfig) -> tuple[TableState, Strike]:
    """The classic pooltool example shot (documented to pot ball "1")."""
    cue_pos = (cfg.width / 2, cfg.length / 2)
    target_pos = (cfg.width / 2, cfg.length * 0.75)
    phi = math.radians(94.0)
    state = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState(id="cue", pos=cue_pos),
            "1": BallState(id="1", pos=target_pos),
        },
    )
    strike = Strike(
        aim=(math.cos(phi), math.sin(phi)),
        speed=1.5,
        spin=Spin(english=-0.3, follow=-0.3),
    )
    return state, strike


def watch_example(engine: PyEngine) -> None:
    """Build the example shot, simulate, and open the viewer."""
    cfg = engine.table_config()
    state, strike = example_shot(cfg)
    system = engine._run(state, strike)
    pt.show(system)


def watch_shots_file(engine: PyEngine, shots_path: str) -> None:
    """Read shots from a JSON file and show each sequentially.

    JSON format: a list of ``{"state": {...}, "strike": {...}}`` dicts,
    mirroring the ``to_plain()`` / ``from_plain()`` structures.
    """
    path = Path(shots_path)
    try:
        raw = json.loads(path.read_text())
    except FileNotFoundError:
        raise SystemExit(f"Shots file not found: {path}") from None
    if not isinstance(raw, list):
        raise SystemExit(f"Expected a JSON list of shots, got {type(raw).__name__}")

    for shot in raw:
        state = TableState.from_plain(shot["state"])
        strike = Strike.from_plain(shot["strike"])
        system = engine._run(state, strike)
        pt.show(system)  # blocks; esc closes; next shot opens in new window
