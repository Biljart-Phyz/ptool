"""The ptool engine: implements the engine API on top of pooltool.

Solver-facing contract (see root AGENTS.md "Engine API contract"):
- ``table_config()`` — table geometry, ball params, cushion/pocket model.
- ``simulate(state, strike) -> outcome`` — ordered events + terminal state.

pooltool is the oracle; nothing but ``ptool.types`` values cross the boundary.
"""

from __future__ import annotations

import math

import pooltool as pt
from attrs import evolve
from pooltool.events import AgentType
from pooltool.objects.ball.params import PrebuiltBallParams
from pooltool.objects.table.collection import default_specs_from_table_type
from pooltool.objects.table.specs import TableSpecs, TableType

from ptool.types import (
    BallEndState,
    Event,
    Outcome,
    Strike,
    TableConfig,
    TableState,
)

_MOTION_NAMES = {
    pt.constants.stationary: "stationary",
    pt.constants.spinning: "spinning",
    pt.constants.sliding: "sliding",
    pt.constants.rolling: "rolling",
    pt.constants.pocketed: "pocketed",
}

_TABLE_TYPE_MAP: dict[str, TableType] = {
    "pocket": TableType.POCKET,
    "billiard": TableType.BILLIARD,
    "snooker": TableType.SNOOKER,
}

_BALL_PARAMS_MAP: dict[TableType, PrebuiltBallParams] = {
    TableType.POCKET: PrebuiltBallParams.POOL_GENERIC,
    TableType.BILLIARD: PrebuiltBallParams.BILLIARD_GENERIC,
    TableType.SNOOKER: PrebuiltBallParams.SNOOKER_GENERIC,
}


