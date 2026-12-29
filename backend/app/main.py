from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from sqlalchemy import select, text

from app.api.routes import router as api_router
from app.api.webhooks import router as webhook_router
from app.core.config import get_settings
from app.core.database import get_engine, init_db, session_scope
from app.core.middleware import RateLimitMiddleware
from app.core.security import hash_password
from app.ingestion.worker import ingestion_worker_loop
from app.models import User
from app.services.demo_seed import seed_demo_environment
from app.services.realtime import realtime_hub

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


def _bootstrap_defaults() -> None:
    settings = get_settings()
    init_db()
    with session_scope() as db:
        user_count = len(db.execute(select(User.id)).all())
        if user_count == 0:
            db.add(
                User(
                    email=settings.bootstrap_admin_email.lower().strip(),
                    full_name=settings.bootstrap_admin_name,
                    password_hash=hash_password(settings.bootstrap_admin_password),
                    role="owner",
                    is_active=True,
                )
            )
            db.commit()
            logger.info("Bootstrapped owner user: %s", settings.bootstrap_admin_email)

        if settings.default_data_environment == "demo":
            seed_demo_environment(db, days=90)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    _bootstrap_defaults()

    stop_event = asyncio.Event()
    worker_task = None
    if settings.ingestion_worker_enabled:
        worker_task = asyncio.create_task(ingestion_worker_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        if worker_task:
            try:
                await asyncio.wait_for(worker_task, timeout=3.0)
            except Exception:
                worker_task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="RetailIQ API",
        description=(
            "Real-Time Retail Business Intelligence, Sales Analytics & Inventory Intelligence Platform. "
            "Strictly separates production, sandbox, and demo data environments."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_middleware(RateLimitMiddleware, requests_per_minute=settings.rate_limit_per_minute)

    app.include_router(api_router)
    app.include_router(webhook_router)

    @app.get("/health", tags=["Health"])
    @app.get("/api/v1/health", tags=["Health"])
    def health():
        db_ok = False
        dialect = "unknown"
        try:
            engine = get_engine()
            dialect = engine.dialect.name
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception as exc:
            logger.error("DB health check failed: %s", exc)
        return {
            "status": "healthy" if db_ok else "degraded",
            "service": settings.app_name,
            "database": {"connected": db_ok, "dialect": dialect},
            "connectors": {
                "square_configured": settings.square_configured,
                "shopify_configured": settings.shopify_configured,
            },
            "realtime_clients": realtime_hub.active_connections,
        }

    @app.websocket("/ws/live")
    async def websocket_live(ws: WebSocket):
        await realtime_hub.connect_ws(ws)
        try:
            await ws.send_json({"type": "connected", "message": "RetailIQ live feed connected."})
            while True:
                # Keep alive & handle ping
                msg = await ws.receive_text()
                if msg == "ping":
                    await ws.send_json({"type": "pong"})
        except WebSocketDisconnect:
            await realtime_hub.disconnect_ws(ws)
        except Exception:
            await realtime_hub.disconnect_ws(ws)

    @app.get("/api/v1/stream", tags=["Realtime"])
    async def sse_stream():
        queue = realtime_hub.subscribe_sse()

        async def _event_gen():
            try:
                yield "data: {\"type\":\"connected\"}\n\n"
                while True:
                    try:
                        payload = await asyncio.wait_for(queue.get(), timeout=20.0)
                        yield f"data: {payload}\n\n"
                    except asyncio.TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                realtime_hub.unsubscribe_sse(queue)

        return StreamingResponse(_event_gen(), media_type="text/event-stream")

    return app


app = create_app()
