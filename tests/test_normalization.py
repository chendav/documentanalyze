from __future__ import annotations

from src.entity import EntityNormalizer
from src.extraction import CandidateExtractor
from src.metrics import MetricNormalizer
from src.models import Block
from src.tables import build_normalized_table, extract_period_label, is_low_signal_descriptor_label, strip_leading_period_context
from src.time_resolution import resolve_relative_time, resolve_table_event_time, resolve_text_event_time
from src.utils import dump_json


def test_resolve_table_event_time_from_quarter_header():
    resolved = resolve_table_event_time("2023Q1")

    assert resolved.event_time == "2023-03-31T00:00:00Z"
    assert resolved.event_time_precision == "quarter"
    assert resolved.event_time_source == "table_header"


def test_resolve_text_event_time_from_explicit_quarter_end_phrase():
    resolved = resolve_text_event_time("Revenue increased for the quarter ended March 31, 2025.")

    assert resolved.event_time == "2025-03-31T00:00:00Z"
    assert resolved.event_time_precision == "day"
    assert resolved.event_time_source == "explicit"


def test_resolve_table_event_time_from_year_ended_header():
    resolved = resolve_table_event_time("Year Ended June 30, 2025")

    assert resolved.event_time == "2025-06-30T00:00:00Z"
    assert resolved.event_time_precision == "day"
    assert resolved.event_time_source == "table_header"


def test_resolve_table_event_time_from_abbreviated_month_header():
    resolved = resolve_table_event_time("AS AT DEC. 31 2025")

    assert resolved.event_time == "2025-12-31T00:00:00Z"
    assert resolved.event_time_precision == "day"
    assert resolved.event_time_source == "table_header"


def test_extract_period_label_handles_split_year_and_ignores_zip_code():
    assert extract_period_label("202 5") == "2025"
    assert extract_period_label("Washington, D.C. 20549") is None


def test_strip_leading_period_context_removes_date_prefix_only():
    assert strip_leading_period_context("June 30, 2025 Changes in Fair Value Recorded in Other Comprehensive Income") == "Changes in Fair Value Recorded in Other Comprehensive Income"
    assert strip_leading_period_context("June 30 | Derivative assets") == "Derivative assets"
    assert strip_leading_period_context("Year Ending June 30 | Operating Leases") == "Operating Leases"
    assert strip_leading_period_context("June 30,") == ""
    assert strip_leading_period_context("2025 Revenue") == "Revenue"
    assert strip_leading_period_context("Revenue") == "Revenue"


def test_ratio_descriptor_rows_are_low_signal():
    assert is_low_signal_descriptor_label("As a percent of revenue")
    assert is_low_signal_descriptor_label("As a percentage of revenue")
    assert not is_low_signal_descriptor_label("Revenue")


def test_resolve_relative_time_requires_anchor():
    assert resolve_relative_time("last year revenue").event_time is None

    anchored = resolve_relative_time("last year revenue", publish_time="2026-05-01T00:00:00Z")
    assert anchored.event_time == "2025-12-31T00:00:00Z"
    assert anchored.event_time_precision == "year"
    assert anchored.event_time_source == "relative"


def test_entity_normalizer_maps_common_aliases():
    normalizer = EntityNormalizer()

    apple = normalizer.normalize("AAPL")
    alphabet = normalizer.normalize("Google")
    microsoft = normalizer.normalize("MSFT")

    assert apple.entity_id == "apple_inc"
    assert apple.entity == "Apple Inc."
    assert alphabet.entity_id == "alphabet_inc"
    assert alphabet.entity == "Alphabet Inc."
    assert microsoft.entity_id == "microsoft_corporation"
    assert microsoft.entity == "Microsoft Corporation"


