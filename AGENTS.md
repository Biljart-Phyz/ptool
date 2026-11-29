# AGENTS.md — engines/ptool

Python engine: wraps `pooltool-billiards` 0.6.0 (the physics **oracle**) and implements the
engine API contract (see root `AGENTS.md`). Solvers consume nothing but this package's
public surface — no pooltool types cross the boundary.

Status: **API implemented + tested.** `PyEngine.simulate`, `PyEngine.simulate_batch`,
`PyEngine.table_config`, the `server.py` REST surface, and value types in `src/ptool/types.py`.
The WebSocket surface is open work ([TBD], see "Batch & REST"
below).

## Commands

Run from this directory. **uv** is the package/project manager — every command goes
through `uv run`; never bare `python`/`pip` (and `pixi` does not work for this tree).

```sh
uv run ptool          # smoke test: simulates the classic example shot (pots ball "1")
uv run ptool --watch  # open the pooltool viewer on the example shot (esc exits)
uv run ptool --watch shots.json  # replay each shot from a JSON file (esc advances)
uv run pytest         # test_api.py + test_cli.py + test_simulate.py + test_server.py
uv run ruff check .   # lint
uv run ruff format .  # autoformat
uv sync               # install deps from uv.lock
```

- Python pinned to **3.12** in `.python-version` (pooltool requires <3.14).
- pooltool-billiards is added via the panda3d archive index:
  `uv add pooltool-billiards --index https://archive.panda3d.org/`
- Dev deps (managed via `uv add --dev`): pytest, ruff.
- Keep the public API JSON-serializable and pooltool-free — that is the contract.

## Structure

```
src/ptool/
  __init__.py   # public API: PyEngine, simulate, table_config, types, main()
  types.py      # solver-facing value types (frozen dataclasses, plain tuples)
  engine.py     # PyEngine: pooltool mapping in, Outcome/values out
  cli.py        # CLI entry point: smoke test + --watch (argparse)
  watch.py      # --watch: simulate a shot/system, open the pooltool viewer
  server.py     # FastAPI REST surface over PyEngine (optional X-API-Key auth)
  presets.py    # TOML table catalog and Pooltool mappings for REST
config/families/     # family directories with one TOML file per table
tests/
  conftest.py         # engine/cfg/example/straight fixtures
  test_api.py         # surface, types, mapping to pooltool defaults, validation
  test_cli.py         # CLI --watch, JSON shot files, to_plain/from_plain
  test_simulate.py    # invariants over outcomes
  test_server.py      # REST surface: contract, validation, no-pooltool-leak, auth
```

## Strike -> pooltool mapping (src/ptool/engine.py)

| our Strike/type         | pooltool `Cue.set_state` | notes |
|-------------------------|--------------------------|-------|
| `aim` (dx, dy)          | `phi = degrees(atan2(dy, dx))` | phi in degrees; 0=+x, 90=+y (foot rail) |
| `speed`                 | `V0`                     | cue stick impact speed, m/s (not ball speed) |
| `spin.english` (-1..1)  | `a`                      | -1 rightmost side, +1 leftmost |
| `spin.follow` (-1..1)   | `b`                      | +1 follow (top), -1 draw (bottom) |
| `elevation` (rad)       | `theta = degrees(elevation)` | cue inclination above cloth |

- Balls: construct with the table-specific ball preset, then translate our centered
  `State.pos (x, y)` to pooltool's corner-origin frame and set z to R; optional
  `vel` -> `ball.state.rvw[1]`.
- Events: pooltool `EventType.name.lower()` (e.g. `ball_ball`, `ball_pocket`,
  `rolling_stationary`); `EventType.NONE` is filtered; involved ball ids come from agents
  with `AgentType.BALL`.
- Terminal: `ball.state.rvw` (r, v, w), motion state int -> name map
  {0 stationary, 1 spinning, 2 sliding, 3 rolling, 4 pocketed}. Ball `history.states`
  becomes the sampled `path (t, x, y)`.
- Everything is deterministic (pure wrapper, no rand/clock); tests assert determinism.

## Batch & REST

- `PyEngine.simulate_batch(state, strikes) -> [Outcome]` is implemented (serial loop
  over independent pooltool runs; determinism tested). Parallelization remains possible —
  each strike is an independent pooltool run.
