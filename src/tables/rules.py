from __future__ import annotations

import re
from typing import Callable

from bs4 import BeautifulSoup

STATEMENT_TITLE_RE = re.compile(
    r"((?:CONDENSED\s+)?CONSOLIDATED\s+(?:STATEMENTS?|BALANCE\s+SHEETS?|STATEMENT\s+OF\s+STOCKHOLDERS['\s]*EQUITY|STATEMENTS?\s+OF\s+STOCKHOLDERS['\s]*EQUITY))",
    re.IGNORECASE,
)
STATEMENT_PERIOD_SUFFIX_RE = re.compile(
    r"\b(?:Three|Six|Nine|Twelve)\s+Months?\s+Ended\b.*$|\bAs\s+of\b.*$",
    re.IGNORECASE,
)
TITLE_TRAILING_PHRASE_RE = re.compile(r"\b(?:was|were)\s+as\s+follows\b.*$", re.IGNORECASE)
TITLE_PARENTHESES_RE = re.compile(r"\((?:[^)]*(?:unaudited|in\s+millions|in\s+billions|amounts?\s+in)[^)]*)\)", re.IGNORECASE)
LOW_SIGNAL_DESCRIPTOR_PREFIXES = (
    "value per share",
    "shares issued and outstanding",
    "shares authorized",
    "par value per share",
)
MEASURE_STOPWORDS = {
    "as",
    "of",
    "year",
    "years",
    "ended",
    "three",
    "six",
    "nine",
    "twelve",
    "months",
    "month",
    "fiscal",
    "percent",
}


