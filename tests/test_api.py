"""The engine API surface: exported names, value types, and mappings."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass

import pytest

import pooltool as pt
import ptool
from ptool import PyEngine, simulate, table_config
from ptool.types import (
    BallEndState,
    BallState,
    Event,
    Outcome,
    Spin,
    Strike,
    TableConfig,
    TableState,
)


def test_public_surface():
    for name in (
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
    ):
        assert getattr(ptool, name, None) is not None, name


def test_value_types_are_frozen(engine):
    shot = ptool.simulate(_dummy_state(engine), Strike(aim=(0, 1), speed=0.5))
    for obj in (
        Strike(aim=(0, 1), speed=1.0),
        TableState(balls={"cue": BallState("cue", (0.5, 0.5))}),
        shot,
        shot.events[0],
        next(iter(shot.terminal_state.values())),
    ):
        assert is_dataclass(obj)
        assert getattr(obj.__class__, "__dataclass_params__", None) and obj.__class__.__dataclass_params__.frozen, type(obj)


def _dummy_state(engine) -> TableState:
    cfg = engine.table_config()
    return TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (cfg.width / 2, cfg.length / 2))},
    )


def test_outcome_is_json_serializable(engine):
    outcome = engine.simulate(_dummy_state(engine), Strike(aim=(0, 1), speed=0.5))
    payload = json.dumps(asdict(outcome))
    assert isinstance(payload, str) and "terminal_state" in payload


def test_no_pooltool_types_leak(engine):
    outcome = engine.simulate(_dummy_state(engine), Strike(aim=(0, 1), speed=0.5))
    assert all(isinstance(e, Event) for e in outcome.events)
    assert all(isinstance(end, BallEndState) for end in outcome.terminal_state.values())
    for event in outcome.events:
        assert not isinstance(event, pt.events.Event)
        assert not isinstance(event.type, pt.events.EventType)


def test_table_config_matches_pooltool_defaults(engine):
    cfg = engine.table_config()
    params = pt.BallParams.default()
    assert cfg.table_type == "pocket"
    assert cfg.length == pytest.approx(1.9812)
    assert cfg.width == pytest.approx(1.9812 / 2)
    assert cfg.pockets == 6
    assert cfg.ball_mass == pytest.approx(params.m)
    assert cfg.ball_radius == pytest.approx(params.R)
    assert cfg.u_s == pytest.approx(params.u_s)
    assert cfg.u_r == pytest.approx(params.u_r)
    assert cfg.e_c == pytest.approx(params.e_c)
    assert cfg.f_c == pytest.approx(params.f_c)
    assert cfg.g == pytest.approx(params.g)


def test_module_functions_match_engine(example_state, example_strike):
    a = ptool.simulate(example_state, example_strike)
    b = PyEngine().simulate(example_state, example_strike)
    assert a == b
    assert ptool.table_config() == PyEngine().table_config()


def test_unknown_table_type_raises():
    with pytest.raises(ValueError):
        PyEngine(table_type="carrom")


def test_zero_aim_raises(engine):
    cfg = engine.table_config()
    state = TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (cfg.width / 2, cfg.length / 2))},
    )
    with pytest.raises(ValueError):
        engine.simulate(state, Strike(aim=(0.0, 0.0), speed=1.0))


def test_missing_cue_ball_raises(engine):
    cfg = engine.table_config()
    state = TableState(
        cue_ball_id="cue",
        balls={"1": BallState("1", (cfg.width / 2, cfg.length / 2))},
    )
    with pytest.raises(ValueError):
        engine.simulate(state, Strike(aim=(0, 1), speed=1.0))