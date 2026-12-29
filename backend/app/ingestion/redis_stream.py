from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RedisStreamBridge:
    """Optional Redis Streams event bus. Gracefully degrades to DB-backed queue if Redis is not configured."""

    def __init__(self) -> None:
        self._client = None

    def _get_client(self):
        settings = get_settings()
        if not settings.redis_url:
            return None
        if self._client is None:
            try:
                import redis  # type: ignore

                self._client = redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2.0)
                self._client.ping()
            except Exception as exc:
                logger.warning("Redis Streams unavailable (%s); using durable DB-backed queue.", exc)
                self._client = None
        return self._client

    def publish_event(self, event_id: str, provider: str, topic: str, data_environment: str) -> Optional[str]:
        client = self._get_client()
        if client is None:
            return None
        try:
            stream_name = get_settings().redis_stream_name
            return client.xadd(
                stream_name,
                {
                    "event_id": event_id,
                    "provider": provider,
                    "topic": topic,
                    "data_environment": data_environment,
                },
                maxlen=50000,
                approximate=True,
            )
        except Exception as exc:
            logger.warning("Failed publishing to Redis Stream: %s", exc)
            return None


redis_bridge = RedisStreamBridge()