VALUE_CELL_RE = re.compile(r"^\(?\$?\s*[-+]?\d[\d,]*(?:\.\d+)?\s*\)?\$?$")
NUMERIC_RE = re.compile(r"[-+]?\d[\d,]*(?:\.\d+)?")
PERIOD_RE = re.compile(r"\b(Q[1-4]\s*\d{4}|\d{4}\s*Q[1-4]|(?:19|20)\d{2})\b", re.IGNORECASE)
MONTH_NAME_PATTERN = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sep\.?|Sept\.?|Oct\.?|Nov\.?|Dec\.?)"
)
MONTH_DATE_RE = re.compile(
    rf"{MONTH_NAME_PATTERN}\s+\d{{1,2}},?\s+\d{{4}}",
    re.IGNORECASE,
)
MONTH_DAY_ONLY_RE = re.compile(
    r"^(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2},?$",
    re.IGNORECASE,
)
LEADING_PERIOD_PREFIX_RE = re.compile(
    r"^(?:(?:as\s+of|year\s+ended|year\s+ending|quarter\s+ended|quarter\s+ending|three\s+months\s+ended|six\s+months\s+ended|nine\s+months\s+ended|twelve\s+months\s+ended)\s+)?"
    r"((?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\s+\d{1,2}(?:,?\s+\d{4})?|(?:19|20)\d{2})"
    r"(?:(?:\s*[|:,-]\s*)|\s+)+",
    re.IGNORECASE,
)
WHITESPACE_RE = re.compile(r"\s+")
NOISE_CHAR_RE = re.compile(r"[�]+")
LABEL_VARIANT_PATTERNS = [
    (
        re.compile(r"^\s*liabilit(?:y|ies)\s+and\s+shareholders['\s]*equit(?:y|ies)\s*:?\s*$", re.IGNORECASE),
        "LIABILITIES AND SHAREHOLDERS' EQUITY",
    ),
    (
        re.compile(r"^\s*shareholders['\s]*equit(?:y|ies)\s*:?\s*$", re.IGNORECASE),
        "Shareholders' equity",
    ),
    (
        re.compile(r"non[\s-]*current", re.IGNORECASE),
        "Non-current",
    ),
]
NOTE_TITLE_RE = re.compile(r"^\s*note\s+\d+\s*[-:]\s*(?P<body>.+?)\s*$", re.IGNORECASE)
ROLLFORWARD_PHASE_PATTERNS = [
    ("beginning_balance", re.compile(r"\b(beginning balance|balance as of|balances as of)\b", re.IGNORECASE)),
    ("additions", re.compile(r"\b(additions|issuances|originations|charged to)\b", re.IGNORECASE)),
    ("reductions", re.compile(r"\b(deductions|payments|settlements|reclassifications|translation adjustments|write-?offs?)\b", re.IGNORECASE)),
    ("amortization", re.compile(r"\b(amortization|depreciation|accretion)\b", re.IGNORECASE)),
    ("ending_balance", re.compile(r"\b(ending balance|balance at|balance,? end of)\b", re.IGNORECASE)),
]
LABEL_DOMAIN_PATTERNS = [
    (
        "share_eps",
        (
            re.compile(r"\bnet income per share\b", re.IGNORECASE),
            re.compile(r"\bearnings per share\b", re.IGNORECASE),
            re.compile(r"\bdiluted\b", re.IGNORECASE),
            re.compile(r"\bbasic\b", re.IGNORECASE),
        ),
    ),
    (
        "intangible_assets",
        (
            re.compile(r"\bintangible assets?\b", re.IGNORECASE),
            re.compile(r"\bacquisition-related intangible assets?\b", re.IGNORECASE),
            re.compile(r"\bpatents?\b", re.IGNORECASE),
            re.compile(r"\blicensed technology\b", re.IGNORECASE),
            re.compile(r"\bamortization\b", re.IGNORECASE),
            re.compile(r"\bcarrying amount\b", re.IGNORECASE),
        ),
    ),
    (
        "tax",
        (
            re.compile(r"\bincome tax", re.IGNORECASE),
            re.compile(r"\btax expense\b", re.IGNORECASE),
            re.compile(r"\bfederal\b", re.IGNORECASE),
            re.compile(r"\bstate income tax", re.IGNORECASE),
            re.compile(r"\bforeign-derived\b", re.IGNORECASE),
        ),
    ),
    (
        "expense",
        (
            re.compile(r"\boperating expenses?\b", re.IGNORECASE),
            re.compile(r"\bcost of revenue\b", re.IGNORECASE),
            re.compile(r"\bcost of sales\b", re.IGNORECASE),
            re.compile(r"\bresearch and development\b", re.IGNORECASE),
            re.compile(r"\bsales,\s*general and administrative\b", re.IGNORECASE),
            re.compile(r"\bgeneral and administrative expenses?\b", re.IGNORECASE),
        ),
    ),
    (
        "income",
        (
            re.compile(r"\bgross profit\b", re.IGNORECASE),
            re.compile(r"\boperating income\b", re.IGNORECASE),
            re.compile(r"\binterest income\b", re.IGNORECASE),
            re.compile(r"\binterest expense\b", re.IGNORECASE),
            re.compile(r"\bother,\s*net\b", re.IGNORECASE),
            re.compile(r"\bincome before\b", re.IGNORECASE),
            re.compile(r"\bnet income\b", re.IGNORECASE),
        ),
    ),
    (
        "lease",
        (
            re.compile(r"\blease\b", re.IGNORECASE),
            re.compile(r"\bleases\b", re.IGNORECASE),
            re.compile(r"\blease liability\b", re.IGNORECASE),
        ),
    ),
    (
        "revenue",
        (
            re.compile(r"\brevenue\b", re.IGNORECASE),
            re.compile(r"\bnet sales\b", re.IGNORECASE),
            re.compile(r"\bend market\b", re.IGNORECASE),
            re.compile(r"\breportable segment\b", re.IGNORECASE),
        ),
    ),
    (
        "securities_cash",
        (
            re.compile(r"\bcash equivalents?\b", re.IGNORECASE),
            re.compile(r"\bmarketable securities\b", re.IGNORECASE),
            re.compile(r"\bdebt securities\b", re.IGNORECASE),
            re.compile(r"\bu\.s\.\s*treasury\b", re.IGNORECASE),
            re.compile(r"\bgovernment agencies\b", re.IGNORECASE),
            re.compile(r"\bcorporate debt securities\b", re.IGNORECASE),
        ),
    ),
]


