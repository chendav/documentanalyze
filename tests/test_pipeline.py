from __future__ import annotations

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet

from src.config import Settings
from src.extraction import CandidateExtractor
from src.models import Block, Document
from src.parsing import DocumentParser
from src.pipeline import build_runtime, run_pipeline
from src.utils import dump_json


def make_runtime(tmp_path, monkeypatch):
    fake_script = tmp_path / "fake-mineru.ps1"
    fake_script.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "stage.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "final.duckdb"))
    monkeypatch.setenv("MINERU_OUTPUT_ROOT", str(tmp_path / "mineru-output"))
    monkeypatch.setenv("MINERU_SCRIPT_PATH", str(fake_script))
    monkeypatch.setenv("PARSER_VERSION", "test-parser")
    monkeypatch.setenv("EXTRACTOR_VERSION", "test-extractor")
    monkeypatch.setenv("EMBEDDING_MODEL", "test-embedding")
    monkeypatch.setenv("VECTOR_DIM", "4")
    return build_runtime()


def build_pdf_sample(path: Path) -> None:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(path), pagesize=letter)
    story = [
        Paragraph("Acme Robotics Q4 2025 Update", styles["Title"]),
        Spacer(1, 12),
        Paragraph("Acme Robotics launched a new warehouse automation platform in Calgary.", styles["BodyText"]),
        Spacer(1, 12),
        Paragraph("Revenue Table (USD million)", styles["Heading2"]),
        Spacer(1, 8),
    ]
    table = Table(
        [
            ["Metric", "Q3 2025", "Q4 2025"],
            ["Revenue", "98", "120"],
            ["Net income", "12", "18"],
        ]
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ]
        )
    )
    story.extend(
        [
            table,
            Spacer(1, 8),
            Paragraph("Note 1: Figures are reported in USD million.", styles["BodyText"]),
        ]
    )
    doc.build(story)


def create_fake_mineru_output(output_root: Path, stem: str) -> Path:
    target_dir = output_root / stem / "txt"
    target_dir.mkdir(parents=True, exist_ok=True)
    content_path = target_dir / f"{stem}_content_list.json"
    content_path.write_text(
        dump_json(
            [
                {"type": "text", "text_level": 1, "text": "Acme Robotics Q4 2025 Update", "page_idx": 0},
                {
                    "type": "text",
                    "text_level": 0,
                    "text": "Acme Robotics launched a new warehouse automation platform in Calgary.",
                    "page_idx": 0,
                },
                {
                    "type": "table",
                    "page_idx": 0,
                    "table_caption": ["Revenue Table (USD million)"],
                    "table_body": """
                    <table>
                      <tr><th>Metric</th><th>Q3 2025</th><th>Q4 2025</th></tr>
                      <tr><td>Revenue</td><td>98</td><td>120</td></tr>
                      <tr><td>Net income</td><td>12</td><td>18</td></tr>
                    </table>
                    """,
                    "table_footnote": ["Note 1: Figures are reported in USD million."],
                },
            ]
        ),
        encoding="utf-8",
    )
    return content_path


