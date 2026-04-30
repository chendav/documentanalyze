from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from src.models import CorrectionRule, MemoryItem, TableTemplate
from src.storage import SQLiteStageRepository


@dataclass(slots=True)
class MemoryContext:
    entity_id: str | None = None
    filing_type: str | None = None
    entity_aliases: list[dict[str, Any]] = field(default_factory=list)
    metric_aliases: list[dict[str, Any]] = field(default_factory=list)
    table_templates: list[dict[str, Any]] = field(default_factory=list)
    correction_rules: list[dict[str, Any]] = field(default_factory=list)
    few_shot_examples: list[dict[str, Any]] = field(default_factory=list)
    time_patterns: list[dict[str, Any]] = field(default_factory=list)
    unit_patterns: list[dict[str, Any]] = field(default_factory=list)
    memory_ids: list[str] = field(default_factory=list)

    def model_dump(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "filing_type": self.filing_type,
            "entity_aliases": self.entity_aliases,
            "metric_aliases": self.metric_aliases,
            "table_templates": self.table_templates,
            "correction_rules": self.correction_rules,
            "few_shot_examples": self.few_shot_examples,
            "time_patterns": self.time_patterns,
            "unit_patterns": self.unit_patterns,
            "memory_ids": self.memory_ids,
        }


class MemoryRetriever:
    def __init__(self, stage_repo: SQLiteStageRepository) -> None:
        self.stage_repo = stage_repo

    def retrieve(self, *, entity_id: str | None = None, filing_type: str | None = None) -> MemoryContext:
        items = self.stage_repo.list_memory_items(entity_id=entity_id, filing_type=filing_type, status="active")
        templates = self.stage_repo.list_table_templates(entity_id=entity_id, filing_type=filing_type)
        rules = self.stage_repo.list_correction_rules(entity_id=entity_id, filing_type=filing_type)
        context = MemoryContext(entity_id=entity_id, filing_type=filing_type)
        for item in items:
            content = self._load_content(item)
            context.memory_ids.append(item.memory_id)
            if item.memory_type == "entity_alias":
                context.entity_aliases.append(content)
            elif item.memory_type == "metric_alias":
                context.metric_aliases.append(content)
            elif item.memory_type == "table_template":
                context.table_templates.append(content)
            elif item.memory_type == "correction_rule":
                context.correction_rules.append(content)
            elif item.memory_type == "prompt_example":
                context.few_shot_examples.append(content)
            elif item.memory_type == "time_pattern":
                context.time_patterns.append(content)
            elif item.memory_type == "unit_pattern":
                context.unit_patterns.append(content)
        context.table_templates.extend(self._template_content(template) for template in templates)
        context.correction_rules.extend(self._rule_content(rule) for rule in rules)
        if context.memory_ids:
            self.stage_repo.mark_memory_items_used(context.memory_ids)
        return context

    def _load_content(self, item: MemoryItem) -> dict[str, Any]:
        try:
            content = json.loads(item.content_json)
        except json.JSONDecodeError:
            content = {"value": item.content_json}
        content.setdefault("memory_id", item.memory_id)
        content.setdefault("confidence", item.confidence)
        content.setdefault("scope_type", item.scope_type)
        content.setdefault("scope_key", item.scope_key)
        return content

    def _template_content(self, template: TableTemplate) -> dict[str, Any]:
        try:
            expected_metrics = json.loads(template.expected_metrics_json)
        except json.JSONDecodeError:
            expected_metrics = []
        return {
            "template_id": template.template_id,
            "entity_id": template.entity_id,
            "filing_type": template.filing_type,
            "table_title": template.table_title,
            "normalized_table_title": template.normalized_table_title,
            "header_signature": template.header_signature,
            "row_label_signature": template.row_label_signature,
            "expected_metrics": expected_metrics,
            "confidence": template.confidence,
        }

    def _rule_content(self, rule: CorrectionRule) -> dict[str, Any]:
        try:
            correction = json.loads(rule.correction_json)
        except json.JSONDecodeError:
            correction = {"value": rule.correction_json}
        return {
            "correction_rule_id": rule.correction_rule_id,
            "scope_type": rule.scope_type,
            "scope_key": rule.scope_key,
            "error_pattern": rule.error_pattern,
            "correction": correction,
            "confidence": rule.confidence,
        }
