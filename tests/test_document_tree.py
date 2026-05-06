from __future__ import annotations

import json
from pathlib import Path

from src.document import DocumentTreeBuilder, NodeSelector
from src.models import Block, Document
from src.pipeline import build_runtime, run_pipeline
from src.ui import services
from src.utils import dump_json


def _doc() -> Document:
    return Document(
        doc_id="doc_tree",
        source_type="txt",
        title="Example Annual Report",
        raw_path="sample.txt",
        file_hash="hash",
        filing_type="annual_report",
        ingestion_time="2026-05-06T00:00:00Z",
        parser_version="test-parser",
    )


def _block(index: int, block_type: str, text: str, page: int | None = 1) -> Block:
    return Block(
        block_id=f"block_{index}",
        doc_id="doc_tree",
        block_type=block_type,  # type: ignore[arg-type]
        block_index=index,
        raw_content=text,
        page_no=page,
        ingestion_time="2026-05-06T00:00:00Z",
    )


def test_document_tree_builder_creates_heading_table_nodes_and_references():
    table_payload = dump_json(
        {
            "table_title": "Consolidated Statements of Operations",
            "column_headers": ["Metric", "2025"],
            "rows": [["Net sales", "100"]],
        }
    )
    blocks = [
        _block(0, "heading", "Item 8. Financial Statements"),
        _block(1, "paragraph", "The following table should be read with the accompanying notes."),
        _block(2, "table", table_payload),
        _block(3, "heading", "Note 1 - Summary of Significant Accounting Policies"),
        _block(4, "paragraph", "See Note 1 for more information."),
    ]

    result = DocumentTreeBuilder().build(_doc(), blocks)
    titles = {node.title for node in result.nodes}

    assert "Example Annual Report" in titles
    assert "Item 8. Financial Statements" in titles
    assert "Consolidated Statements of Operations" in titles
    assert any(node.start_block_id == "block_0" and node.end_block_id == "block_2" for node in result.nodes)
    assert any(reference.reference_type == "notes" for reference in result.references)
    assert any(reference.reference_type == "note" and reference.target_node_id for reference in result.references)


def test_node_selector_ranks_financial_and_event_sections():
    blocks = [
        _block(0, "heading", "Item 8. Financial Statements"),
        _block(1, "paragraph", "Revenue and net income are discussed here."),
        _block(2, "heading", "Item 1A. Risk Factors"),
        _block(3, "paragraph", "Litigation and regulatory risk increased."),
    ]
    result = DocumentTreeBuilder().build(_doc(), blocks)
    selector = NodeSelector()

    financial = selector.select(doc_tree=result.nodes, blocks=blocks, extraction_task="financial_facts", memory_context={})
    events = selector.select(doc_tree=result.nodes, blocks=blocks, extraction_task="events", memory_context={})

    assert financial
    assert "Financial Statements" in " > ".join(financial[0].section_path)
    assert events
    assert "Risk Factors" in " > ".join(events[0].section_path)


def _make_runtime(tmp_path, monkeypatch):
    fake_script = tmp_path / "fake-mineru.ps1"
    fake_script.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "stage.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "final.duckdb"))
    monkeypatch.setenv("MINERU_OUTPUT_ROOT", str(tmp_path / "mineru-output"))
    monkeypatch.setenv("MINERU_SCRIPT_PATH", str(fake_script))
    monkeypatch.setenv("ENABLE_LLM", "false")
    return build_runtime()


class FakeLLMExtractor:
    def __init__(self):
        self.calls: list[tuple[str, dict | None]] = []

    def extract_block(self, *, doc_metadata, block, memory_context, allowed_metric_codes, block_context=None):
        self.calls.append((block.block_id, block_context))
        return [], []


def test_pipeline_llm_extraction_is_limited_to_selected_nodes(tmp_path, monkeypatch):
    runtime = _make_runtime(tmp_path, monkeypatch)
    fake_llm = FakeLLMExtractor()
    runtime.llm_extractor = fake_llm  # type: ignore[assignment]
    sample = tmp_path / "tree_sample.html"
    sample.write_text(
        """
        <html><body>
          <h1>Item 8. Financial Statements</h1>
          <p>Revenue was $100 million for 2025.</p>
          <h1>Item 3. Other Information</h1>
          <p>This section has no extraction target.</p>
        </body></html>
        """,
        encoding="utf-8",
    )

    result = run_pipeline(str(sample), publish_time="2026-05-06T00:00:00Z", runtime=runtime)
    nodes = runtime.stage_repo.list_document_nodes(result.document.doc_id)

    assert nodes
    assert fake_llm.calls
    assert len(fake_llm.calls) < len(result.blocks)
    assert all(call_context and call_context.get("node_id") for _, call_context in fake_llm.calls)


def test_completed_review_lineage_includes_node_and_retrieval_path(tmp_path, monkeypatch):
    runtime = _make_runtime(tmp_path, monkeypatch)
    sample = tmp_path / "apple_quarterly_report_sample.txt"
    sample.write_text(Path("samples/apple_quarterly_report_sample.txt").read_text(encoding="utf-8"), encoding="utf-8")

    result = run_pipeline(str(sample), publish_time="2026-01-30T00:00:00Z", runtime=runtime)
    candidate = runtime.stage_repo.list_financial_fact_candidates(result.document.doc_id)[0]
    task = runtime.review_service.create_review_task(result.document.doc_id)
    runtime.review_service.confirm(task["review_task_id"], candidate.candidate_id)
    runtime.review_service.complete(task["review_task_id"])

    lineage = runtime.final_repo.list_lineage(result.document.doc_id)
    assert lineage
    assert lineage[0].node_id
    retrieval_path = json.loads(lineage[0].retrieval_path_json or "{}")
    assert retrieval_path["node_id"] == lineage[0].node_id

    workspace = services.get_review_workspace(result.document.doc_id)
    assert workspace["nodes"]
    enriched = next(candidate for candidate in workspace["candidates"] if candidate.get("node_id"))
    assert enriched["source_section_path"]
    assert enriched["retrieval_path"]["reason"]