def normalize_ocr_text(text: str | None) -> str:
    if not text:
        return ""
    normalized = str(text)
    char_replacements = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u00a0": " ",
        "锟斤拷": "'",
        "锟?": "'",
    }
    for source, target in char_replacements.items():
        normalized = normalized.replace(source, target)
    normalized = NOISE_CHAR_RE.sub(" ", normalized)
    normalized = normalized.replace("''", "'")
    normalized = WHITESPACE_RE.sub(" ", normalized).strip()
    normalized = _normalize_broken_words(normalized)
    normalized = _canonicalize_label_variants(normalized)
    return normalized.strip()


def clean_label(text: str | None) -> str:
    if not text:
        return ""
    cleaned = normalize_ocr_text(text).strip("| ").strip()
    if cleaned.startswith(") "):
        cleaned = cleaned[2:]
    if cleaned.startswith("(1) "):
        cleaned = cleaned[4:]
    return cleaned


def canonicalize_metric_context_label(text: str | None) -> str:
    cleaned = clean_label(text)
    if not cleaned:
        return ""
    trailing_colon = ":" if cleaned.endswith(":") else ""
    cleaned = TITLE_TRAILING_PHRASE_RE.sub("", cleaned).strip(" :;,-")
    statement_match = STATEMENT_TITLE_RE.search(cleaned)
    if statement_match:
        cleaned = cleaned[statement_match.start() :]
        cleaned = TITLE_PARENTHESES_RE.sub("", cleaned)
        cleaned = STATEMENT_PERIOD_SUFFIX_RE.sub("", cleaned)
        cleaned = WHITESPACE_RE.sub(" ", cleaned).strip(" :;,-")
        return cleaned
    removed_leading_article = False
    if cleaned.lower().startswith("the ") and len(cleaned.split()) > 4:
        cleaned = cleaned[4:]
        removed_leading_article = True
    cleaned = TITLE_PARENTHESES_RE.sub("", cleaned)
    cleaned = WHITESPACE_RE.sub(" ", cleaned).strip(" :;,-")
    if removed_leading_article and cleaned and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    if trailing_colon and cleaned and not cleaned.endswith(":"):
        cleaned = f"{cleaned}:"
    return cleaned


def compress_descriptor_label(text: str | None) -> str:
    cleaned = strip_leading_period_context(canonicalize_metric_context_label(text))
    if is_low_signal_descriptor_label(cleaned):
        return ""
    if not any(char.isdigit() for char in cleaned):
        return cleaned
    head = re.split(r"[;,]", cleaned, maxsplit=1)[0].strip()
    if head != cleaned and 1 <= len(head.split()) <= 10:
        return head
    if len(cleaned) <= 80:
        return cleaned
    if 1 <= len(head.split()) <= 10:
        return head
    return cleaned


def is_low_signal_descriptor_label(text: str | None) -> bool:
    cleaned = clean_label(text).lower()
    if not cleaned:
        return False
    if any(cleaned.startswith(prefix) for prefix in LOW_SIGNAL_DESCRIPTOR_PREFIXES):
        return True
    if cleaned.startswith(("as a percent of", "as a percentage of", "as % of")):
        return True
    return False


def infer_financial_label_domain(text: str | None) -> str | None:
    cleaned = clean_label(text)
    if not cleaned:
        return None
    note_match = NOTE_TITLE_RE.match(cleaned)
    target = note_match.group("body") if note_match else cleaned
    for domain, patterns in LABEL_DOMAIN_PATTERNS:
        if any(pattern.search(target) for pattern in patterns):
            return domain
    return None


def note_title_conflicts_with_table_content(
    table_title: str | None,
    section_path: list[str],
    row_header: str | None,
    column_headers: list[str],
) -> bool:
    cleaned_title = clean_label(table_title)
    if not cleaned_title or NOTE_TITLE_RE.match(cleaned_title) is None:
        return False
    title_domain = infer_financial_label_domain(cleaned_title)
    if not title_domain:
        return False
    content_parts = [*section_path, row_header or "", *column_headers]
    content_domain = infer_financial_label_domain(" ".join(clean_label(part) for part in content_parts if clean_label(part)))
    if not content_domain:
        return False
    return content_domain != title_domain


