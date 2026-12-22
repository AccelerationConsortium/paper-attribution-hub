"""Zero Trust AI Gateway for PAS.

Mediates all LLM calls (Amazon Bedrock via IAM SigV4, Kimi, Anthropic) through:
  1. Deterministic credential / secret leak blocking (always on, zero cost)
  2. Per-actor daily token budget enforcement (prevents Wallet Exhaustion / DoW)
  3. Amazon Bedrock Guardrails (ApplyGuardrail API) for input & output screening
  4. Structured CloudWatch-ready AI_SECURITY_EVENT audit logging (never logs raw secrets/prompts)
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("pas.ai_security")

_PLACEHOLDER_KEYS = frozenset({
    "placeholder",
    "replace-me",
    "changeme",
    "not-configured",
})

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("anthropic_api_key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
)


class AIGuardrailBlockedError(RuntimeError):
    """Raised when an AI input or output is blocked by security policy."""


class AITokenBudgetExceededError(RuntimeError):
    """Raised when an actor exceeds their daily AI token budget."""


@dataclass
class GatewayResult:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    guardrail_action: str = "NONE"


def configured_key(value: str | None) -> str | None:
    normalized = (value or "").strip()
    if not normalized or normalized.casefold() in _PLACEHOLDER_KEYS:
        return None
    return normalized


def _prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def emit_ai_security_event(
    action: str,
    *,
    actor_id: str = "system",
    route: str = "internal",
    provider: str = "none",
    model: str = "",
    prompt_hash: str = "",
    tokens: int = 0,
    reason: str = "",
) -> None:
    """Emit a structured JSON log line matched by CloudWatch Metric Filters."""
    payload = {
        "event": "AI_SECURITY_EVENT",
        "ts": int(time.time()),
        "action": action,
        "actor_id": actor_id,
        "route": route,
        "provider": provider,
        "model": model,
        "prompt_hash": prompt_hash,
        "tokens": tokens,
        "reason": reason,
    }
    logger.warning(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _scan_local_secrets(text: str) -> str | None:
    """Return the matched secret type if credential material is found."""
    for name, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            return name
    return None


class _DailyTokenBudget:
    """Reserve before inference, reconcile against provider usage on the same UTC day."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._usage: dict[str, int] = {}

    def adjust(self, key: str, delta: int, limit: int | None = None) -> None:
        from app.config import settings

        if limit is not None and delta > limit:
            raise AITokenBudgetExceededError("Daily AI token budget exceeded.")
        if settings.ai_budget_table:
            import boto3

            client = boto3.client("dynamodb", region_name=settings.aws_region)
            values = {":delta": {"N": str(delta)}, ":ttl": {"N": str(int(time.time()) + 172800)}}
            condition = {}
            if limit is not None:
                values[":remaining"] = {"N": str(limit - delta)}
                condition["ConditionExpression"] = "attribute_not_exists(tokens_used) OR tokens_used <= :remaining"
            try:
                client.update_item(
                    TableName=settings.ai_budget_table,
                    Key={"actor_day": {"S": key}},
                    UpdateExpression="SET expires_at = :ttl ADD tokens_used :delta",
                    ExpressionAttributeValues=values,
                    **condition,
                )
            except client.exceptions.ConditionalCheckFailedException as exc:
                raise AITokenBudgetExceededError("Daily AI token budget exceeded.") from exc
            return

        with self._lock:
            total = self._usage.get(key, 0) + delta
            if limit is not None and total > limit:
                raise AITokenBudgetExceededError("Daily AI token budget exceeded.")
            if len(self._usage) > 2048:
                today = datetime.now(timezone.utc).date().isoformat()
                self._usage = {k: v for k, v in self._usage.items() if k.startswith(today)}
            self._usage[key] = total

    def reset(self) -> None:
        with self._lock:
            self._usage.clear()


_token_budget = _DailyTokenBudget()


def reset_token_budget() -> None:
    """Reset in-memory token counters (for tests)."""
    _token_budget.reset()


def _get_bedrock_runtime_client(region_name: str):
    import boto3

    return boto3.client("bedrock-runtime", region_name=region_name)


