from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Sequence

from src.models import EntityRegistrySuggestion, MetricRegistrySuggestion
from src.storage import SQLiteStageRepository
from src.tables import clean_label
from src.utils import make_id

SuggestionType = Literal["entity", "metric"]


@dataclass(slots=True)
class AliasFrequency:
    occurrence_count: int = 0
    doc_count: int = 0


@dataclass(slots=True)
class ConflictState:
    normalized_alias: str
    has_conflict: bool = False
    conflict_type: str | None = None
    summary: str | None = None
    conflicting_targets: list[str] = field(default_factory=list)
    registry_target: str | None = None
    suggestion_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class AutoApplyEvaluation:
    suggestion_id: str
    alias: str
    suggestion_type: SuggestionType
    action: str
    status: str
    confidence: float
    frequency: int
    doc_count: int
    eligible: bool
    result: str
    reason: str
    target_id: str | None = None
    target_name: str | None = None
    conflict: ConflictState | None = None


@dataclass(slots=True)
class AutoApplyRunSummary:
    run_id: str
    scanned: int = 0
    eligible: int = 0
    applied: int = 0
    skipped_conflict: int = 0
    skipped_low_confidence: int = 0
    skipped_low_frequency: int = 0
    skipped_action: int = 0
    skipped_status: int = 0
    skipped_missing_target: int = 0
    evaluations: list[AutoApplyEvaluation] = field(default_factory=list)


@dataclass(slots=True)
class ReviewQueueItem:
    suggestion_type: SuggestionType
    suggestion_id: str
    alias: str
    suggested_target: str | None
    action: str
    status: str
    confidence: float
    frequency: int
    doc_count: int
    reason: str | None
    conflict_summary: str | None


