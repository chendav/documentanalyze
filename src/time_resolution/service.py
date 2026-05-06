from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from src.tables import clean_label
from src.utils import normalize_datetime


MONTH_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sep\.?|Sept\.?|Oct\.?|Nov\.?|Dec\.?)\s+\d{1,2},?\s+\d{4}",
    re.IGNORECASE,
)
QUARTER_RE = re.compile(r"\b(?:FY\s*)?(\d{4})\s*Q([1-4])\b|\bQ([1-4])\s*(\d{4})\b", re.IGNORECASE)
FY_RE = re.compile(r"\bFY\s*(\d{4})\b", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(20\d{2}|19\d{2})\b")
QUARTER_ENDED_RE = re.compile(r"\b(?:for\s+the\s+)?quarter\s+ended\s+(.+?)\b", re.IGNORECASE)
YEAR_ENDED_RE = re.compile(r"\b(?:for\s+the\s+)?year\s+ended\s+(.+?)\b", re.IGNORECASE)


@dataclass(slots=True)
class ResolvedTime:
    event_time: str | None
    event_time_precision: str
    event_time_source: str


def resolve_table_event_time(period_text: str | None, table_title: str | None = None, document_context: str | None = None, publish_time: str | None = None) -> ResolvedTime:
    for source_name, text in (("table_header", period_text), ("doc_context", table_title), ("doc_context", document_context)):
        resolved = _resolve_absolute_time(text, source_name)
        if resolved.event_time:
            return resolved
    return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")


def resolve_text_event_time(text: str | None, publish_time: str | None = None, document_context: str | None = None) -> ResolvedTime:
    for source_name, candidate in (("explicit", text), ("doc_context", document_context)):
        resolved = _resolve_absolute_time(candidate, source_name)
        if resolved.event_time:
            return resolved
    relative = resolve_relative_time(text, publish_time=publish_time, document_context=document_context)
    if relative.event_time:
        return relative
    return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")


def resolve_relative_time(text: str | None, publish_time: str | None = None, document_context: str | None = None) -> ResolvedTime:
    cleaned = clean_label(text).lower()
    anchor = _resolve_anchor_datetime(publish_time, document_context)
    if not cleaned or anchor is None:
        return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")

    if "last year" in cleaned:
        return ResolvedTime(event_time=f"{anchor.year - 1}-12-31T00:00:00Z", event_time_precision="year", event_time_source="relative")
    if "this quarter" in cleaned:
        return _quarter_end_resolution(anchor.year, ((anchor.month - 1) // 3) + 1, "relative")
    if "last quarter" in cleaned:
        quarter = ((anchor.month - 1) // 3) + 1
        year = anchor.year
        if quarter == 1:
            quarter = 4
            year -= 1
        else:
            quarter -= 1
        return _quarter_end_resolution(year, quarter, "relative")
    return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")


def _resolve_absolute_time(text: str | None, source: str) -> ResolvedTime:
    cleaned = clean_label(text)
    if not cleaned:
        return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")

    month_match = MONTH_DATE_RE.search(cleaned)
    if month_match:
        event_time = _month_date_to_iso(month_match.group(0))
        return ResolvedTime(event_time=event_time, event_time_precision="day", event_time_source=source)

    quarter_match = QUARTER_RE.search(cleaned)
    if quarter_match:
        year = int(quarter_match.group(1) or quarter_match.group(4))
        quarter = int(quarter_match.group(2) or quarter_match.group(3))
        return _quarter_end_resolution(year, quarter, source)

    fy_match = FY_RE.search(cleaned)
    if fy_match:
        year = int(fy_match.group(1))
        return ResolvedTime(event_time=f"{year}-12-31T00:00:00Z", event_time_precision="year", event_time_source=source)

    year_ended = YEAR_ENDED_RE.search(cleaned)
    if year_ended:
        month_match = MONTH_DATE_RE.search(year_ended.group(1))
        if month_match:
            return ResolvedTime(event_time=_month_date_to_iso(month_match.group(0)), event_time_precision="day", event_time_source=source)

    quarter_ended = QUARTER_ENDED_RE.search(cleaned)
    if quarter_ended:
        month_match = MONTH_DATE_RE.search(quarter_ended.group(1))
        if month_match:
            return ResolvedTime(event_time=_month_date_to_iso(month_match.group(0)), event_time_precision="day", event_time_source=source)

    year_match = YEAR_RE.fullmatch(cleaned)
    if year_match:
        year = int(year_match.group(1))
        return ResolvedTime(event_time=f"{year}-12-31T00:00:00Z", event_time_precision="year", event_time_source=source)

    return ResolvedTime(event_time=None, event_time_precision="unknown", event_time_source="unresolved")


def _month_date_to_iso(text: str) -> str:
    normalized = text.replace(",", "").replace(".", "")
    for fmt in ("%B %d %Y", "%b %d %Y"):
        try:
            dt = datetime.strptime(normalized, fmt).replace(tzinfo=UTC)
            return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
        except ValueError:
            continue
    raise ValueError(f"Unsupported month date format: {text}")


def _quarter_end_resolution(year: int, quarter: int, source: str) -> ResolvedTime:
    quarter_month = quarter * 3
    month_end = calendar.monthrange(year, quarter_month)[1]
    return ResolvedTime(
        event_time=f"{year:04d}-{quarter_month:02d}-{month_end:02d}T00:00:00Z",
        event_time_precision="quarter",
        event_time_source=source,
    )


def _resolve_anchor_datetime(publish_time: str | None, document_context: str | None) -> datetime | None:
    normalized_publish_time = normalize_datetime(publish_time)
    if normalized_publish_time:
        return datetime.fromisoformat(normalized_publish_time.replace("Z", "+00:00"))
    doc_context_resolution = _resolve_absolute_time(document_context, "doc_context")
    if doc_context_resolution.event_time:
        return datetime.fromisoformat(doc_context_resolution.event_time.replace("Z", "+00:00"))
    return None