class PyEngine:
    """Python engine backed by pooltool-billiards."""

    def __init__(self, table_type: str = "pocket") -> None:
        if table_type not in _TABLE_TYPE_MAP:
            raise ValueError(f"Unknown table type '{table_type}'")
        self._configure(default_specs_from_table_type(_TABLE_TYPE_MAP[table_type]))

    @classmethod
    def _from_specs(
        cls, specs: TableSpecs, ball_diameter: float, **ball_overrides: float
    ) -> PyEngine:
        engine = cls.__new__(cls)
        engine._configure(specs, R=ball_diameter / 2, **ball_overrides)
        return engine

    def _configure(self, specs: TableSpecs, **ball_overrides: float) -> None:
        self._table_type = specs.table_type
        self._specs = specs
        self._table = pt.Table.from_table_specs(specs)
        self._ball_params = pt.BallParams.prebuilt(_BALL_PARAMS_MAP[self._table_type])
        if ball_overrides:
            self._ball_params = evolve(self._ball_params, **ball_overrides)

    def table_config(self, ball_params: pt.BallParams | None = None) -> TableConfig:
        """Table geometry, ball params, and friction/restitution model."""
        params = self._ball_params if ball_params is None else ball_params
        return TableConfig(
            table_type=self._table_type.name.lower(),
            length=self._specs.l,
            width=self._specs.w,
            pockets=len(self._table.pockets),
            ball_mass=params.m,
            ball_radius=params.R,
            u_s=params.u_s,
            u_r=params.u_r,
            e_c=params.e_c,
            f_c=params.f_c,
            g=params.g,
            x_min=-self._specs.w / 2,
            x_max=self._specs.w / 2,
            y_min=-self._specs.l / 2,
            y_max=self._specs.l / 2,
        )

    def simulate(self, state: TableState, strike: Strike) -> Outcome:
        """Run physics on a strike and return the ordered events + terminal state."""
        return self._to_outcome(self._run(state, strike), state.cue_ball_id)

    def simulate_batch(self, state: TableState, strikes: list[Strike]) -> list[Outcome]:
        """Simulate many strikes against the same table state and return one outcome each."""
        return [self.simulate(state, strike) for strike in strikes]

    def _build_system(self, state: TableState) -> pt.System:
        if state.cue_ball_id not in state.balls:
            raise ValueError(f"cue_ball_id '{state.cue_ball_id}' missing from state.balls")

        x_min, x_max, y_min, y_max = (
            -self._specs.w / 2,
            self._specs.w / 2,
            -self._specs.l / 2,
            self._specs.l / 2,
        )
        for ball_state in state.balls.values():
            x, y = ball_state.pos
            if not (x_min <= x <= x_max and y_min <= y <= y_max):
                raise ValueError(
                    f"ball '{ball_state.id}' at ({x}, {y}) is off the cloth: "
                    f"x must be in [{x_min}, {x_max}], y in [{y_min}, {y_max}], "
                    "origin is the table center"
                )

        # pooltool keeps its own frame with the origin at the foot-rail corner; translate.
        px, py = self._specs.w / 2, self._specs.l / 2
        balls: dict[str, pt.Ball] = {}
        for ball_state in state.balls.values():
            x, y = ball_state.pos
            ball = pt.Ball(id=ball_state.id, params=self._ball_params)
            ball.state.rvw[0] = [x + px, y + py, ball.params.R]
            if ball_state.vel is not None:
                ball.state.rvw[1] = list(ball_state.vel)
            balls[ball_state.id] = ball

        cue = pt.Cue.default()
        cue.cue_ball_id = state.cue_ball_id
        system = pt.System(
            cue=cue,
            table=self._table,
            balls=balls,
        )
        return system

    def _run(self, state: TableState, strike: Strike) -> pt.System:
        norm = math.hypot(*strike.aim)
        if norm == 0.0:
            raise ValueError(f"strike.aim must be a non-zero direction, got {strike.aim}")
        aim = (strike.aim[0] / norm, strike.aim[1] / norm)

        system = self._build_system(state)
        try:
            system.strike(
                V0=strike.speed,
                phi=math.degrees(math.atan2(aim[1], aim[0])),
                a=strike.spin.english,
                b=strike.spin.follow,
                theta=math.degrees(strike.elevation),
            )
            pt.simulate(system, inplace=True)
        except Exception as exc:
            # pooltool can fail on numerical edge cases; surface a clean, actionable
            # error instead of an opaque internal crash.
            raise ValueError(
                f"pooltool failed to simulate this state/strike: {type(exc).__name__}: {exc}"
            ) from exc
        return system

    def _to_outcome(self, system: pt.System, cue_ball_id: str) -> Outcome:
        events = tuple(
            self._to_event(event)
            for event in system.events
            if event.event_type is not pt.events.EventType.NONE
        )
        terminal = {ball_id: self._to_end_state(ball) for ball_id, ball in system.balls.items()}
        if cue_ball_id not in terminal:
            terminal[cue_ball_id] = BallEndState(
                pos=(float("nan"), float("nan")),
                vel=(0.0, 0.0, 0.0),
                pocketed=True,
                motion="pocketed",
                path=(),
            )
        return Outcome(events=events, terminal_state=terminal)

    @staticmethod
    def _to_event(event: pt.Event) -> Event:
        return Event(
            type=event.event_type.name.lower(),
            time=float(event.time),
            ids=tuple(event.ids),
            balls=tuple(agent.id for agent in event.agents if agent.agent_type == AgentType.BALL),
        )

    def _to_end_state(self, ball: pt.Ball) -> BallEndState:
        """Terminal ball state in the centered API frame.

        pooltool simulates in a corner-origin frame (origin at the foot-rail corner);
        translate back so clients always get a table-centered coordinate system.
        """
        ox, oy = self._specs.w / 2, self._specs.l / 2
        r, v, _w = ball.state.rvw
        return BallEndState(
            pos=(float(r[0] - ox), float(r[1] - oy)),
            vel=(float(v[0]), float(v[1]), float(v[2])),
            pocketed=ball.state.s == pt.constants.pocketed,
            motion=_MOTION_NAMES[ball.state.s],
            path=tuple(
                (float(state.t), (float(state.rvw[0, 0] - ox), float(state.rvw[0, 1] - oy)))
                for state in ball.history.states
            ),
        )


__all__ = ["PyEngine"]
