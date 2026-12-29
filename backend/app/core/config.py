from __future__ import annotations

import os
from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # App
    app_name: str = "RetailIQ"
    app_env: str = "development"
    debug: bool = False
    secret_key: str = "dev-only-change-in-production-retailiq-secret-key-min32"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173"
    rate_limit_per_minute: int = 240

    # Database (PostgreSQL in production/Docker, SQLite fallback for local dev/testing)
    database_url: str = Field(
        default="sqlite:///./retailiq_local.db",
        alias="DATABASE_URL",
    )

    # Optional Redis Streams
    redis_url: str = ""
    redis_stream_name: str = "retailiq:events"

    # Default data environment
    default_data_environment: str = "demo"

    # Ingestion worker
    ingestion_worker_interval_seconds: float = 2.0
    ingestion_max_retries: int = 5
    ingestion_worker_enabled: bool = True

    # Bootstrap admin (created if DB has zero users)
    bootstrap_admin_email: str = "admin@retailiq.local"
    bootstrap_admin_password: str = "ChangeMe123!"
    bootstrap_admin_name: str = "RetailIQ Owner"

    # Square POS
    square_environment: str = "sandbox"
    square_access_token: str = ""
    square_location_id: str = ""
    square_webhook_signature_key: str = ""
    square_webhook_notification_url: str = ""
    square_api_version: str = "2025-01-23"

    # Shopify GraphQL Admin API
    shopify_environment: str = "sandbox"
    shopify_shop_domain: str = ""
    shopify_access_token: str = ""
    shopify_webhook_secret: str = ""
    shopify_api_version: str = "2025-01"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def square_configured(self) -> bool:
        return bool(self.square_access_token.strip())

    @property
    def shopify_configured(self) -> bool:
        return bool(self.shopify_shop_domain.strip() and self.shopify_access_token.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
