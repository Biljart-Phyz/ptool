"""ptool: the Python billiards engine.

Implements the engine API (contract in the root AGENTS.md) on top of
pooltool-billiards. Solvers (`genetic`, `search`) consume this package's public
surface only — nothing of pooltool leaks through.

Public API:
- ``PyEngine`` — the engine; ``simulate(state, strike) -> outcome``,
  ``simulate_batch(state, strikes) -> outcomes`` and ``table_config() -> TableConfig``.
- Module-level ``simulate`` / ``simulate_batch`` / ``table_config`` on a lazily-created
  default engine.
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
    "simulate_batch",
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


def simulate_batch(state: TableState, strikes: list[Strike]) -> list[Outcome]:
    """Simulate many strikes against the same table state using the default engine."""
    return _engine().simulate_batch(state, strikes)


def table_config() -> TableConfig:
    """Return the default engine's table configuration."""
    return _engine().table_config()


def main() -> None:
    """Command-line entry point (`ptool`, `ptool --watch ...`)."""
    from ptool.cli import main as cli_main

    cli_main()
