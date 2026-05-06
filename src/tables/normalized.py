from __future__ import annotations

import re
from typing import Any

from .rules import (
    clean_label,
    extract_period_label,
    extract_rollforward_phase,
    extract_value_measure_label,
    initial_section_stack,
    parse_numeric_cell,
    normalize_anchor_year_value,
    strip_leading_period_context,
    update_section_stack,
)
from .semantics import DEFAULT_COLUMN_SEMANTIC_CLASSIFIER, DEFAULT_ROW_SEMANTIC_CLASSIFIER


NOTE_ROW_MARKERS = (
    "note ",
    "notes ",
    "source:",
    "see note",
    "see notes",
    "see accompanying",
    "unaudited",
    "footnote",
    "commitments and contingencies",
)
GENERIC_ROW_HEADER_LABELS = {
    "metric",
    "metrics",
    "item",
    "items",
    "instrument",
    "instruments",
    "name",
    "names",
    "description",
    "descriptions",
    "account",
    "accounts",
}
CURRENCY_ONLY_RE = re.compile(r"^[\s$()\-]+$")
PERCENT_VALUE_RE = re.compile(r"^\(?\s*[-+]?\d[\d,]*(?:\.\d+)?\s*%\s*\)?$")


def build_normalized_table(
    table_title: str,
    column_headers: list[str],
    header_rows: list[list[str]],
    rows: list[list[str]],
    footnotes: list[str],
    document_context: str,
) -> dict[str, Any]:
    normalized_title = clean_label(table_title)
    section_stack = initial_section_stack(column_headers, normalized_title)
    if len(section_stack) == 1 and section_stack[0].strip().lower() in GENERIC_ROW_HEADER_LABELS:
        section_stack = []
    normalized_rows: list[dict[str, Any]] = []
    anchor_rows, working_rows = _split_leading_period_anchor_rows(rows)
    table_period_hint = _derive_table_period_hint(column_headers, header_rows, anchor_rows, normalized_title)
    value_columns = _build_value_columns(column_headers, header_rows, anchor_rows, working_rows)
    value_column_map = {column["column_index"]: column for column in value_columns}
    table_semantics = _classify_table_semantics(normalized_title, column_headers, working_rows)

    pending_label: str | None = None
    for row_index, row in enumerate(working_rows):
        row_header = clean_label(row[0] if row else "")
        value_cells = [(value, parse_numeric_cell(value)) for value in row[1:]]
        numeric_cells = [parsed for _, parsed in value_cells]
        non_header_cells = [clean_label(value) for value, _ in value_cells if clean_label(value)]

        if not any(cell for cell in row_header.split()) and all(value is None for value in numeric_cells):
            normalized_rows.append(
                {
                    "row_index": row_index,
                    "row_type": "empty",
                    "row_header": "",
                    "section_path": list(section_stack),
                    "rollforward_phase": None,
                    "values": [],
                }
            )
            continue

        if all(value is None for value in numeric_cells):
            row_type = _classify_non_numeric_row(row_header, non_header_cells)
            if row_header and row_type == "section":
                section_stack = update_section_stack(section_stack, row_header)
                pending_label = row_header if not row_header.endswith(":") else None
            else:
                pending_label = None
            normalized_rows.append(
                {
                    "row_index": row_index,
                    "row_type": row_type,
                    "row_header": row_header,
                    "section_path": list(section_stack),
                    "rollforward_phase": extract_rollforward_phase(row_header),
                    "values": [],
                }
            )
            continue

        effective_row_header = row_header or pending_label or ""
        if not effective_row_header:
            normalized_rows.append(
                {
                    "row_index": row_index,
                    "row_type": "data",
                    "row_header": "",
                    "section_path": list(section_stack),
                    "rollforward_phase": None,
                    "values": [],
                }
            )
            continue
        pending_label = effective_row_header
        row_type = _classify_numeric_row(effective_row_header)
        value_entries = []
        for cell_position, (raw_value, numeric_value) in enumerate(value_cells, start=1):
            if numeric_value is None:
                continue
            column_profile = value_column_map.get(cell_position)
            header = column_profile["header"] if column_profile else None
            semantic_type = column_profile["semantic_type"] if column_profile else "measure_value"
            measure_label = column_profile.get("measure_label") if column_profile else None
            if not measure_label:
                measure_label = _resolve_measure_label_from_adjacent_currency_split(cell_position, value_cells, value_column_map)
            value_entries.append(
                {
                    "column_index": cell_position,
                    "header": header,
                    "period": (
                        column_profile["period"]
                        if column_profile and column_profile.get("period")
                        else extract_period_label(header) or table_period_hint
                    ),
                    "measure_label": measure_label,
                    "semantic_type": semantic_type,
                    "raw_value": raw_value,
                    "numeric_value": numeric_value,
                }
            )

        normalized_rows.append(
            {
                "row_index": row_index,
                "row_type": row_type,
                "row_header": effective_row_header,
                "section_path": list(section_stack),
                "rollforward_phase": extract_rollforward_phase(effective_row_header),
                "values": value_entries,
            }
        )

    return {
        "table_title": normalized_title,
        "table_semantics": table_semantics,
        "document_context": document_context,
        "column_headers": column_headers,
        "header_rows": header_rows,
        "footnotes": footnotes,
        "table_period_hint": table_period_hint,
        "value_columns": value_columns,
        "rows": normalized_rows,
    }


