from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, Sequence
import re

from src.models import (
    Block,
    StructurePatternBlockRunStatRecord,
    StructurePatternRegistryRecord,
    StructurePatternSuggestionRecord,
    StructurePatternUsageLogRecord,
    StructurePatternUsageRunRecord,
)
from src.tables import clean_label, extract_period_label
from src.utils import dump_json, make_id, utc_now_iso

if TYPE_CHECKING:
    from src.storage import SQLiteStageRepository

PatternType = Literal["period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"]


@dataclass(slots=True)
class StructurePatternSignature:
    pattern_type: PatternType
    signature: str
    canonical_name: str
    matcher: dict[str, Any]
    examples: dict[str, Any]


@dataclass(slots=True)
class StructurePatternMatch:
    signature: StructurePatternSignature
    registry_record: StructurePatternRegistryRecord


@dataclass(slots=True)
class StructurePatternObservationResult:
    signatures: list[StructurePatternSignature] = field(default_factory=list)
    matches: list[StructurePatternMatch] = field(default_factory=list)
    suggestions: list[StructurePatternSuggestionRecord] = field(default_factory=list)
    hints: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class StructurePatternFrequency:
    occurrence_count: int = 0
    doc_count: int = 0


@dataclass(slots=True)
class StructurePatternConflictState:
    pattern_type: PatternType
    signature: str
    has_conflict: bool = False
    conflict_type: str | None = None
    summary: str | None = None
    conflicting_targets: list[str] = field(default_factory=list)
    suggestion_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class StructurePatternUsageSummary:
    records: list[StructurePatternUsageLogRecord] = field(default_factory=list)
    accepted_pattern_hits: int = 0
    accepted_pattern_effect_hits: int = 0
    unresolved_count: int = 0
    event_time_resolved_count: int = 0
    candidate_count: int = 0


