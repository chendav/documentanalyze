from __future__ import annotations

import json
from typing import Any

from src.models import CorrectionRule, MemoryItem, ReviewAction, TableTemplate
from src.storage import SQLiteStageRepository
from src.tables import clean_label
from src.utils import make_id, utc_now_iso


class MemoryGenerator:
    def __init__(self, stage_repo: SQLiteStageRepository) -> None:
        self.stage_repo = stage_repo

    def generate_for_review_task(self, review_task_id: str) -> dict[str, int]:
        actions = self.stage_repo.list_review_actions(review_task_id)
        counts = {"memory_items": 0, "table_templates": 0, "correction_rules": 0}
        for action in actions:
            generated = self.generate_for_action(action)
            counts["memory_items"] += generated["memory_items"]
            counts["table_templates"] += generated["table_templates"]
            counts["correction_rules"] += generated["correction_rules"]
        return counts

    def generate_for_action(self, action: ReviewAction) -> dict[str, int]:
        before = self._loads(action.before_json)
        after = self._loads(action.after_json)
        counts = {"memory_items": 0, "table_templates": 0, "correction_rules": 0}
        if action.action_type in {"confirm", "edit", "add"} and after:
            if self._maybe_store_metric_alias(action, before, after):
                counts["memory_items"] += 1
            if self._maybe_store_prompt_example(action, before, after):
                counts["memory_items"] += 1
            if self._maybe_store_table_template(action, after):
                counts["table_templates"] += 1
        if action.action_type in {"delete", "reject"}:
            if self._store_rejection_rule(action, before):
                counts["memory_items"] += 1
                counts["correction_rules"] += 1
        elif action.action_type == "edit" and before and after:
            if self._store_edit_rule_if_needed(action, before, after):
                counts["memory_items"] += 1
                counts["correction_rules"] += 1
        return counts

    def _maybe_store_metric_alias(self, action: ReviewAction, before: dict[str, Any], after: dict[str, Any]) -> bool:
        metric_code = after.get("metric_code") or after.get("metric_code_guess")
        raw_label = after.get("raw_metric_label") or after.get("metric") or before.get("metric")
        if not metric_code or not raw_label:
            return False
        entity_id = after.get("entity_id") or after.get("entity_id_guess") or before.get("entity_id")
        filing_type = after.get("filing_type") or before.get("filing_type")
        scope_type, scope_key = self._scope(entity_id, filing_type)
        now = utc_now_iso()
        item = MemoryItem(
            memory_id=make_id("mem"),
            memory_type="metric_alias",
            scope_type=scope_type,
            scope_key=scope_key,
            content_json=json.dumps(
                {
                    "raw_label": raw_label,
                    "metric_code": metric_code,
                    "reason": action.reason or f"{action.action_type} review action",
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            confidence=1.0,
            source_review_action_id=action.review_action_id,
            source_doc_id=action.doc_id,
            created_at=now,
            updated_at=now,
        )
        self.stage_repo.upsert_memory_item(item)
        return True

    def _maybe_store_prompt_example(self, action: ReviewAction, before: dict[str, Any], after: dict[str, Any]) -> bool:
        if action.action_type not in {"confirm", "edit"}:
            return False
        source_text = after.get("source_text") or before.get("source_text")
        if not source_text:
            return False
        entity_id = after.get("entity_id") or before.get("entity_id")
        filing_type = after.get("filing_type") or before.get("filing_type")
        scope_type, scope_key = self._scope(entity_id, filing_type)
        now = utc_now_iso()
        self.stage_repo.upsert_memory_item(
            MemoryItem(
                memory_id=make_id("mem"),
                memory_type="prompt_example",
                scope_type=scope_type,
                scope_key=scope_key,
                content_json=json.dumps(
                    {
                        "input_excerpt": source_text[:1000],
                        "accepted_output": after,
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                confidence=0.8,
                source_review_action_id=action.review_action_id,
                source_doc_id=action.doc_id,
                created_at=now,
                updated_at=now,
            )
        )
        return True

    def _maybe_store_table_template(self, action: ReviewAction, after: dict[str, Any]) -> bool:
        source_table_cell = after.get("source_table_cell") or after.get("source_table_cell_json")
        if not source_table_cell:
            return False
        metric_code = after.get("metric_code") or after.get("metric_code_guess")
        if not metric_code:
            return False
        now = utc_now_iso()
        entity_id = after.get("entity_id") or after.get("entity_id_guess")
        filing_type = after.get("filing_type")
        raw_label = after.get("raw_metric_label") or after.get("metric")
        table_title = after.get("table_title") or ""
        template = TableTemplate(
            template_id=make_id("tt"),
            entity_id=entity_id,
            filing_type=filing_type,
            table_title=table_title,
            normalized_table_title=clean_label(table_title).lower() or None,
            header_signature=None,
            row_label_signature=clean_label(raw_label).lower() if raw_label else None,
            expected_metrics_json=json.dumps([metric_code], ensure_ascii=False),
            confidence=0.8,
            source_doc_id=action.doc_id,
            created_at=now,
            updated_at=now,
        )
        self.stage_repo.upsert_table_template(template)
        return True

    def _store_rejection_rule(self, action: ReviewAction, before: dict[str, Any]) -> bool:
        if not before:
            return False
        label = before.get("raw_metric_label") or before.get("metric") or before.get("event_type") or before.get("description")
        if not label:
            return False
        return self._store_correction_rule(
            action,
            before,
            error_pattern=f"Rejected candidate: {label}",
            correction={"action": "do_not_extract", "candidate": before},
        )

    def _store_edit_rule_if_needed(self, action: ReviewAction, before: dict[str, Any], after: dict[str, Any]) -> bool:
        changed = {
            key: {"before": before.get(key), "after": after.get(key)}
            for key in sorted(set(before) | set(after))
            if before.get(key) != after.get(key)
            and key in {"metric_code", "event_time", "event_time_precision", "unit", "scale", "value", "event_type"}
        }
        if not changed:
            return False
        return self._store_correction_rule(
            action,
            after,
            error_pattern="Human edited candidate fields",
            correction={"field_changes": changed},
        )

    def _store_correction_rule(
        self,
        action: ReviewAction,
        scoped_payload: dict[str, Any],
        *,
        error_pattern: str,
        correction: dict[str, Any],
    ) -> bool:
        entity_id = scoped_payload.get("entity_id") or scoped_payload.get("entity_id_guess")
        filing_type = scoped_payload.get("filing_type")
        scope_type, scope_key = self._scope(entity_id, filing_type)
        now = utc_now_iso()
        rule = CorrectionRule(
            correction_rule_id=make_id("cr"),
            scope_type=scope_type,
            scope_key=scope_key,
            error_pattern=error_pattern,
            correction_json=json.dumps(correction, ensure_ascii=False, sort_keys=True),
            source_review_action_id=action.review_action_id,
            confidence=0.9,
            created_at=now,
            updated_at=now,
        )
        self.stage_repo.upsert_correction_rule(rule)
        self.stage_repo.upsert_memory_item(
            MemoryItem(
                memory_id=make_id("mem"),
                memory_type="correction_rule",
                scope_type=scope_type,
                scope_key=scope_key,
                content_json=json.dumps(
                    {"error_pattern": error_pattern, "correction": correction},
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                confidence=0.9,
                source_review_action_id=action.review_action_id,
                source_doc_id=action.doc_id,
                created_at=now,
                updated_at=now,
            )
        )
        return True

    def _scope(self, entity_id: str | None, filing_type: str | None) -> tuple[str, str]:
        if entity_id and filing_type:
            return "entity_and_filing_type", f"{entity_id}:{filing_type}"
        if entity_id:
            return "entity", entity_id
        if filing_type:
            return "filing_type", filing_type
        return "global", "global"

    def _loads(self, value: str | None) -> dict[str, Any]:
        if not value:
            return {}
        try:
            loaded = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return loaded if isinstance(loaded, dict) else {}
