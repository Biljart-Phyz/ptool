"""simulate() behavior: invariants over outcomes produced against pooltool."""

from __future__ import annotations

import math

import pytest

from ptool import PyEngine
from ptool.types import BallState, Spin, Strike, TableState


def test_example_shot_pots_ball_1(engine, example_state, example_strike):
    outcome = engine.simulate(example_state, example_strike)
    assert "1" in outcome.potted
    assert all(outcome.terminal_state[i].pocketed for i in outcome.potted)
    assert all(end.motion == "pocketed" for end in outcome.terminal_state.values() if end.pocketed)


def test_events_are_clean_ordered(engine, example_state, example_strike):
    outcome = engine.simulate(example_state, example_strike)
    kinds = [e.type for e in outcome.events]
    assert kinds[0] == "stick_ball"
    assert "ball_ball" in kinds
    assert "ball_pocket" in kinds
    assert not any(e.type == "none" for e in outcome.events)
    times = [e.time for e in outcome.events]
    assert times == sorted(times)


def test_stick_ball_ball_at_zero(engine, example_state, example_strike):
    outcome = engine.simulate(example_state, example_strike)
    assert outcome.events[0].time == 0.0
    assert outcome.events[0].balls == (example_state.cue_ball_id,)


def test_untouched_ball_stays_put(engine, straight_state, straight_strike):
    before = straight_state.balls["2"].pos
    outcome = engine.simulate(straight_state, straight_strike)
    end = outcome.terminal_state["2"]
    assert not end.pocketed
    assert end.pos == pytest.approx(before)
    assert all("2" not in e.balls for e in outcome.events)


def test_straight_shot_moves_object_ball(engine, straight_state, straight_strike):
    before = straight_state.balls["1"].pos
    outcome = engine.simulate(straight_state, straight_strike)
    assert not outcome.potted
    end = outcome.terminal_state["1"]
    assert math.dist(end.pos, before) > 0.05
    assert end.pos[0] == pytest.approx(before[0], abs=0.02)


def test_stationary_ball_has_no_velocity(engine, straight_state, straight_strike):
    outcome = engine.simulate(straight_state, straight_strike)
    for _ball_id, end in outcome.terminal_state.items():
        if end.motion == "stationary":
            assert end.vel == pytest.approx((0, 0, 0), abs=1e-9)


def test_deterministic(engine, example_state, example_strike):
    a = engine.simulate(example_state, example_strike)
    b = engine.simulate(example_state, example_strike)
    assert a == b
    assert [e.type for e in a.events] == [e.type for e in b.events]


def test_input_state_not_mutated(engine, example_state, example_strike):
    snapshot = {i: b.pos for i, b in example_state.balls.items()}
    engine.simulate(example_state, example_strike)
    assert {i: b.pos for i, b in example_state.balls.items()} == snapshot


def test_aim_is_normalized(engine, example_state):
    fast = Strike(aim=(0, 2), speed=2.0)
    slow = Strike(aim=(0, 1), speed=2.0)
    assert engine.simulate(example_state, fast) == engine.simulate(example_state, slow)


def _with_spin(base: Strike, spin: Spin) -> Strike:
    return Strike(aim=base.aim, speed=base.speed, elevation=base.elevation, spin=spin)


@pytest.mark.parametrize(
    "spin_a,spin_b",
    [
        (Spin(), Spin(english=0.6)),
        (Spin(), Spin(follow=0.5)),
        (Spin(follow=0.5), Spin(follow=-0.5)),
    ],
)
def test_spin_changes_outcome(engine, straight_state, spin_a, spin_b):
    base = Strike(aim=(0, 1), speed=2.0)
    a = engine.simulate(straight_state, _with_spin(base, spin_a))
    b = engine.simulate(straight_state, _with_spin(base, spin_b))
    assert a != b


def test_speed_changes_outcome(engine, straight_state):
    a = engine.simulate(straight_state, Strike(aim=(0, 1), speed=2.0))
    b = engine.simulate(straight_state, Strike(aim=(0, 1), speed=5.0))
    assert a != b


def test_elevation_changes_outcome(engine, straight_state):
    a = engine.simulate(straight_state, Strike(aim=(0, 1), speed=3.0, elevation=0.0))
    b = engine.simulate(straight_state, Strike(aim=(0, 1), speed=3.0, elevation=0.2))
    assert a != b


def test_velocity_input_is_used(engine, cfg):
    state = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (0.0, 0.0)),
        },
    )
    moving = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (0.0, 0.0), vel=(3.0, 0.0, 0.0)),
        },
    )
    still = engine.simulate(state, Strike(aim=(0, 1), speed=0.5))
    rolling = engine.simulate(moving, Strike(aim=(0, 1), speed=0.5))
    assert still != rolling