def apply_bedrock_guardrail(
    text: str,
    *,
    source: str,
    actor_id: str = "system",
    route: str = "internal",
    provider: str = "none",
    grounding_source: str | None = None,
    grounding_query: str | None = None,
    bedrock_client: Any | None = None,
) -> tuple[str, str]:
    """Screen text through local secret rules and (when configured) Bedrock Guardrails.

    Returns ``(safe_text, action)`` where action is ``"NONE"`` or ``"ANONYMIZED"``.
    Raises ``AIGuardrailBlockedError`` if blocked or if fail-closed triggers on error.
    """
    from app.config import settings

    p_hash = _prompt_hash(text)

    # 1. Deterministic local secret screening (always active, zero cost)
    secret_hit = _scan_local_secrets(text)
    if secret_hit:
        emit_ai_security_event(
            "guardrail_blocked",
            actor_id=actor_id,
            route=route,
            provider=provider,
            prompt_hash=p_hash,
            reason=f"local_secret_detected:{secret_hit}:{source.lower()}",
        )
        raise AIGuardrailBlockedError(
            f"Blocked {source.lower()} containing sensitive credential pattern."
        )

    guardrail_id = (settings.bedrock_guardrail_id or "").strip()
    if not guardrail_id:
        return text, "NONE"

    content: list[dict[str, Any]] = [{"text": {"text": text}}]
    if (
        source == "OUTPUT"
        and settings.bedrock_guardrail_grounding_enabled
        and grounding_source
    ):
        content.append(
            {
                "text": {
                    "text": grounding_source[:15000],
                    "qualifiers": ["grounding_source"],
                }
            }
        )
        if grounding_query:
            content.append(
                {
                    "text": {
                        "text": grounding_query[:2000],
                        "qualifiers": ["query"],
                    }
                }
            )

    try:
        client = bedrock_client or _get_bedrock_runtime_client(settings.aws_region)
        resp = client.apply_guardrail(
            guardrailIdentifier=guardrail_id,
            guardrailVersion=settings.bedrock_guardrail_version or "DRAFT",
            source=source,
            content=content,
        )
    except Exception as exc:
        if settings.ai_guardrail_fail_closed:
            emit_ai_security_event(
                "guardrail_blocked",
                actor_id=actor_id,
                route=route,
                provider=provider,
                prompt_hash=p_hash,
                reason=f"guardrail_error_fail_closed:{type(exc).__name__}",
            )
            raise AIGuardrailBlockedError(
                "AI Guardrail check failed and fail-closed policy is enabled."
            ) from exc
        logger.warning("Bedrock guardrail error (fail-open): %s", type(exc).__name__)
        return text, "ERROR_BYPASSED"

    action = resp.get("action", "NONE")
    if action == "GUARDRAIL_INTERVENED":
        outputs = resp.get("outputs") or []
        replacement = "".join(o.get("text", "") for o in outputs if isinstance(o, dict))
        # Distinguish anonymization from hard block via assessments
        assessments = resp.get("assessments") or []
        anonymized_only = bool(replacement) and _is_anonymization_only(assessments)
        if anonymized_only:
            emit_ai_security_event(
                "guardrail_anonymized",
                actor_id=actor_id,
                route=route,
                provider=provider,
                prompt_hash=p_hash,
                reason=f"pii_anonymized:{source.lower()}",
            )
            return replacement, "ANONYMIZED"

        emit_ai_security_event(
            "guardrail_blocked",
            actor_id=actor_id,
            route=route,
            provider=provider,
            prompt_hash=p_hash,
            reason=f"bedrock_guardrail_intervened:{source.lower()}",
        )
        raise AIGuardrailBlockedError(
            replacement or "Request blocked by PAS AI security policy."
        )

    return text, "NONE"


def _is_anonymization_only(assessments: list[dict[str, Any]]) -> bool:
    """Return True if all guardrail interventions were ANONYMIZED (no BLOCKED)."""
    saw_anonymized = False
    for item in assessments:
        if not isinstance(item, dict):
            continue
        content_policy = item.get("contentPolicy") or {}
        for filt in content_policy.get("filters") or []:
            if filt.get("action") == "BLOCKED":
                return False
        topic_policy = item.get("topicPolicy") or {}
        for topic in topic_policy.get("topics") or []:
            if topic.get("action") == "BLOCKED":
                return False
        grounding = item.get("contextualGroundingPolicy") or {}
        for filt in grounding.get("filters") or []:
            if filt.get("action") == "BLOCKED":
                return False
        sensitive = item.get("sensitiveInformationPolicy") or {}
        for ent in sensitive.get("piiEntities") or []:
            if ent.get("action") == "BLOCKED":
                return False
            if ent.get("action") == "ANONYMIZED":
                saw_anonymized = True
        for rx in sensitive.get("regexes") or []:
            if rx.get("action") == "BLOCKED":
                return False
            if rx.get("action") == "ANONYMIZED":
                saw_anonymized = True
    return saw_anonymized


def resolve_provider(preferred: str | None = None) -> str:
    """Resolve active LLM provider: bedrock | kimi | anthropic | none."""
    from app.config import settings

    provider = (preferred or settings.llm_provider or "auto").strip().lower()
    kimi_key = configured_key(settings.kimi_api_key)
    anthropic_key = configured_key(settings.anthropic_api_key)

    if provider == "auto":
        if settings.bedrock_enabled:
            return "bedrock"
        if kimi_key:
            return "kimi"
        if anthropic_key:
            return "anthropic"
        return "none"

    if provider == "bedrock":
        return "bedrock"
    if provider == "kimi" and kimi_key:
        return "kimi"
    if provider == "anthropic" and anthropic_key:
        return "anthropic"
    return "none"