class RegistryAutoApplyService:
    def __init__(self, stage_repo: SQLiteStageRepository) -> None:
        self.stage_repo = stage_repo

    def run(
        self,
        *,
        suggestion_type: Literal["entity", "metric", "all"],
        min_confidence: float,
        min_frequency: int,
        dry_run: bool = False,
        limit: int | None = None,
        source_doc_id: str | None = None,
        suggestion_ids: Sequence[str] | None = None,
    ) -> AutoApplyRunSummary:
        run_id = make_id("raa")
        summary = AutoApplyRunSummary(run_id=run_id)
        for current_type in self._expand_types(suggestion_type):
            suggestions = self.collect_suggestions(
                current_type,
                limit=limit,
                source_doc_id=source_doc_id,
                suggestion_ids=suggestion_ids,
            )
            frequency_cache = self._build_frequency_cache(current_type, source_doc_id=source_doc_id)
            all_suggestions = self.collect_suggestions(current_type, limit=None, source_doc_id=source_doc_id)
            for suggestion in suggestions:
                evaluation = self._evaluate_suggestion(
                    current_type,
                    suggestion,
                    all_suggestions=all_suggestions,
                    frequency_cache=frequency_cache,
                    min_confidence=min_confidence,
                    min_frequency=min_frequency,
                )
                summary.scanned += 1
                if evaluation.eligible:
                    summary.eligible += 1
                    if not dry_run:
                        self.apply_suggestion(
                            current_type,
                            suggestion,
                            run_id=run_id,
                            mode="auto",
                            apply_reason=evaluation.reason,
                        )
                        summary.applied += 1
                else:
                    if evaluation.result == "skipped_conflict":
                        summary.skipped_conflict += 1
                        if not dry_run:
                            self._mark_conflict(current_type, suggestion, evaluation.conflict, evaluation.reason)
                    elif evaluation.result == "skipped_low_confidence":
                        summary.skipped_low_confidence += 1
                    elif evaluation.result == "skipped_low_frequency":
                        summary.skipped_low_frequency += 1
                    elif evaluation.result == "skipped_action":
                        summary.skipped_action += 1
                    elif evaluation.result == "skipped_status":
                        summary.skipped_status += 1
                    elif evaluation.result == "skipped_missing_target":
                        summary.skipped_missing_target += 1
                summary.evaluations.append(evaluation)
        return summary

    def collect_suggestions(
        self,
        suggestion_type: SuggestionType,
        *,
        limit: int | None,
        source_doc_id: str | None = None,
        suggestion_ids: Sequence[str] | None = None,
    ) -> list[EntityRegistrySuggestion | MetricRegistrySuggestion]:
        if suggestion_type == "entity":
            rows: list[EntityRegistrySuggestion | MetricRegistrySuggestion] = self.stage_repo.list_entity_registry_suggestions(
                source_doc_id=source_doc_id
            )
        else:
            rows = self.stage_repo.list_metric_registry_suggestions(source_doc_id=source_doc_id)
        if suggestion_ids is not None:
            suggestion_id_set = set(suggestion_ids)
            rows = [row for row in rows if row.suggestion_id in suggestion_id_set]
        if limit is not None:
            rows = rows[: max(limit, 0)]
        return rows

    def compute_alias_frequency(
        self,
        suggestion_type: SuggestionType,
        alias: str,
        *,
        source_doc_id: str | None = None,
        frequency_cache: dict[str, AliasFrequency] | None = None,
    ) -> AliasFrequency:
        cache = frequency_cache or self._build_frequency_cache(suggestion_type, source_doc_id=source_doc_id)
        return cache.get(self.normalize_alias(alias), AliasFrequency())

    def detect_conflicts(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
        *,
        confidence_floor: float,
        all_suggestions: Sequence[EntityRegistrySuggestion | MetricRegistrySuggestion] | None = None,
    ) -> ConflictState:
        normalized_alias = self.normalize_alias(suggestion.alias)
        target_id = self._target_id(suggestion_type, suggestion)
        if not normalized_alias or not target_id:
            return ConflictState(normalized_alias=normalized_alias)

        registry_rows = (
            self.stage_repo.list_entity_registry()
            if suggestion_type == "entity"
            else self.stage_repo.list_metric_registry()
        )
        registry_targets = {
            self._registry_target_id(suggestion_type, row)
            for row in registry_rows
            if self.normalize_alias(str(row.get("alias") or "")) == normalized_alias
        }
        registry_targets.discard(None)
        if registry_targets and target_id not in registry_targets:
            return ConflictState(
                normalized_alias=normalized_alias,
                has_conflict=True,
                conflict_type="formal_registry_mismatch",
                summary=f"Alias already exists in formal registry with different target(s): {', '.join(sorted(registry_targets))}.",
                conflicting_targets=sorted(str(value) for value in registry_targets),
                registry_target=", ".join(sorted(str(value) for value in registry_targets)),
            )

        peer_rows = list(all_suggestions or self.collect_suggestions(suggestion_type, limit=None))
        peer_targets: dict[str, list[str]] = {}
        for peer in peer_rows:
            if self.normalize_alias(peer.alias) != normalized_alias:
                continue
            if peer.action not in {"map_existing", "map_suspected"}:
                continue
            if peer.confidence < confidence_floor:
                continue
            peer_target = self._target_id(suggestion_type, peer)
            if not peer_target:
                continue
            peer_targets.setdefault(peer_target, []).append(peer.suggestion_id)
        if len(peer_targets) > 1:
            suggestion_ids = sorted({item for values in peer_targets.values() for item in values})
            return ConflictState(
                normalized_alias=normalized_alias,
                has_conflict=True,
                conflict_type="staging_multiple_targets",
                summary=f"Alias maps to multiple staged targets: {', '.join(sorted(peer_targets))}.",
                conflicting_targets=sorted(peer_targets),
                suggestion_ids=suggestion_ids,
            )
        return ConflictState(normalized_alias=normalized_alias)

    def should_auto_apply(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
        *,
        confidence: float,
        frequency: int,
        conflict_state: ConflictState,
        min_confidence: float,
        min_frequency: int,
    ) -> tuple[bool, str, str]:
        if suggestion.action != "map_existing":
            return False, "skipped_action", "Only map_existing suggestions are eligible for automatic apply."
        if suggestion.status not in {"validated", "ready"}:
            return False, "skipped_status", f"Suggestion status {suggestion.status!r} is not auto-apply eligible."
        if confidence < min_confidence:
            return False, "skipped_low_confidence", f"Confidence {confidence:.2f} is below threshold {min_confidence:.2f}."
        if frequency < min_frequency:
            return False, "skipped_low_frequency", f"Alias frequency {frequency} is below threshold {min_frequency}."
        if conflict_state.has_conflict:
            return False, "skipped_conflict", conflict_state.summary or "Conflict detected."
        if not self._target_exists_in_registry(suggestion_type, self._target_id(suggestion_type, suggestion)):
            return False, "skipped_missing_target", "Suggested target does not exist in the formal registry."
        if not self._target_id(suggestion_type, suggestion):
            return False, "skipped_missing_target", "Suggestion is missing a target id."
        return True, "applied", "High-confidence, conflict-free map_existing suggestion met auto-apply thresholds."

    def apply_suggestion(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
        *,
        run_id: str,
        mode: Literal["manual", "auto"],
        apply_reason: str,
    ) -> None:
        if suggestion_type == "entity":
            entity_suggestion = suggestion
            assert isinstance(entity_suggestion, EntityRegistrySuggestion)
            if entity_suggestion.suggested_entity_id and entity_suggestion.suggested_canonical_name:
                self.stage_repo.add_entity_alias(
                    entity_id=entity_suggestion.suggested_entity_id,
                    canonical_name=entity_suggestion.suggested_canonical_name,
                    alias=entity_suggestion.alias,
                )
            self.stage_repo.mark_entity_registry_suggestion_applied(
                entity_suggestion.suggestion_id,
                status="applied_auto" if mode == "auto" else "applied",
                apply_mode=mode,
                apply_run_id=run_id,
                apply_reason=apply_reason,
            )
        else:
            metric_suggestion = suggestion
            assert isinstance(metric_suggestion, MetricRegistrySuggestion)
            if (
                metric_suggestion.suggested_metric_code
                and metric_suggestion.suggested_canonical_name
                and metric_suggestion.suggested_tier
                and metric_suggestion.suggested_category
            ):
                self.stage_repo.add_metric_alias(
                    metric_code=metric_suggestion.suggested_metric_code,
                    canonical_name=metric_suggestion.suggested_canonical_name,
                    alias=metric_suggestion.alias,
                    tier=metric_suggestion.suggested_tier,
                    category=metric_suggestion.suggested_category,
                )
            self.stage_repo.mark_metric_registry_suggestion_applied(
                metric_suggestion.suggestion_id,
                status="applied_auto" if mode == "auto" else "applied",
                apply_mode=mode,
                apply_run_id=run_id,
                apply_reason=apply_reason,
            )

    def build_review_queue(
        self,
        *,
        suggestion_type: Literal["entity", "metric", "all"],
        min_confidence: float,
        min_frequency: int,
        limit: int = 20,
        source_doc_id: str | None = None,
    ) -> list[ReviewQueueItem]:
        queue: list[ReviewQueueItem] = []
        for current_type in self._expand_types(suggestion_type):
            all_suggestions = self.collect_suggestions(current_type, limit=None, source_doc_id=source_doc_id)
            frequency_cache = self._build_frequency_cache(current_type, source_doc_id=source_doc_id)
            for suggestion in all_suggestions:
                frequency = self.compute_alias_frequency(
                    current_type,
                    suggestion.alias,
                    source_doc_id=source_doc_id,
                    frequency_cache=frequency_cache,
                )
                conflict = self.detect_conflicts(
                    current_type,
                    suggestion,
                    confidence_floor=min_confidence,
                    all_suggestions=all_suggestions,
                )
                include = (
                    suggestion.action in {"map_suspected", "create_new"}
                    or suggestion.status in {"needs_review", "conflict"}
                    or conflict.has_conflict
                    or (
                        suggestion.action == "map_existing"
                        and suggestion.status in {"validated", "ready"}
                        and (
                            suggestion.confidence < min_confidence
                            or frequency.occurrence_count < min_frequency
                        )
                    )
                )
                if not include:
                    continue
                queue.append(
                    ReviewQueueItem(
                        suggestion_type=current_type,
                        suggestion_id=suggestion.suggestion_id,
                        alias=suggestion.alias,
                        suggested_target=self._target_display(current_type, suggestion),
                        action=suggestion.action,
                        status=suggestion.status,
                        confidence=suggestion.confidence,
                        frequency=frequency.occurrence_count,
                        doc_count=frequency.doc_count,
                        reason=suggestion.reason,
                        conflict_summary=conflict.summary,
                    )
                )
        queue.sort(key=lambda item: (-(item.frequency or 0), -(item.confidence or 0), item.alias))
        return queue[: max(limit, 0)]

    def list_conflicts(
        self,
        *,
        suggestion_type: Literal["entity", "metric", "all"],
        min_confidence: float,
        limit: int = 20,
        source_doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str | None]] = set()
        for current_type in self._expand_types(suggestion_type):
            all_suggestions = self.collect_suggestions(current_type, limit=None, source_doc_id=source_doc_id)
            for suggestion in all_suggestions:
                conflict = self.detect_conflicts(
                    current_type,
                    suggestion,
                    confidence_floor=min_confidence,
                    all_suggestions=all_suggestions,
                )
                if not conflict.has_conflict:
                    continue
                key = (current_type, conflict.normalized_alias, conflict.conflict_type)
                if key in seen:
                    continue
                seen.add(key)
                rows.append(
                    {
                        "type": current_type,
                        "alias": suggestion.alias,
                        "normalized_alias": conflict.normalized_alias,
                        "conflict_type": conflict.conflict_type,
                        "conflicting_targets": conflict.conflicting_targets,
                        "registry_target": conflict.registry_target,
                        "suggestion_ids": conflict.suggestion_ids or [suggestion.suggestion_id],
                    }
                )
        rows.sort(key=lambda row: (row["type"], row["normalized_alias"], row["conflict_type"] or ""))
        return rows[: max(limit, 0)]

    def _evaluate_suggestion(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
        *,
        all_suggestions: Sequence[EntityRegistrySuggestion | MetricRegistrySuggestion],
        frequency_cache: dict[str, AliasFrequency],
        min_confidence: float,
        min_frequency: int,
    ) -> AutoApplyEvaluation:
        frequency = self.compute_alias_frequency(
            suggestion_type,
            suggestion.alias,
            frequency_cache=frequency_cache,
        )
        conflict = self.detect_conflicts(
            suggestion_type,
            suggestion,
            confidence_floor=min_confidence,
            all_suggestions=all_suggestions,
        )
        eligible, result, reason = self.should_auto_apply(
            suggestion_type,
            suggestion,
            confidence=suggestion.confidence,
            frequency=frequency.occurrence_count,
            conflict_state=conflict,
            min_confidence=min_confidence,
            min_frequency=min_frequency,
        )
        return AutoApplyEvaluation(
            suggestion_id=suggestion.suggestion_id,
            alias=suggestion.alias,
            suggestion_type=suggestion_type,
            action=suggestion.action,
            status=suggestion.status,
            confidence=suggestion.confidence,
            frequency=frequency.occurrence_count,
            doc_count=frequency.doc_count,
            eligible=eligible,
            result=result,
            reason=reason,
            target_id=self._target_id(suggestion_type, suggestion),
            target_name=self._target_name(suggestion_type, suggestion),
            conflict=conflict,
        )

    def _mark_conflict(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
        conflict: ConflictState | None,
        reason: str,
    ) -> None:
        if suggestion_type == "entity":
            self.stage_repo.update_entity_registry_suggestion_state(
                suggestion.suggestion_id,
                status="conflict",
                conflict_flag=True,
                conflict_reason=(conflict.summary if conflict else None) or reason,
                apply_reason=reason,
            )
        else:
            self.stage_repo.update_metric_registry_suggestion_state(
                suggestion.suggestion_id,
                status="conflict",
                conflict_flag=True,
                conflict_reason=(conflict.summary if conflict else None) or reason,
                apply_reason=reason,
            )

    def _build_frequency_cache(
        self,
        suggestion_type: SuggestionType,
        *,
        source_doc_id: str | None = None,
    ) -> dict[str, AliasFrequency]:
        cache: dict[str, AliasFrequency] = {}
        if suggestion_type == "entity":
            rows = self.stage_repo.list_unresolved_entities(limit=100000, doc_id=source_doc_id)
            for row in rows:
                normalized = self.normalize_alias(str(row.get("entity") or ""))
                if not normalized:
                    continue
                current = cache.setdefault(normalized, AliasFrequency())
                current.occurrence_count += int(row.get("occurrence_count") or 0)
                current.doc_count += int(row.get("doc_count") or 0)
        else:
            rows = self.stage_repo.list_unresolved_metrics(
                group_by="metric",
                doc_id=source_doc_id,
                limit=100000,
                recent=False,
            )
            doc_sets: dict[str, set[str]] = {}
            for row in rows:
                normalized = self.normalize_alias(str(row.get("label") or ""))
                if not normalized:
                    continue
                current = cache.setdefault(normalized, AliasFrequency())
                current.occurrence_count += int(row.get("occurrence_count") or 0)
                doc_ids = set(str(value) for value in (row.get("sample_doc_ids") or []) if value)
                doc_sets.setdefault(normalized, set()).update(doc_ids)
                current.doc_count = len(doc_sets[normalized]) or int(row.get("doc_count") or 0)
        return cache

    def _expand_types(self, suggestion_type: Literal["entity", "metric", "all"]) -> list[SuggestionType]:
        return ["entity", "metric"] if suggestion_type == "all" else [suggestion_type]

    def _target_id(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
    ) -> str | None:
        if suggestion_type == "entity":
            return getattr(suggestion, "suggested_entity_id", None)
        return getattr(suggestion, "suggested_metric_code", None)

    def _target_name(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
    ) -> str | None:
        del suggestion_type
        return getattr(suggestion, "suggested_canonical_name", None)

    def _target_display(
        self,
        suggestion_type: SuggestionType,
        suggestion: EntityRegistrySuggestion | MetricRegistrySuggestion,
    ) -> str | None:
        target_id = self._target_id(suggestion_type, suggestion)
        target_name = self._target_name(suggestion_type, suggestion)
        if target_id and target_name:
            return f"{target_id} ({target_name})"
        return target_id or target_name

    def _registry_target_id(self, suggestion_type: SuggestionType, row: dict[str, Any]) -> str | None:
        if suggestion_type == "entity":
            return row.get("entity_id")
        return row.get("metric_code")

    def _target_exists_in_registry(self, suggestion_type: SuggestionType, target_id: str | None) -> bool:
        if not target_id:
            return False
        registry_rows = self.stage_repo.list_entity_registry() if suggestion_type == "entity" else self.stage_repo.list_metric_registry()
        column = "entity_id" if suggestion_type == "entity" else "metric_code"
        return any(str(row.get(column) or "") == target_id for row in registry_rows)

    def normalize_alias(self, alias: str | None) -> str:
        cleaned = clean_label(alias).lower()
        return " ".join(cleaned.split())