def test_billiard_table_has_no_pockets():
    engine = PyEngine(table_type="billiard")
    assert engine.table_config().pockets == 0
    state = TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (0.0, 0.0))},
    )
    outcome = engine.simulate(state, Strike(aim=(0, 1), speed=2.0))
    assert not outcome.potted


def test_snooker_table_simulates(engine):
    snooker = PyEngine(table_type="snooker")
    assert snooker.table_config().pockets == 6
    state = TableState(
        cue_ball_id="cue",
        balls={"cue": BallState("cue", (0.0, 0.0))},
    )
    outcome = snooker.simulate(state, Strike(aim=(0, 1), speed=2.0))
    assert len(outcome.events) > 0


# --- simulate_batch ---


def test_batch_empty_list(engine, straight_state):
    assert engine.simulate_batch(straight_state, []) == []


def test_batch_matches_sequential(engine, example_state, example_strike):
    strikes = [
        example_strike,
        Strike(aim=(0, 1), speed=2.0),
        Strike(aim=(1, 0), speed=3.0, spin=Spin(follow=0.5)),
    ]
    batch = engine.simulate_batch(example_state, strikes)
    assert len(batch) == 3
    for outcome, strike in zip(batch, strikes, strict=True):
        assert outcome == engine.simulate(example_state, strike)


def test_batch_deterministic(engine, straight_state):
    strikes = [Strike(aim=(0, 1), speed=s) for s in [1.0, 2.0, 3.0]]
    a = engine.simulate_batch(straight_state, strikes)
    b = engine.simulate_batch(straight_state, strikes)
    assert a == b


def test_batch_different_strikes_differ(engine, straight_state):
    strikes = [Strike(aim=(0, 1), speed=2.0), Strike(aim=(0, 1), speed=5.0)]
    outcomes = engine.simulate_batch(straight_state, strikes)
    assert outcomes[0] != outcomes[1]


def test_batch_single_strike(engine, example_state, example_strike):
    batch = engine.simulate_batch(example_state, [example_strike])
    assert len(batch) == 1
    assert batch[0] == engine.simulate(example_state, example_strike)


def test_batch_state_not_mutated(engine, example_state):
    strikes = [Strike(aim=(0, 1), speed=2.0), Strike(aim=(1, 0), speed=3.0)]
    snapshot = {i: b.pos for i, b in example_state.balls.items()}
    engine.simulate_batch(example_state, strikes)
    assert {i: b.pos for i, b in example_state.balls.items()} == snapshot


def test_module_simulate_batch(example_state):
    strikes = [Strike(aim=(0, 1), speed=1.0), Strike(aim=(0, 1), speed=4.0)]
    from ptool import simulate_batch

    module_batch = simulate_batch(example_state, strikes)
    engine_batch = PyEngine().simulate_batch(example_state, strikes)
    assert module_batch == engine_batch


def test_cue_ball_id_need_not_be_named_cue(engine):
    """Non-'cue' ball ids work (regression: pooltool validates cue_ball_id at System
    construction, so it must be set before instancing)."""
    state = TableState(
        cue_ball_id="yellow",
        balls={
            "white": BallState("white", (-0.4, 0.2)),
            "red": BallState("red", (0.1, 0.1)),
            "yellow": BallState("yellow", (0.3, -0.2)),
        },
    )
    outcome = engine.simulate(state, Strike(aim=(1.0, 0.0), speed=1.0))
    assert outcome.terminal_state["yellow"].pos != pytest.approx((0.3, -0.2))

    strikes = [Strike(aim=(1.0, 0.0), speed=s) for s in (1.0, 2.0, 3.0)]
    batch = engine.simulate_batch(state, strikes)
    assert len(batch) == 3
    assert [o.terminal_state["yellow"].pos for o in batch] == [
        engine.simulate(state, s).terminal_state["yellow"].pos for s in strikes
    ]


def test_pooltool_crash_is_surfaced_cleanly(engine, monkeypatch):
    """pooltool's internal numerical failures must not leak as AssertionError/500."""
    import pooltool as pt

    def boom(system, **kwargs):
        raise AssertionError("v_n_0 < 0")

    monkeypatch.setattr(pt, "simulate", boom)
    with pytest.raises(ValueError, match="pooltool failed to simulate"):
        engine.simulate(
            TableState(
                cue_ball_id="cue",
                balls={"cue": BallState("cue", (0.0, 0.0))},
            ),
            Strike(aim=(0, 1), speed=1.0),
        )
