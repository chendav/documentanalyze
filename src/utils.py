from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4


def utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def normalize_datetime(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    else:
        dt = dt.astimezone(UTC)
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def make_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def infer_filing_type(*parts: str | None) -> str | None:
    text = " ".join(part or "" for part in parts).lower()
    text = re.sub(r"[_-]+", " ", text)
    if not text.strip():
        return None
    if any(marker in text for marker in ("10-k", "10k", "annual report", "form 20-f", "year ended")):
        return "annual_report"
    if any(marker in text for marker in ("10-q", "10q", "quarterly report", "quarter ended", "three months ended", "q1", "q2", "q3", "q4")):
        return "quarterly_report"
    if any(marker in text for marker in ("earnings release", "results release", "press release")):
        return "earnings_release"
    if any(marker in text for marker in ("announcement", "8-k", "current report")):
        return "company_announcement"
    return None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_vector(text: str, dim: int) -> list[float]:
    values: list[float] = []
    material = hashlib.sha256(text.encode("utf-8")).digest()
    while len(values) < dim:
        for byte in material:
            values.append(round(byte / 255.0, 6))
            if len(values) == dim:
                break
        material = hashlib.sha256(material).digest()
    return values


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def load_json(data: str | None) -> Any:
    if not data:
        return None
    return json.loads(data)


def copy_raw_file(source: Path, target_dir: Path, target_name: str) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / target_name
    shutil.copy2(source, target_path)
    return target_path


def slugify_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")
    return base or "file"
