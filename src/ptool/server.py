"""FastAPI REST surface over PyEngine.

The HTTP surface mirrors the import API: JSON-serializable, pooltool-free, and built
on the ``to_plain()`` / ``from_plain()`` wire formats from ``ptool.types``. The only
crossings are plain dicts — no pooltool objects leave this module.

Families and their tables are browsable under ``GET /families``. The table detail
route returns the geometry and ball parameters. Both simulation routes require
a ``table_id`` query parameter.

Optional auth: when created with an ``api_key`` (or ``PTOOL_API_KEY`` env is set),
requests must send it in the ``X-API-Key`` header.

Request logging (on by default): every HTTP request is logged to the ``ptool.server``
logger with method, path, client, a request id, and the raw request body; the response
status + duration are logged as well. Inbound ``X-Request-Id`` headers are honored and
the id is echoed back on the response. Disable via ``create_app(log_requests=False)``,
``PTOOL_LOG_REQUESTS=false``, or the ``--no-log-requests`` CLI flag.
"""

from __future__ import annotations

import argparse
import logging
import os
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Annotated
from uuid import uuid4

import uvicorn
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from ptool.engine import PyEngine
from ptool.presets import (
    CUSTOM_TABLE_ID,
    FAMILY_LABELS,
    CustomTable,
    Family,
    PresetConfig,
    TableSummary,
    load_presets,
)
from ptool.types import BallState, Outcome, Spin, Strike, TableState


def _load_environment(path: Path | None = None) -> bool:
    """Load local settings without replacing environment provided by the process."""
    return load_dotenv(dotenv_path=path or Path.cwd() / ".env", override=False)


_load_environment()


class SpinModel(BaseModel):
    english: float = 0.0
    follow: float = 0.0


class StrikeModel(BaseModel):
    aim: tuple[float, float]
    speed: float
    spin: SpinModel = Field(default_factory=SpinModel)
    elevation: float = 0.0


class BallStateModel(BaseModel):
    id: str
    pos: tuple[float, float]
    vel: tuple[float, float, float] | None = None


class TableStateModel(BaseModel):
    cue_ball_id: str = "cue"
    balls: dict[str, BallStateModel]


class SimulateRequest(BaseModel):
    state: TableStateModel
    strike: StrikeModel
    table: CustomTable | None = None


class SimulateBatchRequest(BaseModel):
    state: TableStateModel
    strikes: list[StrikeModel]
    table: CustomTable | None = None


class CustomSimulateResponse(BaseModel):
    table: CustomTable
    outcome: Outcome


class CustomSimulateBatchResponse(BaseModel):
    table: CustomTable
    outcomes: list[Outcome]


class FamilySummary(BaseModel):
    family: Family
    label: str


def _to_strike(model: StrikeModel) -> Strike:
    return Strike(
        aim=model.aim,
        speed=model.speed,
        spin=Spin(english=model.spin.english, follow=model.spin.follow),
        elevation=model.elevation,
    )


def _to_state(model: TableStateModel) -> TableState:
    balls = {
        ball_id: BallState(id=ball.id, pos=ball.pos, vel=ball.vel)
        for ball_id, ball in model.balls.items()
    }
    return TableState(balls=balls, cue_ball_id=model.cue_ball_id)


logger = logging.getLogger(__name__)

_LOG_BODY_LIMIT = 32768  # chars; request bodies longer than this are truncated in logs