def _classify_non_numeric_row(row_header: str, non_header_cells: list[str]) -> str:
    return DEFAULT_ROW_SEMANTIC_CLASSIFIER.classify_non_numeric(row_header, non_header_cells)


def _classify_numeric_row(row_header: str) -> str:
    return DEFAULT_ROW_SEMANTIC_CLASSIFIER.classify_numeric(row_header)


def _build_value_columns(
    column_headers: list[str],
    header_rows: list[list[str]],
    anchor_rows: list[list[str]],
    rows: list[list[str]],
) -> list[dict[str, Any]]:
    effective_headers = _build_effective_headers(column_headers, header_rows, anchor_rows, rows)
    anchor_period_overrides = _build_anchor_period_overrides(effective_headers, anchor_rows, rows)
    profiles: list[dict[str, Any]] = []
    for index, header in enumerate(effective_headers[1:], start=1):
        cleaned_header = clean_label(header)
        period_override = anchor_period_overrides.get(index)
        column_cells = [row[index] for row in rows if len(row) > index]
        measure_label = extract_value_measure_label(cleaned_header)
        semantic_header = cleaned_header or period_override or ""
        semantic_type = _classify_value_column(semantic_header, measure_label, column_cells)
        profiles.append(
            {
                "column_index": index,
                "header": header,
                "period": period_override or extract_period_label(cleaned_header),
                "measure_label": measure_label,
                "semantic_type": semantic_type,
            }
        )
    return profiles


def _classify_value_column(header: str, measure_label: str | None, column_cells: list[str]) -> str:
    return DEFAULT_COLUMN_SEMANTIC_CLASSIFIER.classify(header, column_cells, measure_label)


def _classify_table_semantics(table_title: str, column_headers: list[str], rows: list[list[str]]) -> str:
    title = clean_label(table_title).lower()
    row_headers = [clean_label(row[0] if row else "") for row in rows if clean_label(row[0] if row else "")]
    rollforward_matches = sum(1 for header in row_headers if extract_rollforward_phase(header))
    period_header_count = sum(1 for header in column_headers if extract_period_label(header))
    if rollforward_matches >= 2 and (period_header_count >= 1 or "activity" in title or "rollforward" in title):
        return "rollforward"
    return "standard"


def _resolve_measure_label_from_adjacent_currency_split(
    cell_position: int,
    value_cells: list[tuple[str, float | None]],
    value_column_map: dict[int, dict[str, Any]],
) -> str | None:
    current_profile = value_column_map.get(cell_position)
    if not current_profile:
        return None
    current_period = current_profile.get("period")
    current_raw = value_cells[cell_position - 1][0] if len(value_cells) >= cell_position else ""
    previous_index = cell_position - 1
    if previous_index < 1:
        return None
    previous_profile = value_column_map.get(previous_index)
    if not previous_profile or previous_profile.get("period") != current_period:
        return None
    previous_measure = previous_profile.get("measure_label")
    if not previous_measure:
        return None
    previous_raw = value_cells[previous_index - 1][0] if len(value_cells) >= previous_index else ""
    if _is_currency_only_cell(previous_raw):
        return str(previous_measure)
    if str(current_raw).strip().startswith("$") or str(current_raw).strip().startswith("($"):
        return str(previous_measure)
    return None


def _is_currency_only_cell(value: str | None) -> bool:
    cleaned = clean_label(value)
    if not cleaned:
        return False
    return bool(CURRENCY_ONLY_RE.match(cleaned))


