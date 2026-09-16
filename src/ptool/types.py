"""Engine API value types — the solver-facing interface.

Only these types cross the engine boundary; no pooltool objects leak here.
Units are SI throughout: meters, kilograms, seconds, radians.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

Position = tuple[float, float]  # (x, y) in meters; ball center sits at z = R
Velocity = tuple[float, float, float]  # (vx, vy, vz) in m/s


@dataclass(frozen=True)
class Spin:
    """Cue strike point offsets on the cue ball face.

    english:
        Side spin: -1 = rightmost side of the ball, +1 = leftmost side.
    follow:
        Top/bottom spin: +1 = follow (top), -1 = draw (bottom).
    """

    english: float = 0.0
    follow: float = 0.0


@dataclass(frozen=True)
class Strike:
    """A cue strike — the shot parameter space the solvers search over.

    aim:
        Unit direction (dx, dy) the cue ball is driven towards, on the cloth plane.
    speed:
        Cue stick impact speed in m/s (pooltool's ``Cue.V0``, not the ball speed).
    spin:
        Side and follow/draw spin at the strike point.
    elevation:
        Cue inclination above the table plane in radians (0 = parallel to the cloth).
    """

    aim: tuple[float, float]
    speed: float
    spin: Spin = Spin()
    elevation: float = 0.0


@dataclass(frozen=True)
class BallState:
    """A ball's position on the table before the shot.

    vel:
        Optional velocity (m/s), set for non-break shots where a ball is already moving.
    """

    id: str
    pos: Position
    vel: Velocity | None = None


@dataclass(frozen=True)
class TableState:
    """The balls on the table at the start of a shot (immutable solver input)."""

    balls: Mapping[str, BallState]
    cue_ball_id: str = "cue"


@dataclass(frozen=True)
class BallEndState:
    """A ball's terminal state after the shot.

    motion:
        One of ``stationary``, ``spinning``, ``sliding``, ``rolling``, ``pocketed``.
    path:
        Sampled trajectory as ``(t, (x, y))`` states in seconds and meters.
    """

    pos: Position
    vel: Velocity
    pocketed: bool
    motion: str
    path: tuple[tuple[float, Position], ...]


@dataclass(frozen=True)
class Event:
    """One resolved event of the shot.

    ``type`` is the snake_case event name, e.g. ``ball_ball``, ``ball_pocket``,
    ``ball_linear_cushion``, ``stick_ball``, ``sliding_rolling``, ``rolling_stationary``.
    ``ids`` are the agent ids (balls, cushion segments, pockets, cue stick);
    ``balls`` holds just the ball-agent ids.
    """

    type: str
    time: float  # seconds
    ids: tuple[str, ...] = ()
    balls: tuple[str, ...] = ()


@dataclass(frozen=True)
class Outcome:
    """Result of ``simulate()``: ordered events plus terminal states."""

    events: tuple[Event, ...]
    terminal_state: Mapping[str, BallEndState]

    @property
    def potted(self) -> frozenset[str]:
        """Ids of all balls captured in a pocket."""
        return frozenset(ball_id for ball_id, end in self.terminal_state.items() if end.pocketed)

    def summary(self) -> str:
        lines = [
            f"Shot outcome: {len(self.events)} events, t={self.events[-1].time:.3f}s"
            if self.events
            else "Shot outcome: no events",
        ]
        if self.potted:
            lines.append(f"  potted: {', '.join(sorted(self.potted))}")
        for ball_id, end in self.terminal_state.items():
            x, y = end.pos
            lines.append(
                f"  {ball_id}: ({x:.3f}, {y:.3f}) {end.motion}{'  POT' if end.pocketed else ''}"
            )
        kinds = [f"{e.type}@{e.time:.2f}" for e in self.events]
        if kinds:
            lines.append("  events: " + ", ".join(kinds[:10]) + ("..." if len(kinds) > 10 else ""))
        return "\n".join(lines)


@dataclass(frozen=True)
class TableConfig:
    """The table and ball model the engine simulates on.

    Geometry (m), mass (kg), dimensionless friction/restitution coefficients, gravity
    (m/s^2). Values match pooltool's defaults for the given game.
    """

    table_type: str  # "pocket" | "billiard" | "snooker"
    length: float  # long axis (m)
    width: float  # short axis (m)
    pockets: int
    ball_mass: float
    ball_radius: float
    u_s: float  # sliding friction
    u_r: float  # rolling friction
    e_c: float  # cushion restitution
    f_c: float  # cushion friction
    g: float  # gravity

    def to_plain(self) -> dict:
        return dict(self.__dict__)
