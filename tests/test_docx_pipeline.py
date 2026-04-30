from __future__ import annotations

import zipfile
from pathlib import Path

from src.pipeline import build_runtime, run_pipeline


def _make_runtime(tmp_path, monkeypatch):
    fake_script = tmp_path / "fake-mineru.ps1"
    fake_script.write_text("Write-Output 'fake mineru'", encoding="utf-8")
    monkeypatch.setenv("RAW_STORAGE_DIR", str(tmp_path / "raw"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "stage.sqlite"))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "final.duckdb"))
    monkeypatch.setenv("MINERU_OUTPUT_ROOT", str(tmp_path / "mineru-output"))
    monkeypatch.setenv("MINERU_SCRIPT_PATH", str(fake_script))
    monkeypatch.setenv("LLM_PROVIDER", "none")
    return build_runtime()


def _write_fake_docx(path: Path) -> None:
    document_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p>
      <w:pPr><w:pStyle w:val="Heading1" /></w:pPr>
      <w:r><w:t>Microsoft FY25q4 10K</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>For the year ended June 30, 2025.</w:t></w:r>
    </w:p>
    <w:p>
      <w:r><w:t>Revenue was $12 billion for the quarter ended March 31, 2025.</w:t></w:r>
    </w:p>
    <w:tbl>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Metric</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Year Ended</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>Year Ended</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Metric</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>June 30, 2024</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>June 30, 2025</w:t></w:r></w:p></w:tc>
      </w:tr>
      <w:tr>
        <w:tc><w:p><w:r><w:t>Revenue</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>19</w:t></w:r></w:p></w:tc>
        <w:tc><w:p><w:r><w:t>22</w:t></w:r></w:p></w:tc>
      </w:tr>
    </w:tbl>
    <w:sectPr />
  </w:body>
</w:document>
"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
</Types>
"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document_xml)


def test_docx_pipeline_parses_paragraphs_and_tables(tmp_path, monkeypatch):
    runtime = _make_runtime(tmp_path, monkeypatch)
    docx_path = tmp_path / "microsoft_FY25q4_10K.docx"
    _write_fake_docx(docx_path)

    result = run_pipeline(str(docx_path), publish_time="2025-04-01T00:00:00Z", runtime=runtime)

    assert any(block.block_type == "heading" for block in result.blocks)
    assert any(block.block_type == "paragraph" for block in result.blocks)
    assert any(block.block_type == "table" for block in result.blocks)
    assert result.validated_fact_candidates
    assert result.financial_facts == []
    assert any(fact.entity_id == "microsoft_corporation" for fact in result.validated_fact_candidates)
    assert any(fact.event_time == "2025-06-30T00:00:00Z" for fact in result.validated_fact_candidates)
    assert all("fy25q4" not in (fact.metric or "").lower() for fact in result.validated_fact_candidates)
    assert all("10k" not in (fact.metric or "").lower() for fact in result.validated_fact_candidates)
