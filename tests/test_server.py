"""REST surface: contract, validation, and the no-pooltool-leak guard over HTTP."""

from __future__ import annotations

import json
import logging

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from ptool.engine import PyEngine
from ptool.server import create_app
from ptool.types import Strike, TableState


@pytest.fixture(scope="session")
def client(engine: PyEngine) -> TestClient:
    return TestClient(create_app(engine=engine))


def test_service_root(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["service"] == "ptool"
    assert "/simulate" in "/".join(body["endpoints"])


def test_table_config(client, engine):
    resp = client.get("/table_config")
    assert resp.status_code == 200
    assert resp.json() == jsonable_encoder(engine.table_config())


def test_simulate_matches_engine(client, engine, example_state, example_strike):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    resp = client.post("/simulate", json=payload)
    assert resp.status_code == 200
    assert resp.json() == jsonable_encoder(engine.simulate(example_state, example_strike))


def test_simulate_response_is_pure_json(client, example_state, example_strike):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    resp = client.post("/simulate", json=payload)
    raw = json.dumps(resp.json())  # round-trips through stdlib json
    assert isinstance(raw, str)
    assert json.loads(raw) == resp.json()


def test_simulate_defaults_applied(client, engine):
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    strike = {"aim": [0.0, 1.0], "speed": 2.0}  # spin/elevation default
    resp = client.post("/simulate", json={"state": state, "strike": strike})
    assert resp.status_code == 200
    expected = engine.simulate(TableState.from_plain(state), Strike.from_plain(strike))
    assert resp.json() == jsonable_encoder(expected)


def test_simulate_invalid_body_returns_422(client):
    resp = client.post("/simulate", json={"state": {"balls": {}}, "strike": {"aim": [0]}})
    assert resp.status_code == 422


def test_simulate_zero_aim_returns_422(client):
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    resp = client.post(
        "/simulate", json={"state": state, "strike": {"aim": [0.0, 0.0], "speed": 1.0}}
    )
    assert resp.status_code == 422


def test_simulate_missing_cue_ball_returns_422(client):
    state = {
        "cue_ball_id": "cue",
        "balls": {"1": {"id": "1", "pos": [0.0, 0.0]}},
    }
    resp = client.post("/simulate", json={"state": state, "strike": {"aim": [0, 1], "speed": 1.0}})
    assert resp.status_code == 422


def test_simulate_batch_matches_sequential(client, engine, example_state, example_strike):
    strikes = [
        example_strike,
        Strike(aim=(0, 1), speed=2.0),
        Strike(aim=(1, 0), speed=3.0),
    ]
    payload = {"state": example_state.to_plain(), "strikes": [s.to_plain() for s in strikes]}
    resp = client.post("/simulate_batch", json=payload)
    assert resp.status_code == 200
    expected = [jsonable_encoder(o) for o in engine.simulate_batch(example_state, strikes)]
    assert resp.json() == expected


def test_simulate_batch_empty(client):
    payload = {
        "state": {"cue_ball_id": "cue", "balls": {}},
        "strikes": [],
    }
    resp = client.post("/simulate_batch", json=payload)
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.fixture(scope="module")
def authed_client(engine: PyEngine) -> TestClient:
    return TestClient(create_app(engine=engine, api_key="opensesame"))


def test_auth_requires_key(authed_client):
    strike = {"aim": [0, 1], "speed": 1.0}
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    payload = {"state": state, "strike": strike}
    assert authed_client.post("/simulate", json=payload).status_code == 401
    assert authed_client.get("/table_config").status_code == 401
    wrong = authed_client.post("/simulate", json=payload, headers={"X-API-Key": "nope"})
    assert wrong.status_code == 401
    ok = authed_client.post("/simulate", json=payload, headers={"X-API-Key": "opensesame"})
    assert ok.status_code == 200


def test_no_auth_when_key_disabled(client):
    payload = {
        "state": {
            "cue_ball_id": "cue",
            "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
        },
        "strike": {"aim": [0, 1], "speed": 1.0},
    }
    assert client.post("/simulate", json=payload).status_code == 200


def test_requests_are_logged(client, example_state, example_strike, caplog):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = client.post("/simulate", json=payload)
    assert resp.status_code == 200
    assert resp.headers["X-Request-Id"]
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("request ") and "POST /simulate" in m and '"speed":1.5' in m for m in messages
    )
    assert any(m.startswith("response ") and "status=200" in m for m in messages)


def test_invalid_request_is_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = client.post("/simulate", json={"state": {"balls": {}}, "strike": {"aim": [0]}})
    assert resp.status_code == 422
    assert any("status=422" in r.getMessage() for r in caplog.records)


def test_client_supplied_request_id_is_honored(client):
    payload = {
        "state": {
            "cue_ball_id": "cue",
            "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
        },
        "strike": {"aim": [0, 1], "speed": 1.0},
    }
    resp = client.post("/simulate", json=payload, headers={"X-Request-Id": "bug-42"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-Id"] == "bug-42"


def test_logging_can_be_disabled(engine, example_state, example_strike, caplog):
    quiet = TestClient(create_app(engine=engine, log_requests=False))
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = quiet.post("/simulate", json=payload)
    assert resp.status_code == 200
    assert "X-Request-Id" not in resp.headers
    assert not any(r.name == "ptool.server" for r in caplog.records)


def test_simulate_batch_with_custom_cue_ball_id(client):
    """Regression: cue_ball_id must be set before pooltool instantiates the System,
    so non-'cue' cue ball ids work over REST too."""
    payload = {
        "state": {
            "balls": {
                "white": {"id": "white", "pos": [-0.4, 0.2]},
                "red": {"id": "red", "pos": [0.1, 0.1]},
                "yellow": {"id": "yellow", "pos": [0.3, -0.2]},
            },
            "cue_ball_id": "yellow",
        },
        "strikes": [
            {"aim": [1.0, 0.0], "speed": 1.0},
            {"aim": [1.0, 0.0], "speed": 2.0},
            {"aim": [1.0, 0.0], "speed": 3.0},
        ],
    }
    resp = client.post("/simulate_batch", json=payload)
    assert resp.status_code == 200
    assert len(resp.json()) == 3
    assert all("yellow" in o["terminal_state"] for o in resp.json())


def test_off_cloth_balls_return_422(client):
    """Regression: the reported client 500 (pooltool cushion AssertionError) with balls
    off the cloth is now a clean, actionable 422."""
    payload = {
        "state": {
            "balls": {
                "white": {"id": "white", "pos": [1.5, 0.7]},
                "red": {"id": "red", "pos": [0.9, 0.9]},
                "yellow": {"id": "yellow", "pos": [1.8, 0.3]},
            },
            "cue_ball_id": "yellow",
        },
        "strikes": [{"aim": [1.0, 0.0], "speed": 1.0}],
    }
    resp = client.post("/simulate_batch", json=payload)
    assert resp.status_code == 422
    assert "off the cloth" in resp.json()["detail"]
