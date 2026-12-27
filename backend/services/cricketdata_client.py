"""Backend-only CricketData (CricAPI v1) HTTP client.

Security & safety guarantees:
- Reads CRICKETDATA_API_KEY exclusively from environment via core.config.
- Never makes outbound requests unless CRICKETDATA_ENABLED=true AND key is configured.
- Strips every occurrence of `apikey` recursively from provider payloads before returning.
- Never logs or includes the API key or raw query URL in logs or exception messages.
- Never fabricates match data on errors, timeouts, or quota exhaustion.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from core.config import (
    get_cricketdata_api_key,
    get_cricketdata_base_url,
    get_cricketdata_timeout_seconds,
    is_cricketdata_enabled,
)

logger = logging.getLogger("krikbuzz.cricketdata")


class CricketDataError(Exception):
    """Base error for CricketData client failures (always sanitized)."""

    def __init__(self, message: str, code: str = "provider_error", status_code: int = 502):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class CricketDataDisabledError(CricketDataError):
    def __init__(self) -> None:
        super().__init__(
            "CricketData provider is disabled (CRICKETDATA_ENABLED=false).",
            code="provider_disabled",
            status_code=503,
        )


class CricketDataMissingKeyError(CricketDataError):
    def __init__(self) -> None:
        super().__init__(
            "CRICKETDATA_API_KEY is not configured on the backend.",
            code="missing_api_key",
            status_code=503,
        )


class CricketDataAuthError(CricketDataError):
    def __init__(self, message: str = "CricketData rejected the configured API key.") -> None:
        super().__init__(message, code="invalid_api_key", status_code=502)


class CricketDataQuotaError(CricketDataError):
    def __init__(self, message: str = "CricketData daily request quota reached.") -> None:
        super().__init__(message, code="quota_exhausted", status_code=429)


class CricketDataTimeoutError(CricketDataError):
    def __init__(self) -> None:
        super().__init__(
            "CricketData provider request timed out.",
            code="provider_timeout",
            status_code=504,
        )


class CricketDataInvalidResponseError(CricketDataError):
    def __init__(self, message: str = "CricketData returned an invalid response.") -> None:
        super().__init__(message, code="invalid_response", status_code=502)


class CricketDataUnavailableError(CricketDataError):
    def __init__(self, message: str = "Requested CricketData data is unavailable for this match.") -> None:
        super().__init__(message, code="data_unavailable", status_code=404)


def strip_apikey_recursive(value: Any) -> Any:
    """Recursively remove any `apikey` key (case-insensitive) from dicts/lists."""
    if isinstance(value, dict):
        return {
            k: strip_apikey_recursive(v)
            for k, v in value.items()
            if str(k).lower() != "apikey"
        }
    if isinstance(value, list):
        return [strip_apikey_recursive(item) for item in value]
    return value


def _classify_failure_reason(reason: str) -> CricketDataError:
    low = (reason or "").lower()
    if any(tok in low for tok in ("blocked", "limit", "hits", "quota", "rate")):
        return CricketDataQuotaError()
    if any(tok in low for tok in ("invalid apikey", "invalid api key", "apikey", "unauthorized", "forbidden")):
        return CricketDataAuthError()
    if any(tok in low for tok in ("not found", "no data", "unavailable", "not available")):
        return CricketDataUnavailableError()
    return CricketDataError("CricketData provider reported an error.", code="provider_failure", status_code=502)


class CricketDataClient:
    """Async client for CricketData v1 endpoints (`cricScore`, `currentMatches`, `matches`, `match_info`, `match_scorecard`)."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        enabled: Optional[bool] = None,
        timeout_seconds: Optional[float] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._enabled = enabled
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    def _resolve_config(self) -> tuple[str, str, float]:
        enabled = is_cricketdata_enabled() if self._enabled is None else self._enabled
        if not enabled:
            raise CricketDataDisabledError()

        api_key = get_cricketdata_api_key() if self._api_key is None else self._api_key.strip()
        if not api_key:
            raise CricketDataMissingKeyError()

        base_url = (get_cricketdata_base_url() if self._base_url is None else self._base_url).rstrip("/")
        timeout = (
            get_cricketdata_timeout_seconds()
            if self._timeout_seconds is None
            else max(1.0, float(self._timeout_seconds))
        )
        return base_url, api_key, timeout

    async def _get(self, endpoint: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        base_url, api_key, timeout = self._resolve_config()
        url = f"{base_url}/{endpoint.lstrip('/')}"
        query: dict[str, Any] = {"apikey": api_key}
        if params:
            query.update(params)

        try:
            async with httpx.AsyncClient(timeout=timeout, transport=self._transport) as client:
                response = await client.get(url, params=query, headers={"Accept": "application/json"})
        except httpx.TimeoutException:
            logger.warning("CricketData request timed out endpoint=%s", endpoint)
            raise CricketDataTimeoutError() from None
        except httpx.HTTPError as exc:
            logger.warning("CricketData network error endpoint=%s (%s)", endpoint, type(exc).__name__)
            raise CricketDataError(
                "Unable to reach CricketData provider.",
                code="provider_unreachable",
                status_code=502,
            ) from None

        if response.status_code == 429:
            logger.warning("CricketData HTTP 429 endpoint=%s", endpoint)
            raise CricketDataQuotaError()
        if response.status_code in (401, 403):
            logger.warning("CricketData HTTP %s endpoint=%s", response.status_code, endpoint)
            raise CricketDataAuthError()
        if response.status_code >= 500:
            logger.warning("CricketData HTTP %s endpoint=%s", response.status_code, endpoint)
            raise CricketDataError(
                "CricketData provider is temporarily unavailable.",
                code="provider_outage",
                status_code=502,
            )
        if response.status_code >= 400:
            logger.warning("CricketData HTTP %s endpoint=%s", response.status_code, endpoint)
            raise CricketDataError(
                "CricketData rejected the request.",
                code="provider_bad_request",
                status_code=502,
            )

        try:
            raw = response.json()
        except ValueError:
            logger.warning("CricketData malformed JSON endpoint=%s", endpoint)
            raise CricketDataInvalidResponseError() from None

        if not isinstance(raw, dict):
            logger.warning("CricketData unexpected JSON root endpoint=%s", endpoint)
            raise CricketDataInvalidResponseError()

        sanitized = strip_apikey_recursive(raw)
        status = str(sanitized.get("status") or "").strip().lower()
        if status != "success":
            reason = str(sanitized.get("reason") or "")
            logger.warning("CricketData failure envelope endpoint=%s status=%s", endpoint, status or "empty")
            raise _classify_failure_reason(reason)

        return sanitized

    async def cric_score(self) -> dict[str, Any]:
        """Fetch live, upcoming (+7d), and recent (-7d) fixtures via `GET /v1/cricScore`."""
        payload = await self._get("cricScore")
        data = payload.get("data")
        if data is None:
            payload["data"] = []
        elif not isinstance(data, list):
            raise CricketDataInvalidResponseError("Expected match list in cricScore response.")
        return payload

    async def current_matches(self, offset: int = 0) -> dict[str, Any]:
        payload = await self._get("currentMatches", {"offset": max(0, int(offset))})
        data = payload.get("data")
        if data is None:
            payload["data"] = []
        elif not isinstance(data, list):
            raise CricketDataInvalidResponseError("Expected match list in currentMatches response.")
        return payload

    async def matches(self, offset: int = 0) -> dict[str, Any]:
        payload = await self._get("matches", {"offset": max(0, int(offset))})
        data = payload.get("data")
        if data is None:
            payload["data"] = []
        elif not isinstance(data, list):
            raise CricketDataInvalidResponseError("Expected match list in matches response.")
        return payload

    async def match_info(self, external_id: str) -> dict[str, Any]:
        cleaned = (external_id or "").strip()
        if not cleaned:
            raise ValueError("external_id is required.")
        payload = await self._get("match_info", {"id": cleaned})
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CricketDataUnavailableError("Match info is unavailable for this match.")
        return payload

    async def match_scorecard(self, external_id: str) -> dict[str, Any]:
        cleaned = (external_id or "").strip()
        if not cleaned:
            raise ValueError("external_id is required.")
        payload = await self._get("match_scorecard", {"id": cleaned})
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CricketDataUnavailableError("Scorecard is unavailable for this match.")
        return payload
