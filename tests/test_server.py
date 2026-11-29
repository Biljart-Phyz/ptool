"""REST surface: contract, validation, and the no-pooltool-leak guard over HTTP."""

from __future__ import annotations

import json
import logging
import os
from importlib.metadata import version
from math import dist

import pytest
from fastapi.encoders import jsonable_encoder
from fastapi.testclient import TestClient

from ptool.engine import PyEngine
from ptool.server import _load_environment, create_app
from ptool.types import Strike, TableState

SIMULATE = "/simulate?table_id=seven-foot-showood"
SIMULATE_BATCH = "/simulate_batch?table_id=seven-foot-showood"
CUSTOM = "/simulate?table_id=custom"
CUSTOM_BATCH = "/simulate_batch?table_id=custom"


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(create_app())


def test_service_root(client):
    resp = client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["service"] == "ptool"
    assert "/simulate" in "/".join(body["endpoints"])
    assert "GET /status" in body["endpoints"]


def test_status_reports_package_versions(client):
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json() == {
        "version": version("ptool"),
        "pooltool_version": version("pooltool-billiards"),
    }
    assert client.get("/openapi.json").json()["info"]["version"] == response.json()["version"]


def test_load_environment_uses_file_without_overriding_process_environment(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("PTOOL_PORT=9000\nPTOOL_API_KEY=from-file\n")

    original = {name: os.environ.get(name) for name in ("PTOOL_PORT", "PTOOL_API_KEY")}
    try:
        os.environ.pop("PTOOL_PORT", None)
        os.environ.pop("PTOOL_API_KEY", None)
        assert _load_environment(env_file)
        assert os.environ["PTOOL_PORT"] == "9000"
        assert os.environ["PTOOL_API_KEY"] == "from-file"

        os.environ["PTOOL_PORT"] = "8001"
        assert _load_environment(env_file)
        assert os.environ["PTOOL_PORT"] == "8001"
    finally:
        for name, value in original.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_family_discovery(client):
    resp = client.get("/families")
    assert resp.status_code == 200
    assert [entry["family"] for entry in resp.json()] == ["carom", "pool", "snooker"]
    resp = client.get("/families/carom/tables")
    assert resp.status_code == 200
    assert {"table_id": "table-top-carom", "label": "Table-top Carom"} in resp.json()
    assert all(set(entry) == {"table_id", "label"} for entry in resp.json())


@pytest.mark.parametrize(
    ("family", "table_id", "table_type"),
    [
        ("pool", "seven-foot-showood", "pocket"),
        ("carom", "standard-carom", "billiard"),
        ("snooker", "generic-snooker", "snooker"),
    ],
)
def test_table_config(client, family, table_id, table_type):
    resp = client.get(f"/families/{family}/tables/{table_id}")
    assert resp.status_code == 200
    config = resp.json()
    assert config["table_id"] == table_id
    assert config["family"] == family
    assert "table_type" not in config and "ball_radius" not in config
    expected = PyEngine(table_type=table_type).table_config().to_plain()
    default_diameter = 2 * expected.pop("ball_radius")
    expected["ball_diameter"] = 0.0525 if family == "snooker" else default_diameter
    del expected["table_type"]
    for field, value in expected.items():
        assert config[field] == value
    assert config["cushion_height"] > 0


def test_table_config_rejects_wrong_family(client):
    assert client.get("/families/pool/tables/table-top-carom").status_code == 404


def test_simulate_matches_engine(client, engine, example_state, example_strike):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    resp = client.post(SIMULATE, json=payload)
    assert resp.status_code == 200
    assert resp.json() == jsonable_encoder(engine.simulate(example_state, example_strike))


def test_simulate_uses_tabletop_geometry_and_ball_diameter(client):
    state = {
        "balls": {
            "cue": {"id": "cue", "pos": [0.0, -0.3]},
            "red": {"id": "red", "pos": [0.0, 0.12]},
        },
    }
    payload = {"state": state, "strike": {"aim": [0, 1], "speed": 1.2}}
    config = client.get("/families/carom/tables/table-top-carom").json()
    assert (config["length"], config["width"], config["pockets"]) == (1.0, 0.5, 0)
    assert config["ball_diameter"] == 0.0523875
    resp = client.post("/simulate?table_id=table-top-carom", json=payload)
    assert resp.status_code == 200
    outcome = resp.json()
    contact = next(event for event in outcome["events"] if event["type"] == "ball_ball")
    positions = [
        next(pos for t, pos in outcome["terminal_state"][ball]["path"] if t == contact["time"])
        for ball in ("cue", "red")
    ]
    # Pooltool separates the balls slightly when resolving contact.
    assert dist(*positions) == pytest.approx(config["ball_diameter"], abs=2e-6)

    state["balls"]["cue"]["pos"] = [0.3, -0.3]
    resp = client.post("/simulate?table_id=table-top-carom", json=payload)
    assert resp.status_code == 422
    assert "off the cloth" in resp.json()["detail"]


def test_simulate_requires_known_table_id(example_state, example_strike):
    client = TestClient(create_app())
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    assert client.post("/simulate", json=payload).status_code == 422
    assert client.post("/simulate?table_id=unknown", json=payload).status_code == 422


@pytest.fixture
def custom_shot():
    return {
        "table": {
            "family": "carom",
            "geometry": {"width": 1.0, "length": 1.0},
            "ball": {"diameter": 0.0655},
        },
        "state": {
            "balls": {
                "cue": {"id": "cue", "pos": [0.0, -0.3]},
                "red": {"id": "red", "pos": [0.0, 0.12]},
            },
        },
        "strike": {"aim": [0, 1], "speed": 1.2},
    }


def test_custom_carom_square_uses_requested_diameter(client, custom_shot):
    response = client.post(CUSTOM, json=custom_shot)
    assert response.status_code == 200, response.text
    table, outcome = (response.json()[field] for field in ("table", "outcome"))
    assert table["family"] == "carom"
    assert table["geometry"] == {
        "width": 1.0,
        "length": 1.0,
        "cushion_width": 0.0508,
        "cushion_height": 0.037,
    }
    assert table["ball"] == {"diameter": 0.0655, "mass": 0.210}
    assert table["physics"] == {
        "u_s": 0.2,
        "u_r": 0.01,
        "u_sp_proportionality": 4 / 9,
        "u_b": 0.05,
        "e_b": 0.95,
        "e_c": 0.85,
        "f_c": 0.15,
        "g": 9.81,
    }
    contact = next(event for event in outcome["events"] if event["type"] == "ball_ball")
    positions = [
        next(pos for t, pos in outcome["terminal_state"][ball]["path"] if t == contact["time"])
        for ball in ("cue", "red")
    ]
    assert dist(*positions) == pytest.approx(0.0655, abs=2e-6)


def test_custom_tailuge_batch_resolves_overrides_and_matches_single(client, custom_shot):
    table = custom_shot["table"]
    table["geometry"].update(width=1.512395, length=3.024790, cushion_height=0.04)
    baseline = client.post(CUSTOM, json=custom_shot)
    assert baseline.status_code == 200, baseline.text
    table["ball"]["mass"] = 0.22
    table["physics"] = {"u_s": 0.3, "u_r": 0.02}
    single = client.post(CUSTOM, json=custom_shot)
    assert single.status_code == 200, single.text
    batch = client.post(
        CUSTOM_BATCH,
        json={"table": table, "state": custom_shot["state"], "strikes": [custom_shot["strike"]]},
    )
    assert batch.status_code == 200, batch.text
    resolved = single.json()["table"]
    assert resolved["geometry"] == {**table["geometry"], "cushion_width": 0.0508}
    assert resolved["ball"] == table["ball"]
    assert resolved["physics"] == {**baseline.json()["table"]["physics"], **table["physics"]}
    assert single.json()["outcome"] != baseline.json()["outcome"]
    assert batch.json() == {"table": resolved, "outcomes": [single.json()["outcome"]]}
    assert client.get("/families/carom/tables/custom").status_code == 404


@pytest.mark.parametrize(
    ("family", "u_s", "mass"), [("pool", 0.2, 0.170097), ("snooker", 0.5, 0.14)]
)
def test_custom_pocket_tables_resolve_family_defaults(client, custom_shot, family, u_s, mass):
    table = custom_shot["table"]
    table["family"] = family
    table["geometry"]["corner_pocket_width"] = 0.10
    response = client.post(CUSTOM, json=custom_shot)
    assert response.status_code == 200, response.text
    resolved = response.json()["table"]
    assert resolved["ball"]["mass"] == mass
    assert resolved["physics"]["u_s"] == u_s
    assert resolved["geometry"]["corner_pocket_width"] == 0.10
    assert resolved["geometry"]["side_pocket_width"] > 0


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("geometry", "width", -1),
        ("geometry", "corner_pocket_width", 0.10),
        ("ball", "diameter", 1.0),
        ("ball", "mass", "inf"),
        ("physics", "u_r", 0),
        ("physics", "e_c", 1.1),
        ("physics", "rolling_resistance", 0.01),
    ],
)
def test_invalid_custom_table_settings_return_422(client, custom_shot, section, field, value):
    custom_shot["table"].setdefault(section, {})[field] = value
    response = client.post(CUSTOM, json=custom_shot)
    assert response.status_code == 422
    assert field in response.text