def test_metric_normalizer_maps_common_aliases():
    normalizer = MetricNormalizer()

    assert normalizer.normalize("Net income").metric_code == "net_income"
    assert normalizer.normalize("Profit").metric_code == "net_income"
    assert normalizer.normalize("Net sales").metric_code == "revenue"
    assert normalizer.normalize("Gross profit").metric_code == "gross_profit"
    assert normalizer.normalize("Research and development").metric_code == "research_and_development"
    assert normalizer.normalize("Selling, general and administrative").metric_code == "selling_general_and_administrative"
    assert normalizer.normalize("Operating cash flow").metric_code == "operating_cash_flow"
    assert normalizer.normalize("Free cash flow").metric_code == "free_cash_flow"
    assert normalizer.normalize("Goodwill").metric_code == "goodwill"
    assert normalizer.normalize("Contract liabilities").metric_code == "contract_liabilities"
    assert normalizer.normalize("Income before provision for income taxes").metric_code == "income_before_taxes"
    assert normalizer.normalize("Other income (expense), net").metric_code == "other_income_expense_net"
    assert normalizer.normalize("Provision for income taxes").metric_code == "provision_for_income_taxes"
    assert normalizer.normalize("Other comprehensive income (loss)").metric_code == "other_comprehensive_income"
    assert normalizer.normalize("Amounts reclassified from AOCI").metric_code == "aoci_reclassification"
    assert normalizer.normalize("Corporate debt securities").metric_code == "debt_securities"
    assert normalizer.normalize("Marketable securities").metric_code == "marketable_securities"
    assert normalizer.normalize("Property, plant and equipment, net").metric_code == "property_plant_equipment_net"
    assert normalizer.normalize("Deferred income tax assets").metric_code == "deferred_income_tax_assets"
    assert normalizer.normalize("Cash generated by/(used in) investing activities").metric_code == "investing_cash_flow"
    assert normalizer.normalize("Foreign currency exchange gain (loss), net").metric_code == "foreign_currency_exchange_gain_loss"
    assert normalizer.normalize("Gain (loss) on equity securities, net").metric_code == "gain_loss_on_equity_securities"
    assert normalizer.normalize("Income (loss) and impairment from equity method investments, net").metric_code == "equity_method_investments_net"
    assert normalizer.normalize("Common stock").metric_code == "common_stock"
    assert normalizer.normalize("Repurchases of stock").metric_code == "share_repurchases"
    assert normalizer.normalize("Basic", context="Net income per share").metric_code == "eps_basic"
    assert normalizer.normalize("Capital expenditures").metric_code == "capital_expenditures"
    assert normalizer.normalize("Capital expenditures").metric_tier == "extended"
    assert normalizer.normalize("Long-lived assets by geography").metric_code is None
    assert normalizer.normalize("Long-lived assets by geography").metric_tier == "display_only"


def test_extractor_populates_normalized_identity_metric_and_event_time_fields():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_norm_1",
        doc_id="doc_norm_1",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Net sales",
                "column_headers": ["Metric", "2023Q1"],
                "header_rows": [["Metric", "2023Q1"]],
                "rows": [["Revenue", "120"]],
                "footnotes": [],
                "document_context": "Apple Inc.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Apple Inc.", "entity_hint": "AAPL"})

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.entity_id == "apple_inc"
    assert candidate.entity == "Apple Inc."
    assert candidate.metric_code == "revenue"
    assert candidate.event_time == "2023-03-31T00:00:00Z"
    assert candidate.event_time_precision == "quarter"
    assert candidate.event_time_source == "table_header"


def test_build_normalized_table_inherits_period_headers_across_blank_docx_columns():
    normalized = build_normalized_table(
        table_title="Summary",
        column_headers=["Metric", "", "202 5", "", "", "202 4", "", "Percentage Change", "", "", ""],
        header_rows=[["Metric", "", "202 5", "", "", "202 4", "", "Percentage Change", "", "", ""]],
        rows=[
            ["Revenue", "", "$", "281,724", "", "", "$", "245,122", "", "", "15%", ""],
        ],
        footnotes=[],
        document_context="Microsoft Corporation",
    )

    row_values = normalized["rows"][0]["values"]
    periods = [value["period"] for value in row_values]
    semantics = [value["semantic_type"] for value in row_values]

    assert "2025" in periods
    assert "2024" in periods
    assert "attribute_numeric" in semantics


def test_build_normalized_table_uses_table_period_hint_from_header_rows():
    normalized = build_normalized_table(
        table_title="Summary",
        column_headers=["(In millions) June 30, 2025 Changes in Fair Value Recorded in Other Comprehensive Income", "", "Fair Value Level", "", "", "Adjusted Cost Basis"],
        header_rows=[
            ["(In millions)", "", "Fair Value Level", "", "", "Adjusted Cost Basis"],
            ["June 30, 2025", "", "", "", "", ""],
            ["Changes in Fair Value Recorded in Other Comprehensive Income", "", "", "", "", ""],
        ],
        rows=[
            ["Commercial paper", "", "Level 2", "", "", "4,666"],
        ],
        footnotes=[],
        document_context="Microsoft Corporation",
    )

    assert normalized["table_period_hint"] == "June 30 2025"
    value_entry = normalized["rows"][0]["values"][-1]
    assert value_entry["period"] == "June 30 2025"