def invoke_llm(
    *,
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 1024,
    temperature: float = 0.0,
    timeout: float = 15.0,
    actor_id: str = "system",
    route: str = "internal",
    preferred_provider: str | None = None,
    model_override: str | None = None,
    grounding_source: str | None = None,
    grounding_query: str | None = None,
    bedrock_client: Any | None = None,
) -> GatewayResult | None:
    """Invoke the configured LLM through Zero Trust controls.

    Returns ``None`` if no provider is configured.
    Raises ``AIGuardrailBlockedError`` or ``AITokenBudgetExceededError`` on policy violation.
    """
    from app.config import settings

    provider = resolve_provider(preferred_provider)
    if provider == "none":
        return None

    # Screen before reserving so local rejections do not consume inference quota.
    if _scan_local_secrets(system_prompt):
        apply_bedrock_guardrail(system_prompt, source="INPUT", actor_id=actor_id, route=route, provider=provider)
    safe_user_prompt, in_action = apply_bedrock_guardrail(
        user_prompt, source="INPUT", actor_id=actor_id, route=route, provider=provider,
        bedrock_client=bedrock_client,
    )
    budget = settings.ai_daily_token_budget_per_user
    key = f"{datetime.now(timezone.utc).date().isoformat()}:{actor_id}"
    est_tokens = len(system_prompt.encode()) + len(safe_user_prompt.encode()) + max_tokens + 32
    try:
        if budget > 0:
            _token_budget.adjust(key, est_tokens, budget)
    except AITokenBudgetExceededError:
        emit_ai_security_event(
            "token_budget_exceeded",
            actor_id=actor_id,
            route=route,
            provider=provider,
            prompt_hash=_prompt_hash(user_prompt),
            tokens=est_tokens,
            reason="daily_budget_exceeded",
        )
        raise

    # Keep the reservation on ambiguous upstream failures to avoid double spending.
    text = ""
    model_used = ""
    in_tokens = 0
    out_tokens = 0

    if provider == "bedrock":
        model_used = model_override or settings.bedrock_model_id
        client = bedrock_client or _get_bedrock_runtime_client(settings.aws_region)
        converse_kwargs: dict[str, Any] = {
            "modelId": model_used,
            "messages": [{"role": "user", "content": [{"text": safe_user_prompt}]}],
            "inferenceConfig": {
                "maxTokens": max_tokens,
                "temperature": temperature,
            },
        }
        if system_prompt:
            converse_kwargs["system"] = [{"text": system_prompt}]
        resp = client.converse(**converse_kwargs)
        blocks = resp.get("output", {}).get("message", {}).get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        usage = resp.get("usage") or {}
        in_tokens = int(usage.get("inputTokens", 0))
        out_tokens = int(usage.get("outputTokens", 0))

    elif provider == "kimi":
        import openai

        model_used = model_override or settings.kimi_model
        client = openai.OpenAI(
            api_key=configured_key(settings.kimi_api_key),
            base_url=settings.kimi_base_url,
            timeout=timeout,
            max_retries=0,
        )
        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": safe_user_prompt})
        resp = client.chat.completions.create(
            model=model_used,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        text = (resp.choices[0].message.content or "") if resp.choices else ""
        usage = getattr(resp, "usage", None)
        if usage is not None:
            in_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            out_tokens = int(getattr(usage, "completion_tokens", 0) or 0)

    elif provider == "anthropic":
        import anthropic

        model_used = model_override or "claude-sonnet-4-6"
        client = anthropic.Anthropic(
            api_key=configured_key(settings.anthropic_api_key),
            timeout=timeout,
            max_retries=0,
        )
        kwargs: dict[str, Any] = {
            "model": model_used,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [{"role": "user", "content": safe_user_prompt}],
        }
        if system_prompt:
            kwargs["system"] = system_prompt
        resp = client.messages.create(**kwargs)
        chunks = [
            b.text for b in (resp.content or []) if getattr(b, "type", None) == "text"
        ]
        text = "".join(chunks)
        usage = getattr(resp, "usage", None)
        if usage is not None:
            in_tokens = int(getattr(usage, "input_tokens", 0) or 0)
            out_tokens = int(getattr(usage, "output_tokens", 0) or 0)

    if budget > 0 and in_tokens + out_tokens:
        _token_budget.adjust(key, in_tokens + out_tokens - est_tokens)

    # Post-call output screening
    safe_output, out_action = apply_bedrock_guardrail(
        text,
        source="OUTPUT",
        actor_id=actor_id,
        route=route,
        provider=provider,
        grounding_source=grounding_source,
        grounding_query=grounding_query,
        bedrock_client=bedrock_client,
    )

    final_action = out_action if out_action != "NONE" else in_action
    return GatewayResult(
        text=safe_output,
        provider=provider,
        model=model_used,
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        guardrail_action=final_action,
    )
