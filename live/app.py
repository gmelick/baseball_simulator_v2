"""The live service's own small web app, and the browser socket route.

``create_app`` serves the game follower (the ``live`` service, which publishes on
Redis). The API mounts ``ws_router``, the browser socket ``/ws/games/{game_pk}``.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.routing import APIRouter

from api.app.auth import authenticate_websocket
from ingest.games.parse_live_state import build_live_state
from live.broadcast import _json_default, connection_manager
from live.follow_games import LiveIngestionPipeline
from live.settings import (
    RESIM_COOLDOWN_S,
)

ws_router = APIRouter(prefix="/ws", tags=["live"])


@ws_router.websocket("/games/{game_pk}")
async def game_state_ws(websocket: WebSocket, game_pk: int) -> None:
    # require_auth takes a Request, and FastAPI does not supply one
    # in a WebSocket scope, so on ws_router it would fail every handshake with
    # a TypeError. ws_router therefore carries no router dependency, and the
    # handler checks the handshake's cookie or key first. A refused handshake
    # is closed with code 1008 before it is accepted.
    if await authenticate_websocket(websocket) is None:
        return
    await connection_manager.connect(game_pk, websocket)
    # In the app, the live service's messages arrive on Redis;
    # the bridge subscribes to this game's channel while anyone watches it.
    bridge = getattr(websocket.app.state, "live_bridge", None)
    if bridge is not None:
        await bridge.retain(game_pk)
    try:
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                if data.strip().lower() == "ping":
                    await websocket.send_text(json.dumps({"type": "pong"}))
            except TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}))
    except WebSocketDisconnect:
        pass
    finally:
        connection_manager.disconnect(game_pk, websocket)
        if bridge is not None:
            await bridge.release(game_pk)


def create_app(
    dsn=None, redis_url=None, simulation_callback=None, *, publish_to_redis: bool = False
) -> FastAPI:
    """The live service's app: the pipeline, the WebSocket and odds routes, a
    rate-limited resimulate endpoint and ``/health``.

    The ``live`` container runs this app (``python -m
    live.run_live``) with ``publish_to_redis=True``: every
    browser-bound message goes to the game's Redis channel, which the main
    app's bridge forwards to the browsers. ``/health`` answers with the age of
    the last schedule poll.
    """
    pipeline = LiveIngestionPipeline(
        dsn=dsn,
        redis_url=redis_url,
        simulation_callback=simulation_callback,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await pipeline.start()
        if publish_to_redis and pipeline._redis is not None:
            from live.broadcast import RedisBroadcaster

            pipeline._broadcaster = RedisBroadcaster(pipeline._redis, default=_json_default)
        yield
        await pipeline.stop()

    app = FastAPI(title="MLB Live Ingestion", lifespan=lifespan)
    app.include_router(ws_router)

    @app.get("/health")
    async def live_health(response: Response):
        from live.broadcast import HEARTBEAT_STALE_S, heartbeat_age_s

        age = None
        if pipeline._redis is not None:
            try:
                age = await heartbeat_age_s(pipeline._redis)
            except Exception:  # noqa: BLE001
                age = None
        # Before the first poll completes the service is starting, not failing.
        ok = age is not None and age <= HEARTBEAT_STALE_S
        if not ok:
            response.status_code = 503
        return {"status": "ok" if ok else "stale", "heartbeat_age_s": age}

    @app.get("/api/pipeline/status")
    async def pipeline_status():
        return {
            "live_games": pipeline.live_game_pks,
            "live_game_count": len(pipeline.live_game_pks),
        }

    @app.post("/api/games/{game_pk}/resimulate")
    async def manual_resimulate(game_pk: int, response: Response):
        # Per-game Redis cooldown (resim_cooldown:<game_pk>).
        if pipeline._redis:
            cooldown_key = "resim_cooldown:" + str(game_pk)
            ttl = await pipeline._redis.ttl(cooldown_key)
            if ttl is not None and ttl > 0:
                response.status_code = 429
                return {
                    "status": "rate_limited",
                    "retry_after_seconds": int(ttl),
                    "detail": (
                        "Manual re-simulation for game "
                        + str(game_pk)
                        + " is on cooldown. Try again in "
                        + str(int(ttl))
                        + "s."
                    ),
                }
            await pipeline._redis.setex(cooldown_key, RESIM_COOLDOWN_S, "1")

        if not pipeline.is_watching(game_pk):
            cached = (
                await pipeline._redis.get("game_state:" + str(game_pk)) if pipeline._redis else None
            )
            if not cached:
                return {
                    "status": "error",
                    "detail": "game " + str(game_pk) + " is not live and has no cached state",
                }
            game_state = json.loads(cached)
            await pipeline._signal_resimulation(game_pk, game_state)
            return {"status": "triggered", "source": "cache"}

        feed = await pipeline._fetch_feed(game_pk)
        if feed is None:
            return {"status": "error", "detail": "could not fetch game state"}

        game_state = await build_live_state(pipeline._db, pipeline._play_history(game_pk), feed)
        await pipeline._signal_resimulation(game_pk, game_state)
        await pipeline._broadcast_message(
            game_pk,
            {
                "type": "resim_pending",
                "game_pk": game_pk,
                "trigger": "manual",
                "inning": game_state.get("inning"),
                "half": game_state.get("half"),
                "balls": game_state.get("balls"),
                "strikes": game_state.get("strikes"),
                "outs": game_state.get("outs"),
            },
        )
        return {"status": "triggered", "source": "live"}

    return app


def run(dsn=None, redis_url=None, simulation_callback=None, host="0.0.0.0", port=8001) -> None:
    import uvicorn

    app = create_app(dsn=dsn, redis_url=redis_url, simulation_callback=simulation_callback)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run()
