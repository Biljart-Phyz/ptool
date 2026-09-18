# TODOS

Open work for ptool, prioritized MoSCoW (Must / Should / Could / Would). When an item is
done, move it to **Done**. Tracked from `AGENTS.md` / `README.md` `[TBD]` markers.

All commands run through **uv** (`uv run ...`) — uv is the package/project manager for
this project.

## How to work a todo

1. Pick one item; keep its checkbox `[ ]` until the work is done **and** verified.
2. Follow the conventions in `AGENTS.md`:
   - Use `uv run` for every command (never bare `python`/`pip`/`pixi`).
   - Keep the public API (import + HTTP) JSON-serializable and pooltool-free — the
     "no pooltool leak" / JSON/float tests guard that contract.
   - Always verify after a change: `uv run pytest` and `uv run ruff check .` (plus
     `uv run ruff format .` if touched).
3. When done, move the item to the **Done** section at the bottom of this file, keep a
   one-line summary of what shipped, and un-tick (or tick) boxes as appropriate.
4. If the public shape changed, update the root `AGENTS.md` / `README.md` contract
   wording and refresh any stale `[TBD]` markers here.

## Must

(empty)

## Should

- [ ] API must rename pooltool.pocket into pool and vice versa (people know pool better then pocket)
- [ ] REST API should expose table types: pool, snooker, billiard
- [ ] REST API should expose game types: 8-ball, 9-ball, english, carom, 3 cushion, etc
- [ ] REST API should list arguments
- [ ] REST API should list response types ... no need to cast

## Could

- [ ] **`WS /events`** — streaming outcome events / solver telemetry over WebSocket.
- [ ] **Playbook logging** — log solver shots (state + strike) to a JSON "playbook"
  file so they can be replayed with `ptool --watch playbook.json`.
- [ ] **Golden fixtures** — JSON parity fixtures in `tests/fixtures/` once `rengine`
  needs a comparison target.

## Would

- [ ] **Per-request table type** — REST API accepts `table_type` (pocket/snooker/billiard)
  per `POST /simulate` / `POST /simulate_batch` request instead of locking the server to
  one engine at startup. Server lazily caches one `PyEngine` per type; pooltool's
  `default_specs_from_table_type` is called on demand.
- [ ] **Custom table dimensions** — expose pooltool's `Table.from_table_specs(...)` so
  solvers can simulate on non-default table sizes (e.g. a club's match 3-cushion or
  carom table) via `POST /table_config` with explicit `length`, `width`, pocket/cushion
  params, or a `POST /simulate` with a full `TableConfig` override. Requires extending
  the pydantic models and the public API surface.

## Done

- [x] **REST API** — FastAPI app in `server.py` wrapping `PyEngine`: `GET /table_config`,
  `POST /simulate`, `POST /simulate_batch` (all plain-dict, JSON-serializable,
  pooltool-free); optional `X-API-Key` auth and host/port config
  (`ptool-server --host/--port` or `PTOOL_HOST`/`PTOOL_PORT`); 12 tests (contract,
  validation, auth, no-pooltool-leak).
- [x] **`simulate_batch`** — `PyEngine.simulate_batch(state, strikes) -> [Outcome]` (and
  module-level `ptool.simulate_batch`) bulk-evaluates strikes against one state via a
  serial loop over independent pooltool runs; deterministic, 7 tests added (empty,
  matches sequential `simulate`, order, determinism, state not mutated).
- [x] **Watch shots** — `ptool --watch` (example) and `ptool --watch shots.json`
  (replay from JSON) now open pooltool's viewer via `pt.show()`. `from_plain()`
  added to `Spin`, `Strike`, `BallState`, `TableState` for JSON round-trips.
- [x] **Linter (ruff)** — added as dev dep (`uv add --dev ruff`), configured in
  `pyproject.toml`; `uv run ruff check` / `uv run ruff format` are CI-quality clean.

