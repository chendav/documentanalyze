from __future__ import annotations

from src.tables import (
    build_normalized_table,
    canonicalize_metric_context_label,
    clean_label,
    compress_descriptor_label,
    extract_value_measure_label,
    extract_rollforward_phase,
    flatten_header_rows,
    html_table_to_matrix,
    infer_financial_label_domain,
    initial_section_stack,
    is_low_signal_descriptor_label,
    looks_like_continuation_table,
    needs_period_header_inheritance,
    note_title_conflicts_with_table_content,
    normalize_ocr_text,
    parse_numeric_cell,
    split_header_rows,
    trim_conflicting_section_path,
    value_header_sequence,
)


def extract_period(text: str | None) -> str | None:
    if not text:
        return None
    normalized = text.replace(",", "")
    for marker in ["December 27 2025", "December 28 2024", "Q3 2025", "Q4 2025"]:
        if marker in normalized:
            return marker
    return None


def test_html_table_rules_flatten_multirow_headers():
    matrix = html_table_to_matrix(
        """
        <table>
          <tr><td rowspan="2"></td><td colspan="2">Three Months Ended</td></tr>
          <tr><td>December 27, 2025</td><td>December 28, 2024</td></tr>
          <tr><td>Revenue</td><td>120</td><td>95</td></tr>
        </table>
        """
    )

    header_rows, data_rows = split_header_rows(matrix)
    flattened = flatten_header_rows(header_rows)

    assert flattened == ["", "Three Months Ended December 27, 2025", "Three Months Ended December 28, 2024"]
    assert data_rows == [["Revenue", "120", "95"]]


def test_continuation_rules_inherit_period_headers():
    previous_payload = {
        "column_headers": ["", "Three Months Ended December 27, 2025", "Three Months Ended December 28, 2024"],
        "table_title": "Cash Flow",
    }
    flattened_headers = ["Financing activities:", "Financing activities:", "Financing activities:"]
    value_cells = [("100", 100.0), ("80", 80.0)]

    assert not looks_like_continuation_table("Balance Sheet", [["A", "B"]], flattened_headers, previous_payload)
    assert needs_period_header_inheritance(flattened_headers, previous_payload)

    inherited_headers = [flattened_headers[0], *previous_payload["column_headers"][1:]]
    assert value_header_sequence(inherited_headers, value_cells, extract_period) == [
        "Three Months Ended December 27, 2025",
        "Three Months Ended December 28, 2024",
    ]


def test_initial_section_stack_generalizes_beyond_financial_statement_titles():
    assert initial_section_stack(["Inventory metrics: Region", "Q3 2025", "Q4 2025"], "Inventory metrics") == ["Region"]
    assert initial_section_stack(
        ["Liabilities and shareholders' equity Current liabilities", "December 27, 2025", "September 27, 2025"],
        "Liabilities and shareholders' equity",
    ) == ["Current Liabilities"]


def test_parse_numeric_cell_handles_parentheses_as_negative():
    assert parse_numeric_cell("(248)") == -248.0
    assert parse_numeric_cell("($ 1,234)") == -1234.0
    assert parse_numeric_cell("-15") == -15.0


def test_normalize_ocr_text_canonicalizes_noisy_financial_labels():
    assert normalize_ocr_text("LIABILITIES AND SHAREHOLDERS�� EQUITY:") == "LIABILITIES AND SHAREHOLDERS' EQUITY:"
    assert normalize_ocr_text("non current liabilities") == "Non-current liabilities"


def test_clean_label_removes_leading_marker_after_normalization():
    assert clean_label(") Net sales by reportable segment:") == "Net sales by reportable segment:"


def test_build_normalized_table_assigns_general_row_types():
    normalized = build_normalized_table(
        table_title="Operations summary",
        column_headers=["Operations summary", "Q3 2025", "Q4 2025"],
        header_rows=[["Operations summary", "Q3 2025", "Q4 2025"]],
        rows=[
            ["Revenue", "100", "120"],
            ["Subtotal revenue", "100", "120"],
            ["Total revenue", "100", "120"],
            ["Commitments and contingencies", "", ""],
            ["Source: internal reporting", "", ""],
        ],
        footnotes=[],
        document_context="Acme Corp.",
    )

    row_types = [row["row_type"] for row in normalized["rows"]]
    assert row_types == ["data", "subtotal", "total", "note", "note"]


def test_build_normalized_table_classifies_descriptor_columns():
    normalized = build_normalized_table(
        table_title="KPI summary",
        column_headers=["Metric", "Line No.", "Q1 2025"],
        header_rows=[["Metric", "Line No.", "Q1 2025"]],
        rows=[["Revenue", "1", "120"]],
        footnotes=[],
        document_context="Acme Corp.",
    )

    assert normalized["value_columns"] == [
        {"column_index": 1, "header": "Line No.", "period": None, "measure_label": "Line No", "semantic_type": "descriptor"},
        {"column_index": 2, "header": "Q1 2025", "period": "Q1 2025", "measure_label": None, "semantic_type": "period_value"},
    ]


