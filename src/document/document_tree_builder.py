from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from src.models import Block, Document, DocumentNode, DocumentReference
from src.tables import clean_label
from src.utils import load_json, make_id, utc_now_iso


NOTE_REF_RE = re.compile(r"\b(?:see|refer to)\s+(note\s+\d+[a-z]?|item\s+\d+[a-z]?)\b", re.IGNORECASE)
ACCOMPANYING_NOTES_RE = re.compile(r"\bsee accompanying notes\b|\baccompanying notes\b", re.IGNORECASE)
ITEM_TITLE_RE = re.compile(r"^\s*item\s+\d+[a-z]?\b", re.IGNORECASE)
NOTE_TITLE_RE = re.compile(r"^\s*note\s+\d+[a-z]?\b", re.IGNORECASE)


@dataclass(slots=True)
class DocumentTreeBuildResult:
    nodes: list[DocumentNode]
    references: list[DocumentReference]


class DocumentTreeBuilder:
    def build(self, document: Document, blocks: list[Block]) -> DocumentTreeBuildResult:
        if not blocks:
            return DocumentTreeBuildResult(nodes=[], references=[])
        nodes = self._build_nodes(document, blocks)
        references = self._detect_references(blocks, nodes)
        return DocumentTreeBuildResult(nodes=nodes, references=references)

    def _build_nodes(self, document: Document, blocks: list[Block]) -> list[DocumentNode]:
        now = utc_now_iso()
        root = self._node(
            doc_id=document.doc_id,
            parent_node_id=None,
            title=document.title or "Document",
            section_path=[document.title or "Document"],
            blocks=blocks,
            node_type="root",
            reason="Root node covering the full document.",
            now=now,
        )
        nodes = [root]
        heading_indices = [index for index, block in enumerate(blocks) if block.block_type == "heading" and clean_label(block.raw_content)]
        if heading_indices:
            nodes.extend(self._heading_nodes(document, blocks, heading_indices, root.node_id, now))
        else:
            nodes.extend(self._page_fallback_nodes(document, blocks, root.node_id, now))
        nodes.extend(self._table_nodes(document, blocks, nodes, now))
        return sorted(nodes, key=lambda node: (node.start_block_index, node.end_block_index, node.node_type, node.node_id))

    def _heading_nodes(
        self,
        document: Document,
        blocks: list[Block],
        heading_indices: list[int],
        root_node_id: str,
        now: str,
    ) -> list[DocumentNode]:
        nodes: list[DocumentNode] = []
        stack: list[tuple[int, DocumentNode]] = []
        for position, start_index in enumerate(heading_indices):
            end_index = (heading_indices[position + 1] - 1) if position + 1 < len(heading_indices) else len(blocks) - 1
            heading = clean_label(blocks[start_index].raw_content) or f"Section {position + 1}"
            level = self._heading_level(heading)
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent = stack[-1][1] if stack else None
            parent_id = parent.node_id if parent else root_node_id
            section_path = self._section_path(parent, heading, document.title)
            node = self._node(
                doc_id=document.doc_id,
                parent_node_id=parent_id,
                title=heading,
                section_path=section_path,
                blocks=blocks[start_index : end_index + 1],
                node_type="section",
                reason=f"Built from heading block {blocks[start_index].block_id}.",
                now=now,
            )
            nodes.append(node)
            stack.append((level, node))
        return nodes

    def _page_fallback_nodes(self, document: Document, blocks: list[Block], root_node_id: str, now: str) -> list[DocumentNode]:
        grouped: dict[int, list[Block]] = {}
        for block in blocks:
            page = block.page_no if block.page_no is not None else 0
            grouped.setdefault(page, []).append(block)
        nodes: list[DocumentNode] = []
        for page, page_blocks in sorted(grouped.items()):
            title = f"Page {page}" if page else "Document body"
            nodes.append(
                self._node(
                    doc_id=document.doc_id,
                    parent_node_id=root_node_id,
                    title=title,
                    section_path=[document.title or "Document", title],
                    blocks=page_blocks,
                    node_type="page",
                    reason="Fallback node because no heading structure was available.",
                    now=now,
                )
            )
        return nodes

    def _table_nodes(
        self,
        document: Document,
        blocks: list[Block],
        existing_nodes: list[DocumentNode],
        now: str,
    ) -> list[DocumentNode]:
        table_nodes: list[DocumentNode] = []
        for block in blocks:
            if block.block_type != "table":
                continue
            title = self._table_title(block)
            if not title:
                continue
            parent = self._smallest_covering_node(existing_nodes, block.block_index)
            section_path = [*self._path(parent, document.title), title]
            table_nodes.append(
                self._node(
                    doc_id=document.doc_id,
                    parent_node_id=parent.node_id if parent else None,
                    title=title,
                    section_path=section_path,
                    blocks=[block],
                    node_type="table",
                    reason=f"Built from table title in block {block.block_id}.",
                    now=now,
                )
            )
        return table_nodes

    def _detect_references(self, blocks: list[Block], nodes: list[DocumentNode]) -> list[DocumentReference]:
        references: list[DocumentReference] = []
        now = utc_now_iso()
        for block in blocks:
            text = block.raw_content or ""
            matches = [(match.group(0), match.group(1), self._reference_type(match.group(1))) for match in NOTE_REF_RE.finditer(text)]
            matches.extend((match.group(0), "notes", "notes") for match in ACCOMPANYING_NOTES_RE.finditer(text))
            for reference_text, target_hint, reference_type in matches:
                source_node = self._smallest_covering_node(nodes, block.block_index)
                target_node = self._resolve_reference(target_hint, reference_type, nodes)
                references.append(
                    DocumentReference(
                        reference_id=make_id("ref"),
                        doc_id=block.doc_id,
                        source_node_id=source_node.node_id if source_node else None,
                        target_node_id=target_node.node_id if target_node else None,
                        source_block_id=block.block_id,
                        reference_text=reference_text,
                        reference_type=reference_type,
                        target_hint=target_hint,
                        confidence=0.85 if target_node else 0.45,
                        created_at=now,
                    )
                )
        return references

    def _resolve_reference(self, target_hint: str, reference_type: str, nodes: list[DocumentNode]) -> DocumentNode | None:
        hint = clean_label(target_hint).lower()
        if reference_type == "notes":
            candidates = [node for node in nodes if "note" in clean_label(node.title).lower()]
            return candidates[0] if candidates else None
        for node in nodes:
            title = clean_label(node.title).lower()
            if title.startswith(hint) or hint in title:
                return node
        return None

    def _reference_type(self, target_hint: str) -> str:
        lowered = target_hint.lower()
        if lowered.startswith("note"):
            return "note"
        if lowered.startswith("item"):
            return "item"
        return "other"

    def _node(
        self,
        *,
        doc_id: str,
        parent_node_id: str | None,
        title: str,
        section_path: list[str],
        blocks: list[Block],
        node_type: str,
        reason: str,
        now: str,
    ) -> DocumentNode:
        pages = [block.page_no for block in blocks if block.page_no is not None]
        text = " ".join(block.raw_content for block in blocks[:3] if block.raw_content)
        return DocumentNode(
            node_id=make_id("node"),
            doc_id=doc_id,
            parent_node_id=parent_node_id,
            title=title,
            summary=clean_label(text)[:500] or None,
            section_path_json=json.dumps(section_path, ensure_ascii=False),
            start_block_id=blocks[0].block_id,
            end_block_id=blocks[-1].block_id,
            start_block_index=blocks[0].block_index,
            end_block_index=blocks[-1].block_index,
            start_page=min(pages) if pages else None,
            end_page=max(pages) if pages else None,
            node_type=node_type,
            selection_reason=reason,
            created_at=now,
            updated_at=now,
        )

    def _heading_level(self, heading: str) -> int:
        cleaned = heading.strip()
        if ITEM_TITLE_RE.match(cleaned):
            return 1
        if NOTE_TITLE_RE.match(cleaned):
            return 2
        if cleaned.isupper() and len(cleaned.split()) <= 8:
            return 1
        return 2

    def _section_path(self, parent: DocumentNode | None, heading: str, document_title: str) -> list[str]:
        if parent is None:
            return [document_title or "Document", heading]
        return [*self._path(parent, document_title), heading]

    def _path(self, node: DocumentNode | None, document_title: str) -> list[str]:
        if node is None:
            return [document_title or "Document"]
        try:
            loaded = json.loads(node.section_path_json)
        except json.JSONDecodeError:
            loaded = [node.title]
        return [str(item) for item in loaded if str(item)]

    def _table_title(self, block: Block) -> str | None:
        try:
            payload = load_json(block.raw_content) or {}
        except json.JSONDecodeError:
            return None
        return clean_label(payload.get("table_title")) or None

    def _smallest_covering_node(self, nodes: list[DocumentNode], block_index: int) -> DocumentNode | None:
        candidates = [
            node
            for node in nodes
            if node.start_block_index <= block_index <= node.end_block_index and node.node_type != "table"
        ]
        if not candidates:
            return None
        return min(candidates, key=lambda node: node.end_block_index - node.start_block_index)