def extract_rollforward_phase(text: str | None) -> str | None:
    cleaned = clean_label(text)
    if not cleaned:
        return None
    for phase, pattern in ROLLFORWARD_PHASE_PATTERNS:
        if pattern.search(cleaned):
            return phase
    return None


def trim_conflicting_section_path(section_path: list[str], row_header: str | None) -> list[str]:
    row_domain = infer_financial_label_domain(row_header)
    if not row_domain or not section_path:
        return section_path

    kept_tail: list[str] = []
    matched_domain = False
    saw_conflicting_domain = False
    for part in reversed(section_path):
        part_domain = infer_financial_label_domain(part)
        if part_domain == row_domain:
            kept_tail.append(part)
            matched_domain = True
            continue
        if part_domain is None:
            if matched_domain:
                kept_tail.append(part)
            continue
        saw_conflicting_domain = True
        if matched_domain:
            break

    if matched_domain:
        return list(reversed(kept_tail))
    if saw_conflicting_domain:
        return []
    return section_path


def contains_numeric(text: str | None) -> bool:
    if not text:
        return False
    return any(char.isdigit() for char in text)


def is_value_like_cell(text: str | None) -> bool:
    if not text:
        return False
    cleaned = " ".join(text.split())
    return bool(VALUE_CELL_RE.match(cleaned))


def parse_numeric_cell(text: str | None) -> float | None:
    raw_text = text or ""
    match = NUMERIC_RE.search(raw_text)
    if not match:
        return None
    numeric = abs(float(match.group(0).replace(",", "")))
    normalized = " ".join(raw_text.split())
    if normalized.startswith("(") and normalized.endswith(")"):
        return -numeric
    if normalized.startswith("-"):
        return -numeric
    return numeric


def extract_period_label(text: str | None) -> str | None:
    if not text:
        return None
    normalized = " ".join(text.replace(",", " ").split())
    normalized = re.sub(r"\b((?:19|20)\d)\s+(\d)\b", r"\1\2", normalized)
    date_match = MONTH_DATE_RE.search(normalized)
    if date_match:
        return clean_label(date_match.group(0)).replace(".", "")
    match = PERIOD_RE.search(normalized)
    if not match:
        return None
    value = match.group(1).upper().replace("  ", " ").strip()
    if re.fullmatch(r"\d{4}\s*Q[1-4]", value):
        return value.replace(" ", "")
    if re.fullmatch(r"Q[1-4]\s*\d{4}", value):
        return re.sub(r"\s+", " ", value)
    return value


def extract_value_measure_label(text: str | None) -> str | None:
    cleaned = clean_label(text)
    if not cleaned:
        return None
    normalized = MONTH_DATE_RE.sub(" ", cleaned)
    normalized = re.sub(
        r"\b(Q[1-4]\s*\d{4}|\d{4}|as of|year ended|three months ended|six months ended|nine months ended|twelve months ended)\b",
        " ",
        normalized,
        flags=re.IGNORECASE,
    )
    normalized = re.sub(r"\((?:[^)]*in\s+(?:millions|billions|years|percent)[^)]*)\)", " ", normalized, flags=re.IGNORECASE)
    normalized = re.sub(r"\bUSD\b|\$\s*", " ", normalized, flags=re.IGNORECASE)
    normalized = WHITESPACE_RE.sub(" ", normalized).strip(" ,:;()-")
    tokens = [token for token in re.findall(r"[A-Za-z][A-Za-z'-]*", normalized) if token.lower() not in MEASURE_STOPWORDS]
    if not tokens:
        return None
    candidate = " ".join(tokens)
    candidate = canonicalize_metric_context_label(candidate)
    candidate = compress_descriptor_label(candidate)
    if not candidate:
        return None
    if extract_period_label(candidate):
        return None
    return candidate