def test_build_normalized_table_classifies_attribute_numeric_columns():
    normalized = build_normalized_table(
        table_title="Debt maturity profile",
        column_headers=["Instrument", "Expected Remaining Term (years)", "Effective Interest Rate", "Q1 2025"],
        header_rows=[["Instrument", "Expected Remaining Term (years)", "Effective Interest Rate", "Q1 2025"]],
        rows=[["Senior notes", "5.2", "3.8", "1200"]],
        footnotes=[],
        document_context="Acme Corp.",
    )

    assert normalized["value_columns"] == [
        {
            "column_index": 1,
            "header": "Expected Remaining Term (years)",
            "period": None,
            "measure_label": "Expected Remaining Term",
            "semantic_type": "attribute_numeric",
        },
        {
            "column_index": 2,
            "header": "Effective Interest Rate",
            "period": None,
            "measure_label": "Effective Interest Rate",
            "semantic_type": "attribute_numeric",
        },
        {"column_index": 3, "header": "Q1 2025", "period": "Q1 2025", "measure_label": None, "semantic_type": "period_value"},
    ]


def test_build_normalized_table_detects_rollforward_semantics():
    normalized = build_normalized_table(
        table_title="Three Months Ended March 31, 2025",
        column_headers=["Metric", "Q1 2025"],
        header_rows=[["Metric", "Q1 2025"]],
        rows=[
            ["Balance as of December 31, 2024", "100"],
            ["Additions", "20"],
            ["Payments", "(5)"],
            ["Balance as of March 31, 2025", "115"],
        ],
        footnotes=[],
        document_context="Acme Corp.",
    )

    assert normalized["table_semantics"] == "rollforward"


def test_extract_rollforward_phase_recognizes_common_markers():
    assert extract_rollforward_phase("Beginning balance") == "beginning_balance"
    assert extract_rollforward_phase("Balances as of Jan 26, 2025") == "beginning_balance"
    assert extract_rollforward_phase("Additions") == "additions"
    assert extract_rollforward_phase("Amortization") == "amortization"
    assert extract_rollforward_phase("Ending balance") == "ending_balance"


def test_canonicalize_metric_context_label_compresses_statement_titles_and_note_titles():
    assert (
        canonicalize_metric_context_label(
            "Alphabet Inc. CONSOLIDATED STATEMENTS OF CASH FLOWS (in millions; unaudited) Three Months Ended March 31, 2025 and 2024"
        )
        == "CONSOLIDATED STATEMENTS OF CASH FLOWS"
    )
    assert (
        canonicalize_metric_context_label(
            "The effects on net income of amounts reclassified from AOCI were as follows (in millions):"
        )
        == "Effects on net income of amounts reclassified from AOCI:"
    )


def test_extract_value_measure_label_strips_period_and_unit_noise():
    assert extract_value_measure_label("Jan 26, 2025 Gross Carrying Amount") == "Gross Carrying Amount"
    assert extract_value_measure_label("Jan 28, 2024 Accumulated Amortization") == "Accumulated Amortization"
    assert extract_value_measure_label("Jan 26, 2025 (In millions)") is None


def test_compress_descriptor_label_trims_overlong_legal_row_headers():
    assert (
        compress_descriptor_label(
            "Preferred stock, $0.001 par value per share, 100 shares authorized; no dividends declared"
        )
        == "Preferred stock"
    )


def test_low_signal_descriptor_labels_are_identified():
    assert is_low_signal_descriptor_label("value per share: 300,000 shares authorized")
    assert is_low_signal_descriptor_label("shares issued and outstanding Class A")
    assert not is_low_signal_descriptor_label("Accumulated other comprehensive income (loss)")


def test_infer_financial_label_domain_recognizes_note_and_content_domains():
    assert infer_financial_label_domain("Note 4 - Net Income Per Share") == "share_eps"
    assert infer_financial_label_domain("Acquisition-related intangible assets") == "intangible_assets"
    assert infer_financial_label_domain("Note 13 - Income Taxes") == "tax"


def test_note_title_conflicts_with_table_content_when_domains_diverge():
    assert note_title_conflicts_with_table_content(
        "Note 4 - Net Income Per Share",
        [],
        "Acquisition-related intangible assets",
        [
            "",
            "Jan 26, 2025 Gross Carrying Amount",
            "Jan 26, 2025 Accumulated Amortization",
            "Jan 26, 2025 Net Carrying Amount",
        ],
    )
    assert not note_title_conflicts_with_table_content(
        "Note 13 - Income Taxes",
        ["Expense (benefit) resulting from"],
        "Income tax expense (benefit)",
        ["2025", "2024"],
    )


def test_trim_conflicting_section_path_drops_incompatible_prefixes_but_keeps_matching_tail():
    assert trim_conflicting_section_path(["Operating expenses"], "Operating income") == []
    assert trim_conflicting_section_path(["Operating expenses", "Net income per share"], "Basic") == ["Net income per share"]
    assert trim_conflicting_section_path(["Expense (benefit) resulting from"], "Income tax expense (benefit)") == [
        "Expense (benefit) resulting from"
    ]
