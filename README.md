# ptool

ptool wraps Pooltool's billiards simulator in an HTTP JSON API. Send the starting ball
positions and a cue strike to get the shot's events, final ball states, and trajectories.

## Install

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then clone ptool
and install its dependencies.

```sh
git clone git@github.com:Biljart-Phyz/ptool.git
cd ptool
uv sync
```

`uv sync` creates the project's virtual environment and installs Pooltool and its
dependencies, including Panda3D. Run the remaining commands from the ptool directory.

## Check that Pooltool runs

```sh
uv run ptool
```

The command prints the example shot's outcome and lists ball `1` under `potted`.
To see the same shot in the Pooltool viewer, run `uv run ptool --watch`. Press Esc
to close the viewer.

## Start the server

```sh
uv run ptool-server
```

- Open [the API root](http://127.0.0.1:8000/) for the list of available API routes.
- Open [Swagger UI](http://127.0.0.1:8000/docs) to inspect schemas and try requests.
  The [OpenAPI document](http://127.0.0.1:8000/openapi.json) is also available as JSON.
- Use [`GET /status`](http://127.0.0.1:8000/status) to check the running `version` and
  `pooltool_version`.

## Pick a table

ptool ships with predefined carom, pool, and snooker tables. List the families, list the
tables in a family, then fetch the selected table's geometry, bounds, ball diameter,
and physics parameters.

```sh
curl -fsS http://127.0.0.1:8000/families
curl -fsS http://127.0.0.1:8000/families/carom/tables
curl -fsS http://127.0.0.1:8000/families/carom/tables/table-top-carom
```

Pass the selected `table_id` as a query parameter on both simulation routes. Ball
positions are center coordinates `[x, y]` in meters, with the origin at the table center.
Viewed from the starting end, `+x` points right across the width and `+y` points away
along the length. Use the table's `x_min`, `x_max`, `y_min`, and `y_max` to place the balls.

## Simulate a shot

This sends the cue ball from the center of the built-in table-top carom table toward
the far cushion.

```sh
curl -fsS 'http://127.0.0.1:8000/simulate?table_id=table-top-carom' \
  -H 'Content-Type: application/json' \
  --data '{
    "state": {
      "balls": {"cue": {"id": "cue", "pos": [0.0, 0.0]}}
    },
    "strike": {"aim": [0.0, 1.0], "speed": 0.5}
  }'
```

`state.balls` is keyed by ball ID. Set `state.cue_ball_id` if the cue ball ID differs
from the default `"cue"`. Each ball can optionally supply `vel` as `[vx, vy, vz]` in m/s.
`aim` is a unit direction on the cloth and `speed` is the cue stick's impact speed in
m/s. Optional `spin.english` and `spin.follow` each range from −1 to +1. Positive
English strikes left of center, and positive follow strikes above center. Cue
`elevation` is in radians. Spin and elevation default to zero.

### Read the response

Here is the response for that shot, with numbers rounded for readability.

```json
{
  "events": [
    {"type": "stick_ball", "time": 0.0, "ids": ["cue_stick", "cue"], "balls": ["cue"]},
    {"type": "sliding_rolling", "time": 0.106266, "ids": ["cue"], "balls": ["cue"]},
    {"type": "ball_linear_cushion", "time": 0.955643, "ids": ["cue", "9"], "balls": ["cue"]},
    {"type": "sliding_rolling", "time": 1.021802, "ids": ["cue"], "balls": ["cue"]},
    {"type": "rolling_stationary", "time": 2.728632, "ids": ["cue"], "balls": ["cue"]}
  ],
  "terminal_state": {
    "cue": {
      "pos": [0.0, 0.315538],
      "vel": [0.0, 0.0, 0.0],
      "pocketed": false,
      "motion": "stationary",
      "path": [
        [0.0, [0.0, 0.0]],
        [0.0, [0.0, 0.0]],
        [0.106266, [0.0, 0.066468]],
        [0.955643, [0.0, 0.473805]],
        [1.021802, [0.0, 0.458434]],
        [2.728632, [0.0, 0.315538]],
        [2.728632, [0.0, 0.315538]]
      ]
    }
  }
}
```

- `events` are ordered by time in seconds. `ids` contains all participants, such as a
  ball and a cushion. `balls` contains the participating ball IDs.
- `terminal_state` is keyed by ball ID. Each `path` sample has the form
  `[time, [x, y]]`, in seconds and meters. Timestamps can repeat. Use `pocketed` to
  identify balls that ended in a pocket.

### Send a batch

Post to `/simulate_batch?table_id=table-top-carom` with the same `state` and a
`strikes` array in place of `strike`. Each strike starts from the supplied state.
The response is a JSON array with one outcome per strike, in input order.

## Use a custom table

Set `table_id=custom` and add a `table` object alongside `state` and `strike` or
`strikes`. For example, this uses Tailuge's carom dimensions.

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

Choose `carom`, `pool`, or `snooker` and supply the playing width, length, and ball
diameter in meters. Carom also supports square dimensions. Pooltool supplies
family defaults for omitted geometry, mass, and physics values.
Geometry uses meters and pocket angles use degrees. Ball mass is in kilograms.
See Swagger UI for the accepted fields. The selected Pooltool collision model
determines which physics overrides it uses.

A custom table applies to one request. Single-shot responses wrap the result as
`{"table": {...}, "outcome": {...}}`. Batch responses use
`{"table": {...}, "outcomes": [...]}`. The returned `table` includes the resolved
geometry, mass, and physics parameters.

## Errors and authentication

- Simulation requests with a missing or unknown `table_id`, or invalid inputs,
  return HTTP 422. Omitting `table_id` produces this response.

  ```json
  {
    "detail": [
      {"type": "missing", "loc": ["query", "table_id"], "msg": "Field required", "input": null}
    ]
  }
  ```

  An unknown ID returns a string in `detail`, such as
  `{"detail": "Unknown table_id 'unknown'"}`.
- Fetching an unknown table or using the wrong family for a table returns HTTP 404.
- When the server is configured with `PTOOL_API_KEY` or `--api-key`, include
  `X-API-Key` on API requests. A missing or invalid key returns HTTP 401.

See [CONTRIBUTE.md](CONTRIBUTE.md) for replaying shots from a file, server configuration,
Python usage, and development commands.
