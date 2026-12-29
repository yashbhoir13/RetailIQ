"""Initial RetailIQ schema (17 OLTP + warehouse star schema + audit/ML tables).

Revision ID: 0001_initial_retailiq
Revises:
Create Date: 2026-12-29
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial_retailiq"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create all tables defined in SQLAlchemy Base metadata cleanly
    # (Works identically on PostgreSQL 16 and SQLite 3.x)
    from app.core.database import Base
    from app import models  # noqa: F401

    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    from app.core.database import Base
    from app import models  # noqa: F401

    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
