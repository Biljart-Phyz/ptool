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

    def to_plain(self) -> dict:
        return {"english": self.english, "follow": self.follow}

    @classmethod
    def from_plain(cls, d: dict) -> Spin:
        return cls(english=float(d["english"]), follow=float(d["follow"]))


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

    def to_plain(self) -> dict:
        return {
            "aim": list(self.aim),
            "speed": self.speed,
            "spin": self.spin.to_plain(),
            "elevation": self.elevation,
        }

    @classmethod
    def from_plain(cls, d: dict) -> Strike:
        return cls(
            aim=tuple(d["aim"]),
            speed=float(d["speed"]),
            spin=Spin.from_plain(d["spin"]) if "spin" in d else Spin(),
            elevation=float(d.get("elevation", 0.0)),
        )


@dataclass(frozen=True)
class BallState:
    """A ball's position on the table before the shot.

    vel:
        Optional velocity (m/s), set for non-break shots where a ball is already moving.
    """

    id: str
    pos: Position
    vel: Velocity | None = None

    def to_plain(self) -> dict:
        d: dict = {"id": self.id, "pos": list(self.pos)}
        if self.vel is not None:
            d["vel"] = list(self.vel)
        return d

    @classmethod
    def from_plain(cls, d: dict) -> BallState:
        vel = tuple(d["vel"]) if "vel" in d else None
        return cls(id=str(d["id"]), pos=tuple(d["pos"]), vel=vel)


@dataclass(frozen=True)
class TableState:
    """The balls on the table at the start of a shot (immutable solver input)."""

    balls: Mapping[str, BallState]
    cue_ball_id: str = "cue"

    def to_plain(self) -> dict:
        return {
            "cue_ball_id": self.cue_ball_id,
            "balls": {bid: b.to_plain() for bid, b in self.balls.items()},
        }

    @classmethod
    def from_plain(cls, d: dict) -> TableState:
        balls = {str(k): BallState.from_plain(v) for k, v in d["balls"].items()}
        return cls(balls=balls, cue_ball_id=str(d.get("cue_ball_id", "cue")))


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

    Coordinate frame (normalized across engines): the origin is the **table center**.
    ``x`` is the short axis across the ``width``, ``y`` the long axis along the
    ``length``. The cloth spans ``x in [x_min, x_max]`` and ``y in [y_min, y_max]``,
    where ``x_min == -width/2``, ``x_max == +width/2``, ``y_min == -length/2``,
    ``y_max == +length/2``. The bottom short rail sits at ``y_min``, the top short rail
    at ``y_max``, the left long rail at ``x_min``, the right long rail at ``x_max``.
    Ball centers must lie on the cloth.
    """

    table_type: str  # "pocket" | "billiard" | "snooker"
    length: float  # long axis (m), == y_max - y_min
    width: float  # short axis (m), == x_max - x_min
    pockets: int
    ball_mass: float
    ball_radius: float
    u_s: float  # sliding friction
    u_r: float  # rolling friction
    e_c: float  # cushion restitution
    f_c: float  # cushion friction
    g: float  # gravity
    x_min: float  # cloth short-axis lower bound (m); left long rail, == -width/2
    x_max: float  # cloth short-axis upper bound (m); right long rail, == +width/2
    y_min: float  # cloth long-axis lower bound (m); bottom short rail, == -length/2
    y_max: float  # cloth long-axis upper bound (m); top short rail, == +length/2

    def to_plain(self) -> dict:
        return dict(self.__dict__)