def html_table_to_matrix(table_html: str) -> list[list[str]]:
    soup = BeautifulSoup(table_html, "html.parser")
    table = soup.find("table")
    if table is None:
        return []

    grid: list[list[str]] = []
    span_map: dict[tuple[int, int], str] = {}
    for row_index, tr in enumerate(table.find_all("tr")):
        row: list[str] = []
        col_index = 0
        while (row_index, col_index) in span_map:
            row.append(span_map.pop((row_index, col_index)))
            col_index += 1

        for cell in tr.find_all(["td", "th"], recursive=False):
            text = normalize_ocr_text(cell.get_text(" ", strip=True))
            rowspan = int(cell.get("rowspan", 1))
            colspan = int(cell.get("colspan", 1))
            for _ in range(colspan):
                row.append(text)
                if rowspan > 1:
                    for offset in range(1, rowspan):
                        span_map[(row_index + offset, col_index)] = text
                col_index += 1
                while (row_index, col_index) in span_map:
                    row.append(span_map.pop((row_index, col_index)))
                    col_index += 1
        grid.append(row)

    width = max((len(row) for row in grid), default=0)
    return [row + [""] * (width - len(row)) for row in grid]


def is_first_data_row(row: list[str]) -> bool:
    if not row:
        return False
    first = clean_label(row[0])
    numeric_count = sum(1 for value in row[1:] if is_value_like_cell(value))
    return bool(first) and numeric_count > 0


def split_header_rows(matrix: list[list[str]]) -> tuple[list[list[str]], list[list[str]]]:
    header_rows: list[list[str]] = []
    for row in matrix:
        if is_first_data_row(row):
            break
        header_rows.append(row)
    data_rows = matrix[len(header_rows):]
    return header_rows, data_rows


def flatten_header_rows(header_rows: list[list[str]]) -> list[str]:
    if not header_rows:
        return []
    width = max(len(row) for row in header_rows)
    flattened: list[str] = []
    for col_index in range(width):
        parts: list[str] = []
        for row in header_rows:
            value = clean_label(row[col_index]) if col_index < len(row) else ""
            if value and (not parts or parts[-1] != value):
                parts.append(value)
        flattened.append(" ".join(parts).strip())
    return flattened


def infer_mineru_table_title(matrix: list[list[str]]) -> str | None:
    for row in matrix:
        first = clean_label(row[0] if row else "")
        if first and not contains_numeric(first):
            if first.endswith(":") or len([value for value in row if clean_label(value)]) == 1:
                return first
    return None


def looks_like_continuation_table(
    table_caption: str,
    header_rows: list[list[str]],
    flattened_headers: list[str],
    previous_table_payload: dict[str, object] | None,
) -> bool:
    if previous_table_payload is None or table_caption:
        return False
    if not header_rows:
        return True
    joined_headers = " ".join(flattened_headers).strip()
    if not joined_headers:
        return True
    return not any(contains_numeric(value) for value in flattened_headers[1:])


def needs_period_header_inheritance(
    flattened_headers: list[str],
    previous_table_payload: dict[str, object] | None,
) -> bool:
    if previous_table_payload is None:
        return False
    if any(contains_numeric(value) for value in flattened_headers[1:]):
        return False
    previous_headers = [str(value) for value in previous_table_payload.get("column_headers") or []]
    return any(contains_numeric(value) for value in previous_headers[1:])


def extract_standard_section(text: str) -> str | None:
    lowered = clean_label(text).lower()
    section_phrases = [
        "current assets",
        "non-current assets",
        "current liabilities",
        "non-current liabilities",
        "shareholders' equity",
        "stockholders' equity",
        "operating activities",
        "investing activities",
        "financing activities",
        "net sales by reportable segment",
        "net sales by category",
        "cost of sales",
        "operating expenses",
        "earnings per share",
        "shares used in computing earnings per share",
        "net sales",
    ]
    for phrase in section_phrases:
        if phrase in lowered:
            return phrase.title().replace("And", "and")
    return None