def test_build_normalized_table_uses_leftmost_header_period_even_with_dimension_headers():
    normalized = build_normalized_table(
        table_title="Subsidiaries",
        column_headers=["AS AT DEC. 31, 2025", "Infrastructure", "Private Equity", "Total"],
        header_rows=[["AS AT DEC. 31, 2025", "Infrastructure", "Private Equity", "Total"]],
        rows=[["Cash and cash equivalents", "515", "78", "708"]],
        footnotes=[],
        document_context="Brookfield Corporation",
    )

    assert normalized["table_period_hint"] == "DEC 31 2025"
    assert [value["period"] for value in normalized["rows"][0]["values"]] == ["DEC 31 2025", "DEC 31 2025", "DEC 31 2025"]


def test_build_normalized_table_uses_anchor_rows_to_attach_periods_to_measure_columns():
    normalized = build_normalized_table(
        table_title="Assets",
        column_headers=["Metric", "Current Distribution Rate1", "Distribution Hurdless (per unit)2", "Incentive Distributions"],
        header_rows=[],
        rows=[
            ["AS AT DEC. 31", "2025", "2024", "2023"],
            ["Brookfield Asset", "5.1", "4.7", "4.2"],
        ],
        footnotes=[],
        document_context="Brookfield Corporation",
    )

    assert len(normalized["rows"]) == 1
    value_entries = normalized["rows"][0]["values"]
    assert [value["period"] for value in value_entries] == ["DEC 31 2025", "DEC 31 2024", "DEC 31 2023"]
    assert [value["measure_label"] for value in value_entries] == [
        "Current Distribution Rate",
        "Distribution Hurdless per unit",
        "Incentive Distributions",
    ]


def test_extractor_uses_anchor_row_periods_for_event_time():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_brookfield_anchor",
        doc_id="doc_brookfield_anchor",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Assets",
                "column_headers": ["Metric", "Current Distribution Rate1", "Distribution Hurdless (per unit)2", "Incentive Distributions"],
                "header_rows": [],
                "rows": [
                    ["AS AT DEC. 31", "2025", "2024", "2023"],
                    ["Brookfield Asset", "5.1", "4.7", "4.2"],
                ],
                "footnotes": [],
                "document_context": "Brookfield Corporation",
            }
        ),
        page_no=1,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-29T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(
        block,
        {
            "document_context": "Brookfield Corporation",
            "entity_hint": "Brookfield",
        },
    )

    assert [candidate.event_time for candidate in candidates] == [
        "2025-12-31T00:00:00Z",
        "2024-12-31T00:00:00Z",
        "2023-12-31T00:00:00Z",
    ]


def test_extractor_rebuilds_stale_normalized_table_when_anchor_row_periods_are_missing():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_brookfield_stale",
        doc_id="doc_brookfield_stale",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Assets",
                "column_headers": ["Metric", "Current Distribution Rate1", "Distribution Hurdless (per unit)2", "Incentive Distributions"],
                "header_rows": [],
                "rows": [
                    ["AS AT DEC. 31", "2025", "2024", "2023"],
                    ["Brookfield Asset", "5.1", "4.7", "4.2"],
                ],
                "footnotes": [],
                "document_context": "Brookfield Corporation",
                "normalized_table": {
                    "table_title": "Assets",
                    "table_semantics": "standard",
                    "column_headers": ["Metric", "Current Distribution Rate1", "Distribution Hurdless (per unit)2", "Incentive Distributions"],
                    "header_rows": [],
                    "table_period_hint": None,
                    "value_columns": [
                        {"column_index": 1, "header": "Current Distribution Rate1", "period": None, "measure_label": "Current Distribution Rate", "semantic_type": "measure_value"},
                        {"column_index": 2, "header": "Distribution Hurdless (per unit)2", "period": None, "measure_label": "Distribution Hurdless per unit", "semantic_type": "measure_value"},
                        {"column_index": 3, "header": "Incentive Distributions", "period": None, "measure_label": "Incentive Distributions", "semantic_type": "measure_value"},
                    ],
                    "rows": [
                        {
                            "row_type": "data",
                            "row_header": "AS AT DEC. 31",
                            "section_path": [],
                            "rollforward_phase": None,
                            "values": [
                                {"column_index": 1, "header": "Current Distribution Rate1", "period": None, "measure_label": "Current Distribution Rate", "semantic_type": "measure_value", "raw_value": "2025", "numeric_value": 2025.0},
                                {"column_index": 2, "header": "Distribution Hurdless (per unit)2", "period": None, "measure_label": "Distribution Hurdless per unit", "semantic_type": "measure_value", "raw_value": "2024", "numeric_value": 2024.0},
                                {"column_index": 3, "header": "Incentive Distributions", "period": None, "measure_label": "Incentive Distributions", "semantic_type": "measure_value", "raw_value": "2023", "numeric_value": 2023.0},
                            ],
                        },
                        {
                            "row_type": "data",
                            "row_header": "Brookfield Asset",
                            "section_path": [],
                            "rollforward_phase": None,
                            "values": [
                                {"column_index": 1, "header": "Current Distribution Rate1", "period": None, "measure_label": "Current Distribution Rate", "semantic_type": "measure_value", "raw_value": "5.1", "numeric_value": 5.1},
                                {"column_index": 2, "header": "Distribution Hurdless (per unit)2", "period": None, "measure_label": "Distribution Hurdless per unit", "semantic_type": "measure_value", "raw_value": "4.7", "numeric_value": 4.7},
                                {"column_index": 3, "header": "Incentive Distributions", "period": None, "measure_label": "Incentive Distributions", "semantic_type": "measure_value", "raw_value": "4.2", "numeric_value": 4.2},
                            ],
                        },
                    ],
                },
            }
        ),
        page_no=1,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-29T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(
        block,
        {
            "document_context": "Brookfield Corporation",
            "entity_hint": "Brookfield",
        },
    )

    assert [candidate.event_time for candidate in candidates] == [
        "2025-12-31T00:00:00Z",
        "2024-12-31T00:00:00Z",
        "2023-12-31T00:00:00Z",
    ]


