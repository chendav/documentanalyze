from __future__ import annotations

import csv
import json
import re
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from src.config import Settings
from src.models import Block, Document
from src.tables import (
    build_normalized_table,
    clean_label,
    extract_period_label,
    flatten_header_rows,
    html_table_to_matrix,
    infer_mineru_table_title,
    looks_like_continuation_table,
    needs_period_header_inheritance,
    normalize_ocr_text,
    split_header_rows,
)
from src.utils import dump_json, make_id


DOC_CONTEXT_HINT_RE = re.compile(
    r"\b("
    r"annual report|quarterly report|annual review|quarterly results|earnings release|"
    r"financial statements|consolidated financial statements|form 10[- ]k|form 10[- ]q|"
    r"fiscal year|year ended|quarter ended|as of|"
    r"january|february|march|april|may|june|july|august|september|october|november|december"
    r")\b",
    re.IGNORECASE,
)


class DocumentParser:
    def __init__(self, settings: Settings, command_runner=None) -> None:
        self.settings = settings
        self.command_runner = command_runner or subprocess.run

    def parse_document(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        raw_path = Path(document.raw_path)
        suffix = raw_path.suffix.lower()
        if suffix == ".csv":
            return self._parse_csv(document)
        if suffix == ".html":
            return self._parse_html(document)
        if suffix == ".txt":
            return self._parse_txt(document)
        if suffix == ".docx":
            return self._parse_docx(document)
        if suffix == ".pdf":
            return self._parse_pdf(document)
        raise ValueError(f"Unsupported file type: {suffix}")

    def _parse_docx(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        namespace = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with zipfile.ZipFile(document.raw_path) as archive:
            xml_bytes = archive.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        body = root.find("w:body", namespace)
        if body is None:
            return [], {
                "document_context": document.title,
                "document_title": document.title,
                "entity_hint": self._find_entity_hint(document.title) or document.title,
            }

        blocks: list[Block] = []
        block_index = 0
        cleaned_title = self._clean_document_title(document.title)
        previous_heading = cleaned_title or document.title
        entity_hint = self._find_entity_hint(document.title) or cleaned_title or document.title
        context_fragments: list[str] = []
        self._append_context_fragment(context_fragments, cleaned_title or document.title)

        for child in body:
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                text = self._docx_paragraph_text(child, namespace)
                if not text:
                    continue
                block_type = "heading" if self._docx_paragraph_style(child, namespace).startswith("Heading") else "paragraph"
                if block_type == "heading":
                    previous_heading = text
                    if entity_hint == document.title:
                        entity_hint = self._find_entity_hint(text) or entity_hint
                if self._is_context_candidate(text):
                    self._append_context_fragment(context_fragments, text)
                blocks.append(
                    Block(
                        block_id=make_id("block"),
                        doc_id=document.doc_id,
                        block_type=block_type,
                        block_index=block_index,
                        raw_content=text,
                        event_time=None,
                        publish_time=document.publish_time,
                        ingestion_time=document.ingestion_time,
                        version=document.version,
                    )
                )
                block_index += 1
                continue
            if tag != "tbl":
                continue

            rows = self._docx_table_rows(child, namespace)
            if not rows:
                continue
            header_rows, data_rows = self._split_docx_header_rows(rows)
            if not header_rows and rows:
                header_rows = [rows[0]]
                data_rows = rows[1:]
            table_width = max([*(len(row) for row in header_rows), *(len(row) for row in data_rows), 0])
            if table_width:
                header_rows = [row + [""] * (table_width - len(row)) for row in header_rows]
                data_rows = [row + [""] * (table_width - len(row)) for row in data_rows]
            flattened_headers = flatten_header_rows(header_rows)
            if not flattened_headers and rows:
                flattened_headers = rows[0] + [""] * max(0, table_width - len(rows[0]))
            if table_width and len(flattened_headers) < table_width:
                flattened_headers = flattened_headers + [""] * (table_width - len(flattened_headers))
            doc_context = self._build_document_context(document.title, context_fragments)
            structured = {
                "table_title": previous_heading or cleaned_title or document.title,
                "column_headers": flattened_headers,
                "header_rows": header_rows,
                "row_headers": [row[0] if row else None for row in data_rows],
                "rows": data_rows,
                "footnotes": [],
                "document_context": doc_context,
                "table_source": "docx",
            }
            structured["normalized_table"] = build_normalized_table(
                table_title=str(structured["table_title"]),
                column_headers=[normalize_ocr_text(value) for value in structured["column_headers"]],
                header_rows=[[normalize_ocr_text(value) for value in row] for row in structured["header_rows"]],
                rows=[[normalize_ocr_text(value) for value in row] for row in structured["rows"]],
                footnotes=[],
                document_context=doc_context,
            )
            blocks.append(
                Block(
                    block_id=make_id("block"),
                    doc_id=document.doc_id,
                    block_type="table",
                    block_index=block_index,
                    raw_content=dump_json(structured),
                    event_time=None,
                    publish_time=document.publish_time,
                    ingestion_time=document.ingestion_time,
                    version=document.version,
                )
            )
            block_index += 1

        return blocks, {
            "document_context": self._build_document_context(document.title, context_fragments),
            "document_title": document.title,
            "entity_hint": entity_hint,
        }

    def _parse_csv(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        with Path(document.raw_path).open("r", encoding="utf-8") as handle:
            rows = list(csv.reader(handle))
        if not rows:
            rows = [[]]
        structured = {
            "table_title": document.title,
            "column_headers": rows[0] if rows else [],
            "header_rows": [rows[0] if rows else []],
            "row_headers": [row[0] if row else None for row in rows[1:]],
            "rows": rows[1:],
            "footnotes": [],
            "document_context": document.title,
        }
        structured["normalized_table"] = build_normalized_table(
            table_title=str(structured["table_title"]),
            column_headers=[normalize_ocr_text(value) for value in structured["column_headers"]],
            header_rows=[[normalize_ocr_text(value) for value in row] for row in structured["header_rows"]],
            rows=[[normalize_ocr_text(value) for value in row] for row in structured["rows"]],
            footnotes=[],
            document_context=document.title,
        )
        block = Block(
            block_id=make_id("block"),
            doc_id=document.doc_id,
            block_type="table",
            block_index=0,
            raw_content=dump_json(structured),
            event_time=None,
            publish_time=document.publish_time,
            ingestion_time=document.ingestion_time,
            version=document.version,
        )
        return [block], {"document_context": document.title, "document_title": document.title, "entity_hint": document.title}

    def _parse_html(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        content = Path(document.raw_path).read_text(encoding="utf-8")
        soup = BeautifulSoup(content, "html.parser")
        title = (soup.title.string.strip() if soup.title and soup.title.string else None) or document.title
        entity_hint = self._find_entity_hint(title)
        blocks: list[Block] = []
        block_index = 0
        for element in soup.find_all(["h1", "h2", "h3", "p", "table"]):
            if element.name == "table":
                blocks.append(
                    Block(
                        block_id=make_id("block"),
                        doc_id=document.doc_id,
                        block_type="table",
                        block_index=block_index,
                        raw_content=dump_json(self._extract_html_table(element, self._previous_heading(element), title)),
                        event_time=None,
                        publish_time=document.publish_time,
                        ingestion_time=document.ingestion_time,
                        version=document.version,
                    )
                )
                block_index += 1
                continue
            text = element.get_text(" ", strip=True)
            if not text:
                continue
            block_type = "heading" if element.name in {"h1", "h2", "h3"} else "paragraph"
            blocks.append(
                Block(
                    block_id=make_id("block"),
                    doc_id=document.doc_id,
                    block_type=block_type,
                    block_index=block_index,
                    raw_content=text,
                    event_time=None,
                    publish_time=document.publish_time,
                    ingestion_time=document.ingestion_time,
                    version=document.version,
                )
            )
            block_index += 1
        return blocks, {"document_context": title, "document_title": title, "entity_hint": entity_hint}

    def _docx_paragraph_text(self, paragraph, namespace: dict[str, str]) -> str:
        text_parts = [
            node.text.strip()
            for node in paragraph.findall(".//w:t", namespace)
            if node.text and node.text.strip()
        ]
        return " ".join(text_parts).strip()

    def _docx_paragraph_style(self, paragraph, namespace: dict[str, str]) -> str:
        node = paragraph.find("./w:pPr/w:pStyle", namespace)
        return node.attrib.get(f"{{{namespace['w']}}}val", "") if node is not None else ""

    def _docx_table_rows(self, table, namespace: dict[str, str]) -> list[list[str]]:
        rows: list[list[str]] = []
        for row in table.findall("./w:tr", namespace):
            cells: list[str] = []
            for cell in row.findall("./w:tc", namespace):
                text = " ".join(
                    node.text.strip()
                    for node in cell.findall(".//w:t", namespace)
                    if node.text and node.text.strip()
                ).strip()
                cells.append(text)
            if any(cell for cell in cells):
                rows.append(cells)
        return rows

    def _split_docx_header_rows(self, rows: list[list[str]]) -> tuple[list[list[str]], list[list[str]]]:
        header_rows, data_rows = split_header_rows(rows)
        if not header_rows or not data_rows:
            return header_rows, data_rows
        first_header_label = clean_label(header_rows[-1][0] if header_rows[-1] else "")
        first_data_label = clean_label(data_rows[0][0] if data_rows[0] else "")
        period_cells = [extract_period_label(value) for value in data_rows[0][1:]]
        if (
            first_header_label
            and first_data_label
            and first_header_label.lower() == first_data_label.lower()
            and any(period_cells)
        ):
            header_rows = [*header_rows, data_rows[0]]
            data_rows = data_rows[1:]
        return header_rows, data_rows

    def _parse_txt(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        content = Path(document.raw_path).read_text(encoding="utf-8")
        blocks: list[Block] = []
        for idx, paragraph in enumerate(part.strip() for part in content.split("\n\n") if part.strip()):
            blocks.append(
                Block(
                    block_id=make_id("block"),
                    doc_id=document.doc_id,
                    block_type="paragraph",
                    block_index=idx,
                    raw_content=paragraph,
                    event_time=None,
                    publish_time=document.publish_time,
                    ingestion_time=document.ingestion_time,
                    version=document.version,
                )
            )
        return blocks, {"document_context": document.title, "document_title": document.title, "entity_hint": self._find_entity_hint(document.title)}

    def _parse_pdf(self, document: Document) -> tuple[list[Block], dict[str, str | None]]:
        mineru_json = self._ensure_mineru_content_json(document)
        return self._parse_pdf_with_mineru(document, mineru_json)

    def _parse_pdf_with_mineru(self, document: Document, content_json_path: Path) -> tuple[list[Block], dict[str, str | None]]:
        items = json.loads(content_json_path.read_text(encoding="utf-8"))
        blocks: list[Block] = []
        block_index = 0
        document_context = document.title
        entity_hint: str | None = None
        previous_table_payload: dict[str, object] | None = None
        page_heading_map = self._build_page_heading_map(items)

        for item in items:
            item_type = item.get("type")
            if item_type == "text":
                text = " ".join((item.get("text") or "").split())
                if not text:
                    continue
                if entity_hint is None and self._looks_like_entity(text):
                    entity_hint = text
                if item.get("text_level") == 1 and (not document_context or document_context == document.title):
                    document_context = text
                block_type = "heading" if item.get("text_level") == 1 else "paragraph"
                blocks.append(
                    Block(
                        block_id=make_id("block"),
                        doc_id=document.doc_id,
                        block_type=block_type,
                        block_index=block_index,
                        raw_content=text,
                        page_no=(item.get("page_idx", 0) or 0) + 1,
                        event_time=None,
                        publish_time=document.publish_time,
                        ingestion_time=document.ingestion_time,
                        version=document.version,
                    )
                )
                block_index += 1
                continue

            if item_type == "table":
                page_idx = item.get("page_idx", 0) or 0
                payload = self._extract_mineru_table(
                    item,
                    document_context,
                    page_heading_map.get(page_idx),
                    previous_table_payload,
                )
                previous_table_payload = payload
                blocks.append(
                    Block(
                        block_id=make_id("block"),
                        doc_id=document.doc_id,
                        block_type="table",
                        block_index=block_index,
                        raw_content=dump_json(payload),
                        page_no=page_idx + 1,
                        event_time=None,
                        publish_time=document.publish_time,
                        ingestion_time=document.ingestion_time,
                        version=document.version,
                    )
                )
                block_index += 1

        if blocks:
            return blocks, {"document_context": document_context, "document_title": document.title, "entity_hint": entity_hint}
        raise RuntimeError(f"MinerU produced no parseable blocks for PDF: {document.raw_path}")

    def _build_page_heading_map(self, items: list[dict[str, Any]]) -> dict[int, str]:
        page_heading_map: dict[int, str] = {}
        for item in items:
            if item.get("type") != "text" or item.get("text_level") != 1:
                continue
            text = " ".join((item.get("text") or "").split())
            if not text or self._looks_like_entity(text):
                continue
            page_idx = item.get("page_idx", 0) or 0
            page_heading_map.setdefault(page_idx, text)
        return page_heading_map

    def _clean_pdf_table_rows(self, rows: list[list[str | None]]) -> list[list[str]]:
        cleaned: list[list[str]] = []
        for row in rows:
            cleaned_row = [normalize_ocr_text(cell) if cell is not None else "" for cell in row]
            if any(cell for cell in cleaned_row):
                cleaned.append(cleaned_row)
        return cleaned

    def _build_pdf_table_payload(
        self,
        page,
        table_bbox: tuple[float, float, float, float],
        extracted_rows: list[list[str]],
        document_context: str,
    ) -> dict[str, object]:
        header_rows, data_rows = split_header_rows(extracted_rows)
        if not header_rows and extracted_rows:
            header_rows = [extracted_rows[0]]
            data_rows = extracted_rows[1:]
        flattened_headers = flatten_header_rows(header_rows)
        if not flattened_headers and extracted_rows:
            flattened_headers = extracted_rows[0]
        title_lines = self._collect_pdf_lines_in_band(page, max(table_bbox[1] - 70, 0), table_bbox[1] - 2)
        footnote_lines = self._collect_pdf_lines_in_band(page, table_bbox[3] + 2, min(table_bbox[3] + 60, page.height))
        table_title = title_lines[-1] if title_lines else None
        footnotes = [line for line in footnote_lines if line.lower().startswith("note") or line.startswith("*")]
        normalized_headers = [normalize_ocr_text(value) for value in flattened_headers]
        normalized_header_rows = [[normalize_ocr_text(value) for value in row] for row in header_rows]
        normalized_rows = [[normalize_ocr_text(value) for value in row] for row in data_rows]
        normalized_footnotes = [normalize_ocr_text(value) for value in footnotes]
        normalized_title = normalize_ocr_text(table_title)
        return {
            "table_title": normalized_title,
            "column_headers": normalized_headers,
            "header_rows": normalized_header_rows,
            "row_headers": [normalize_ocr_text(row[0]) if row else None for row in normalized_rows],
            "rows": normalized_rows,
            "footnotes": normalized_footnotes,
            "document_context": document_context,
            "normalized_table": build_normalized_table(
                table_title=normalized_title,
                column_headers=normalized_headers,
                header_rows=normalized_header_rows,
                rows=normalized_rows,
                footnotes=normalized_footnotes,
                document_context=document_context,
            ),
        }

    def _collect_pdf_lines_in_band(self, page, y_start: float, y_end: float) -> list[str]:
        words = page.extract_words(use_text_flow=True, keep_blank_chars=False)
        filtered = [
            word for word in words
            if y_start <= float(word["top"]) <= y_end
        ]
        lines: list[list[dict[str, str | float]]] = []
        for word in sorted(filtered, key=lambda item: (round(float(item["top"]), 1), float(item["x0"]))):
            if not lines or abs(float(lines[-1][0]["top"]) - float(word["top"])) > 3:
                lines.append([word])
            else:
                lines[-1].append(word)
        return [" ".join(item["text"] for item in line).strip() for line in lines if line]

    def _extract_pdf_paragraphs(self, page, table_bboxes: list[tuple[float, float, float, float]]) -> list[str]:
        words = page.extract_words(use_text_flow=True, keep_blank_chars=False)
        filtered_words = [word for word in words if not self._word_inside_any_table(word, table_bboxes)]
        lines: list[list[dict[str, str | float]]] = []
        for word in sorted(filtered_words, key=lambda item: (round(float(item["top"]), 1), float(item["x0"]))):
            if not lines or abs(float(lines[-1][0]["top"]) - float(word["top"])) > 3:
                lines.append([word])
            else:
                lines[-1].append(word)

        line_texts: list[tuple[float, str]] = []
        for line in lines:
            text = " ".join(item["text"] for item in line).strip()
            if text:
                line_texts.append((float(line[0]["top"]), text))

        paragraphs: list[str] = []
        current: list[str] = []
        last_top: float | None = None
        for top, text in line_texts:
            if last_top is not None and top - last_top > 14:
                paragraph = " ".join(current).strip()
                if paragraph:
                    paragraphs.append(paragraph)
                current = [text]
            else:
                current.append(text)
            last_top = top
        if current:
            paragraph = " ".join(current).strip()
            if paragraph:
                paragraphs.append(paragraph)
        return paragraphs

    def _word_inside_any_table(self, word: dict[str, str | float], table_bboxes: list[tuple[float, float, float, float]]) -> bool:
        x0 = float(word["x0"])
        x1 = float(word["x1"])
        top = float(word["top"])
        bottom = float(word["bottom"])
        for bbox in table_bboxes:
            if x0 >= bbox[0] and x1 <= bbox[2] and top >= bbox[1] and bottom <= bbox[3]:
                return True
        return False

    def _extract_html_table(self, table, table_title: str | None, document_context: str) -> dict[str, object]:
        rows = []
        footnotes: list[str] = []
        for tr in table.find_all("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in tr.find_all(["th", "td"])]
            if cells:
                rows.append(cells)
        sibling = table.find_next_sibling()
        while sibling and sibling.name == "p" and sibling.get_text(" ", strip=True).startswith("Note"):
            footnotes.append(sibling.get_text(" ", strip=True))
            sibling = sibling.find_next_sibling()
        headers = rows[0] if rows else []
        data_rows = rows[1:] if len(rows) > 1 else []
        return {
            "table_title": normalize_ocr_text(table_title),
            "column_headers": [normalize_ocr_text(value) for value in headers],
            "header_rows": [[normalize_ocr_text(value) for value in headers]],
            "row_headers": [normalize_ocr_text(row[0]) if row else None for row in data_rows],
            "rows": data_rows,
            "footnotes": [normalize_ocr_text(value) for value in footnotes],
            "document_context": document_context,
            "normalized_table": build_normalized_table(
                table_title=normalize_ocr_text(table_title),
                column_headers=[normalize_ocr_text(value) for value in headers],
                header_rows=[[normalize_ocr_text(value) for value in headers]],
                rows=[[normalize_ocr_text(value) for value in row] for row in data_rows],
                footnotes=[normalize_ocr_text(value) for value in footnotes],
                document_context=document_context,
            ),
        }

    def _extract_mineru_table(
        self,
        item: dict[str, Any],
        document_context: str,
        fallback_title: str | None,
        previous_table_payload: dict[str, object] | None,
    ) -> dict[str, object]:
        table_body = item.get("table_body") or ""
        matrix = html_table_to_matrix(table_body)
        header_rows, data_rows = split_header_rows(matrix)
        flattened_headers = flatten_header_rows(header_rows)
        table_caption = normalize_ocr_text(" ".join(" ".join(part.split()) for part in item.get("table_caption") or [] if part).strip())
        inferred_title = infer_mineru_table_title(matrix)
        table_title = normalize_ocr_text(table_caption or fallback_title or inferred_title or "")
        footnotes = [" ".join(part.split()) for part in item.get("table_footnote") or [] if part]

        if looks_like_continuation_table(table_caption, header_rows, flattened_headers, previous_table_payload):
            table_title = str(previous_table_payload.get("table_title") or table_title)
            flattened_headers = list(previous_table_payload.get("column_headers") or flattened_headers)
            if not footnotes:
                footnotes = list(previous_table_payload.get("footnotes") or [])
        elif needs_period_header_inheritance(flattened_headers, previous_table_payload):
            inherited_headers = list(previous_table_payload.get("column_headers") or [])
            if inherited_headers:
                flattened_headers = [flattened_headers[0] if flattened_headers else "", *inherited_headers[1:]]

        return {
            "table_title": table_title,
            "column_headers": [normalize_ocr_text(value) for value in flattened_headers],
            "header_rows": [[normalize_ocr_text(value) for value in row] for row in header_rows],
            "row_headers": [normalize_ocr_text(row[0]) if row else None for row in data_rows],
            "rows": data_rows,
            "footnotes": [normalize_ocr_text(value) for value in footnotes],
            "document_context": document_context,
            "table_source": "mineru",
            "normalized_table": build_normalized_table(
                table_title=table_title,
                column_headers=[normalize_ocr_text(value) for value in flattened_headers],
                header_rows=[[normalize_ocr_text(value) for value in row] for row in header_rows],
                rows=[[normalize_ocr_text(value) for value in row] for row in data_rows],
                footnotes=[normalize_ocr_text(value) for value in footnotes],
                document_context=document_context,
            ),
        }

    def _ensure_mineru_content_json(self, document: Document) -> Path:
        for stem in self._candidate_mineru_stems(document):
            content_json = self._find_mineru_content_json(stem)
            if content_json:
                return content_json
        self._run_mineru(document.raw_path)
        for stem in self._candidate_mineru_stems(document):
            content_json = self._find_mineru_content_json(stem)
            if content_json:
                return content_json
        raise RuntimeError(f"MinerU did not produce content_list.json for PDF: {document.raw_path}")

    def _candidate_mineru_stems(self, document: Document) -> list[str]:
        raw_stem = Path(document.raw_path).stem
        candidates = [raw_stem]
        if document.title and document.title not in candidates:
            candidates.append(document.title)
        if document.title and raw_stem.endswith(f"_{document.title}") and document.title not in candidates:
            candidates.append(document.title)
        return candidates

    def _run_mineru(self, pdf_path: str) -> None:
        self.settings.mineru_output_root.mkdir(parents=True, exist_ok=True)
        if not self.settings.mineru_script_path.exists():
            raise FileNotFoundError(f"MinerU script not found: {self.settings.mineru_script_path}")
        command = [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(self.settings.mineru_script_path),
            "-PdfPath",
            str(pdf_path),
            "-OutputRoot",
            str(self.settings.mineru_output_root),
            "-Lang",
            self.settings.mineru_lang,
            "-Method",
            self.settings.mineru_method,
        ]
        result = self.command_runner(command, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            stdout = (result.stdout or "").strip()
            stderr = (result.stderr or "").strip()
            raise RuntimeError(f"MinerU failed for {pdf_path}\nstdout:\n{stdout}\nstderr:\n{stderr}")

    def _find_mineru_content_json(self, stem: str) -> Path | None:
        for root in (self.settings.mineru_output_root, Path.cwd() / "samples" / "mineru-output"):
            for subdir in ("txt", "ocr"):
                candidate = root / stem / subdir / f"{stem}_content_list.json"
                if candidate.exists():
                    return candidate
        matches = list(self.settings.mineru_output_root.glob(f"**/{stem}_content_list.json"))
        return matches[0] if matches else None

    def _previous_heading(self, element) -> str | None:
        previous = element.find_previous(["h1", "h2", "h3"])
        if previous:
            return previous.get_text(" ", strip=True)
        return None

    def _find_entity_hint(self, text: str) -> str | None:
        if not text:
            return None
        cleaned = text.replace("_", " ").replace("-", " ").strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        cleaned = re.sub(
            r"\b(?:fy\d{2,4}|q[1-4]\s*\d{2,4}|20\d{2}|19\d{2})\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.sub(
            r"\b(?:annual report|quarterly report|annual review|quarterly results|earnings release|investor update|financial statements|consolidated financial statements|form 10[- ]k|form 10[- ]q|annualreport|quarterlyreport)\b",
            " ",
            cleaned,
            flags=re.IGNORECASE,
        )
        cleaned = re.split(
            r"\b(?:announced|update|results|statement|statements|report)\b",
            cleaned,
            maxsplit=1,
            flags=re.IGNORECASE,
        )[0]
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_:,")
        if not cleaned:
            return None
        words = [word for word in cleaned.split() if word]
        if len(words) > 6:
            return None
        return " ".join(word.capitalize() if word.islower() else word for word in words)

    def _clean_document_title(self, text: str) -> str:
        cleaned = self._find_entity_hint(text)
        return cleaned or text

    def _is_context_candidate(self, text: str) -> bool:
        cleaned = normalize_ocr_text(text)
        if not cleaned or len(cleaned) > 180:
            return False
        return bool(DOC_CONTEXT_HINT_RE.search(cleaned) or self._looks_like_entity(cleaned))

    def _append_context_fragment(self, fragments: list[str], text: str | None) -> None:
        cleaned = normalize_ocr_text(text)
        if not cleaned:
            return
        if cleaned not in fragments:
            fragments.append(cleaned)

    def _build_document_context(self, title: str, fragments: list[str]) -> str:
        ordered: list[str] = []
        for fragment in [self._clean_document_title(title), *fragments]:
            cleaned = normalize_ocr_text(fragment)
            if not cleaned or cleaned in ordered:
                continue
            ordered.append(cleaned)
            if len(ordered) >= 4:
                break
        return " | ".join(ordered)

    def _looks_like_entity(self, text: str) -> bool:
        stripped = text.strip()
        if not stripped:
            return False
        if any(marker in stripped for marker in ["Inc.", "Ltd.", "Corp", "Company", "PLC", "Corporation"]):
            return True
        words = stripped.replace("_", " ").replace("-", " ").split()
        if 1 <= len(words) <= 4 and all(word[:1].isupper() for word in words if word[:1].isalpha()):
            return True
        return False