class _RequestLoggingMiddleware:
    """ASGI middleware that logs method, path, client, request body, and the response
    status + duration for every HTTP request, keyed by a request id.

    The request body is buffered once and replayed downstream, so handlers still see it.
    Inbound ``X-Request-Id`` headers are honored and echoed back on the response.
    """

    def __init__(self, app, enabled: bool = True):
        self.app = app
        self.enabled = enabled

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or not self.enabled:
            await self.app(scope, receive, send)
            return

        request_id = _request_id(scope)
        body = await _read_body(receive)
        client = scope.get("client")
        host = f"{client[0]}:{client[1]}" if client else "-"
        query = scope.get("query_string", b"")
        url = scope.get("path", "") + (f"?{query.decode('latin1')}" if query else "")
        logger.info(
            "request id=%s %s %s from=%s body=%s",
            request_id,
            scope.get("method", "-"),
            url,
            host,
            _format_body(body),
        )

        started = time.perf_counter()
        status = {"code": 0}

        async def receive_replay():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send_with_id(message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                message.setdefault("headers", []).append(
                    (b"x-request-id", request_id.encode("ascii"))
                )
            await send(message)

        try:
            await self.app(scope, receive_replay, send_with_id)
        except Exception:
            duration = (time.perf_counter() - started) * 1000
            logger.exception("response id=%s status=500 duration_ms=%.1f", request_id, duration)
            raise

        duration = (time.perf_counter() - started) * 1000
        logger.info(
            "response id=%s status=%s duration_ms=%.1f",
            request_id,
            status["code"],
            duration,
        )


async def _read_body(receive) -> bytes:
    """Consume the full request body from the ASGI ``receive`` channel."""
    chunks = []
    more = True
    while more:
        message = await receive()
        if message.get("type") == "http.disconnect":
            break
        if message.get("type") != "http.request":
            continue
        chunk = message.get("body", b"")
        if chunk:
            chunks.append(chunk)
        more = bool(message.get("more_body", False))
    return b"".join(chunks)


def _format_body(body: bytes) -> str:
    if not body:
        return "-"
    text = body.decode("utf-8", errors="replace")
    if len(text) > _LOG_BODY_LIMIT:
        return text[:_LOG_BODY_LIMIT] + f" … ({len(body)} bytes total)"
    return text


def _request_id(scope) -> str:
    for name, value in scope.get("headers", []):
        if name.lower() == b"x-request-id":
            inbound = value.decode("latin1").strip()
            if inbound:
                return inbound
    return uuid4().hex[:12]


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def create_app(
    api_key: str | None = None,
    log_requests: bool | None = None,
) -> FastAPI:
    """Build the FastAPI app with the configured table presets.

    If ``api_key`` is truthy (or ``PTOOL_API_KEY`` is set), every endpoint requires it
    in the ``X-API-Key`` header. Request logging defaults on unless ``log_requests`` is
    ``False`` or ``PTOOL_LOG_REQUESTS`` is set to a falsy value.
    """
    presets = load_presets()
    api_key = api_key if api_key else os.environ.get("PTOOL_API_KEY")
    if log_requests is None:
        log_requests = _env_bool("PTOOL_LOG_REQUESTS", default=True)

    dependencies = []
    if api_key:

        def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
            if x_api_key != api_key:
                raise HTTPException(status_code=401, detail="invalid or missing API key")

        dependencies = [Depends(require_api_key)]

    app = FastAPI(
        title="ptool engine",
        description="Python billiards engine (pooltool-backed). JSON only, pooltool-free.",
        version=version("ptool"),
        dependencies=dependencies,
    )
    if log_requests:
        app.add_middleware(_RequestLoggingMiddleware)

    def engine_for_shot(
        table_id: str, table: CustomTable | None
    ) -> tuple[PyEngine, CustomTable | None]:
        if table_id == CUSTOM_TABLE_ID:
            if table is None:
                raise HTTPException(status_code=422, detail="table is required for table_id=custom")
            return table.build_engine()
        if table is not None:
            raise HTTPException(status_code=422, detail="table requires table_id=custom")
        preset = presets.get(table_id)
        if preset is None:
            raise HTTPException(status_code=422, detail=f"Unknown table_id '{table_id}'")
        return preset.engine(), None

    @app.get("/")
    def root() -> dict:
        return {
            "service": "ptool",
            "endpoints": [
                "GET /status",
                "GET /families",
                "GET /families/{family}/tables",
                "GET /families/{family}/tables/{table_id}",
                "POST /simulate",
                "POST /simulate_batch",
            ],
        }

    @app.get("/status")
    def status() -> dict[str, str]:
        return {"version": app.version, "pooltool_version": version("pooltool-billiards")}

    @app.get("/families")
    def families() -> list[FamilySummary]:
        return [
            FamilySummary(family=family, label=label) for family, label in FAMILY_LABELS.items()
        ]

    @app.get("/families/{family}/tables")
    def family_tables(family: Family) -> list[TableSummary]:
        return [
            TableSummary(table_id=preset.id, label=preset.label)
            for preset in presets.values()
            if preset.family == family
        ]

    @app.get("/families/{family}/tables/{table_id}", response_model_exclude_none=True)
    def table_config(family: Family, table_id: str) -> PresetConfig:
        preset = presets.get(table_id)
        if preset is None or preset.family != family:
            raise HTTPException(status_code=404, detail="Table not found in this family")
        return PresetConfig.from_preset(preset)

    @app.post("/simulate", response_model_exclude_none=True)
    def simulate(request: SimulateRequest, table_id: str) -> Outcome | CustomSimulateResponse:
        try:
            engine, table = engine_for_shot(table_id, request.table)
            outcome = engine.simulate(_to_state(request.state), _to_strike(request.strike))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if table is not None:
            return CustomSimulateResponse(table=table, outcome=outcome)
        return outcome

    @app.post("/simulate_batch", response_model_exclude_none=True)
    def simulate_batch(
        request: SimulateBatchRequest,
        table_id: str,
    ) -> list[dict] | CustomSimulateBatchResponse:
        try:
            engine, table = engine_for_shot(table_id, request.table)
            outcomes = engine.simulate_batch(
                _to_state(request.state), [_to_strike(s) for s in request.strikes]
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if table is not None:
            return CustomSimulateBatchResponse(table=table, outcomes=outcomes)
        return [_asdict(outcome) for outcome in outcomes]

    return app


def _asdict(outcome) -> dict:
    """Convert an Outcome to a plain JSON-ready dict."""
    return asdict(outcome)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ptool-server",
        description="Run the ptool REST server.",
    )
    parser.add_argument("--host", default=os.environ.get("PTOOL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PTOOL_PORT", "8000")))
    parser.add_argument(
        "--api-key",
        default=os.environ.get("PTOOL_API_KEY"),
        help="require this key in the X-API-Key header (defaults to PTOOL_API_KEY env)",
    )
    parser.add_argument(
        "--log-requests/--no-log-requests",
        dest="log_requests",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="log request bodies + response status for every request "
        "(default: PTOOL_LOG_REQUESTS env, else on)",
    )
    args = parser.parse_args()

    _setup_logging()
    app = create_app(
        api_key=args.api_key,
        log_requests=args.log_requests,
    )
    logging.getLogger("ptool.server").info(
        "Starting ptool %s (pooltool-billiards %s)", app.version, version("pooltool-billiards")
    )
    uvicorn.run(app, host=args.host, port=args.port)


def _setup_logging() -> None:
    """Send ``ptool.server`` records to stderr (idempotent)."""
    server_logger = logging.getLogger("ptool.server")
    if not any(isinstance(h, logging.StreamHandler) for h in server_logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        server_logger.addHandler(handler)
    server_logger.setLevel(logging.INFO)
    server_logger.propagate = False


if __name__ == "__main__":
    main()
