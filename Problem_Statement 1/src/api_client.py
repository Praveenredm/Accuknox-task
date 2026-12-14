"""HTTP REST API client with retries, timeouts, and local cache fallback."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class FetchResult:
    """Container holding fetched JSON payload and provenance metadata."""

    payload: Any
    source: str
    used_fallback: bool
    error_detail: str | None = None


def fetch_json_with_fallback(
    url: str,
    fallback_path: Path | None = None,
    *,
    timeout_seconds: float = 15.0,
    max_retries: int = 2,
    force_offline: bool = False,
) -> FetchResult:
    """
    Fetch JSON from an external REST endpoint with bounded retries.

    If `force_offline` is True or all network attempts fail and `fallback_path` exists,
    loads the cached JSON snapshot so pipelines remain reproducible offline.
    """
    if force_offline:
        if fallback_path and fallback_path.exists():
            payload = json.loads(fallback_path.read_text(encoding="utf-8"))
            return FetchResult(
                payload=payload,
                source=str(fallback_path),
                used_fallback=True,
                error_detail="Offline mode requested.",
            )
        raise RuntimeError("Offline mode requested, but no cache file was provided.")

    last_error: str | None = None
    headers = {
        "User-Agent": "InternDataPipeline/1.0 (+https://openlibrary.org)",
        "Accept": "application/json",
    }

    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                if resp.status < 200 or resp.status >= 300:
                    raise urllib.error.HTTPError(
                        url, resp.status, f"Unexpected HTTP status {resp.status}", resp.headers, None
                    )
                raw = resp.read().decode("utf-8")
                payload = json.loads(raw)
                if fallback_path is not None:
                    fallback_path.parent.mkdir(parents=True, exist_ok=True)
                    fallback_path.write_text(raw, encoding="utf-8")
                return FetchResult(payload=payload, source=url, used_fallback=False)
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if attempt < max_retries:
                time.sleep(0.5 * (2**attempt))

    if fallback_path and fallback_path.exists():
        payload = json.loads(fallback_path.read_text(encoding="utf-8"))
        return FetchResult(
            payload=payload,
            source=str(fallback_path),
            used_fallback=True,
            error_detail=last_error,
        )

    raise RuntimeError(f"Failed to fetch JSON from {url}: {last_error}")
