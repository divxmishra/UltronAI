"""One redacted row per graph run (CLAUDE.md §11 observability).

Holds the graph name, run id, status, nodes visited, latency and a short error category.
Never prompts, passages, answers or other user content.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, Index, String, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPk

JsonType = JSON().with_variant(JSONB(), "postgresql")


class AgentRun(UUIDPk, Base):
    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_graph_created", "graph", "created_at"),)

    graph: Mapped[str] = mapped_column(String(48), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # no FK: survives account deletion
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # ok | refused | error
    error_category: Mapped[str | None] = mapped_column(String(48))
    nodes: Mapped[list[Any]] = mapped_column(JsonType, nullable=False, default=list)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
