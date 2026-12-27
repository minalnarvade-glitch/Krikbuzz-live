"""Shared in-memory cooldown & sanitized error guard for Gemini API callers.

Prevents repeated failing HTTP requests across ball commentary, real-match
commentary, chat moderation, and Ask the Match when Gemini returns auth errors,
model errors, quota limits, timeouts, or outages.

Never logs API keys, query parameters, or full URLs.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from typing import Any, Optional

import httpx

logger = logging.getLogger("krikbuzz.gemini")

_FENCED_BLOCK_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.I)
_META_PREFIX_RE = re.compile(
    r"^(?:sure[,!.]?|here(?:'s| is)\b|certainly[,!.]?|as an ai\b|i cannot\b|sorry[,!.]?)",
    re.I,
)


def extract_gemini_finish_reason(body: Any) -> Optional[str]:
    """Return sanitized finishReason string (e.g. STOP, MAX_TOKENS, SAFETY) if present."""
    if not isinstance(body, dict):
        return None
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return None
    fr = candidates[0].get("finishReason")
    return str(fr).strip() if fr else None


def extract_gemini_text(body: Any) -> Optional[str]:
    """Extract concatenated non-thought text from Gemini generateContent response JSON."""
    if not isinstance(body, dict):
        return None
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        return None
    content = candidates[0].get("content")
    if not isinstance(content, dict):
        return None
    parts = content.get("parts")
    if not isinstance(parts, list) or not parts:
        return None

    chunks: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            continue
        txt = part.get("text")
        if isinstance(txt, str) and txt.strip():
            chunks.append(txt.strip())

    if not chunks:
        return None
    return "\n".join(chunks).strip()


def extract_gemini_json(raw_text: str) -> Optional[dict[str, Any]]:
    """Parse JSON dict from direct JSON, Markdown-fenced JSON, or prose-wrapped JSON."""
    text = (raw_text or "").strip()
    if not text:
        return None

    candidates: list[str] = [text]
    for match in _FENCED_BLOCK_RE.finditer(text):
        inner = match.group(1).strip()
        if inner:
            candidates.append(inner)
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(text[first_brace : last_brace + 1].strip())

    for cand in candidates:
        try:
            parsed = json.loads(cand)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def parse_gemini_commentary_response(body: Any, *, allow_plain_text: bool = True) -> Optional[str]:
    """Extract validated commentary string from JSON, fenced JSON, or clean plain text.

    Never accepts truncated/malformed JSON fragments or meta chatter; callers still run
    strict match-fact grounding validation before persisting or broadcasting.
    """
    raw = extract_gemini_text(body)
    if not raw:
        fr = extract_gemini_finish_reason(body)
        if fr:
            logger.debug("Gemini commentary empty text finishReason=%s", fr)
        return None

    parsed = extract_gemini_json(raw)
    if parsed is not None:
        val = parsed.get("commentary")
        if isinstance(val, str) and val.strip():
            return val.strip()
        return None

    if not allow_plain_text:
        return None

    # Reject truncated/malformed JSON fragments (never treat broken JSON as commentary)
    cleaned = raw.strip()
    fenced = _FENCED_BLOCK_RE.search(cleaned)
    if fenced:
        cleaned = fenced.group(1).strip()
    if (
        cleaned.startswith(("{", "[", "```"))
        or cleaned.endswith("}")
        or re.search(r'"commentary"\s*:', cleaned, re.I)
        or "{" in cleaned
    ):
        logger.debug(
            "Gemini commentary rejected malformed JSON fragment finishReason=%s len=%d",
            extract_gemini_finish_reason(body) or "unknown",
            len(raw),
        )
        return None

    single = re.sub(r"\s+", " ", cleaned).strip("\"'` ")
    if len(single) < 8 or _META_PREFIX_RE.search(single):
        return None
    return single

_DEFAULT_TRANSIENT_BASE_SECONDS = 30
_DEFAULT_TRANSIENT_MAX_SECONDS = 300
_QUOTA_COOLDOWN_SECONDS = 120
_AUTH_OR_MODEL_COOLDOWN_SECONDS = 300

_state: dict[str, object] = {
    "retry_at": 0.0,
    "failures": 0,
    "reason": None,
}


def reset_gemini_cooldown() -> None:
    """Clear cooldown state (used by tests and after config changes)."""
    _state["retry_at"] = 0.0
    _state["failures"] = 0
    _state["reason"] = None


def is_gemini_cooling_down() -> tuple[bool, Optional[str], Optional[int]]:
    """Return `(cooling_down, reason, retry_after_seconds)`."""
    retry_at = float(_state["retry_at"] or 0.0)
    if retry_at <= 0.0:
        return False, None, None
    rem = retry_at - time.monotonic()
    if rem <= 0:
        # Preserve `failures` so consecutive 503/timeout failures after cooldown actually escalate backoff.
        _state["retry_at"] = 0.0
        _state["reason"] = None
        return False, None, None
    reason = str(_state["reason"]) if _state["reason"] else "cooldown"
    return True, reason, max(1, int(math.ceil(rem)))


def record_gemini_success() -> None:
    if _state["failures"] or _state["retry_at"]:
        reset_gemini_cooldown()


def record_gemini_failure(exc: Exception, *, caller: str = "gemini") -> tuple[str, int]:
    """Record a sanitized Gemini failure and return `(reason_code, cooldown_seconds)`."""
    failures = int(_state["failures"] or 0) + 1
    _state["failures"] = failures

    if isinstance(exc, httpx.TimeoutException):
        reason = "timeout"
        delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))
    elif isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            reason = f"auth_http_{code}"
            delay = _AUTH_OR_MODEL_COOLDOWN_SECONDS
        elif code == 404:
            reason = "model_not_found_http_404"
            delay = _AUTH_OR_MODEL_COOLDOWN_SECONDS
        elif code == 400:
            reason = "bad_request_or_invalid_key_http_400"
            delay = _AUTH_OR_MODEL_COOLDOWN_SECONDS
        elif code == 429:
            reason = "quota_http_429"
            delay = _QUOTA_COOLDOWN_SECONDS
        elif code == 503:
            reason = "unavailable_http_503"
            delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))
        elif code in (500, 502, 504):
            reason = f"server_http_{code}"
            delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))
        else:
            reason = f"http_{code}"
            delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))
    elif isinstance(exc, httpx.HTTPError):
        reason = f"network_{type(exc).__name__}"
        delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))
    else:
        reason = type(exc).__name__
        delay = min(_DEFAULT_TRANSIENT_MAX_SECONDS, _DEFAULT_TRANSIENT_BASE_SECONDS * (2 ** min(failures - 1, 5)))

    _state["retry_at"] = time.monotonic() + delay
    _state["reason"] = reason
    logger.warning(
        "Gemini call failed caller=%s reason=%s cooldown=%ss; using deterministic fallback",
        caller,
        reason,
        delay,
    )
    return reason, delay
