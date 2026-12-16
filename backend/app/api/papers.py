from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Author, PaperAuthor

from app.db import get_session
from app.models import Paper, PaperEntity, PaperEvidence
from app.schemas import (
    ClassificationOut,
    FulltextEvidenceOut,
    GraphSignalsOut,
    HumanReviewOut,
    PaperAuthorOut,
    PaperEntityOut,
    PaperOut,
    PipelineStats,
    RagStatusOut,
)
from app.services.filter_spec import PaperFilter, apply_filter, paper_filter_query
from app.services.rag_status_service import rag_status_by_paper
from app.services.stage1_readiness import derived_views_available
from app.review_contract import infer_corpus_sources, normalize_corpus_sources
from app.services.sdl_dimensions import dimensions_from_evidence_summary

router = APIRouter(prefix="/papers", tags=["papers"])


def _paper_to_schema(
    paper: Paper,
    evidence_rows: list[PaperEvidence] | None = None,
    rag_status: RagStatusOut | None = None,
    *,
    include_derived: bool = True,
) -> PaperOut:
    cls_out: ClassificationOut | None = None
    if include_derived and paper.classification:
        c = paper.classification
        cls_out = ClassificationOut(
            label=c.label,
            confidence=c.confidence,
            author_score=c.author_score,
            institution_score=c.institution_score,
            topic_score=c.topic_score,
            network_score=c.network_score,
            fulltext_evidence_score=c.fulltext_evidence_score or 0.0,
            citation_score=c.citation_score or 0.0,
            matched_people=c.matched_people or [],
            matched_institutions=c.matched_institutions or [],
            matched_topics=c.matched_topics or [],
            reasons=c.reasons or [],
            model_version=c.model_version,
            created_at=c.created_at,
            graph_signals=GraphSignalsOut(**c.graph_signals) if c.graph_signals else None,
            funding_signal=c.funding_signal or 0.0,
            acknowledgement_signal=c.acknowledgement_signal or 0.0,
            retrieval_signal=c.retrieval_signal or 0.0,
            architecture_signal=c.architecture_signal or 0.0,
            sdl_relevance_label=c.sdl_relevance_label,
            ac_attribution_label=c.ac_attribution_label,
            model_agreement_status=c.model_agreement_status,
            disagreement_type=c.disagreement_type,
            model_override=c.model_override,
            classification_dimensions=dimensions_from_evidence_summary(c.evidence_summary) or {},
            future_rule_update=c.future_rule_update,
            screening_stage=c.screening_stage,
            screening_route=c.screening_route,
            screening_reason=c.screening_reason,
            fulltext_evidence=[
                FulltextEvidenceOut(
                    id=e.id,
                    chunk_id=e.chunk_id,
                    evidence_type=e.evidence_type,
                    evidence_source=e.evidence_source,
                    evidence_text=e.evidence_text,
                    score=e.score,
                )
                for e in (evidence_rows or [])
            ],
        )
    review_out: HumanReviewOut | None = None
    if include_derived and paper.review:
        r = paper.review
        review_out = HumanReviewOut(
            paper_id=paper.id,
            human_label=r.human_label,
            sdl_judgement=r.sdl_judgement,
            ac_relevance_judgement=r.ac_relevance_judgement,
            ai_for_science_judgement=r.ai_for_science_judgement,
            review_status=r.review_status,
            evidence_level=r.evidence_level,
            judgement_basis=r.judgement_basis,
            corrected_topics=r.corrected_topics,
            corrected_people=r.corrected_people,
            reviewer=r.reviewer,
            notes=r.notes,
            disagreement_type=r.disagreement_type,
            rationale=r.rationale,
            evidence=r.evidence,
            future_rule_update=r.future_rule_update,
            created_at=r.created_at,
        )
    return PaperOut(
        id=paper.id,
        title=paper.title,
        abstract=paper.abstract,
        year=paper.year,
        venue=paper.venue,
        doi=paper.doi,
        keywords=paper.keywords,
        full_text_available=bool(paper.full_text_available),
        rag_status=rag_status,
        provenance=getattr(paper, "provenance", "csv") or "csv",
        source=paper.source or "csv",
        corpus_sources=normalize_corpus_sources(paper.corpus_sources or [])
        or infer_corpus_sources(
            provenance=paper.provenance,
            source=paper.source,
            retrieval_tier=paper.retrieval_tier,
            ac_known_publication=paper.ac_known_publication,
        ),
        authors=[
            PaperAuthorOut(
                name=pa.author.canonical_name,
                order=pa.author_order,
                affiliation=pa.affiliation_text,
            )
            for pa in paper.authors
        ],
        classification=cls_out,
        review=review_out,
    )


@router.get("", response_model=list[PaperOut])
def list_papers(
    filt: PaperFilter = Depends(paper_filter_query),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    # Back-compat aliases — older clients send `label` and `min_confidence`.
    label: str | None = Query(default=None, deprecated=True),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0, deprecated=True),
    session: Session = Depends(get_session),
) -> list[PaperOut]:
    if label and not filt.labels:
        filt.labels = [label]
    if min_confidence is not None and filt.min_confidence is None:
        filt.min_confidence = min_confidence

    stmt = apply_filter(
        select(Paper).options(
            selectinload(Paper.classification),
            selectinload(Paper.authors).selectinload(PaperAuthor.author),
        ),
        filt,
    ).order_by(Paper.year.desc()).offset(offset).limit(limit)
    papers = list(session.execute(stmt).scalars())
    include_derived = derived_views_available(session)
    evidence_index = (
        _evidence_by_paper(session, [p.id for p in papers])
        if include_derived
        else {}
    )
    rag_status = rag_status_by_paper(session, [p.id for p in papers])
    return [
        _paper_to_schema(
            p,
            evidence_index.get(p.id, []),
            rag_status.get(p.id),
            include_derived=include_derived,
        )
        for p in papers
    ]


