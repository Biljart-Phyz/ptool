# Contributing to ptool

See [README.md](README.md) for the HTTP JSON API quickstart.

## Development setup

Run commands from this directory. The project pins Python 3.12 and uses uv to manage
the environment. The Panda3D archive index is configured in `pyproject.toml`.

```sh
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The tests cover the Python and HTTP APIs, value serialization, the CLI and viewer
entry points, strike mapping, determinism, and basic simulation outcomes.

## Python engine API

Solvers import ptool's public types and methods. See the [engine notes](AGENTS.md)
for the shared solver contract and how ptool maps it to Pooltool.

```python
from ptool import PyEngine
from ptool.types import BallState, Spin, Strike, TableState

engine = PyEngine()  # "pocket" | "billiard" | "snooker"
cfg = engine.table_config()

state = TableState(
    cue_ball_id="cue",
    balls={
        "cue": BallState("cue", (-0.2, -0.3)),
        "1": BallState("1", (0.1, 0.2)),
    },
)
strike = Strike(aim=(0.3, 0.9), speed=3.0, spin=Spin(english=0.0, follow=0.0))
outcome = engine.simulate(state, strike)
```

The engine uses the matching Pooltool ball preset for simulation and table config.
`pocket` uses `POOL_GENERIC`, `billiard` uses `BILLIARD_GENERIC`, and `snooker`
uses `SNOOKER_GENERIC`. The public value types are frozen dataclasses with plain
tuples. Inputs round-trip through `to_plain()` and `from_plain()`. `Outcome.potted`
gives the IDs of balls captured in pockets.

`engine.simulate_batch(state, strikes)` evaluates each strike against the same
state and returns one outcome per strike in order. Solvers can combine engine
batches with solver-side concurrency.

## Server configuration

The FastAPI server uses table presets from `config/families/{family}/{table_id}.toml`.
The preset's diameter is halved for the Pooltool radius, and other ball parameters
come from the family defaults. The WebSocket endpoint for streaming events and solver
telemetry is open work.

```sh
uv run ptool-server --host 0.0.0.0 --port 9000
```

The server loads `.env` from the current working directory. Existing environment
variables take precedence over `.env`, and explicit CLI options override the defaults.

```dotenv
PTOOL_HOST=127.0.0.1
PTOOL_PORT=9000
PTOOL_API_KEY=replace-me
PTOOL_LOG_REQUESTS=false
```

`.env` is ignored by Git. Keep actual API keys out of committed files. Request logging
is on by default and can also be disabled with `--no-log-requests`.

## Smoke test and viewer

```sh
uv run ptool                     # Simulate the example shot, which pots ball "1"
uv run ptool --watch             # Open the viewer for the example shot
uv run ptool --watch shots.json  # Replay shots from a file
```

The shot file is a JSON array of `{"state": {...}, "strike": {...}}` objects. Press Esc
to advance to the next shot or close the viewer after the last shot.
