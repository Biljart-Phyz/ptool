# TODOS

Open work for ptool, prioritized MoSCoW (Must / Should / Could / Would). When an item is
done, move it to **Done**. Tracked from `AGENTS.md` / `README.md` `[TBD]` markers.

All commands run through **uv** (`uv run ...`) — uv is the package/project manager for
this project.

## Must

- [ ] **Watch shots** — user must be able to watch shots. Extend `main()` with CLI args:
  - `--server` — serve the REST/WebSocket surface (see Should: REST API)
  - `--watch` — live-shot viewer
- [ ] **`PyEngine.simulate_batch(state, strikes) -> [Outcome]`** — bulk evaluation so
  solvers amortize overhead over many strikes. May parallelize internally; each strike is
  an independent pooltool run.

## Should

- [ ] **REST API** — FastAPI app in `server.py` (WebSocket-capable) wrapping `PyEngine`:
  - `POST /simulate` — one strike
  - `POST /simulate_batch` — many strikes (depends on `simulate_batch`)
  - `GET /table_config` — geometry + ball params
  - Host/port/auth config
  - HTTP surface must be JSON-serializable and pooltool-free, same as the import API
    ("no pooltool leak" / JSON tests guard both surfaces).

## Could

- [ ] **`WS /events`** — streaming outcome events / solver telemetry over WebSocket.
- [ ] **Golden fixtures** — JSON parity fixtures in `tests/fixtures/` once `rengine`
  needs a comparison target.

## Would

- [ ] (nothing yet — backburner ideas land here)

## Done

- [x] **Linter (ruff)** — added as dev dep (`uv add --dev ruff`), configured in
  `pyproject.toml`; `uv run ruff check` / `uv run ruff format` are CI-quality clean.

