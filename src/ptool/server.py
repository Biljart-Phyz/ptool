"""FastAPI REST surface over PyEngine.

The HTTP surface mirrors the import API: JSON-serializable, pooltool-free, and built
on the ``to_plain()`` / ``from_plain()`` wire formats from ``ptool.types``. The only
crossings are plain dicts — no pooltool objects leave this module.

Endpoints:
- ``GET /table_config``     — geometry + ball params.
- ``POST /simulate``        — one strike against one state.
- ``POST /simulate_batch``  — many strikes against one state.

Optional auth: when created with an ``api_key`` (or ``PTOOL_API_KEY`` env is set),
requests must send it in the ``X-API-Key`` header.
"""

from __future__ import annotations

import argparse
import os
from dataclasses import asdict
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from ptool.engine import PyEngine
from ptool.types import BallState, Outcome, Spin, Strike, TableConfig, TableState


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


class SimulateBatchRequest(BaseModel):
    state: TableStateModel
    strikes: list[StrikeModel]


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


def create_app(engine: PyEngine | None = None, api_key: str | None = None, table_type: str = "pocket") -> FastAPI:
    """Build the FastAPI app wrapping ``engine`` (defaults to a fresh ``PyEngine``).

    If ``api_key`` is truthy (or ``PTOOL_API_KEY`` is set), every endpoint requires it
    in the ``X-API-Key`` header.
    """
    engine = engine or PyEngine(table_type=table_type)
    api_key = api_key if api_key else os.environ.get("PTOOL_API_KEY")

    dependencies = []
    if api_key:

        def require_api_key(x_api_key: Annotated[str | None, Header()] = None) -> None:
            if x_api_key != api_key:
                raise HTTPException(status_code=401, detail="invalid or missing API key")

        dependencies = [Depends(require_api_key)]

    app = FastAPI(
        title="ptool engine",
        description="Python billiards engine (pooltool-backed). JSON only, pooltool-free.",
        version="0.1.0",
        dependencies=dependencies,
    )

    @app.get("/")
    def root() -> dict:
        return {
            "service": "ptool",
            "endpoints": ["GET /table_config", "POST /simulate", "POST /simulate_batch"],
        }

    @app.get("/table_config")
    def table_config() -> TableConfig:
        return engine.table_config() #.to_plain()

    @app.post("/simulate")
    def simulate(request: SimulateRequest) -> Outcome:
        try:
            outcome = engine.simulate(_to_state(request.state), _to_strike(request.strike))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return outcome

    @app.post("/simulate_batch")
    def simulate_batch(request: SimulateBatchRequest) -> list[dict]:
        try:
            outcomes = engine.simulate_batch(
                _to_state(request.state), [_to_strike(s) for s in request.strikes]
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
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
        "--table-type", 
        choices=("pocket", "billiard", "snooker"),
        default="pocket",
        help="type of the billiards table (defaults to 'pocket')",
    )
    args = parser.parse_args()

    app = create_app(api_key=args.api_key, table_type=args.table_type)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
