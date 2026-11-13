"""CLI surface: `--watch`, JSON shot files, and to_plain/from_plain round-trips."""

from __future__ import annotations

import json

import pooltool as pt
import pytest

from ptool import cli
from ptool.types import BallState, Spin, Strike, TableState

# --- value type JSON round-trips -------------------------------------------------


def test_spin_plain_round_trip():
    s = Spin(english=-0.3, follow=0.5)
    assert Spin.from_plain(s.to_plain()) == s


def test_strike_plain_round_trip():
    s = Strike(aim=(0.3, 0.9), speed=3.0, spin=Spin(english=-0.1, follow=0.2), elevation=0.1)
    assert Strike.from_plain(s.to_plain()) == s


def test_strike_plain_defaults():
    s = Strike.from_plain({"aim": [0, 1], "speed": 2.0})
    assert s.spin == Spin()
    assert s.elevation == 0.0


def test_ball_state_plain_round_trip():
    b = BallState("cue", (0.5, 0.6), vel=(1.0, 2.0, 0.0))
    assert BallState.from_plain(b.to_plain()) == b


def test_ball_state_plain_no_vel():
    b = BallState.from_plain({"id": "1", "pos": [0.9, 0.7]})
    assert b.vel is None


def test_table_state_plain_round_trip():
    t = TableState(
        cue_ball_id="cue",
        balls={
            "cue": BallState("cue", (0.5, 0.6)),
            "1": BallState("1", (0.9, 0.7), vel=(1.0, 0.0, 0.0)),
        },
    )
    assert TableState.from_plain(t.to_plain()) == t


# --- arg parsing -----------------------------------------------------------------


def test_no_args_is_smoke_test(capsys):
    assert cli.run(cli._parse_args([])) == 0
    out = capsys.readouterr().out
    assert "pots" not in out  # smoke test prints the example outcome summary
    assert "table:" in out


def test_watch_example_arg():
    assert cli._parse_args(["--watch"]).watch == "example"


def test_watch_file_arg(tmp_path):
    shots = tmp_path / "shots.json"
    shots.write_text("[]")
    assert cli._parse_args(["--watch", str(shots)]).watch == str(shots)


def test_unknown_flag_raises():
    with pytest.raises(SystemExit):
        cli._parse_args(["--bogus"])


# --- viewer invocations (pooltool show mocked; no GUI in tests) -------------------


def test_watch_example_calls_pt_show(engine, monkeypatch):
    seen = []

    def fake_show(system):
        assert isinstance(system, pt.System)
        assert len(system.events) > 0  # simulated before showing
        seen.append(system)

    monkeypatch.setattr(pt, "show", fake_show)
    cli.run(cli._parse_args(["--watch"]))
    assert len(seen) == 1


def test_watch_shots_file_calls_pt_show_per_shot(engine, tmp_path, monkeypatch):
    shots = [
        {
            "state": {
                "cue_ball_id": "cue",
                "balls": {
                    "cue": {"id": "cue", "pos": [0.0, 0.0]},
                    "1": {"id": "1", "pos": [0.0, 0.25]},
                },
            },
            "strike": {"aim": [0.3, 0.9], "speed": 3.0, "spin": {"english": 0.0, "follow": 0.0}},
        },
        {
            "state": {
                "cue_ball_id": "cue",
                "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
            },
            "strike": {"aim": [0, 1], "speed": 2.0},
        },
    ]
    shots_file = tmp_path / "shots.json"
    shots_file.write_text(json.dumps(shots))

    shown = []
    monkeypatch.setattr(pt, "show", shown.append)
    cli.run(cli._parse_args(["--watch", str(shots_file)]))
    assert len(shown) == 2


def test_watch_file_missing_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(pt, "show", lambda s: None)
    missing = tmp_path / "nope.json"
    with pytest.raises(SystemExit):
        cli.run(cli._parse_args(["--watch", str(missing)]))


def test_watch_file_not_a_list(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text('{"state": {}}')
    monkeypatch.setattr(pt, "show", lambda s: None)
    with pytest.raises(SystemExit, match="Expected a JSON list"):
        cli.run(cli._parse_args(["--watch", str(bad)]))
