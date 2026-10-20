"""Cross-tier model overrides must stay in human review (PaperEcho-style
adjudication boundary: adjacent changes auto-accept, distant ones need a human)."""
from __future__ import annotations

from app.models import Paper
from app.services.adjudication_boundary import (
    BOUNDARY_DEMOTION,
    BOUNDARY_PROMOTION,
    BOUNDARY_SAME_TIER,
    boundary_between,
    record_override,
)
from app.services.llm_judge import JudgeVerdict, LLMJudge
from app.services.relevance_classifier import classify_all
from app.services.review_queue import compute_priority, list_queue, refresh_queue
from app.services.staged_screening import apply_staged_screening


def test_tier_boundaries():
    assert boundary_between("CORE_RELEVANT", "RELATED_RELEVANT") == BOUNDARY_SAME_TIER
    assert boundary_between("ADJACENT", "EXCLUDE") == BOUNDARY_SAME_TIER
    assert boundary_between("UNCERTAIN", "EXCLUDE") == BOUNDARY_DEMOTION
    assert boundary_between("CORE_RELEVANT", "EXCLUDE") == BOUNDARY_DEMOTION
    assert boundary_between("EXCLUDE", "SDL_FIELD_RELEVANT") == BOUNDARY_PROMOTION
    # Unknown labels are never treated as a safe negative.
    assert boundary_between("BOGUS", "EXCLUDE") == BOUNDARY_DEMOTION


def test_record_override_is_cumulative_against_the_rules_label():
    first = record_override(
        None, source="llm_judge", from_label="UNCERTAIN",
        from_confidence=0.6, to_label="ADJACENT", to_confidence=0.7,
    )
    assert first["requires_human"] is True
    second = record_override(
        first, source="learned", from_label="ADJACENT",
        from_confidence=0.7, to_label="EXCLUDE", to_confidence=0.9,
    )
    assert second["from_label"] == "UNCERTAIN"
    assert second["to_label"] == "EXCLUDE"
    assert second["sources"] == ["llm_judge", "learned"]
    # Returning to the original label leaves nothing to audit.
    assert record_override(
        second, source="learned", from_label="EXCLUDE",
        from_confidence=0.9, to_label="UNCERTAIN", to_confidence=0.6,
    ) is None
    # Same label is not an override.
    assert record_override(
        None, source="llm_judge", from_label="EXCLUDE",
        from_confidence=0.9, to_label="EXCLUDE", to_confidence=0.95,
    ) is None
    same = record_override(
        None, source="learned", from_label="CORE_RELEVANT",
        from_confidence=0.8, to_label="RELATED_RELEVANT", to_confidence=0.9,
    )
    assert same["requires_human"] is False


class _ConfidentExcludeJudge(LLMJudge):
    name = "fake-exclude"

    def adjudicate(self, **kwargs):
        return JudgeVerdict(
            label="EXCLUDE", confidence=0.95, reasons=["fake"],
            disqualifying_evidence=[],
        )


def _force_uncertain(monkeypatch, paper_ids):
    import app.services.relevance_classifier as rc

    original = rc._classify_paper

    def wrapped(paper, *args, **kwargs):
        result = original(paper, *args, **kwargs)
        if paper.id in paper_ids:
            result.label, result.confidence = "UNCERTAIN", 0.55
        return result

    monkeypatch.setattr(rc, "_classify_paper", wrapped)


def test_judge_demotion_is_persisted_and_not_silently_screened_out(
    seeded_session, monkeypatch
):
    monkeypatch.setenv("PAS_LEARNED_CLASSIFIER", "0")
    uncertain = {"P002"}
    _force_uncertain(monkeypatch, uncertain)

    classify_all(seeded_session, judge=_ConfidentExcludeJudge())
    for pid in uncertain:
        cls = seeded_session.get(Paper, pid).classification
        # The judge verdict is persisted by the full re-run …
        assert cls.label == "EXCLUDE"
        assert cls.confidence == 0.95
        assert "+judge" in cls.model_version
        assert cls.model_override["from_label"] == "UNCERTAIN"
        assert cls.model_override["requires_human"] is True

    # … but a confident EXCLUDE produced by a model override stays reviewable.
    apply_staged_screening(seeded_session)
    for pid in uncertain:
        cls = seeded_session.get(Paper, pid).classification
        assert cls.screening_route == "UNCERTAIN_REVIEW"
        assert "crossed a decision tier" in cls.screening_reason

    refresh_queue(seeded_session)
    queued = {item.paper_id: item for item in list_queue(seeded_session, limit=500)}
    for pid in uncertain:
        assert pid in queued
        assert any("crossed a decision tier" in r for r in queued[pid].reasons)


def test_rules_only_exclude_still_screens_out(seeded_session):
    classify_all(seeded_session)
    cls = seeded_session.get(Paper, "P003").classification
    cls.label, cls.confidence, cls.model_override = "EXCLUDE", 0.95, None
    seeded_session.commit()
    apply_staged_screening(seeded_session)
    assert cls.screening_route == "SCREENED_OUT"


def test_learned_model_version_alone_no_longer_claims_an_override(seeded_session):
    classify_all(seeded_session)
    paper = seeded_session.get(Paper, "P002")
    cls = paper.classification
    cls.label, cls.model_version, cls.model_override = (
        "UNCERTAIN", "learned-v9", None
    )
    _, reasons = compute_priority(
        paper, cls, has_review=False, disqualifying_count=0
    )
    assert not any("override" in r for r in reasons)
