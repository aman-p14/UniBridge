"""Operational tables."""

from __future__ import annotations

from datetime import date, datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RateLimitBucket(Base):
    """Fixed-window counters shared by every API instance (see app.core.rate_limit)."""

    __tablename__ = "rate_limit_buckets"
    __table_args__ = {"prefixes": ["UNLOGGED"]}  # disposable, high-churn counters: skip WAL

    key: Mapped[str] = mapped_column(sa.String(200), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(primary_key=True)
    count: Mapped[int] = mapped_column(default=0, server_default="0")


class MetricsDaily(Base):
    """Nightly aggregate snapshots (no user ids) so historical metrics survive account
    deletion and cohort sizes are recorded as they were."""

    __tablename__ = "metrics_daily"

    day: Mapped[date] = mapped_column(primary_key=True)
    metric: Mapped[str] = mapped_column(sa.String(80), primary_key=True)
    value: Mapped[float] = mapped_column(sa.Float)
    created_at: Mapped[datetime] = mapped_column(server_default=sa.func.now())
