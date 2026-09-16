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

- [ ] (empty — next up: WebSocket channel, playbook logging, golden fixtures)

## Could

- [ ] **`WS /events`** — streaming outcome events / solver telemetry over WebSocket.
- [ ] **Playbook logging** — log solver shots (state + strike) to a JSON "playbook"
  file so they can be replayed with `ptool --watch playbook.json`.
- [ ] **Golden fixtures** — JSON parity fixtures in `tests/fixtures/` once `rengine`
  needs a comparison target.

## Would

- [ ] (nothing yet — backburner ideas land here)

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