def _build_effective_headers(
    column_headers: list[str],
    header_rows: list[list[str]],
    anchor_rows: list[list[str]],
    rows: list[list[str]],
) -> list[str]:
    width = max([len(column_headers), *(len(row) for row in rows)] or [0])
    headers = list(column_headers) + [""] * max(0, width - len(column_headers))
    if width <= 1:
        return headers

    column_cells: dict[int, list[str]] = {
        index: [row[index] for row in rows if len(row) > index]
        for index in range(width)
    }
    numeric_columns = {
        index
        for index in range(1, width)
        if any(parse_numeric_cell(cell) is not None for cell in column_cells.get(index, []))
    }
    headers = _realign_special_headers(headers, column_cells, numeric_columns)
    headers = _apply_header_row_period_hints(headers, header_rows, numeric_columns)
    headers = _apply_anchor_row_period_hints(headers, anchor_rows, numeric_columns)

    for index in range(1, width):
        if clean_label(headers[index]):
            continue
        if index not in numeric_columns:
            continue
        inherited = _find_inheritable_header(index, headers, column_cells, numeric_columns)
        if inherited:
            headers[index] = inherited
    return headers


def _find_inheritable_header(
    index: int,
    headers: list[str],
    column_cells: dict[int, list[str]],
    numeric_columns: set[int],
) -> str | None:
    for lookback in range(1, 4):
        source_index = index - lookback
        if source_index < 1:
            break
        source_header = clean_label(headers[source_index])
        if not source_header:
            continue
        if source_index in numeric_columns:
            continue
        if not (
            extract_period_label(source_header)
            or source_header.lower() in {"percentage change", "thereafter", "total"}
            or "interest rate" in source_header.lower()
            or "maturities" in source_header.lower()
        ):
            continue
        bridge_cells = column_cells.get(source_index, [])
        if bridge_cells and not all(_is_currency_only_cell(cell) or not clean_label(cell) for cell in bridge_cells):
            continue
        intervening_headers = [clean_label(headers[position]) for position in range(source_index + 1, index)]
        if any(intervening_headers):
            continue
        return headers[source_index]
    return None


def _realign_special_headers(
    headers: list[str],
    column_cells: dict[int, list[str]],
    numeric_columns: set[int],
) -> list[str]:
    adjusted = list(headers)
    for index in range(1, len(adjusted)):
        header = clean_label(adjusted[index]).lower()
        if header != "percentage change":
            continue
        if _column_looks_percent_like(column_cells.get(index, [])):
            continue
        target_index = _find_percent_target(index, column_cells, numeric_columns)
        if target_index is None:
            continue
        adjusted[target_index] = adjusted[index]
        adjusted[index] = ""
    return adjusted


def _find_percent_target(
    source_index: int,
    column_cells: dict[int, list[str]],
    numeric_columns: set[int],
) -> int | None:
    for target_index in range(source_index + 1, min(source_index + 5, max(numeric_columns, default=source_index) + 1)):
        if target_index not in numeric_columns:
            continue
        if _column_looks_percent_like(column_cells.get(target_index, [])):
            return target_index
    return None


