"""Post-publication status alerts (retractions, withdrawals, concerns).

  GET  /publication-status/alerts                  — open alerts, most serious first
  GET  /publication-status/{paper_id}              — recorded status for one paper
  POST /publication-status/{paper_id}/acknowledge  — reviewer has seen the alert

The monitor itself runs in the daily pipeline (PAS_PIPELINE_STATUS_CHECK=1).
Acknowledging records a human decision only; it never changes the label.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import require_api_key
from app.db import get_session
from app.models import PaperPublicationStatus
from app.services.publication_status_service import acknowledge, list_alerts

router = APIRouter(tags=["publication-status"])


class PublicationStatusOut(BaseModel):
    paper_id: str
    status: str
    notices: list[dict] = Field(default_factory=list)
    sources_checked: list[str] = Field(default_factory=list)
    checked_at: datetime | None = None
    status_changed_at: datetime | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by: str | None = None


class PublicationAlertOut(PublicationStatusOut):
    title: str
    doi: str | None = None
    label: str | None = None
    human_confirmed: bool = False
    ac_known_publication: bool = False


class AcknowledgeInput(BaseModel):
    reviewer: str | None = None


def _out(row: PaperPublicationStatus) -> PublicationStatusOut:
    return PublicationStatusOut(
        paper_id=row.paper_id,
        status=row.status,
        notices=row.notices or [],
        sources_checked=row.sources_checked or [],
        checked_at=row.checked_at,
        status_changed_at=row.status_changed_at,
        acknowledged_at=row.acknowledged_at,
        acknowledged_by=row.acknowledged_by,
    )


@router.get("/publication-status/alerts", response_model=list[PublicationAlertOut])
def get_alerts(
    include_acknowledged: bool = False,
    session: Session = Depends(get_session),
) -> list[PublicationAlertOut]:
    return [
        PublicationAlertOut(**alert)
        for alert in list_alerts(session, include_acknowledged=include_acknowledged)
    ]


@router.get("/publication-status/{paper_id}", response_model=PublicationStatusOut)
def get_status(
    paper_id: str, session: Session = Depends(get_session)
) -> PublicationStatusOut:
    row = session.get(PaperPublicationStatus, paper_id)
    if row is None:
        raise HTTPException(404, "No publication-status check recorded for this paper")
    return _out(row)


@router.post(
    "/publication-status/{paper_id}/acknowledge",
    response_model=PublicationStatusOut,
    dependencies=[Depends(require_api_key)],
)
def post_acknowledge(
    paper_id: str,
    payload: AcknowledgeInput = Body(default_factory=AcknowledgeInput),
    session: Session = Depends(get_session),
) -> PublicationStatusOut:
    row = acknowledge(session, paper_id, reviewer=payload.reviewer)
    if row is None:
        raise HTTPException(404, "No publication-status check recorded for this paper")
    return _out(row)
