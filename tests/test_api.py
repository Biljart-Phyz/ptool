"""The engine API surface: exported names, value types, and mappings."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass

import pooltool as pt
import pytest
from pooltool.objects.ball.params import PrebuiltBallParams

import ptool
from ptool import PyEngine
from ptool.types import (
    BallEndState,
    BallState,
    Event,
    Strike,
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
        assert (
            getattr(obj.__class__, "__dataclass_params__", None)
            and obj.__class__.__dataclass_params__.frozen
        ), type(obj)


def _dummy_state(engine) -> TableState:
    return TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (0.0, 0.0))},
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


@pytest.mark.parametrize(
    ("table_type", "params_name"),
    [
        ("pocket", PrebuiltBallParams.POOL_GENERIC),
        ("billiard", PrebuiltBallParams.BILLIARD_GENERIC),
        ("snooker", PrebuiltBallParams.SNOOKER_GENERIC),
    ],
)
def test_table_config_uses_table_specific_ball_params(table_type, params_name):
    cfg = PyEngine(table_type=table_type).table_config()
    params = pt.BallParams.prebuilt(params_name)
    assert cfg.ball_mass == pytest.approx(params.m)
    assert cfg.ball_radius == pytest.approx(params.R)
    assert cfg.u_s == pytest.approx(params.u_s)
    assert cfg.f_c == pytest.approx(params.f_c)


def test_table_config_exposes_centered_cloth_bounds(engine):
    cfg = engine.table_config()
    assert (cfg.x_min, cfg.x_max) == (-cfg.width / 2, cfg.width / 2)
    assert (cfg.y_min, cfg.y_max) == (-cfg.length / 2, cfg.length / 2)
    assert cfg.to_plain()["x_max"] == cfg.width / 2
    assert cfg.to_plain()["y_max"] == cfg.length / 2


def test_module_functions_match_engine(example_state, example_strike):
    a = ptool.simulate(example_state, example_strike)
    b = PyEngine().simulate(example_state, example_strike)
    assert a == b
    assert ptool.table_config() == PyEngine().table_config()


def test_unknown_table_type_raises():
    with pytest.raises(ValueError):
        PyEngine(table_type="carrom")


def test_zero_aim_raises(engine):
    state = TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (0.0, 0.0))},
    )
    with pytest.raises(ValueError):
        engine.simulate(state, Strike(aim=(0.0, 0.0), speed=1.0))


def test_missing_cue_ball_raises(engine):
    state = TableState(
        cue_ball_id="cue",
        balls={"1": BallState("1", (0.0, 0.0))},
    )
    with pytest.raises(ValueError):
        engine.simulate(state, Strike(aim=(0, 1), speed=1.0))


def test_off_cloth_ball_raises(engine, cfg):
    state = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (0.0, 0.0)),
            "1": BallState("1", (cfg.width, cfg.length)),  # corner beyond the rail
        },
    )
    with pytest.raises(ValueError, match="off the cloth"):
        engine.simulate(state, Strike(aim=(0, 1), speed=1.0))

    state_batch = TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (cfg.width, cfg.length))},
    )
    with pytest.raises(ValueError, match="ball 'cue'"):
        engine.simulate_batch(state_batch, [Strike(aim=(1, 0), speed=1.0)])