class StructurePatternService:
    def __init__(self, stage_repo: SQLiteStageRepository) -> None:
        self.stage_repo = stage_repo

    def start_usage_run(self, doc_id: str) -> StructurePatternUsageRunRecord:
        now = utc_now_iso()
        return self.stage_repo.create_structure_pattern_usage_run(
            doc_id,
            run_id=make_id("spur"),
            created_at=now,
        )

    def finish_usage_run(self, run_id: str) -> None:
        self.stage_repo.complete_structure_pattern_usage_run(run_id, completed_at=utc_now_iso())

    def extract_structure_signatures(
        self,
        block: Block,
        normalized_table: dict[str, Any],
    ) -> list[StructurePatternSignature]:
        if block.block_type != "table":
            return []
        signatures: list[StructurePatternSignature] = []
        table_title = clean_label(normalized_table.get("table_title"))
        header_rows = normalized_table.get("header_rows") or []
        column_headers = normalized_table.get("column_headers") or []
        value_columns = normalized_table.get("value_columns") or []
        rows = normalized_table.get("rows") or []
        table_semantics = clean_label(normalized_table.get("table_semantics")).lower() or "standard"
        table_period_hint = clean_label(normalized_table.get("table_period_hint"))
        period_count = sum(1 for column in value_columns if clean_label(column.get("period")))
        measure_count = sum(1 for column in value_columns if clean_label(column.get("measure_label")))
        descriptor_count = sum(
            1 for column in value_columns if clean_label(column.get("semantic_type")) == "descriptor"
        )

        period_anchor_name = self._detect_period_anchor_canonical_name(
            table_title=table_title,
            header_rows=header_rows,
            table_period_hint=table_period_hint,
            value_columns=value_columns,
        )
        if period_anchor_name:
            signatures.append(
                StructurePatternSignature(
                    pattern_type="period_anchor_pattern",
                    signature=period_anchor_name,
                    canonical_name=period_anchor_name,
                    matcher={
                        "table_period_hint": table_period_hint,
                        "period_count": period_count,
                        "header_row_count": len(header_rows),
                    },
                    examples={
                        "table_title": table_title,
                        "sample_headers": [clean_label(value) for value in column_headers[:5]],
                    },
                )
            )

        header_shape_name = self._detect_header_shape_canonical_name(
            header_rows=header_rows,
            value_columns=value_columns,
            table_period_hint=table_period_hint,
        )
        if header_shape_name:
            signatures.append(
                StructurePatternSignature(
                    pattern_type="header_shape_pattern",
                    signature=header_shape_name,
                    canonical_name=header_shape_name,
                    matcher={
                        "header_row_count": len(header_rows),
                        "measure_count": measure_count,
                        "period_count": period_count,
                    },
                    examples={
                        "sample_header_rows": header_rows[:3],
                        "sample_value_columns": value_columns[:4],
                    },
                )
            )

        semantic_name = self._detect_table_semantic_canonical_name(
            table_title=table_title,
            table_semantics=table_semantics,
            descriptor_count=descriptor_count,
            period_count=period_count,
            rows=rows,
        )
        if semantic_name:
            signatures.append(
                StructurePatternSignature(
                    pattern_type="table_semantic_pattern",
                    signature=semantic_name,
                    canonical_name=semantic_name,
                    matcher={
                        "table_semantics": table_semantics,
                        "descriptor_count": descriptor_count,
                        "period_count": period_count,
                    },
                    examples={
                        "table_title": table_title,
                        "sample_rows": rows[:2],
                    },
                )
            )

        return signatures

    def match_structure_patterns(
        self,
        signatures: Sequence[StructurePatternSignature],
    ) -> list[StructurePatternMatch]:
        registry_rows = self.stage_repo.list_structure_pattern_registry(status="accepted")
        by_key = {
            (row.pattern_type, self._normalize_signature(row.signature)): row
            for row in registry_rows
        }
        matches: list[StructurePatternMatch] = []
        for signature in signatures:
            record = by_key.get((signature.pattern_type, self._normalize_signature(signature.signature)))
            if record:
                matches.append(StructurePatternMatch(signature=signature, registry_record=record))
        return matches

    def suggest_structure_patterns(
        self,
        signatures: Sequence[StructurePatternSignature],
        *,
        source_doc_id: str,
        source_block_id: str,
        persist: bool = True,
    ) -> list[StructurePatternSuggestionRecord]:
        matched_keys = {
            (match.signature.pattern_type, self._normalize_signature(match.signature.signature))
            for match in self.match_structure_patterns(signatures)
        }
        registry_rows = self.stage_repo.list_structure_pattern_registry(status="accepted")
        by_canonical = {
            (row.pattern_type, clean_label(row.canonical_name).lower()): row
            for row in registry_rows
        }
        now = utc_now_iso()
        suggestions: list[StructurePatternSuggestionRecord] = []
        for signature in signatures:
            key = (signature.pattern_type, self._normalize_signature(signature.signature))
            if key in matched_keys:
                continue
            canonical_key = (signature.pattern_type, clean_label(signature.canonical_name).lower())
            existing = by_canonical.get(canonical_key)
            if existing:
                action = "map_existing"
                status = "validated"
                confidence = 0.96
                canonical_name = existing.canonical_name
                reason = "Matched existing structural pattern family."
            else:
                action = "create_new"
                status = "validated"
                confidence = 0.82
                canonical_name = signature.canonical_name
                reason = "New structural pattern variant observed."
            suggestions.append(
                StructurePatternSuggestionRecord(
                    suggestion_id=make_id("sps"),
                    pattern_type=signature.pattern_type,
                    signature=signature.signature,
                    canonical_name=canonical_name,
                    action=action,
                    status=status,
                    confidence=confidence,
                    reason=reason,
                    matcher_json=dump_json(signature.matcher),
                    examples_json=dump_json(signature.examples),
                    source_doc_id=source_doc_id,
                    source_block_id=source_block_id,
                    created_at=now,
                )
            )
        if persist and suggestions:
            self.stage_repo.insert_structure_pattern_suggestions(suggestions)
        return suggestions

    def observe_table_block(
        self,
        block: Block,
        normalized_table: dict[str, Any],
        *,
        persist: bool = True,
    ) -> StructurePatternObservationResult:
        signatures = self.extract_structure_signatures(block, normalized_table)
        matches = self.match_structure_patterns(signatures)
        suggestions = self.suggest_structure_patterns(
            signatures,
            source_doc_id=block.doc_id,
            source_block_id=block.block_id,
            persist=persist,
        )
        return StructurePatternObservationResult(
            signatures=signatures,
            matches=matches,
            suggestions=suggestions,
            hints=self.build_behavior_hints(matches),
        )

    def build_behavior_hints(self, matches: Sequence[StructurePatternMatch]) -> dict[str, Any]:
        period_patterns = [
            match.registry_record.canonical_name
            for match in matches
            if match.registry_record.pattern_type == "period_anchor_pattern"
        ]
        header_patterns = [
            match.registry_record.canonical_name
            for match in matches
            if match.registry_record.pattern_type == "header_shape_pattern"
        ]
        semantic_patterns = [
            match.registry_record.canonical_name
            for match in matches
            if match.registry_record.pattern_type == "table_semantic_pattern"
        ]
        semantic_override = semantic_patterns[0] if semantic_patterns else None
        return {
            "period_anchor_patterns": period_patterns,
            "header_shape_patterns": header_patterns,
            "table_semantic_patterns": semantic_patterns,
            "semantic_override": semantic_override,
        }

    def log_pattern_usage(
        self,
        *,
        run_id: str,
        block: Block,
        matches: Sequence[StructurePatternMatch],
        candidates: Sequence[Any],
        pattern_effects: Sequence[str] | None = None,
    ) -> StructurePatternUsageSummary:
        now = utc_now_iso()
        effect_types = {clean_label(value) for value in (pattern_effects or []) if clean_label(value)}
        unresolved_count = sum(
            1
            for candidate in candidates
            if getattr(candidate, "metric_code", None) is None
            or (getattr(candidate, "event_time_source", None) or "unresolved") == "unresolved"
        )
        candidate_count = len(candidates)
        event_time_resolved_count = sum(
            1
            for candidate in candidates
            if (getattr(candidate, "event_time_source", None) or "unresolved") != "unresolved"
        )
        rows: list[StructurePatternUsageLogRecord] = []
        effect_map = {
            "period_anchor_pattern": "event_time_hint",
            "header_shape_pattern": "header_measure_hint",
            "table_semantic_pattern": "table_semantic_override",
        }
        for match in matches:
            effect_type = effect_map.get(match.registry_record.pattern_type, "none")
            had_effect = effect_type in effect_types if effect_type != "none" else False
            rows.append(
                StructurePatternUsageLogRecord(
                    usage_id=make_id("spu"),
                    run_id=run_id,
                    doc_id=block.doc_id,
                    block_id=block.block_id,
                    pattern_id=match.registry_record.pattern_id,
                    pattern_type=match.registry_record.pattern_type,
                    matched_at=now,
                    created_at=now,
                    had_effect=had_effect,
                    effect_type=effect_type if had_effect else "none",
                    unresolved_count=unresolved_count,
                    event_time_resolved_count=event_time_resolved_count,
                    candidate_count=candidate_count,
                    notes_json=dump_json(
                        {
                            "signature": match.signature.signature,
                            "canonical_name": match.registry_record.canonical_name,
                        }
                    ),
                )
            )
        if rows:
            self.stage_repo.insert_structure_pattern_usage_logs(rows)
        return StructurePatternUsageSummary(
            records=rows,
            accepted_pattern_hits=len(rows),
            accepted_pattern_effect_hits=sum(1 for row in rows if row.had_effect),
            unresolved_count=unresolved_count,
            event_time_resolved_count=event_time_resolved_count,
            candidate_count=candidate_count,
        )

    def log_block_run_stats(
        self,
        *,
        run_id: str,
        block: Block,
        summary: StructurePatternUsageSummary,
    ) -> StructurePatternBlockRunStatRecord:
        record = StructurePatternBlockRunStatRecord(
            run_id=run_id,
            doc_id=block.doc_id,
            block_id=block.block_id,
            candidate_count=summary.candidate_count,
            unresolved_count=summary.unresolved_count,
            event_time_resolved_count=summary.event_time_resolved_count,
            created_at=utc_now_iso(),
        )
        self.stage_repo.insert_structure_pattern_block_run_stats([record])
        return record

    def get_pattern_stats(
        self,
        *,
        doc_id: str | None = None,
        pattern_type: PatternType | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
    ) -> dict[str, Any]:
        return self.stage_repo.get_structure_pattern_stats(
            doc_id=doc_id,
            pattern_type=pattern_type,
            run_id=run_id,
            all_runs=all_runs,
        )

    def get_pattern_quality(
        self,
        *,
        doc_id: str | None = None,
        run_id: str | None = None,
        all_runs: bool = False,
    ) -> dict[str, Any]:
        return self.stage_repo.get_structure_pattern_quality(
            doc_id=doc_id,
            run_id=run_id,
            all_runs=all_runs,
        )

    def get_pattern_registry_health(self, *, recent_days: int = 30) -> dict[str, Any]:
        return self.stage_repo.get_structure_pattern_registry_health(recent_days=recent_days)

    def collect_suggestions(
        self,
        *,
        pattern_type: PatternType | Literal["all"],
        limit: int | None = None,
        source_doc_id: str | None = None,
    ) -> list[StructurePatternSuggestionRecord]:
        rows: list[StructurePatternSuggestionRecord] = []
        types = self._expand_types(pattern_type)
        for current_type in types:
            rows.extend(
                self.stage_repo.list_structure_pattern_suggestions(
                    pattern_type=current_type,
                    source_doc_id=source_doc_id,
                )
            )
        rows.sort(key=lambda row: (row.created_at, row.pattern_type, row.signature), reverse=True)
        if limit is not None:
            return rows[: max(limit, 0)]
        return rows

    def compute_signature_frequency(
        self,
        pattern_type: PatternType,
        signature: str,
        *,
        source_doc_id: str | None = None,
    ) -> StructurePatternFrequency:
        rows = self.stage_repo.list_structure_pattern_suggestion_frequencies(
            pattern_type=pattern_type,
            source_doc_id=source_doc_id,
            limit=100000,
        )
        normalized = self._normalize_signature(signature)
        for row in rows:
            if self._normalize_signature(str(row.get("signature") or "")) == normalized:
                return StructurePatternFrequency(
                    occurrence_count=int(row.get("occurrence_count") or 0),
                    doc_count=int(row.get("doc_count") or 0),
                )
        return StructurePatternFrequency()

    def detect_conflicts(
        self,
        suggestion: StructurePatternSuggestionRecord,
        *,
        confidence_floor: float,
        all_suggestions: Sequence[StructurePatternSuggestionRecord] | None = None,
    ) -> StructurePatternConflictState:
        normalized_signature = self._normalize_signature(suggestion.signature)
        if not normalized_signature or not suggestion.canonical_name:
            return StructurePatternConflictState(
                pattern_type=suggestion.pattern_type,
                signature=suggestion.signature,
            )
        registry_rows = self.stage_repo.list_structure_pattern_registry(pattern_type=suggestion.pattern_type)
        registry_targets = {
            row.canonical_name
            for row in registry_rows
            if self._normalize_signature(row.signature) == normalized_signature
        }
        if registry_targets and suggestion.canonical_name not in registry_targets:
            return StructurePatternConflictState(
                pattern_type=suggestion.pattern_type,
                signature=suggestion.signature,
                has_conflict=True,
                conflict_type="formal_registry_mismatch",
                summary=f"Signature already exists with different canonical target(s): {', '.join(sorted(registry_targets))}.",
                conflicting_targets=sorted(registry_targets),
            )

        peers = list(all_suggestions or self.collect_suggestions(pattern_type=suggestion.pattern_type))
        peer_targets: dict[str, list[str]] = {}
        for peer in peers:
            if peer.pattern_type != suggestion.pattern_type:
                continue
            if self._normalize_signature(peer.signature) != normalized_signature:
                continue
            if peer.action not in {"map_existing", "map_suspected"}:
                continue
            if peer.confidence < confidence_floor or not peer.canonical_name:
                continue
            peer_targets.setdefault(peer.canonical_name, []).append(peer.suggestion_id)
        if len(peer_targets) > 1:
            return StructurePatternConflictState(
                pattern_type=suggestion.pattern_type,
                signature=suggestion.signature,
                has_conflict=True,
                conflict_type="staging_multiple_targets",
                summary=f"Signature maps to multiple staged canonical patterns: {', '.join(sorted(peer_targets))}.",
                conflicting_targets=sorted(peer_targets),
                suggestion_ids=sorted({item for values in peer_targets.values() for item in values}),
            )
        return StructurePatternConflictState(
            pattern_type=suggestion.pattern_type,
            signature=suggestion.signature,
        )

    def should_auto_apply(
        self,
        suggestion: StructurePatternSuggestionRecord,
        *,
        frequency: int,
        conflict_state: StructurePatternConflictState,
        min_confidence: float,
        min_frequency: int,
    ) -> tuple[bool, str]:
        if suggestion.action != "map_existing":
            return False, "Only map_existing structure suggestions are auto-apply eligible."
        if suggestion.status not in {"validated", "ready"}:
            return False, f"Suggestion status {suggestion.status!r} is not auto-apply eligible."
        if suggestion.confidence < min_confidence:
            return False, f"Confidence {suggestion.confidence:.2f} is below threshold {min_confidence:.2f}."
        if frequency < min_frequency:
            return False, f"Frequency {frequency} is below threshold {min_frequency}."
        if conflict_state.has_conflict:
            return False, conflict_state.summary or "Conflict detected."
        if not suggestion.canonical_name:
            return False, "Suggestion is missing canonical pattern name."
        return True, "Eligible for structure pattern auto-apply."

    def apply_structure_pattern_suggestion(
        self,
        suggestion_id: str,
        *,
        mode: Literal["manual", "auto"],
        run_id: str,
        apply_reason: str,
    ) -> StructurePatternRegistryRecord:
        suggestion = self.stage_repo.get_structure_pattern_suggestion(suggestion_id)
        if suggestion is None:
            raise ValueError(f"Unknown structure pattern suggestion_id: {suggestion_id}")
        if suggestion.action not in {"map_existing", "create_new"}:
            raise ValueError(f"Suggestion {suggestion_id} action cannot be applied.")
        if suggestion.status not in {"validated", "ready", "needs_review", "conflict", "applied", "applied_auto"}:
            raise ValueError(f"Suggestion {suggestion_id} is not applyable.")
        if not suggestion.canonical_name:
            raise ValueError(f"Suggestion {suggestion_id} is missing canonical_name.")
        record = self.stage_repo.add_structure_pattern_registry_record(
            pattern_type=suggestion.pattern_type,
            signature=suggestion.signature,
            canonical_name=suggestion.canonical_name,
            matcher_json=suggestion.matcher_json,
            examples_json=suggestion.examples_json,
            status="accepted",
            pattern_id=make_id("spr"),
        )
        self.stage_repo.mark_structure_pattern_suggestion_applied(
            suggestion_id,
            status="applied_auto" if mode == "auto" else "applied",
            apply_mode=mode,
            apply_run_id=run_id,
            apply_reason=apply_reason,
        )
        return record

    def list_review_queue(
        self,
        *,
        pattern_type: PatternType | Literal["all"],
        min_confidence: float,
        min_frequency: int,
        limit: int = 20,
        source_doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        queue: list[dict[str, Any]] = []
        for suggestion in self.collect_suggestions(pattern_type=pattern_type, source_doc_id=source_doc_id):
            frequency = self.compute_signature_frequency(
                suggestion.pattern_type,
                suggestion.signature,
                source_doc_id=source_doc_id,
            )
            conflict = self.detect_conflicts(
                suggestion,
                confidence_floor=min_confidence,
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
                {
                    "suggestion_id": suggestion.suggestion_id,
                    "pattern_type": suggestion.pattern_type,
                    "signature": suggestion.signature,
                    "canonical_name": suggestion.canonical_name,
                    "action": suggestion.action,
                    "status": suggestion.status,
                    "confidence": suggestion.confidence,
                    "frequency": frequency.occurrence_count,
                    "doc_count": frequency.doc_count,
                    "reason": suggestion.reason,
                    "conflict_summary": conflict.summary,
                }
            )
        queue.sort(key=lambda row: (-(row["frequency"] or 0), -(row["confidence"] or 0), row["signature"]))
        return queue[: max(limit, 0)]

    def list_conflicts(
        self,
        *,
        pattern_type: PatternType | Literal["all"],
        min_confidence: float,
        limit: int = 20,
        source_doc_id: str | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str | None]] = set()
        all_suggestions = self.collect_suggestions(pattern_type=pattern_type, source_doc_id=source_doc_id)
        for suggestion in all_suggestions:
            conflict = self.detect_conflicts(
                suggestion,
                confidence_floor=min_confidence,
                all_suggestions=all_suggestions,
            )
            if not conflict.has_conflict:
                continue
            key = (suggestion.pattern_type, self._normalize_signature(suggestion.signature), conflict.conflict_type)
            if key in seen:
                continue
            seen.add(key)
            rows.append(
                {
                    "pattern_type": suggestion.pattern_type,
                    "signature": suggestion.signature,
                    "normalized_signature": self._normalize_signature(suggestion.signature),
                    "conflict_type": conflict.conflict_type,
                    "conflicting_targets": conflict.conflicting_targets,
                    "suggestion_ids": conflict.suggestion_ids or [suggestion.suggestion_id],
                }
            )
        rows.sort(key=lambda row: (row["pattern_type"], row["normalized_signature"], row["conflict_type"] or ""))
        return rows[: max(limit, 0)]

    def auto_apply(
        self,
        *,
        pattern_type: PatternType | Literal["all"],
        min_confidence: float,
        min_frequency: int,
        dry_run: bool = False,
        limit: int | None = None,
        source_doc_id: str | None = None,
    ) -> dict[str, Any]:
        suggestions = self.collect_suggestions(pattern_type=pattern_type, limit=limit, source_doc_id=source_doc_id)
        run_id = make_id("spa")
        summary = {
            "run_id": run_id,
            "scanned": 0,
            "eligible": 0,
            "applied": 0,
            "skipped_conflict": 0,
            "skipped_low_confidence": 0,
            "skipped_low_frequency": 0,
            "skipped_action": 0,
            "skipped_status": 0,
            "dry_run": dry_run,
        }
        for suggestion in suggestions:
            summary["scanned"] += 1
            frequency = self.compute_signature_frequency(
                suggestion.pattern_type,
                suggestion.signature,
                source_doc_id=source_doc_id,
            )
            conflict = self.detect_conflicts(suggestion, confidence_floor=min_confidence, all_suggestions=suggestions)
            eligible, reason = self.should_auto_apply(
                suggestion,
                frequency=frequency.occurrence_count,
                conflict_state=conflict,
                min_confidence=min_confidence,
                min_frequency=min_frequency,
            )
            if eligible:
                summary["eligible"] += 1
                if not dry_run:
                    self.apply_structure_pattern_suggestion(
                        suggestion.suggestion_id,
                        mode="auto",
                        run_id=run_id,
                        apply_reason=reason,
                    )
                    summary["applied"] += 1
                continue
            if "Conflict" in reason or conflict.has_conflict:
                summary["skipped_conflict"] += 1
                if not dry_run:
                    self.stage_repo.update_structure_pattern_suggestion_state(
                        suggestion.suggestion_id,
                        status="conflict",
                        conflict_flag=True,
                        conflict_reason=conflict.summary or reason,
                        apply_reason=reason,
                    )
            elif suggestion.action != "map_existing":
                summary["skipped_action"] += 1
            elif suggestion.status not in {"validated", "ready"}:
                summary["skipped_status"] += 1
            elif suggestion.confidence < min_confidence:
                summary["skipped_low_confidence"] += 1
            else:
                summary["skipped_low_frequency"] += 1
        return summary

    def _detect_period_anchor_canonical_name(
        self,
        *,
        table_title: str,
        header_rows: list[list[str]],
        table_period_hint: str,
        value_columns: list[dict[str, Any]],
    ) -> str | None:
        title_lower = table_title.lower()
        header_text = " ".join(clean_label(value) for row in header_rows for value in row).lower()
        if title_lower.startswith("as at") or title_lower.startswith("as of"):
            return "AS AT <DATE>"
        if header_text.startswith("as at") or header_text.startswith("as of"):
            return "AS AT <DATE>"
        if "for the years ended" in title_lower:
            return "FOR THE YEARS ENDED <DATE>"
        if "for the years ended" in header_text:
            return "FOR THE YEARS ENDED <DATE>"
        if "year ended" in title_lower or "year ending" in title_lower or "years ended" in title_lower:
            return "YEAR ENDED <DATE>"
        if "year ended" in header_text or "year ending" in header_text or "years ended" in header_text:
            return "YEAR ENDED <DATE>"
        quarter_periods = sum(
            1 for column in value_columns if "Q" in clean_label(column.get("period")).upper()
        )
        year_periods = sum(
            1 for column in value_columns if extract_period_label(clean_label(column.get("period")))
        )
        if len(header_rows) >= 2 and quarter_periods >= 2 and year_periods >= 2:
            return "year_row + quarter_row composite header"
        if table_period_hint:
            return "single anchor row with table_period_hint"
        return None

    def _detect_header_shape_canonical_name(
        self,
        *,
        header_rows: list[list[str]],
        value_columns: list[dict[str, Any]],
        table_period_hint: str,
    ) -> str | None:
        measure_count = sum(1 for column in value_columns if clean_label(column.get("measure_label")))
        period_count = sum(1 for column in value_columns if clean_label(column.get("period")))
        quarter_count = sum(
            1 for column in value_columns if "Q" in clean_label(column.get("period")).upper()
        )
        if len(header_rows) >= 2 and quarter_count >= 2 and period_count >= 2:
            return "year_row + quarter_row composite header"
        if len(header_rows) >= 2 and measure_count >= 1 and (period_count >= 1 or table_period_hint):
            return "multi_row_header + measure_columns + period_override_row"
        if measure_count >= 2 and period_count >= 2:
            return "left_stub + grouped_measure + right_period_values"
        return None

    def _detect_table_semantic_canonical_name(
        self,
        *,
        table_title: str,
        table_semantics: str,
        descriptor_count: int,
        period_count: int,
        rows: list[dict[str, Any]],
    ) -> str | None:
        title_lower = table_title.lower()
        if table_semantics == "rollforward":
            return "rollforward_table"
        if any(marker in title_lower for marker in ("statement", "balance sheet", "cash flow", "operations")):
            return "statement_table"
        if title_lower.startswith("note ") and period_count >= 1:
            return "note_table_with_period_columns"
        note_rows = sum(1 for row in rows if clean_label(row.get("row_type")) == "note")
        if descriptor_count >= 1 and note_rows:
            return "explanatory_table_with_descriptor_columns"
        return None

    def _expand_types(self, pattern_type: PatternType | Literal["all"]) -> list[PatternType]:
        if pattern_type == "all":
            return [
                "period_anchor_pattern",
                "header_shape_pattern",
                "table_semantic_pattern",
            ]
        return [pattern_type]

    def _normalize_signature(self, signature: str | None) -> str:
        return " ".join(clean_label(signature).lower().split())


