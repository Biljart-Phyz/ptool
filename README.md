# ptool

The Python billiards engine — an API wrapper around `pooltool-billiards`.

ptool implements the **engine API** (see the root `README.md` / `AGENTS.md` contract):
solvers (`genetic`, `search`) call `ptool.simulate(state, strike)` and
`ptool.table_config()`; nothing of pooltool leaks past this package's public surface.

## Engine API

```python
from ptool import PyEngine
from ptool.types import BallState, TableState, Strike, Spin

engine = PyEngine()  # "pocket" | "billiard" | "snooker"
cfg = engine.table_config()  # geometry + ball params, SI units

state = TableState(
    cue_ball_id="cue",
    balls={"cue": BallState("cue", (-0.2, -0.3)), "1": BallState("1", (0.1, 0.2))},
)
outcome = engine.simulate(
    state, Strike(aim=(0.3, 0.9), speed=3.0, spin=Spin(english=0.0, follow=0.0))
)
```

The table type selects pooltool's matching ball preset for both simulation and
`table_config()`: `pocket` uses `POOL_GENERIC`, `billiard` uses `BILLIARD_GENERIC`,
and `snooker` uses `SNOOKER_GENERIC`. Mass, radius, friction, and restitution follow
that preset. Positions are in meters relative to the table center; use the bounds
in `cfg` to place balls on the cloth.

- `Strike`: `aim` (unit direction on cloth), `speed` (m/s, cue impact), `spin`
  (`english` -1..1, `follow` -1..1), `elevation` (radians).
- `Outcome`: ordered `events` (type, time, ids, balls) + `terminal_state` per ball
  (position, velocity, motion, pocketed, sampled path); shortcut `outcome.potted`.
- All types are frozen dataclasses with plain tuples — solver-friendly, JSON-serializable.
  Each input type round-trips through `to_plain()` / `from_plain()` (e.g. `Strike`,
  `TableState`) for files and the REST surface.
- `simulate_batch(state, strikes) -> [Outcome]`: bulk evaluation for solver workloads —
  runs `simulate` for each strike against the same state, one outcome per strike in order.

## REST API

FastAPI surface over `PyEngine` (WebSocket-capable) so solvers can run in separate
processes/languages:

```bash
uv run ptool-server                       # default: http://127.0.0.1:8000
uv run ptool-server --host 0.0.0.0 --port 9000 --api-key secret
```

- `GET /status` — report the installed ptool version as `version` and the installed
  Pooltool version as `pooltool_version`
- `GET /families` — list table families with labels
- `GET /families/{family}/tables` — list table IDs and labels in a family
- `GET /families/{family}/tables/{table_id}` — full table geometry, ball diameter,
  bounds, and physics parameters
- `POST /simulate` — `{"state": {...}, "strike": {...}}` in `from_plain` format → one
  `Outcome` as plain dict
- `POST /simulate_batch` — `{"state": {...}, "strikes": [...]}` → list of `Outcome` dicts
- `WS /events` — streaming outcome events / solver telemetry [TBD]

Presets live in `config/families/{family}/{table_id}.toml`. Fetch the full detail
for the selected table, for example `GET /families/carom/tables/table-top-carom`.
Use its `table_id` on both simulation routes, for example
`POST /simulate?table_id=table-top-carom`. A missing or unknown simulation
`table_id` returns HTTP 422. A table detail request with an unknown ID or a
mismatched family returns HTTP 404.

Dimensions and ball diameter are in meters. Use the selected table's bounds to
place ball centers. The origin is the table center. Viewed from the starting end,
`+x` points right across the width and `+y` points away along the length. The
adapter uses the same preset for the response and simulation. It passes half the
configured diameter as Pooltool's ball radius and takes the other ball parameters
from the family defaults.

### Custom tables

Use `POST /simulate?table_id=custom` with a `table` object in the request body.
For example, this shot uses Tailuge's carom playing area and ball diameter:

```json
{
  "table": {
    "family": "carom",
    "geometry": {"width": 1.512395, "length": 3.024790},
    "ball": {"diameter": 0.0655}
  },
  "state": {"balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}}},
  "strike": {"aim": [0.0, 1.0], "speed": 2.0}
}
```

Both simulation routes accept `carom`, `pool`, or `snooker`. Supply the width,
length, and ball diameter in meters. Carom also supports square dimensions.
Optional geometry fields use the preset field names, including `cushion_width`
and `cushion_height`. Pool and snooker also accept the `corner_pocket_*`,
`side_pocket_*`, `corner_jaw_radius`, and `side_jaw_radius` fields. Pocket angles
are in degrees. Other geometry values are in meters.

Set `ball.mass` in kilograms and optionally supply `physics` fields `u_s`,
`u_r`, `u_sp_proportionality`, `u_b`, `e_b`, `e_c`, `f_c`, and `g`. Omitted
geometry, mass, and physics values inherit Pooltool's defaults for the family.
The server's Pooltool resolver selects the collision models. Some models
calculate their own coefficients, so a field such as `u_b` may affect only
specific models. Invalid or unsupported fields return HTTP 422.

The single-shot response is `{"table": {...}, "outcome": {...}}`. For
`POST /simulate_batch?table_id=custom`, send one `table` alongside `state` and
`strikes` and receive `{"table": {...}, "outcomes": [...]}`. The returned
`table` includes the resolved geometry, mass, and physics parameters. Custom
tables apply to one request. Named presets keep their existing response shapes.

Auth is optional: set `--api-key` (or the `PTOOL_API_KEY` env var) and every endpoint
requires it in the `X-API-Key` header. Host/port default to `PTOOL_HOST`/`PTOOL_PORT`
(env) falling back to `127.0.0.1:8000`. The HTTP surface is JSON-serializable and
pooltool-free, same as the import API.

The server loads `.env` from the current working directory when its module is
imported. Existing process environment variables take precedence, and explicit CLI
options override their environment defaults. For example:

```dotenv
PTOOL_HOST=127.0.0.1
PTOOL_PORT=9000
PTOOL_API_KEY=replace-me
PTOOL_LOG_REQUESTS=false
```

`.env` is ignored by Git. Keep actual API keys out of committed files.

## Batch evaluation

Solvers sweep a large strike space; `PyEngine.simulate_batch(state, strikes)` amortizes
overhead. Engine-side batching + solver-side concurrency compose (see root
`AGENTS.md` performance contract).

## Smoke test and watch

```bash
uv run ptool          # simulates the classic pooltool example shot (pots ball "1")
uv run ptool --watch  # opens the pooltool viewer on the example shot (esc exits)
```

`--watch` also takes a JSON file of shots (a list of `{"state": ..., "strike": ...}`
dicts in `from_plain` format) and plays each sequentially:

```bash
uv run ptool --watch shots.json   # replay every shot; esc advances to the next
```

## Tests

```bash
uv run pytest         # API surface, CLI/watch, types, mapping, invariants, REST
uv run ruff check .   # lint
```

Tests assert only that **ptool's API runs against pooltool** — public surface, value
types (frozen, JSON-serializable, no pooltool leaks), correct strike->pooltool mapping
(aim/speed/spin/elevation all wired), determinism, and gross sanity (example shot pots
ball "1", untouched balls stay put). Pooltool's own physics fidelity is not re-tested.

## Setup notes

Seems not to work with `pixi`.

```bash
uv init
uv add pooltool-billiards --index https://archive.panda3d.org/
```

But we had to edit `.python-version` lowering to `3.12`.

Guess `uv init` has option to init with lower python version.
