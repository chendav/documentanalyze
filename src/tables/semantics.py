from __future__ import annotations

import re

from .rules import clean_label, extract_period_label, infer_financial_label_domain, parse_numeric_cell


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
DESCRIPTOR_COLUMN_MARKERS = (
    "line no",
    "line number",
    "location",
    "description",
    "reference",
    "note",
    "notes",
)
ATTRIBUTE_NUMERIC_COLUMN_PATTERNS = (
    re.compile(r"\bpercentage change\b", re.IGNORECASE),
    re.compile(r"\bexpected remaining term\b", re.IGNORECASE),
    re.compile(r"\beffective interest rate\b", re.IGNORECASE),
    re.compile(r"\bweighted[-\s]*average exercise price\b", re.IGNORECASE),
    re.compile(r"\bweighted[-\s]*average grant[-\s]*date fair value\b", re.IGNORECASE),
    re.compile(r"\bgrant[-\s]*date fair value\b", re.IGNORECASE),
    re.compile(r"\bcontractual term\b", re.IGNORECASE),
    re.compile(r"\bexercise price\b", re.IGNORECASE),
    re.compile(r"\binterest rate\b", re.IGNORECASE),
    re.compile(r"\bmaturities?\b", re.IGNORECASE),
    re.compile(r"\bshares?\b", re.IGNORECASE),
    re.compile(r"\byears?\s+on\b", re.IGNORECASE),
)


class ColumnSemanticClassifier:
    def classify(self, header: str, column_cells: list[str], measure_label: str | None) -> str:
        raise NotImplementedError


class RowSemanticClassifier:
    def classify_non_numeric(self, row_header: str, non_header_cells: list[str]) -> str:
        raise NotImplementedError

    def classify_numeric(self, row_header: str) -> str:
        raise NotImplementedError


class MetricSemanticClassifier:
    def classify_domain(self, metric_text: str) -> str | None:
        raise NotImplementedError


class RuleBasedColumnSemanticClassifier(ColumnSemanticClassifier):
    def classify(self, header: str, column_cells: list[str], measure_label: str | None) -> str:
        cleaned_header = clean_label(header)
        lowered_header = cleaned_header.lower()
        if any(marker in lowered_header for marker in DESCRIPTOR_COLUMN_MARKERS):
            return "descriptor"
        if any(pattern.search(cleaned_header) for pattern in ATTRIBUTE_NUMERIC_COLUMN_PATTERNS):
            return "attribute_numeric"
        if measure_label:
            return "measure_value"
        if extract_period_label(cleaned_header):
            return "period_value"

        cleaned_cells = [clean_label(cell) for cell in column_cells if clean_label(cell)]
        if not cleaned_cells:
            return "descriptor"
        numeric_count = sum(1 for cell in cleaned_cells if parse_numeric_cell(cell) is not None)
        text_count = len(cleaned_cells) - numeric_count
        if numeric_count == 0 or text_count > numeric_count:
            return "descriptor"
        return "measure_value"


class RuleBasedRowSemanticClassifier(RowSemanticClassifier):
    def classify_non_numeric(self, row_header: str, non_header_cells: list[str]) -> str:
        lowered = clean_label(row_header).lower()
        if any(marker in lowered for marker in NOTE_ROW_MARKERS):
            return "note"
        if non_header_cells and all(value.lower() == lowered for value in non_header_cells if lowered):
            if any(marker in lowered for marker in NOTE_ROW_MARKERS):
                return "note"
        return "section"

    def classify_numeric(self, row_header: str) -> str:
        lowered = clean_label(row_header).lower().strip()
        if lowered.startswith("total ") or lowered.endswith(" total") or "total liabilities and shareholders' equity" in lowered:
            return "total"
        if lowered and "subtotal" in lowered:
            return "subtotal"
        return "data"


class RuleBasedMetricSemanticClassifier(MetricSemanticClassifier):
    def classify_domain(self, metric_text: str) -> str | None:
        return infer_financial_label_domain(metric_text)


DEFAULT_COLUMN_SEMANTIC_CLASSIFIER = RuleBasedColumnSemanticClassifier()
DEFAULT_ROW_SEMANTIC_CLASSIFIER = RuleBasedRowSemanticClassifier()
DEFAULT_METRIC_SEMANTIC_CLASSIFIER = RuleBasedMetricSemanticClassifier()
