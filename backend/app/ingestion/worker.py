from __future__ import annotations

import asyncio
import logging

from app.core.config import get_settings
from app.core.database import session_scope
from app.ingestion.engine import process_pending_events
from app.services.realtime import realtime_hub

logger = logging.getLogger(__name__)


async def ingestion_worker_loop(stop_event: asyncio.Event) -> None:
    """Durable background worker that drains webhook_events on startup and continuously."""
    interval = max(0.5, get_settings().ingestion_worker_interval_seconds)
    logger.info("RetailIQ durable ingestion worker started (interval=%.1fs)", interval)

    while not stop_event.is_set():
        try:
            with session_scope() as db:
                processed = process_pending_events(db, limit=25)
            for item in processed:
                await realtime_hub.broadcast(
                    event_type=f"ingestion.{item.get('kind', 'event')}",
                    data=item,
                    data_environment=item.get("data_environment", "demo"),
                )
        except Exception as exc:
            logger.exception("Ingestion worker iteration failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

    logger.info("RetailIQ durable ingestion worker stopped.")
