"""Post-publication status monitor (retractions, corrections, concerns).

A paper attributed to AC can be retracted or corrected after it was
reviewed. This service checks DOI-bearing papers against two public sources:

  * Crossref ``updated-by`` on the work (publisher notices plus the
    Retraction Watch data Crossref redistributes), and ``update-to`` when
    the DOI is itself a notice.
  * OpenAlex ``is_retracted``.

It is deliberately conservative:

  * it never changes a label, confirmation or route — it only records status
    and raises an alert a human acknowledges;
  * a failed lookup never downgrades a previously recorded status;
  * the status only escalates on new evidence, and a new serious status
    re-opens an earlier acknowledgement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.logging_utils import get_logger
from app.models import Paper, PaperPublicationStatus
from app.services.normalization_service import normalize_doi

logger = get_logger(__name__)

STATUS_OK = "ok"
STATUS_UNKNOWN = "unknown"
STATUS_CORRECTED = "corrected"
STATUS_CONCERN = "expression_of_concern"
STATUS_RETRACTED = "retracted"
STATUS_WITHDRAWN = "withdrawn"
STATUS_IS_NOTICE = "is_notice"

# Higher = more serious. The recorded status is the most serious notice seen.
SEVERITY = {
    STATUS_UNKNOWN: -1,
    STATUS_OK: 0,
    STATUS_IS_NOTICE: 1,
    STATUS_CORRECTED: 2,
    STATUS_CONCERN: 3,
    STATUS_WITHDRAWN: 4,
    STATUS_RETRACTED: 5,
}
ALERT_STATUSES = frozenset({STATUS_CONCERN, STATUS_WITHDRAWN, STATUS_RETRACTED})

_NOTICE_TYPES = {
    "retraction": STATUS_RETRACTED,
    "partial_retraction": STATUS_RETRACTED,
    "withdrawal": STATUS_WITHDRAWN,
    "removal": STATUS_WITHDRAWN,
    "expression_of_concern": STATUS_CONCERN,
    "correction": STATUS_CORRECTED,
    "erratum": STATUS_CORRECTED,
    "corrigendum": STATUS_CORRECTED,
    "addendum": STATUS_CORRECTED,
    "clarification": STATUS_CORRECTED,
}


def _notice_status(raw_type: object) -> str | None:
    key = str(raw_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    return _NOTICE_TYPES.get(key)


def _date_parts(value: object) -> str | None:
    parts = ((value or {}).get("date-parts") or [[]])[0] if isinstance(value, dict) else []
    if not parts or parts[0] is None:
        return None
    return "-".join(f"{int(p):02d}" if i else str(int(p)) for i, p in enumerate(parts))


def parse_crossref_work(work: dict | None) -> tuple[list[dict], bool]:
    """Return (notices about this work, whether this DOI is itself a notice)."""
    if not work:
        return [], False
    notices: list[dict] = []
    for item in work.get("updated-by") or []:
        status = _notice_status(item.get("type"))
        if status is None:
            continue
        notices.append(
            {
                "status": status,
                "type": str(item.get("type")),
                "notice_doi": normalize_doi(item.get("DOI") or item.get("doi")),
                "label": item.get("label"),
                "date": _date_parts(item.get("updated")),
                "source": f"crossref:{item.get('source') or 'publisher'}",
            }
        )
    is_notice = any(
        _notice_status(item.get("type")) for item in work.get("update-to") or []
    )
    return notices, is_notice


def parse_openalex_work(work: dict | None) -> list[dict]:
    if work and work.get("is_retracted") is True:
        return [
            {
                "status": STATUS_RETRACTED,
                "type": "retraction",
                "notice_doi": None,
                "label": "OpenAlex is_retracted",
                "date": None,
                "source": "openalex",
            }
        ]
    return []


def derive_status(notices: list[dict], *, is_notice: bool) -> str:
    status = STATUS_IS_NOTICE if is_notice else STATUS_OK
    for notice in notices:
        if SEVERITY[notice["status"]] > SEVERITY[status]:
            status = notice["status"]
    return status


def _notice_key(notice: dict) -> tuple:
    return (notice["source"], notice["status"], notice.get("notice_doi"))


@dataclass
class StatusCheckSummary:
    checked: int = 0
    skipped_no_doi: int = 0
    lookup_failures: int = 0
    status_counts: dict[str, int] = field(default_factory=dict)
    new_alerts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "checked": self.checked,
            "skipped_no_doi": self.skipped_no_doi,
            "lookup_failures": self.lookup_failures,
            "status_counts": dict(self.status_counts),
            "new_alerts": len(self.new_alerts),
            "new_alert_paper_ids": list(self.new_alerts),
        }


def _candidate_papers(
    session: Session, *, paper_ids: list[str] | None, limit: int | None
) -> list[Paper]:
    """Never-checked papers first, then the stalest checks."""
    stmt = (
        select(Paper)
        .outerjoin(PaperPublicationStatus, PaperPublicationStatus.paper_id == Paper.id)
        .order_by(
            PaperPublicationStatus.checked_at.is_not(None),
            PaperPublicationStatus.checked_at,
            Paper.id,
        )
    )
    if paper_ids is not None:
        stmt = stmt.where(Paper.id.in_(paper_ids))
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(session.execute(stmt).scalars())


def check_publication_status(
    session: Session,
    *,
    crossref=None,
    openalex=None,
    paper_ids: list[str] | None = None,
    limit: int | None = 200,
    now: datetime | None = None,
) -> StatusCheckSummary:
    """Check up to ``limit`` papers and persist their publication status."""
    now = now or datetime.now(UTC)
    summary = StatusCheckSummary()
    papers = _candidate_papers(session, paper_ids=paper_ids, limit=limit)

    with_doi = [(p, normalize_doi(p.doi)) for p in papers]
    summary.skipped_no_doi = sum(1 for _, doi in with_doi if not doi)
    with_doi = [(p, doi) for p, doi in with_doi if doi]

    openalex_by_doi: dict[str, dict] | None = None
    if openalex is not None and with_doi:
        try:
            openalex_by_doi = openalex.works_by_dois(
                session, [doi for _, doi in with_doi]
            )
        except Exception as exc:  # whole-source outage: keep going on Crossref
            logger.warning("publication_status openalex_failed error=%r", exc)

    for paper, doi in with_doi:
        sources: list[str] = []
        notices: list[dict] = []
        is_notice = False
        if crossref is not None:
            try:
                work = crossref.work_by_doi(session, doi)
            except Exception as exc:
                logger.warning(
                    "publication_status crossref_failed paper=%s error=%r",
                    paper.id,
                    exc,
                )
                work = None
            if work:
                sources.append("crossref")
                cr_notices, is_notice = parse_crossref_work(work)
                notices.extend(cr_notices)
        if openalex_by_doi is not None and doi in openalex_by_doi:
            sources.append("openalex")
            notices.extend(parse_openalex_work(openalex_by_doi[doi]))

        row = session.get(PaperPublicationStatus, paper.id)
        if not sources:
            summary.lookup_failures += 1
            if row is None:
                row = PaperPublicationStatus(
                    paper_id=paper.id,
                    status=STATUS_UNKNOWN,
                    notices=[],
                    sources_checked=[],
                )
                session.add(row)
            row.checked_at = now
            continue

        summary.checked += 1
        if row is None:
            row = PaperPublicationStatus(
                paper_id=paper.id,
                status=STATUS_UNKNOWN,
                notices=[],
                sources_checked=[],
            )
            session.add(row)

        # Union with what was seen before: a source that stops reporting a
        # notice is not treated as evidence that the notice was withdrawn.
        merged = {_notice_key(n): n for n in (row.notices or [])}
        for notice in notices:
            merged.setdefault(_notice_key(notice), notice)
        merged_notices = sorted(merged.values(), key=_notice_key)
        new_status = derive_status(
            merged_notices,
            is_notice=is_notice or row.status == STATUS_IS_NOTICE,
        )
        if SEVERITY[new_status] < SEVERITY.get(row.status, -1):
            new_status = row.status

        if new_status != row.status:
            row.status_changed_at = now
            if new_status in ALERT_STATUSES:
                row.acknowledged_at = None
                row.acknowledged_by = None
                summary.new_alerts.append(paper.id)
        row.status = new_status
        row.notices = merged_notices
        row.sources_checked = sorted(set(sources))
        row.checked_at = now
        summary.status_counts[new_status] = (
            summary.status_counts.get(new_status, 0) + 1
        )

    session.commit()
    return summary


def list_alerts(
    session: Session, *, include_acknowledged: bool = False
) -> list[dict]:
    """Serious statuses joined with the paper's current attribution state."""
    stmt = (
        select(PaperPublicationStatus, Paper)
        .join(Paper, Paper.id == PaperPublicationStatus.paper_id)
        .where(PaperPublicationStatus.status.in_(sorted(ALERT_STATUSES)))
    )
    if not include_acknowledged:
        stmt = stmt.where(PaperPublicationStatus.acknowledged_at.is_(None))
    out = []
    for row, paper in session.execute(stmt).all():
        cls = paper.classification
        out.append(
            {
                "paper_id": paper.id,
                "title": paper.title,
                "doi": paper.doi,
                "status": row.status,
                "notices": row.notices or [],
                "sources_checked": row.sources_checked or [],
                "checked_at": row.checked_at,
                "status_changed_at": row.status_changed_at,
                "acknowledged_at": row.acknowledged_at,
                "acknowledged_by": row.acknowledged_by,
                "label": cls.label if cls else None,
                "human_confirmed": bool(cls and cls.human_confirmed),
                "ac_known_publication": bool(paper.ac_known_publication),
            }
        )
    out.sort(
        key=lambda a: (
            -SEVERITY[a["status"]],
            not a["human_confirmed"],
            a["paper_id"],
        )
    )
    return out


def acknowledge(
    session: Session, paper_id: str, *, reviewer: str | None, now: datetime | None = None
) -> PaperPublicationStatus | None:
    row = session.get(PaperPublicationStatus, paper_id)
    if row is None:
        return None
    row.acknowledged_at = now or datetime.now(UTC)
    row.acknowledged_by = reviewer
    session.commit()
    return row