def _column_looks_percent_like(column_cells: list[str]) -> bool:
    cleaned_cells = [clean_label(cell) for cell in column_cells if clean_label(cell)]
    if not cleaned_cells:
        return False
    percent_count = sum(1 for cell in cleaned_cells if PERCENT_VALUE_RE.match(cell))
    return percent_count >= max(1, len(cleaned_cells) // 2)


def _split_leading_period_anchor_rows(rows: list[list[str]]) -> tuple[list[list[str]], list[list[str]]]:
    anchor_rows: list[list[str]] = []
    remaining_rows = list(rows)
    while remaining_rows and (
        _is_period_anchor_row(remaining_rows[0]) or _is_period_anchor_continuation_row(remaining_rows[0], anchor_rows)
    ):
        anchor_rows.append(remaining_rows.pop(0))
    return anchor_rows, remaining_rows


def _is_period_anchor_row(row: list[str]) -> bool:
    if not row:
        return False
    row_header = clean_label(row[0])
    lowered = row_header.lower()
    if not lowered.startswith(
        (
            "year ended",
            "years ended",
            "year ending",
            "quarter ended",
            "quarter ending",
            "as of",
            "as at",
            "as at and for the year ended",
            "as at and for the years ended",
            "for the periods ended",
            "for the period ended",
            "for the year ended",
            "for the years ended",
            "three months ended",
            "six months ended",
            "nine months ended",
            "twelve months ended",
        )
    ):
        return False
    year_cells = 0
    for value in row[1:]:
        if normalize_anchor_year_value(value):
            year_cells += 1
    return year_cells >= 2


def _is_period_anchor_continuation_row(row: list[str], anchor_rows: list[list[str]]) -> bool:
    if not row or not anchor_rows:
        return False
    row_header = clean_label(row[0])
    anchor_header = clean_label(anchor_rows[0][0] if anchor_rows[0] else "")
    if not row_header or row_header.lower() != anchor_header.lower():
        return False
    quarter_cells = 0
    month_date_cells = 0
    for value in row[1:]:
        cleaned = clean_label(value).upper()
        if re.fullmatch(r"Q[1-4]", cleaned):
            quarter_cells += 1
            continue
        if extract_period_label(cleaned):
            month_date_cells += 1
    return quarter_cells >= 2 or month_date_cells >= 2


def _derive_table_period_hint(
    column_headers: list[str],
    header_rows: list[list[str]],
    anchor_rows: list[list[str]],
    normalized_title: str,
) -> str | None:
    for row in header_rows:
        if not row:
            continue
        first = clean_label(row[0] if row else "")
        others = [clean_label(value) for value in row[1:]]
        if extract_period_label(first) and not any(others):
            return extract_period_label(first)
        if extract_period_label(first) and not any(extract_period_label(value) for value in others):
            return extract_period_label(first)
    for row in anchor_rows:
        row_header = clean_label(row[0] if row else "")
        if extract_period_label(row_header):
            return extract_period_label(row_header)
        for value in row[1:]:
            period = _build_period_from_anchor_row(row_header, clean_label(value))
            if period:
                return period
    return extract_period_label(strip_leading_period_context(normalized_title))


def _apply_header_row_period_hints(headers: list[str], header_rows: list[list[str]], numeric_columns: set[int]) -> list[str]:
    adjusted = list(headers)
    for row in header_rows:
        if not row:
            continue
        first = clean_label(row[0] if row else "")
        others = [clean_label(value) for value in row[1:]]
        period = extract_period_label(first)
        if not period or any(others):
            if not period or any(extract_period_label(value) for value in others):
                continue
        for index in numeric_columns:
            if not clean_label(adjusted[index]):
                adjusted[index] = period
    return adjusted


def _apply_anchor_row_period_hints(headers: list[str], anchor_rows: list[list[str]], numeric_columns: set[int]) -> list[str]:
    adjusted = list(headers)
    for row in anchor_rows:
        row_header = clean_label(row[0] if row else "")
        anchor_positions: list[tuple[int, str]] = []
        for index in range(1, min(len(row), len(headers))):
            period = _build_period_from_anchor_row(row_header, clean_label(row[index]))
            if period:
                anchor_positions.append((index, period))
        if not anchor_positions:
            continue
        for anchor_index, period in anchor_positions:
            target_index = _find_next_numeric_column(anchor_index, numeric_columns)
            if target_index is not None and not clean_label(adjusted[target_index]):
                adjusted[target_index] = period
    return adjusted


def _build_anchor_period_overrides(
    headers: list[str],
    anchor_rows: list[list[str]],
    rows: list[list[str]],
) -> dict[int, str]:
    width = len(headers)
    numeric_columns = {
        index
        for index in range(1, width)
        if any(len(row) > index and parse_numeric_cell(row[index]) is not None for row in rows)
    }
    overrides: dict[int, str] = {}
    year_by_index: dict[int, str] = {}
    for row in anchor_rows:
        row_header = clean_label(row[0] if row else "")
        if not row_header:
            continue
        for index in range(1, min(len(row), width)):
            raw_value = clean_label(row[index])
            period = _build_period_from_anchor_row(row_header, raw_value)
            if not period:
                quarter_match = re.fullmatch(r"Q([1-4])", raw_value.upper())
                if quarter_match and year_by_index.get(index):
                    period = extract_period_label(f"{year_by_index[index]} {raw_value.upper()}")
                elif extract_period_label(raw_value):
                    period = extract_period_label(raw_value)
                else:
                    continue
            normalized_year = normalize_anchor_year_value(raw_value)
            if normalized_year:
                year_by_index[index] = normalized_year
            target_index = index if index in numeric_columns else _find_next_numeric_column(index, numeric_columns)
            if target_index is not None and target_index not in overrides:
                overrides[target_index] = period
            elif target_index is not None and _period_is_more_specific(period, overrides.get(target_index)):
                overrides[target_index] = period
    return overrides


def _build_period_from_anchor_row(row_header: str, value: str) -> str | None:
    normalized_year = normalize_anchor_year_value(value)
    if not normalized_year:
        return None
    combined = f"{row_header} {normalized_year}".strip()
    return extract_period_label(combined)


def _find_next_numeric_column(start_index: int, numeric_columns: set[int]) -> int | None:
    for index in sorted(numeric_columns):
        if index >= start_index:
            return index
    return None


def _period_is_more_specific(new_period: str | None, existing_period: str | None) -> bool:
    if not new_period:
        return False
    if not existing_period:
        return True
    new_has_quarter = bool(re.search(r"Q[1-4]", new_period, re.IGNORECASE))
    existing_has_quarter = bool(re.search(r"Q[1-4]", existing_period, re.IGNORECASE))
    return new_has_quarter and not existing_has_quarter