def default_structure_pattern_registry_rows(timestamp: str | None = None) -> list[dict[str, Any]]:
    now = timestamp or utc_now_iso()
    seeds: list[tuple[PatternType, str, str, dict[str, Any]]] = [
        ("period_anchor_pattern", "AS AT <DATE>", "AS AT <DATE>", {"seed": True}),
        ("period_anchor_pattern", "YEAR ENDED <DATE>", "YEAR ENDED <DATE>", {"seed": True}),
        ("period_anchor_pattern", "FOR THE YEARS ENDED <DATE>", "FOR THE YEARS ENDED <DATE>", {"seed": True}),
        ("period_anchor_pattern", "single anchor row with table_period_hint", "single anchor row with table_period_hint", {"seed": True}),
        ("period_anchor_pattern", "year_row + quarter_row composite header", "year_row + quarter_row composite header", {"seed": True}),
        ("header_shape_pattern", "multi_row_header + measure_columns + period_override_row", "multi_row_header + measure_columns + period_override_row", {"seed": True}),
        ("header_shape_pattern", "year_row + quarter_row composite header", "year_row + quarter_row composite header", {"seed": True}),
        ("header_shape_pattern", "left_stub + grouped_measure + right_period_values", "left_stub + grouped_measure + right_period_values", {"seed": True}),
        ("table_semantic_pattern", "rollforward_table", "rollforward_table", {"seed": True}),
        ("table_semantic_pattern", "statement_table", "statement_table", {"seed": True}),
        ("table_semantic_pattern", "note_table_with_period_columns", "note_table_with_period_columns", {"seed": True}),
    ]
    rows: list[dict[str, Any]] = []
    for pattern_type, signature, canonical_name, matcher in seeds:
        rows.append(
            {
                "pattern_id": "spr_seed_" + re.sub(r"[^a-z0-9]+", "_", canonical_name.lower()).strip("_"),
                "pattern_type": pattern_type,
                "signature": signature,
                "canonical_name": canonical_name,
                "status": "accepted",
                "matcher_json": dump_json(matcher),
                "examples_json": dump_json({"seed": canonical_name}),
                "first_seen_at": now,
                "last_seen_at": now,
                "seen_count": 1,
                "created_at": now,
                "updated_at": now,
            }
        )
    return rows