def strip_leading_period_context(text: str | None) -> str:
    cleaned = clean_label(text)
    if not cleaned:
        return ""
    stripped = cleaned
    while True:
        next_value = LEADING_PERIOD_PREFIX_RE.sub("", stripped, count=1).strip()
        if not next_value or next_value == stripped:
            break
        stripped = next_value
    if MONTH_DAY_ONLY_RE.fullmatch(stripped):
        return ""
    return stripped


def initial_section_stack(column_headers: list[str], table_title: str) -> list[str]:
    if not column_headers:
        return []
    first_header = clean_label(column_headers[0])
    if not first_header:
        return []
    cleaned_title = clean_label(table_title).rstrip(":")
    if cleaned_title and first_header.startswith(cleaned_title):
        remainder = clean_label(first_header[len(cleaned_title):].strip(" :"))
        if remainder:
            first_header = remainder
    standard_section = extract_standard_section(first_header)
    if standard_section:
        return [standard_section]
    parts = [clean_label(part) for part in first_header.split(":") if clean_label(part)]
    if not parts:
        return []
    filtered = [part for part in parts if part.lower() not in cleaned_title.lower()]
    if not filtered:
        filtered = parts[-1:]
    candidate = filtered[-1]
    if candidate.lower().startswith(("three months ended", "december", "september")):
        return []
    return [candidate]


def update_section_stack(stack: list[str], label: str) -> list[str]:
    normalized = clean_label(label.rstrip(":"))
    if not normalized:
        return stack
    if normalized.lower().startswith("total "):
        return stack
    if extract_standard_section(normalized) is not None:
        return [normalized]
    if normalized in stack:
        return stack[: stack.index(normalized) + 1]
    if stack:
        return [stack[0], normalized]
    return [normalized]


def value_header_sequence(
    column_headers: list[str],
    value_cells: list[tuple[str, float | None]],
    period_extractor: Callable[[str | None], str | None],
) -> list[str | None]:
    candidate_headers = [header for header in column_headers[1:] if period_extractor(header)]
    numeric_count = sum(1 for _, parsed in value_cells if parsed is not None)
    if candidate_headers and len(candidate_headers) == numeric_count:
        sequence: list[str | None] = []
        header_iter = iter(candidate_headers)
        for _, parsed in value_cells:
            sequence.append(next(header_iter) if parsed is not None else None)
        return sequence
    return [column_headers[index] if index < len(column_headers) else None for index in range(1, len(value_cells) + 1)]


def normalize_anchor_year_value(text: str | None) -> str | None:
    cleaned = clean_label(text).replace(" ", "")
    if re.fullmatch(r"(?:19|20)\d{2}", cleaned):
        return cleaned
    if re.fullmatch(r"(?:19|20)\d{3}", cleaned):
        return cleaned[:4]
    return None


def _normalize_broken_words(text: str) -> str:
    replacements = {
        "EQUIT Y": "EQUITY",
        "EQUITY!": "EQUITY",
        "EQUIT Y!": "EQUITY",
        "LIABILIT IES": "LIABILITIES",
        "SHAREHOLDERS' EQUIT Y": "SHAREHOLDERS' EQUITY",
        "SHAREHOLDERS EQUIT Y": "SHAREHOLDERS' EQUITY",
    }
    normalized = text
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
    return normalized


def _canonicalize_label_variants(text: str) -> str:
    normalized = text
    trailing_colon = ":" if normalized.rstrip().endswith(":") else ""
    long_form_pattern = LABEL_VARIANT_PATTERNS[0][0]
    if long_form_pattern.search(normalized):
        normalized = LABEL_VARIANT_PATTERNS[0][1]
        if trailing_colon:
            normalized = f"{normalized}:"
        return normalized
    for pattern, replacement in LABEL_VARIANT_PATTERNS:
        normalized = pattern.sub(replacement, normalized)
    normalized = WHITESPACE_RE.sub(" ", normalized).strip()
    if trailing_colon and not normalized.endswith(":"):
        normalized = f"{normalized}:"
    return normalized