- REST API implemented: FastAPI app in `server.py` wrapping `PyEngine` — `POST /simulate`,
  `POST /simulate_batch`, and table discovery and details under `GET /families`,
  plus optional `X-API-Key` auth
  (`create_app(api_key=...)` / `PTOOL_API_KEY` env) and host/port via
  `ptool-server --host/--port` (or `PTOOL_HOST`/`PTOOL_PORT`).
- `GET /families/{family}/tables` lists table IDs and labels. The detail route
  `GET /families/{family}/tables/{table_id}` returns the full table config.
  Simulation requests require `?table_id=...`. Both use presets from `config/families/`.
  Diameter is in meters and the adapter derives the radius for Pooltool.
- Both simulation routes accept the reserved `?table_id=custom` with a request-scoped
  `table` object. See README for the schema, family defaults, and the custom response
  wrappers. Named preset calls keep their existing response shapes.
- Importing `ptool.server` loads `.env` from the current working directory with
  `python-dotenv`, preserving existing process environment values. Explicit CLI
  options override their environment defaults. `.env` is ignored by Git.
- Request logging (on by default): an ASGI middleware logs every HTTP request to the
  `ptool.server` logger — request id (inbound `X-Request-Id` honored and echoed back),
  method, path, client, body (truncated at 32768 chars), then response status + duration
  (500s logged with traceback). Toggle with `create_app(log_requests=...)`,
  `PTOOL_LOG_REQUESTS=false`, or `ptool-server --no-log-requests`. Intended for
  diagnosing client-reported bugs.
- Open work: the WebSocket channel (`WS /events`) for streaming events/solver telemetry.
- The HTTP surface must be JSON-serializable and pooltool-free, same as the import API;
  the "no pooltool leak" and JSON/float tests guard that contract on both surfaces.

## Domain constants

Coordinate system (normalized, engine-independent): origin is the **table center**;
positions are ball-center `(x, y)` in meters with **long axis = y** (the ``length``),
short axis = x (the ``width``). Bounds: `x` in `[-width/2, +width/2]`, `y` in
`[-length/2, +length/2]` — bottom short rail = `y_min`, top short rail = `y_max`,
left long rail = `x_min`, right long rail = `x_max`. Cloth z = 0, ball centers z = R.

Internally the engine translates to pooltool's corner-origin frame (origin at the
foot-rail corner, `x` in `[0, w]`, `y` in `[0, l]`); no pooltool coordinates cross the
API. `TableConfig` exposes `x_min/x_max/y_min/y_max` plus `length`/`width` so clients
can place and validate balls; off-cloth ball positions raise a clear error.

Ball params — `pooltool.objects.BallParams` defaults (SI):

Both simulation and `table_config()` use the table-specific preset: `pocket` ->
`POOL_GENERIC`, `snooker` -> `SNOOKER_GENERIC`, `billiard` -> `BILLIARD_GENERIC`.

| param | POOL_GENERIC | SNOOKER_GENERIC | BILLIARD_GENERIC |
|-------|-------------|-----------------|------------------|
| m     | 0.170097    | 0.140           | 0.210 |
| R     | 0.028575    | 0.02619375      | 0.0615/2 |
| u_s   | 0.2         | 0.5             | 0.2 |
| u_r   | 0.01        | 0.01            | 0.01 |
| e_b   | 0.95        | 0.95            | 0.95 |
| e_c   | 0.85        | 0.85            | 0.85 |
| f_c   | 0.2         | 0.5             | 0.15 |
| u_b   | 0.05        | 0.05            | 0.05 |
| g     | 9.81        | 9.81            | 9.81 |

(`u_sp = u_sp_proportionality * R` with proportionality `10 * 2/5/9`.)

Table specs (`pocket` = 7 ft Showood default): length/width 1.9812 / 0.9906 m, 6 pockets;
`snooker` 3.5445 / 1.7465 m, 6 pockets; `billiard` 2.84 / 1.42 m, 0 pockets. Sources:
billiards.colostate.edu physical-properties FAQ; pooltool `objects/ball/params.py`,
`objects/table/specs.py`.

## Workflow

- Update the ptool version by one patch level in `pyproject.toml` and `uv.lock` before committing.
- After each successful Git change, commit the files involved.
- Scope engine-API changes to this repo; update root AGENTS/README contract wording if the
  public shape changes.
- Run `uv run pytest` after any change; the "no pooltool leak" and JSON/float tests guard
  the solver contract.
- Golden fixtures (JSON) for parity land here once `rengine` needs a comparison target.
