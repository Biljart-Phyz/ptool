"""ptool: the Python billiards engine.

Implements the engine API (contract in the root AGENTS.md) on top of
pooltool-billiards. Solvers (`genetic`, `search`) consume this package's public
surface only — nothing of pooltool leaks through.

Public API:
- ``PyEngine`` — the engine; ``simulate(state, strike) -> outcome`` and
  ``table_config() -> TableConfig``.
- Module-level ``simulate`` / ``table_config`` on a lazily-created default engine.
- Value types in the ``types`` module (``Strike``, ``TableState``, ``Outcome``, ...).
"""

from __future__ import annotations

from ptool.engine import PyEngine
from ptool.types import (
    BallEndState,
    BallState,
    Event,
    Outcome,
    Position,
    Spin,
    Strike,
    TableConfig,
    TableState,
    Velocity,
)

__all__ = [
    "PyEngine",
    "simulate",
    "table_config",
    "Spin",
    "Strike",
    "BallState",
    "TableState",
    "BallEndState",
    "Event",
    "Outcome",
    "TableConfig",
    "Position",
    "Velocity",
]

_DEFAULT_ENGINE: PyEngine | None = None


def _engine() -> PyEngine:
    """The module-level default engine, created lazily."""
    global _DEFAULT_ENGINE
    if _DEFAULT_ENGINE is None:
        _DEFAULT_ENGINE = PyEngine()
    return _DEFAULT_ENGINE


def simulate(state: TableState, strike: Strike) -> Outcome:
    """Simulate a strike on a state using the default engine."""
    return _engine().simulate(state, strike)


def table_config() -> TableConfig:
    """Return the default engine's table configuration."""
    return _engine().table_config()


def main() -> None:
    """Smoke test: simulate pooltool's classic example shot (pots ball "1")."""
    import math

    engine = PyEngine()
    cfg = engine.table_config()
    print(
        f"table: {cfg.table_type} {cfg.width:.3f} x {cfg.length:.3f} m, "
        f"{cfg.pockets} pockets, R={cfg.ball_radius:.4f} m"
    )

    # pooltool System.example: cue at center, "1" at 3/4 length, struck with
    # phi=94 deg, V0=1.5, slight draw + english. Documented to pot ball "1".
    cue_pos = (cfg.width / 2, cfg.length / 2)
    target_pos = (cfg.width / 2, cfg.length * 0.75)
    phi = math.radians(94.0)
    state = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", cue_pos),
            "1": BallState("1", target_pos),
        },
    )
    outcome = engine.simulate(
        state,
        Strike(aim=(math.cos(phi), math.sin(phi)), speed=1.5, spin=Spin(english=-0.3, follow=-0.3)),
    )
    print(outcome.summary())