def _evidence_by_paper(session: Session, paper_ids: list[str]) -> dict[str, list[PaperEvidence]]:
    if not paper_ids:
        return {}
    rows = (
        session.execute(
            select(PaperEvidence).where(PaperEvidence.paper_id.in_(paper_ids))
        )
        .scalars()
        .all()
    )
    out: dict[str, list[PaperEvidence]] = {}
    for r in rows:
        out.setdefault(r.paper_id, []).append(r)
    return out

@router.get("/stats", response_model=PipelineStats)
def stats(session: Session = Depends(get_session)) -> PipelineStats:
    from sqlalchemy import func

    from app.config import settings
    from app.models import Institution, Topic

    papers = list(session.execute(select(Paper)).scalars())
    include_derived = derived_views_available(session)
    label_counts: dict[str, int] = {}
    last_run = None
    for p in papers:
        if include_derived and p.classification:
            label_counts[p.classification.label] = label_counts.get(p.classification.label, 0) + 1
            if last_run is None or p.classification.created_at > last_run:
                last_run = p.classification.created_at
    institution_count = (
        session.scalar(
            select(func.count(PaperEntity.normalized_name.distinct())).where(
                PaperEntity.entity_type == "institution"
            )
        )
        or 0
        if settings.sdl_stage1_only
        else session.scalar(select(func.count(Institution.id))) or 0
    )
    return PipelineStats(
        papers=len(papers),
        authors=session.scalar(select(func.count(Author.id))) or 0,
        institutions=institution_count,
        topics=(
            session.scalar(select(func.count(Topic.id))) or 0
            if include_derived
            else 0
        ),
        classifications=label_counts,
        last_run_at=last_run,
    )


@router.get("/export.csv", include_in_schema=True)
def export_csv(
    filt: PaperFilter = Depends(paper_filter_query),
    label: str | None = Query(default=None, deprecated=True),
    session: Session = Depends(get_session),
) -> StreamingResponse:
    if label and not filt.labels:
        filt.labels = [label]
    stmt = apply_filter(select(Paper), filt)
    papers = list(session.execute(stmt).scalars())
    include_derived = derived_views_available(session)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "paper_id",
            "title",
            "year",
            "venue",
            "doi",
            "authors",
            "matched_ac_people",
            "matched_partner_institutions",
            "matched_topics",
            "label",
            "confidence",
            "author_score",
            "institution_score",
            "topic_score",
            "reasons",
            "human_label",
        ]
    )
    for p in papers:
        c = p.classification if include_derived else None
        r = p.review if include_derived else None
        writer.writerow(
            [
                p.id,
                p.title,
                p.year or "",
                p.venue or "",
                p.doi or "",
                "; ".join(pa.author.canonical_name for pa in p.authors),
                "; ".join(
                    m["name"] for m in (c.matched_people or []) if c
                ) if c else "",
                "; ".join(
                    m["canonical_name"]
                    for m in (c.matched_institutions or [])
                    if c and m.get("is_partner")
                )
                if c
                else "",
                "; ".join(m["name"] for m in (c.matched_topics or []) if c) if c else "",
                c.label if c else "",
                f"{c.confidence:.3f}" if c else "",
                f"{c.author_score:.3f}" if c else "",
                f"{c.institution_score:.3f}" if c else "",
                f"{c.topic_score:.3f}" if c else "",
                " | ".join(c.reasons or []) if c else "",
                r.human_label if r else "",
            ]
        )

    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="paper_attribution_export.csv"'
        },
    )


@router.get("/{paper_id}", response_model=PaperOut)
def get_paper(paper_id: str, session: Session = Depends(get_session)) -> PaperOut:
    paper = session.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found")
    include_derived = derived_views_available(session)
    evidence_rows = (
        _evidence_by_paper(session, [paper.id]).get(paper.id, [])
        if include_derived
        else []
    )
    rag_status = rag_status_by_paper(session, [paper.id]).get(paper.id)
    return _paper_to_schema(
        paper,
        evidence_rows,
        rag_status,
        include_derived=include_derived,
    )


@router.get("/{paper_id}/entities", response_model=list[PaperEntityOut])
def get_paper_entities(
    paper_id: str, session: Session = Depends(get_session)
) -> list[PaperEntityOut]:
    """Typed entities (method/material/instrument/software) for a paper."""
    paper = session.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail=f"Paper {paper_id} not found")
    rows = session.execute(
        select(PaperEntity)
        .where(PaperEntity.paper_id == paper_id)
        .order_by(PaperEntity.entity_type, PaperEntity.normalized_name)
    ).scalars()
    return [
        PaperEntityOut(
            id=r.id,
            entity_type=r.entity_type,
            name=r.name,
            normalized_name=r.normalized_name,
            evidence_chunk_id=r.evidence_chunk_id,
            section=r.section,
            confidence=r.confidence,
            extractor=r.extractor,
            stage=r.stage,
            usage_snippet=r.usage_snippet,
        )
        for r in rows
    ]
