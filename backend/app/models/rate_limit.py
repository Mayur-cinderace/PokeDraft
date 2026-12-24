from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ApiRateLimit(Base):
    __tablename__ = "api_rate_limits"
    __table_args__ = (
        CheckConstraint("request_count >= 1", name="ck_api_rate_limits_count"),
        Index("ix_api_rate_limits_window_started", "window_started_at"),
    )

    scope: Mapped[str] = mapped_column(String(24), primary_key=True)
    client_ip: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
