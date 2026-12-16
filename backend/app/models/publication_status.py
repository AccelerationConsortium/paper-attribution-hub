"""Post-publication status of a paper (retraction, correction, concern).

One row per checked paper. The monitor never changes a classification; it
only records what Crossref / OpenAlex report so reviewers can decide.
"""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class PaperPublicationStatus(Base):
    __tablename__ = "paper_publication_status"

    paper_id: Mapped[str] = mapped_column(
        ForeignKey("papers.id", ondelete="CASCADE"), primary_key=True
    )
    # ok | corrected | expression_of_concern | retracted | withdrawn |
    # is_notice | unknown
    status: Mapped[str] = mapped_column(String, default="unknown", index=True)
    notices: Mapped[list[dict]] = mapped_column(JSON, default=list)
    sources_checked: Mapped[list[str]] = mapped_column(JSON, default=list)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, index=True
    )
    status_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_by: Mapped[str | None] = mapped_column(String, nullable=True)