def test_build_normalized_table_combines_year_and_quarter_anchor_rows():
    normalized = build_normalized_table(
        table_title="Class A Preferred Shares",
        column_headers=["", "Distribution per Security 2025 $", "Distribution per Security 2024", "Distribution per Security 2023"],
        header_rows=[],
        rows=[
            ["FOR THE PERIODS ENDED (MILLIONS, EXCEPT PER SHARE AMOUNTS)", "2025", "2025", "2025", "2025", "2024", "2024", "2024", "2024"],
            ["FOR THE PERIODS ENDED (MILLIONS, EXCEPT PER SHARE AMOUNTS)", "Q4", "Q3", "Q2", "Q1", "Q4", "Q3", "Q2", "Q1"],
            ["Revenues", "$20,156", "$18,917", "$18,083", "$17,944", "$19,426", "$20,623", "$23,050", "$22,907"],
        ],
        footnotes=[],
        document_context="Brookfield Corporation",
    )

    periods = [value["period"] for value in normalized["rows"][0]["values"]]
    assert periods == ["2025Q4", "2025Q3", "2025Q2", "2025Q1", "2024Q4", "2024Q3", "2024Q2", "2024Q1"]


def test_process_table_block_falls_back_to_grouped_measure_labels_for_period_anchor_tables():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_test",
        doc_id="doc_test",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Microsoft FY25q4 10K",
                "column_headers": [
                    "(In millions) Year Ending June 30,",
                    "",
                    "Operating Leases",
                    "",
                    "",
                    "Finance Leases",
                    "",
                    "",
                    "",
                ],
                "document_context": "Microsoft Corporation",
                "normalized_table": {
                    "table_semantics": "standard",
                    "table_period_hint": None,
                    "column_headers": [
                        "(In millions) Year Ending June 30,",
                        "",
                        "Operating Leases",
                        "",
                        "",
                        "Finance Leases",
                        "",
                        "",
                        "",
                    ],
                    "value_columns": [],
                    "rows": [
                        {
                            "row_type": "data",
                            "row_header": "202 6",
                            "section_path": ["(In millions) Year Ending June 30,"],
                            "values": [
                                {
                                    "column_index": 3,
                                    "header": "",
                                    "measure_label": None,
                                    "numeric_value": 6111.0,
                                    "period": None,
                                    "raw_value": "6,111",
                                    "semantic_type": "measure_value",
                                },
                                {
                                    "column_index": 7,
                                    "header": "",
                                    "measure_label": None,
                                    "numeric_value": 5008.0,
                                    "period": None,
                                    "raw_value": "5,008",
                                    "semantic_type": "measure_value",
                                },
                            ],
                        }
                    ],
                },
            }
        ),
        ingestion_time="2026-03-28T00:00:00Z",
    )

    facts = extractor.process_table_block(
        block,
        {
            "document_context": "Microsoft Corporation",
            "document_title": "Microsoft FY25q4 10K",
            "entity_hint": "Microsoft",
        },
    )

    metrics = sorted(fact.metric for fact in facts)
    periods = sorted(fact.period for fact in facts)
    assert metrics == ["Finance Leases", "Operating Leases"]
    assert periods == ["June 30 2026", "June 30 2026"]
