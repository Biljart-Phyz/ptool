from __future__ import annotations

import math

import pytest

from ptool import PyEngine
from ptool.types import BallState, Spin, Strike, TableState


@pytest.fixture(scope="session")
def engine() -> PyEngine:
    return PyEngine()


@pytest.fixture(scope="session")
def cfg(engine: PyEngine):
    return engine.table_config()


@pytest.fixture(scope="session")
def example_state(cfg) -> TableState:
    """The classic pooltool System.example geometry."""
    return TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (cfg.width / 2, cfg.length / 2)),
            "1": BallState("1", (cfg.width / 2, cfg.length * 0.75)),
        },
    )


@pytest.fixture(scope="session")
def example_strike() -> Strike:
    """The example shot (phi=94, V0=1.5, draw + english) documented to pot ball "1"."""
    phi = math.radians(94.0)
    return Strike(
        aim=(math.cos(phi), math.sin(phi)),
        speed=1.5,
        spin=Spin(english=-0.3, follow=-0.3),
    )


@pytest.fixture(scope="session")
def straight_state(cfg) -> TableState:
    """Cue below ball "1", both on the center line; a straight follow-up shot."""
    return TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (cfg.width / 2, cfg.length / 2)),
            "1": BallState("1", (cfg.width / 2, cfg.length * 0.75)),
            "2": BallState("2", (cfg.width / 2 + 0.3, cfg.length / 2 + 0.2)),
        },
    )


@pytest.fixture(scope="session")
def straight_strike() -> Strike:
    return Strike(aim=(0, 1), speed=2.0)
