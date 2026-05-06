from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from src.models import Block, DocumentNode
from src.tables import clean_label


FINANCIAL_TERMS = {
    "financial": 2.0,
    "statement": 2.0,
    "operations": 2.0,
    "income": 2.0,
    "balance": 1.8,
    "cash flow": 2.0,
    "assets": 1.5,
    "liabilities": 1.5,
    "revenue": 1.7,
    "sales": 1.7,
    "earnings": 1.5,
    "note": 0.6,
}
EVENT_TERMS = {
    "risk": 2.0,
    "management": 1.6,
    "dividend": 2.0,
    "buyback": 2.0,
    "repurchase": 2.0,
    "litigation": 2.0,
    "guidance": 2.0,
    "capital": 1.4,
    "announcement": 1.5,
}


@dataclass(slots=True)
class SelectedNode:
    node_id: str
    score: float
    reason: str
    matched_terms: list[str] = field(default_factory=list)
    section_path: list[str] = field(default_factory=list)
    start_block_index: int = 0
    end_block_index: int = 0

    def model_dump(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "score": self.score,
            "reason": self.reason,
            "matched_terms": self.matched_terms,
            "section_path": self.section_path,
            "start_block_index": self.start_block_index,
            "end_block_index": self.end_block_index,
        }


class NodeSelector:
    def select(
        self,
        *,
        doc_tree: list[DocumentNode],
        blocks: list[Block],
        extraction_task: str,
        memory_context: dict[str, Any],
        limit: int = 12,
    ) -> list[SelectedNode]:
        terms = FINANCIAL_TERMS if extraction_task == "financial_facts" else EVENT_TERMS
        block_map = {block.block_index: block for block in blocks}
        selected: list[SelectedNode] = []
        for node in doc_tree:
            if node.node_type == "root":
                continue
            text = self._node_text(node, block_map)
            search = " ".join([node.title, " ".join(self._path(node)), node.summary or "", text]).lower()
            score = 0.0
            matched: list[str] = []
            for term, weight in terms.items():
                if term in search:
                    score += weight
                    matched.append(term)
            memory_hits = self._memory_hits(search, memory_context)
            if memory_hits:
                score += min(3.0, len(memory_hits) * 0.8)
                matched.extend(memory_hits[:5])
            if node.node_type == "table" and extraction_task == "financial_facts":
                score += 2.0
                matched.append("table")
            if extraction_task == "events" and node.node_type == "section":
                score += 0.3
            if score <= 0:
                continue
            reason = self._reason(extraction_task, matched, node)
            selected.append(
                SelectedNode(
                    node_id=node.node_id,
                    score=round(score, 4),
                    reason=reason,
                    matched_terms=matched,
                    section_path=self._path(node),
                    start_block_index=node.start_block_index,
                    end_block_index=node.end_block_index,
                )
            )
        selected.sort(key=lambda item: (-item.score, item.start_block_index, item.node_id))
        return selected[:limit]

    def blocks_for_selection(self, selected_nodes: list[SelectedNode], blocks: list[Block]) -> dict[str, dict[str, Any]]:
        selected_by_block: dict[str, dict[str, Any]] = {}
        for selected in selected_nodes:
            for block in blocks:
                if selected.start_block_index <= block.block_index <= selected.end_block_index:
                    current = selected_by_block.get(block.block_id)
                    if current is None or selected.score > float(current["score"]):
                        selected_by_block[block.block_id] = selected.model_dump()
        return selected_by_block

    def _node_text(self, node: DocumentNode, block_map: dict[int, Block]) -> str:
        parts = []
        for index in range(node.start_block_index, node.end_block_index + 1):
            block = block_map.get(index)
            if block is not None:
                parts.append(block.raw_content[:1500])
        return " ".join(parts)

    def _memory_hits(self, search: str, memory_context: dict[str, Any]) -> list[str]:
        hits: list[str] = []
        for alias in memory_context.get("metric_aliases") or []:
            raw_label = clean_label(str(alias.get("raw_label") or alias.get("alias") or "")).lower()
            if raw_label and raw_label in search:
                hits.append(f"memory:{raw_label}")
        for template in memory_context.get("table_templates") or []:
            title = clean_label(str(template.get("table_title") or template.get("normalized_table_title") or "")).lower()
            if title and title in search:
                hits.append(f"template:{title}")
        for rule in memory_context.get("correction_rules") or []:
            pattern = clean_label(str(rule.get("error_pattern") or "")).lower()
            if pattern and pattern in search:
                hits.append(f"correction:{pattern}")
        return hits

    def _reason(self, extraction_task: str, matched: list[str], node: DocumentNode) -> str:
        if matched:
            return f"Selected for {extraction_task} because node matched: {', '.join(dict.fromkeys(matched[:8]))}."
        return f"Selected for {extraction_task} by fallback score in {node.node_type} node."

    def _path(self, node: DocumentNode) -> list[str]:
        try:
            loaded = json.loads(node.section_path_json)
        except json.JSONDecodeError:
            loaded = [node.title]
        return [str(item) for item in loaded if str(item)]