def test_custom_table_requires_query_and_body_to_agree(client, custom_shot):
    assert client.post(SIMULATE, json=custom_shot).status_code == 422
    del custom_shot["table"]
    assert client.post(CUSTOM, json=custom_shot).status_code == 422


def test_simulate_response_is_pure_json(client, example_state, example_strike):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    resp = client.post(SIMULATE, json=payload)
    raw = json.dumps(resp.json())  # round-trips through stdlib json
    assert isinstance(raw, str)
    assert json.loads(raw) == resp.json()


def test_simulate_defaults_applied(client, engine):
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    strike = {"aim": [0.0, 1.0], "speed": 2.0}  # spin/elevation default
    resp = client.post(SIMULATE, json={"state": state, "strike": strike})
    assert resp.status_code == 200
    expected = engine.simulate(TableState.from_plain(state), Strike.from_plain(strike))
    assert resp.json() == jsonable_encoder(expected)


def test_simulate_invalid_body_returns_422(client):
    resp = client.post(SIMULATE, json={"state": {"balls": {}}, "strike": {"aim": [0]}})
    assert resp.status_code == 422


def test_simulate_zero_aim_returns_422(client):
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    resp = client.post(SIMULATE, json={"state": state, "strike": {"aim": [0.0, 0.0], "speed": 1.0}})
    assert resp.status_code == 422


