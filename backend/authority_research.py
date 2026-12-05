"""Bengaluru Authority Knowledge Base and Source-Backed Web Retrieval Layer."""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .config import DEFAULT_DATA_DIR

_DATA_DIR = Path(__file__).resolve().parent / "data"
_AUTHORITIES_PATH = _DATA_DIR / "bengaluru_authorities.json"
_SOURCES_PATH = _DATA_DIR / "bengaluru_sources.json"
_CACHE_PATH = DEFAULT_DATA_DIR / "authority_research_cache.json"

ALLOWED_OFFICIAL_HOSTS = {
    "www.bbmp.gov.in",
    "bbmp.gov.in",
    "gba.karnataka.gov.in",
    "nammabengaluru.org.in",
    "www.bwssb.gov.in",
    "bwssb.gov.in",
    "bwssb.karnataka.gov.in",
    "cms.bwssb.gov.in",
    "bescom.karnataka.gov.in",
    "nhai.gov.in",
    "www.bmrc.co.in",
    "bmrc.co.in",
    "kpwd.karnataka.gov.in",
    "www.krdcl.in",
    "krdcl.in",
    "www.bdakarnataka.in",
    "bdakarnataka.in",
    "mybmtc.karnataka.gov.in",
    "bmicapa.tpa.gov.in",
    "swr.indianrailways.gov.in",
    "karnataka.gov.in",
    "kgis.ksrsac.in",
    "ipgrs.karnataka.gov.in",
}

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


def _read_json(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def load_cache() -> dict:
    data = _read_json(_CACHE_PATH)
    return data if data is not None else {}


def save_cache(cache: dict) -> None:
    try:
        _CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    except OSError:
        pass


def load_authorities() -> list[dict]:
    data = _read_json(_AUTHORITIES_PATH)
    if not data or not isinstance(data.get("authorities"), list):
        return []
    cache = load_cache()
    records: list[dict] = []
    for item in data["authorities"]:
        if not isinstance(item, dict):
            continue
        record = dict(item)
        cached = cache.get(record.get("id", ""))
        if isinstance(cached, dict):
            record["live_retrieval"] = cached
            if cached.get("checked_date"):
                record["last_checked_date"] = cached["checked_date"]
        records.append(record)
    return records


def load_source_registry() -> list[dict]:
    data = _read_json(_SOURCES_PATH)
    if not data or not isinstance(data.get("sources"), list):
        return []
    return [item for item in data["sources"] if isinstance(item, dict)]


def is_allowlisted_official_url(url: Optional[str]) -> bool:
    if not url:
        return False
    parsed = urlparse(url)
    return parsed.scheme in {"https", "http"} and (parsed.hostname or "").lower() in ALLOWED_OFFICIAL_HOSTS


def fetch_official_source_status(url: str, timeout_seconds: float = 4.0) -> dict:
    """Perform a live HTTP check against an allowlisted official portal URL.

    Never claims live verification if the request fails, times out, or is blocked.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    today = now_iso[:10]
    if not is_allowlisted_official_url(url):
        return {
            "url": url,
            "retrieval_mode": "rejected_non_official_url",
            "reachable": False,
            "http_status": None,
            "retrieved_title": None,
            "checked_at": now_iso,
            "checked_date": today,
            "error": "URL host is not in the allowlisted official Bengaluru authority domains.",
        }

    req = Request(
        url,
        headers={
            "User-Agent": "CivicFix-Authority-Research/1.0 (public-grievance-routing)",
            "Accept": "text/html,application/xhtml+xml",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=timeout_seconds) as resp:
            status_code = getattr(resp, "status", 200)
            raw_bytes = resp.read(48_000)
            charset = resp.headers.get_content_charset() or "utf-8"
            text = raw_bytes.decode(charset, errors="replace")
            title_match = _TITLE_RE.search(text)
            title = (
                re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", title_match.group(1)))).strip()[:160]
                if title_match
                else None
            )
            return {
                "url": url,
                "retrieval_mode": "live_web_verified",
                "reachable": 200 <= status_code < 400,
                "http_status": status_code,
                "retrieved_title": title,
                "checked_at": now_iso,
                "checked_date": today,
                "error": None,
            }
    except HTTPError as exc:
        return {
            "url": url,
            "retrieval_mode": "live_fetch_http_error",
            "reachable": False,
            "http_status": exc.code,
            "retrieved_title": None,
            "checked_at": now_iso,
            "checked_date": today,
            "error": f"HTTP {exc.code}",
        }
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "url": url,
            "retrieval_mode": "cached_verified_kb",
            "reachable": False,
            "http_status": None,
            "retrieved_title": None,
            "checked_at": now_iso,
            "checked_date": today,
            "error": f"Live retrieval unavailable ({type(exc).__name__}); using stored KB record.",
        }


def research_authorities(
    authority_ids: Optional[list[str]] = None,
    *,
    live_web: bool = True,
) -> list[dict]:
    """Refresh/inspect Bengaluru authority records with optional live web retrieval."""
    authorities = load_authorities()
    target_set = set(authority_ids) if authority_ids else None
    cache = load_cache()
    results: list[dict] = []

    for record in authorities:
        aid = record.get("id", "")
        if target_set is not None and aid not in target_set:
            continue
        url = record.get("source_url")
        if live_web and url:
            live = fetch_official_source_status(url)
            cache[aid] = live
            record["live_retrieval"] = live
            if live.get("reachable"):
                record["last_checked_date"] = live["checked_date"]
        results.append(record)

    if live_web:
        save_cache(cache)
    return results