def test_table_block_is_not_chunked(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = run_pipeline("samples/company_update.html", publish_time="2026-03-20T00:00:00Z", runtime=runtime)

    table_blocks = [block for block in result.blocks if block.block_type == "table"]
    assert table_blocks
    chunk_block_ids = {chunk.block_id for chunk in runtime.stage_repo.list_chunks(result.document.doc_id)}
    for block in table_blocks:
        assert block.block_id not in chunk_block_ids


def test_text_block_generates_chunks(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = run_pipeline("samples/earnings_note.txt", publish_time="2026-03-21T00:00:00Z", runtime=runtime)

    chunks = runtime.stage_repo.list_chunks(result.document.doc_id)
    assert chunks
    assert all(chunk.block_id for chunk in chunks)


def test_candidate_validation_stays_in_staging_until_review(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = run_pipeline("samples/company_update.html", publish_time="2026-03-20T00:00:00Z", runtime=runtime)

    assert result.validated_fact_candidates
    final_facts = runtime.final_repo.list_financial_facts(result.document.doc_id)
    assert final_facts == []


def test_final_lineage_traces_to_candidate_and_document(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = run_pipeline("samples/company_update.html", publish_time="2026-03-20T00:00:00Z", runtime=runtime)
    task = runtime.review_service.create_review_task(result.document.doc_id)
    first_candidate = runtime.stage_repo.list_financial_fact_candidates(result.document.doc_id)[0]
    runtime.review_service.confirm(task["review_task_id"], first_candidate.candidate_id)
    runtime.review_service.complete(task["review_task_id"])

    lineage = runtime.final_repo.list_lineage(result.document.doc_id)
    candidates = {candidate.candidate_id for candidate in runtime.stage_repo.list_financial_fact_candidates(result.document.doc_id)}
    document = runtime.stage_repo.get_document(result.document.doc_id)
    assert document is not None
    assert Path(document.raw_path).exists()
    assert lineage
    assert all(item.candidate_id in candidates for item in lineage if item.final_table == "financial_facts")


def test_publish_time_can_be_null_and_event_time_stays_null(tmp_path, monkeypatch):
    runtime = make_runtime(tmp_path, monkeypatch)
    result = run_pipeline("samples/earnings_note.txt", runtime=runtime)

    document = runtime.stage_repo.get_document(result.document.doc_id)
    assert document is not None
    assert document.publish_time is None
    assert document.ingestion_time is not None

    final_events = runtime.final_repo.list_events(result.document.doc_id)
    final_facts = runtime.final_repo.list_financial_facts(result.document.doc_id)
    assert all(record.publish_time is None for record in [*final_events, *final_facts])
    assert all(record.event_time is None for record in [*final_events, *final_facts])


def test_pdf_table_is_parsed_as_structured_table_block(tmp_path, monkeypatch):
    pdf_path = tmp_path / "sample.pdf"
    build_pdf_sample(pdf_path)
    runtime = make_runtime(tmp_path, monkeypatch)
    create_fake_mineru_output(tmp_path / "mineru-output", pdf_path.stem)
    result = run_pipeline(str(pdf_path), publish_time="2026-03-20T00:00:00Z", runtime=runtime)

    table_blocks = [block for block in result.blocks if block.block_type == "table"]
    assert table_blocks
    assert result.validated_fact_candidates
    table_block_ids = {block.block_id for block in table_blocks}
    assert any(fact.source_block_id in table_block_ids for fact in result.validated_fact_candidates)
    chunk_block_ids = {chunk.block_id for chunk in runtime.stage_repo.list_chunks(result.document.doc_id)}
    assert table_block_ids.isdisjoint(chunk_block_ids)


def test_pdf_parser_invokes_mineru_when_sidecar_is_missing(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    build_pdf_sample(pdf_path)
    output_root = tmp_path / "mineru-output"
    script_path = tmp_path / "fake-mineru.ps1"
    script_path.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    settings = Settings(
        raw_storage_dir=tmp_path / "raw",
        sqlite_path=tmp_path / "stage.sqlite",
        duckdb_path=tmp_path / "final.duckdb",
        mineru_output_root=output_root,
        mineru_script_path=script_path,
        mineru_lang="en",
        mineru_method="auto",
        parser_version="test-parser",
        extractor_version="test-extractor",
        embedding_model="test-embedding",
        vector_dim=4,
    )
    calls: list[list[str]] = []

    def fake_runner(command, capture_output, text, check):
        calls.append(command)
        create_fake_mineru_output(output_root, pdf_path.stem)

        class Result:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return Result()

    parser = DocumentParser(settings, command_runner=fake_runner)
    document = Document(
        doc_id="doc_pdf",
        source_type="pdf",
        title=pdf_path.stem,
        raw_path=str(pdf_path),
        file_hash="hash",
        publish_time=None,
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
        parser_version="test-parser",
    )

    blocks, context = parser.parse_document(document)

    assert calls
    assert "-PdfPath" in calls[0]
    assert any(block.block_type == "table" for block in blocks)
    assert context["document_context"] == "Acme Robotics Q4 2025 Update"


def test_complex_table_headers_become_periods_not_metric_noise():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_1",
        doc_id="doc_1",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Net sales:",
                "column_headers": ["", "Three Months Ended December 27 2025", "Three Months Ended December 28 2024"],
                "header_rows": [
                    ["", "Three Months Ended December 27,", "Three Months Ended December 28, 2024"],
                    ["", "2025", "December 28, 2024"],
                ],
                "row_headers": ["Products", "Services"],
                "rows": [
                    ["Products", "$ 113,743", "$ 97,960"],
                    ["Services", "30,013", "26,340"],
                    ["Net sales by category:", "", ""],
                    ["iPhone", "$ 85,269", "$ 69,138"],
                ],
                "footnotes": [],
                "document_context": "Apple Inc.",
                "table_source": "mineru",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Apple Inc.", "entity_hint": "Apple Inc."})
    metrics = {candidate.metric for candidate in candidates}
    periods = {candidate.period for candidate in candidates}

    assert "Net sales: | Products" in metrics
    assert "Net sales: | Net sales by category | iPhone" in metrics
    assert "December 27 2025" in periods
    assert "December 28 2024" in periods


def test_note_rows_are_not_projected_to_fact_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_2",
        doc_id="doc_2",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Operations summary",
                "column_headers": ["Operations summary", "Q3 2025", "Q4 2025"],
                "header_rows": [["Operations summary", "Q3 2025", "Q4 2025"]],
                "row_headers": ["Revenue", "Commitments and contingencies", "Total revenue"],
                "rows": [
                    ["Revenue", "100", "120"],
                    ["Commitments and contingencies", "", ""],
                    ["Total revenue", "100", "120"],
                ],
                "footnotes": [],
                "document_context": "Acme Corp.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})
    metrics = {candidate.metric for candidate in candidates}

    assert "Operations summary | Revenue" in metrics
    assert "Operations summary | Total revenue" in metrics
    assert all("Commitments and contingencies" not in metric for metric in metrics)


def test_contextless_total_row_is_not_projected_to_fact_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_contextless_total",
        doc_id="doc_contextless_total",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Microsoft FY25q4 10K",
                "column_headers": ["(In millions) Year Ended June 30,", "2025", "2024"],
                "header_rows": [["(In millions) Year Ended June 30,", "2025", "2024"]],
                "rows": [["Total", "100", "90"]],
                "footnotes": [],
                "document_context": "Microsoft Corporation",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Microsoft Corporation", "entity_hint": "Microsoft"})

    assert candidates == []


def test_descriptor_columns_are_not_projected_to_fact_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_3",
        doc_id="doc_3",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "KPI summary",
                "column_headers": ["Metric", "Line No.", "Q1 2025"],
                "header_rows": [["Metric", "Line No.", "Q1 2025"]],
                "row_headers": ["Revenue"],
                "rows": [["Revenue", "1", "120"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    assert len(candidates) == 1
    assert candidates[0].metric == "KPI summary | Revenue"
    assert candidates[0].value == 120.0


def test_signature_language_is_filtered_from_event_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_text_1",
        doc_id="doc_4",
        block_type="paragraph",
        block_index=0,
        raw_content="The registrant has duly caused this report to be signed on its behalf by the undersigned thereunto duly authorized.",
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    _, events = extractor.process_text_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})
    assert events == []


def test_period_only_rollforward_rows_are_skipped_without_context():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_4",
        doc_id="doc_5",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Three Months Ended March 31, 2025",
                "column_headers": ["Metric", "Q1 2025"],
                "header_rows": [["Metric", "Q1 2025"]],
                "rows": [
                    ["Balance as of December 31, 2024", "100"],
                    ["Additions", "20"],
                    ["Balance as of March 31, 2025", "120"],
                ],
                "footnotes": [],
                "document_context": "Acme Corp.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})
    assert candidates == []


def test_sec_boilerplate_is_removed_from_metric_context():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_5",
        doc_id="doc_6",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "PART I. FINANCIAL INFORMATION ITEM 1. FINANCIAL STATEMENTS",
                "column_headers": ["Current liabilities", "March 31 2025", "December 31 2024"],
                "header_rows": [["Current liabilities", "March 31 2025", "December 31 2024"]],
                "rows": [["Accounts payable", "100", "90"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    assert len(candidates) == 2
    assert all(candidate.metric == "Current Liabilities | Accounts payable" for candidate in candidates)


def test_statement_titles_and_long_row_headers_are_compressed_in_metrics():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_6",
        doc_id="doc_7",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Alphabet Inc. CONSOLIDATED STATEMENTS OF CASH FLOWS (in millions; unaudited) Three Months Ended March 31, 2025 and 2024",
                "column_headers": ["Current liabilities", "March 31 2025", "December 31 2024"],
                "header_rows": [["Current liabilities", "March 31 2025", "December 31 2024"]],
                "rows": [
                    [
                        "Preferred stock, $0.001 par value per share, 100 shares authorized; no dividends declared",
                        "100",
                        "90",
                    ]
                ],
                "footnotes": [],
                "document_context": "Alphabet Inc.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Alphabet Inc.", "entity_hint": "Alphabet Inc."})

    assert len(candidates) == 2
    assert all(
        candidate.metric == "CONSOLIDATED STATEMENTS OF CASH FLOWS | Current Liabilities | Preferred stock"
        for candidate in candidates
    )


def test_rollforward_balance_rows_are_skipped_even_with_section_context():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_7",
        doc_id="doc_8",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Accrued Expenses and Other Current Liabilities",
                "column_headers": ["Metric", "Q1 2025"],
                "header_rows": [["Metric", "Q1 2025"]],
                "rows": [
                    ["Balance as of December 31, 2024", "100"],
                    ["Additions", "20"],
                    ["Payments", "(5)"],
                ],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "Accrued Expenses and Other Current Liabilities",
                    "table_semantics": "rollforward",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Metric", "Q1 2025"],
                    "header_rows": [["Metric", "Q1 2025"]],
                    "value_columns": [{"column_index": 1, "header": "Q1 2025", "period": "Q1 2025", "semantic_type": "period_value"}],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "Balance as of December 31, 2024",
                            "section_path": ["Accrued Expenses and Other Current Liabilities"],
                            "values": [{"column_index": 1, "header": "Q1 2025", "period": "Q1 2025", "semantic_type": "period_value", "raw_value": "100", "numeric_value": 100.0}],
                        },
                        {
                            "row_index": 1,
                            "row_type": "data",
                            "row_header": "Additions",
                            "section_path": ["Accrued Expenses and Other Current Liabilities"],
                            "values": [{"column_index": 1, "header": "Q1 2025", "period": "Q1 2025", "semantic_type": "period_value", "raw_value": "20", "numeric_value": 20.0}],
                        },
                        {
                            "row_index": 2,
                            "row_type": "data",
                            "row_header": "Payments",
                            "section_path": ["Accrued Expenses and Other Current Liabilities"],
                            "values": [{"column_index": 1, "header": "Q1 2025", "period": "Q1 2025", "semantic_type": "period_value", "raw_value": "(5)", "numeric_value": -5.0}],
                        },
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    metrics = {candidate.metric for candidate in candidates}
    assert "Accrued Expenses and Other Current Liabilities | Additions" in metrics
    assert "Accrued Expenses and Other Current Liabilities | Payments" in metrics
    assert all("Balance as of" not in metric for metric in metrics)


def test_conflicting_standard_sections_are_pruned_to_latest_branch():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_8",
        doc_id="doc_9",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "PART I. FINANCIAL INFORMATION ITEM 1. FINANCIAL STATEMENTS",
                "column_headers": ["Metric", "March 31 2025"],
                "header_rows": [["Metric", "March 31 2025"]],
                "rows": [["Retained earnings", "100"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "PART I. FINANCIAL INFORMATION ITEM 1. FINANCIAL STATEMENTS",
                    "table_semantics": "standard",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Metric", "March 31 2025"],
                    "header_rows": [["Metric", "March 31 2025"]],
                    "value_columns": [{"column_index": 1, "header": "March 31 2025", "period": "March 31 2025", "semantic_type": "period_value"}],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "Retained earnings",
                            "section_path": ["Current liabilities", "Stockholders' equity: Preferred stock, $0.001 par value per share"],
                            "values": [{"column_index": 1, "header": "March 31 2025", "period": "March 31 2025", "semantic_type": "period_value", "raw_value": "100", "numeric_value": 100.0}],
                        }
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    assert len(candidates) == 1
    assert candidates[0].metric == "Stockholders' equity: Preferred stock | Retained earnings"


def test_peer_sections_keep_only_latest_sibling_branch():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_9",
        doc_id="doc_10",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Effects on net income of amounts reclassified from AOCI:",
                "column_headers": ["Metric", "March 31 2025"],
                "header_rows": [["Metric", "March 31 2025"]],
                "rows": [["Benefit (provision) for income taxes", "(45)"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "Effects on net income of amounts reclassified from AOCI:",
                    "table_semantics": "standard",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Metric", "March 31 2025"],
                    "header_rows": [["Metric", "March 31 2025"]],
                    "value_columns": [{"column_index": 1, "header": "March 31 2025", "period": "March 31 2025", "semantic_type": "period_value"}],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "Benefit (provision) for income taxes",
                            "section_path": [
                                "Unrealized gains (losses) on available-for-sale investments",
                                "Unrealized gains (losses) on cash flow hedges",
                            ],
                            "values": [{"column_index": 1, "header": "March 31 2025", "period": "March 31 2025", "semantic_type": "period_value", "raw_value": "(45)", "numeric_value": -45.0}],
                        }
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    assert len(candidates) == 1
    assert (
        candidates[0].metric
        == "Effects on net income of amounts reclassified from AOCI: | Unrealized gains (losses) on cash flow hedges | Benefit (provision) for income taxes"
    )


def test_headerish_numeric_rows_are_skipped():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_10",
        doc_id="doc_11",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Effects on net income of amounts reclassified from AOCI:",
                "column_headers": ["Metric", "As of December 31, 2024", "As of March 31, 2025"],
                "header_rows": [],
                "rows": [["AOCI Components Location", "2024", "2025"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "Effects on net income of amounts reclassified from AOCI:",
                    "table_semantics": "standard",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Metric", "As of December 31, 2024", "As of March 31, 2025"],
                    "header_rows": [],
                    "value_columns": [
                        {"column_index": 1, "header": "As of December 31, 2024", "period": "December 31 2024", "semantic_type": "period_value"},
                        {"column_index": 2, "header": "As of March 31, 2025", "period": "March 31 2025", "semantic_type": "period_value"},
                    ],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "AOCI Components Location",
                            "section_path": [],
                            "values": [
                                {"column_index": 1, "header": "As of December 31, 2024", "period": "December 31 2024", "semantic_type": "period_value", "raw_value": "2024", "numeric_value": 2024.0},
                                {"column_index": 2, "header": "As of March 31, 2025", "period": "March 31 2025", "semantic_type": "period_value", "raw_value": "2025", "numeric_value": 2025.0},
                            ],
                        }
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})
    assert candidates == []


def test_incomplete_section_suffix_merges_with_lowercase_continuation_row():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_11",
        doc_id="doc_12",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Offsetting of Derivatives",
                "column_headers": ["Metric", "2025"],
                "header_rows": [["Metric", "2025"]],
                "rows": [["effectiveness Effect of net investment hedges:", "3"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "Offsetting of Derivatives",
                    "table_semantics": "standard",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Metric", "2025"],
                    "header_rows": [["Metric", "2025"]],
                    "value_columns": [{"column_index": 1, "header": "2025", "period": "2025", "semantic_type": "period_value"}],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "effectiveness Effect of net investment hedges:",
                            "section_path": [
                                "Foreign exchange contracts Amount reclassified from AOCI to income",
                                "Amount excluded from the assessment of",
                            ],
                            "values": [{"column_index": 1, "header": "2025", "period": "2025", "semantic_type": "period_value", "raw_value": "3", "numeric_value": 3.0}],
                        }
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    assert len(candidates) == 1
    assert (
        candidates[0].metric
        == "Offsetting of Derivatives | Foreign exchange contracts Amount reclassified from AOCI to income | Amount excluded from the assessment of effectiveness Effect of net investment hedges:"
    )


def test_proxy_summary_table_is_ineligible_for_financial_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_12",
        doc_id="doc_13",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "PROXY SUMMARY",
                "column_headers": ["Matter", "Management Proposals", "Page"],
                "header_rows": [["Matter", "Management Proposals", "Page"]],
                "rows": [["2", "Approval of compensation", "43"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Annual Meeting",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Annual Meeting", "entity_hint": "NVIDIA Corporation"})
    assert candidates == []


def test_compensation_table_is_ineligible_for_financial_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_13",
        doc_id="doc_14",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Summary Compensation Table for Fiscal 2025, 2024, and 2023",
                "column_headers": ["Name and Principal Position", "Year", "Salary ($)", "Stock Awards ($)"],
                "header_rows": [["Name and Principal Position", "Year", "Salary ($)", "Stock Awards ($)"]],
                "rows": [["Jen-Hsun Huang", "2025", "1486199", "38811306"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Proxy Statement",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Proxy Statement", "entity_hint": "NVIDIA Corporation"})
    assert candidates == []


def test_security_ownership_table_is_ineligible_for_financial_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_14",
        doc_id="doc_15",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Security Ownership of Certain Beneficial Owners and Management",
                "column_headers": ["Name of Beneficial Owner", "Shares"],
                "header_rows": [["Name of Beneficial Owner", "Shares"]],
                "rows": [["Jen-Hsun Huang", "922922938"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Proxy Statement",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Proxy Statement", "entity_hint": "NVIDIA Corporation"})
    assert candidates == []


def test_schedule_ii_table_is_ineligible_for_financial_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_15",
        doc_id="doc_16",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "NVIDIA Corporation and Subsidiaries Schedule II - Valuation and Qualifying Accounts",
                "column_headers": ["Description", "Fiscal year 2025", "Write-offs"],
                "header_rows": [["Description", "Fiscal year 2025", "Write-offs"]],
                "rows": [["Allowance for doubtful accounts", "8", "3"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Annual Report",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Annual Report", "entity_hint": "NVIDIA Corporation"})
    assert candidates == []


def test_grant_date_fair_value_table_is_ineligible_for_financial_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_16",
        doc_id="doc_17",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Recently Issued Accounting Pronouncements",
                "column_headers": ["Year Ended Jan 26", "Weighted average grant-date fair value per share"],
                "header_rows": [["Year Ended Jan 26", "Weighted average grant-date fair value per share"]],
                "rows": [["2025", "81.5"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Annual Report",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Annual Report", "entity_hint": "NVIDIA Corporation"})
    assert candidates == []


def test_note_title_bleed_is_removed_when_table_content_domain_conflicts():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_17",
        doc_id="doc_18",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Note 4 - Net Income Per Share",
                "column_headers": [
                    "",
                    "Jan 26, 2025 Gross Carrying Amount",
                    "Jan 26, 2025 Accumulated Amortization",
                    "Jan 26, 2025 Net Carrying Amount",
                ],
                "header_rows": [
                    ["", "Jan 26, 2025", "Jan 26, 2025", "Jan 26, 2025"],
                    ["", "Gross Carrying Amount", "Accumulated Amortization", "Net Carrying Amount"],
                ],
                "rows": [["Acquisition-related intangible assets", "2900", "(2264)", "636"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Annual Report",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Annual Report", "entity_hint": "NVIDIA Corporation"})

    assert candidates
    assert all(not candidate.metric.startswith("Note 4 - Net Income Per Share") for candidate in candidates)
    metrics = {candidate.metric for candidate in candidates}
    assert "Acquisition-related intangible assets | Gross Carrying Amount" in metrics
    assert "Acquisition-related intangible assets | Accumulated Amortization" in metrics
    assert "Acquisition-related intangible assets | Net Carrying Amount" in metrics


def test_section_bleed_is_trimmed_to_matching_tail_sections():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_18",
        doc_id="doc_19",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Consolidated Statements of Income",
                "column_headers": ["Year Ended", "2025"],
                "header_rows": [["Year Ended", "2025"]],
                "rows": [["Basic", "1.23"], ["Operating income", "10"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
                "normalized_table": {
                    "table_title": "Consolidated Statements of Income",
                    "table_semantics": "standard",
                    "document_context": "Acme Corp.",
                    "column_headers": ["Year Ended", "2025"],
                    "header_rows": [["Year Ended", "2025"]],
                    "value_columns": [{"column_index": 1, "header": "2025", "period": "2025", "semantic_type": "period_value"}],
                    "rows": [
                        {
                            "row_index": 0,
                            "row_type": "data",
                            "row_header": "Basic",
                            "section_path": ["Operating expenses", "Net income per share"],
                            "values": [{"column_index": 1, "header": "2025", "period": "2025", "semantic_type": "period_value", "raw_value": "1.23", "numeric_value": 1.23}],
                        },
                        {
                            "row_index": 1,
                            "row_type": "data",
                            "row_header": "Operating income",
                            "section_path": ["Operating expenses"],
                            "values": [{"column_index": 1, "header": "2025", "period": "2025", "semantic_type": "period_value", "raw_value": "10", "numeric_value": 10.0}],
                        },
                    ],
                },
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    metrics = {candidate.metric for candidate in candidates}
    assert "Consolidated Statements of Income | Net income per share | Basic" in metrics
    assert "Consolidated Statements of Income | Operating income" in metrics
    assert "Consolidated Statements of Income | Operating expenses | Net income per share | Basic" not in metrics
    assert "Consolidated Statements of Income | Operating expenses | Operating income" not in metrics


def test_measure_labels_are_appended_only_for_multi_measure_value_columns():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_19",
        doc_id="doc_20",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Intangible assets",
                "column_headers": [
                    "",
                    "Jan 26, 2025 Gross Carrying Amount",
                    "Jan 26, 2025 Accumulated Amortization",
                    "Jan 26, 2025 Net Carrying Amount",
                ],
                "header_rows": [
                    ["", "Jan 26, 2025", "Jan 26, 2025", "Jan 26, 2025"],
                    ["", "Gross Carrying Amount", "Accumulated Amortization", "Net Carrying Amount"],
                ],
                "rows": [["Acquisition-related intangible assets", "2900", "(2264)", "636"]],
                "footnotes": [],
                "document_context": "Acme Corp.",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Acme Corp.", "entity_hint": "Acme Corp."})

    metrics = {candidate.metric for candidate in candidates}
    assert "Intangible assets | Acquisition-related intangible assets | Gross Carrying Amount" in metrics
    assert "Intangible assets | Acquisition-related intangible assets | Accumulated Amortization" in metrics
    assert "Intangible assets | Acquisition-related intangible assets | Net Carrying Amount" in metrics


def test_attribute_numeric_columns_are_not_projected_to_fact_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_20",
        doc_id="doc_21",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Debt maturity profile",
                "column_headers": ["Instrument", "Expected Remaining Term (years)", "Effective Interest Rate", "Q1 2025"],
                "header_rows": [["Instrument", "Expected Remaining Term (years)", "Effective Interest Rate", "Q1 2025"]],
                "rows": [["Senior notes", "5.2", "3.8", "1200"]],
                "footnotes": [],
                "document_context": "NVIDIA Corporation Annual Report",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "NVIDIA Corporation Annual Report", "entity_hint": "NVIDIA Corporation"})

    assert len(candidates) == 1
    assert candidates[0].metric == "Debt maturity profile | Senior notes"
    assert candidates[0].value == 1200.0


def test_note_table_without_financial_signal_is_ineligible_for_fact_projection():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_table_21",
        doc_id="doc_22",
        block_type="table",
        block_index=0,
        raw_content=dump_json(
            {
                "table_title": "Note 7 - Governance and Board Composition",
                "column_headers": ["Director", "Years on Board"],
                "header_rows": [["Director", "Years on Board"]],
                "rows": [["Jane Doe", "7"]],
                "footnotes": [],
                "document_context": "Example Proxy Statement",
            }
        ),
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    candidates = extractor.process_table_block(block, {"document_context": "Example Proxy Statement", "entity_hint": "Example Corp."})
    assert candidates == []


def test_proxy_record_date_language_is_filtered_from_event_candidates():
    extractor = CandidateExtractor("test-extractor")
    block = Block(
        block_id="block_text_2",
        doc_id="doc_23",
        block_type="paragraph",
        block_index=0,
        raw_content="Stockholders of record on April 1, 2025 are entitled to vote at the annual meeting pursuant to the proxy materials.",
        page_no=1,
        event_time=None,
        publish_time="2026-03-20T00:00:00Z",
        ingestion_time="2026-03-27T00:00:00Z",
        version=1,
    )

    _, events = extractor.process_text_block(block, {"document_context": "Example Proxy Statement", "entity_hint": "Example Corp."})
    assert events == []
