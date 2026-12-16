"""Adjudication boundary for automatic label overrides.

The rules engine produces the first label. Two later stages may replace it:
the LLM judge (UNCERTAIN bucket only) and the learned classifier. A
replacement inside the same decision tier (CORE <-> RELATED, ADJACENT <->
EXCLUDE) is accepted automatically. A replacement that crosses a tier
(positive / uncertain / negative) is still applied, but it is recorded as
needing human confirmation, so a model can never silently move a paper out of
the human-review subset.
"""

from __future__ import annotations

from app.classification_labels import (
    LABEL_ADJACENT,
    LABEL_CORE,
    LABEL_EXCLUDE,
    LABEL_RELATED,
    LABEL_SDL_FIELD,
    LABEL_UNCERTAIN,
    normalize_classification_label,
)

TIER_POSITIVE = "positive"
TIER_UNCERTAIN = "uncertain"
TIER_NEGATIVE = "negative"

_TIERS = {
    LABEL_CORE: TIER_POSITIVE,
    LABEL_RELATED: TIER_POSITIVE,
    LABEL_SDL_FIELD: TIER_POSITIVE,
    LABEL_UNCERTAIN: TIER_UNCERTAIN,
    LABEL_ADJACENT: TIER_NEGATIVE,
    LABEL_EXCLUDE: TIER_NEGATIVE,
}
_TIER_RANK = {TIER_NEGATIVE: 0, TIER_UNCERTAIN: 1, TIER_POSITIVE: 2}

BOUNDARY_SAME_TIER = "same_tier"
BOUNDARY_PROMOTION = "promotion"
BOUNDARY_DEMOTION = "demotion"


def label_tier(label: object) -> str:
    """Unknown labels are treated as uncertain (never as a safe negative)."""
    return _TIERS.get(normalize_classification_label(label), TIER_UNCERTAIN)


def boundary_between(from_label: str, to_label: str) -> str:
    before = _TIER_RANK[label_tier(from_label)]
    after = _TIER_RANK[label_tier(to_label)]
    if after == before:
        return BOUNDARY_SAME_TIER
    return BOUNDARY_PROMOTION if after > before else BOUNDARY_DEMOTION


def record_override(
    current: dict | None,
    *,
    source: str,
    from_label: str,
    from_confidence: float,
    to_label: str,
    to_confidence: float,
) -> dict | None:
    """Return the cumulative override record after one more automatic stage.

    The record always compares the *original* rules label with the final
    label. If later stages return the paper to its original label, there is
    no override left to audit and ``None`` is returned.
    """
    if current is None:
        if from_label == to_label:
            return None
        origin_label, origin_conf, sources = from_label, from_confidence, []
    else:
        origin_label = current["from_label"]
        origin_conf = current["from_confidence"]
        sources = list(current["sources"])
    if source not in sources:
        sources.append(source)
    if to_label == origin_label:
        return None
    boundary = boundary_between(origin_label, to_label)
    return {
        "sources": sources,
        "from_label": origin_label,
        "from_confidence": round(float(origin_conf), 3),
        "to_label": to_label,
        "to_confidence": round(float(to_confidence), 3),
        "boundary": boundary,
        "requires_human": boundary != BOUNDARY_SAME_TIER,
    }


def requires_human(model_override: dict | None) -> bool:
    return bool(model_override and model_override.get("requires_human"))


def describe(model_override: dict) -> str:
    sources = "+".join(model_override.get("sources") or ["model"])
    return (
        f"{sources} override {model_override['from_label']} -> "
        f"{model_override['to_label']} ({model_override['boundary']})"
    )