def test_simulate_missing_cue_ball_returns_422(client):
    state = {
        "cue_ball_id": "cue",
        "balls": {"1": {"id": "1", "pos": [0.0, 0.0]}},
    }
    resp = client.post(SIMULATE, json={"state": state, "strike": {"aim": [0, 1], "speed": 1.0}})
    assert resp.status_code == 422


def test_simulate_batch_matches_sequential(client, engine, example_state, example_strike):
    strikes = [
        example_strike,
        Strike(aim=(0, 1), speed=2.0),
        Strike(aim=(1, 0), speed=3.0),
    ]
    payload = {"state": example_state.to_plain(), "strikes": [s.to_plain() for s in strikes]}
    resp = client.post(SIMULATE_BATCH, json=payload)
    assert resp.status_code == 200
    expected = [jsonable_encoder(o) for o in engine.simulate_batch(example_state, strikes)]
    assert resp.json() == expected


def test_simulate_batch_accepts_table_id(client, example_state, example_strike):
    payload = {
        "state": example_state.to_plain(),
        "strikes": [example_strike.to_plain(), {"aim": [0.0, 1.0], "speed": 2.0}],
    }
    resp = client.post("/simulate_batch?table_id=standard-carom", json=payload)
    assert resp.status_code == 200
    expected = PyEngine(table_type="billiard").simulate_batch(
        example_state,
        [example_strike, Strike(aim=(0.0, 1.0), speed=2.0)],
    )
    assert resp.json() == jsonable_encoder(expected)


def test_simulate_batch_empty(client):
    payload = {
        "state": {"cue_ball_id": "cue", "balls": {}},
        "strikes": [],
    }
    resp = client.post(SIMULATE_BATCH, json=payload)
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.fixture(scope="module")
def authed_client() -> TestClient:
    return TestClient(create_app(api_key="opensesame"))


def test_auth_requires_key(authed_client):
    strike = {"aim": [0, 1], "speed": 1.0}
    state = {
        "cue_ball_id": "cue",
        "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
    }
    payload = {"state": state, "strike": strike}
    assert authed_client.post(SIMULATE, json=payload).status_code == 401
    assert authed_client.get("/families").status_code == 401
    wrong = authed_client.post(SIMULATE, json=payload, headers={"X-API-Key": "nope"})
    assert wrong.status_code == 401
    ok = authed_client.post(SIMULATE, json=payload, headers={"X-API-Key": "opensesame"})
    assert ok.status_code == 200


def test_no_auth_when_key_disabled(client):
    payload = {
        "state": {
            "cue_ball_id": "cue",
            "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}},
        },
        "strike": {"aim": [0, 1], "speed": 1.0},
    }
    assert client.post(SIMULATE, json=payload).status_code == 200


def test_requests_are_logged(client, example_state, example_strike, caplog):
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = client.post(SIMULATE, json=payload)
    assert resp.status_code == 200
    assert resp.headers["X-Request-Id"]
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("request ") and "POST /simulate" in m and '"speed":1.5' in m for m in messages
    )
    assert any(m.startswith("response ") and "status=200" in m for m in messages)


def test_invalid_request_is_logged(client, caplog):
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = client.post(SIMULATE, json={"state": {"balls": {}}, "strike": {"aim": [0]}})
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
    resp = client.post(SIMULATE, json=payload, headers={"X-Request-Id": "bug-42"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-Id"] == "bug-42"


def test_logging_can_be_disabled(example_state, example_strike, caplog):
    quiet = TestClient(create_app(log_requests=False))
    payload = {"state": example_state.to_plain(), "strike": example_strike.to_plain()}
    with caplog.at_level(logging.INFO, logger="ptool.server"):
        resp = quiet.post(SIMULATE, json=payload)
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
    resp = client.post(SIMULATE_BATCH, json=payload)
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
    resp = client.post(SIMULATE_BATCH, json=payload)
    assert resp.status_code == 422
    assert "off the cloth" in resp.json()["detail"]
