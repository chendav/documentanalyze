from __future__ import annotations

from dataclasses import dataclass

from src.chunking import TextChunker
from src.config import Settings, load_settings
from src.document import DocumentTreeBuilder, NodeSelector
from src.embeddings import EmbeddingService
from src.extraction import CandidateExtractor, LLMCandidateExtractor
from src.ingestion import IngestionService
from src.llm import LLMClient, build_llm_client
from src.memory import MemoryGenerator, MemoryRetriever
from src.models import (
    Block,
    Document,
    EntityRegistrySuggestion,
    EventCandidate,
    EventRecord,
    FinalizationLineage,
    FinancialFact,
    FinancialFactCandidate,
    MetricRegistrySuggestion,
)
from src.parsing import DocumentParser
from src.registry import RegistrySuggestionService
from src.registry_auto_apply import RegistryAutoApplyService
from src.review import ReviewFinalizer, ReviewRepository, ReviewService
from src.storage import DuckDBFinalRepository, SQLiteStageRepository
from src.structure_patterns import StructurePatternService
from src.utils import dump_json, infer_filing_type, make_id, sha256_text, utc_now_iso
from src.validation import CandidateValidator


@dataclass(slots=True)
class Runtime:
    settings: Settings
    stage_repo: SQLiteStageRepository
    final_repo: DuckDBFinalRepository
    ingestion_service: IngestionService
    parser: DocumentParser
    extractor: CandidateExtractor
    llm_extractor: LLMCandidateExtractor
    chunker: TextChunker
    embedding_service: EmbeddingService
    validator: CandidateValidator
    llm_client: LLMClient
    registry_suggestion_service: RegistrySuggestionService
    registry_auto_apply_service: RegistryAutoApplyService
    structure_pattern_service: StructurePatternService
    memory_retriever: MemoryRetriever
    memory_generator: MemoryGenerator
    review_service: ReviewService
    document_tree_builder: DocumentTreeBuilder
    node_selector: NodeSelector


@dataclass(slots=True)
class PipelineResult:
    document: Document
    blocks: list[Block]
    fact_candidates: list[FinancialFactCandidate]
    event_candidates: list[EventCandidate]
    validated_fact_candidates: list[FinancialFactCandidate]
    validated_event_candidates: list[EventCandidate]
    financial_facts: list[FinancialFact]
    events: list[EventRecord]
    lineage: list[FinalizationLineage]
    entity_registry_suggestions: list[EntityRegistrySuggestion]
    metric_registry_suggestions: list[MetricRegistrySuggestion]


def build_runtime(settings: Settings | None = None) -> Runtime:
    settings = settings or load_settings()
    stage_repo = SQLiteStageRepository(settings.sqlite_path)
    final_repo = DuckDBFinalRepository(settings.duckdb_path)
    llm_client = build_llm_client(settings)
    memory_retriever = MemoryRetriever(stage_repo)
    memory_generator = MemoryGenerator(stage_repo)
    review_repo = ReviewRepository(stage_repo)
    finalizer = ReviewFinalizer(final_repo)
    runtime = Runtime(
        settings=settings,
        stage_repo=stage_repo,
        final_repo=final_repo,
        ingestion_service=IngestionService(settings, stage_repo),
        parser=DocumentParser(settings),
        extractor=CandidateExtractor(settings.extractor_version),
        llm_extractor=LLMCandidateExtractor(llm_client, extractor_version=settings.extractor_version),
        chunker=TextChunker(),
        embedding_service=EmbeddingService(settings.embedding_model, settings.vector_dim),
        validator=CandidateValidator(),
        llm_client=llm_client,
        registry_suggestion_service=RegistrySuggestionService(
            stage_repo=stage_repo,
            llm_client=llm_client,
            enabled=settings.registry_suggestions_enabled,
            suggestion_limit=settings.registry_suggestion_limit,
            auto_apply=settings.registry_auto_apply,
            auto_apply_confidence=settings.registry_auto_apply_confidence,
        ),
        registry_auto_apply_service=RegistryAutoApplyService(stage_repo),
        structure_pattern_service=StructurePatternService(stage_repo),
        memory_retriever=memory_retriever,
        memory_generator=memory_generator,
        review_service=ReviewService(
            stage_repo=stage_repo,
            review_repo=review_repo,
            finalizer=finalizer,
            memory_generator=memory_generator,
        ),
        document_tree_builder=DocumentTreeBuilder(),
        node_selector=NodeSelector(),
    )
    return runtime


def initialize_storage(runtime: Runtime) -> None:
    runtime.settings.raw_storage_dir.mkdir(parents=True, exist_ok=True)
    runtime.stage_repo.initialize()
    runtime.final_repo.initialize()
    runtime.extractor.refresh_registries(
        runtime.stage_repo.list_entity_registry(),
        runtime.stage_repo.list_metric_registry(),
    )


def run_pipeline(path: str, publish_time: str | None = None, source_type: str | None = None, runtime: Runtime | None = None) -> PipelineResult:
    runtime = runtime or build_runtime()
    initialize_storage(runtime)
    document = runtime.ingestion_service.ingest_file(path, publish_time=publish_time, source_type=source_type)
    blocks, document_context = runtime.parser.parse_document(document)
    filing_type = document.filing_type or infer_filing_type(document.title, document.raw_path, document_context.get("document_context"))
    if filing_type != document.filing_type:
        document = document.model_copy(update={"filing_type": filing_type})
        runtime.stage_repo.upsert_document(document)
    document_context["filing_type"] = filing_type
    entity_resolution = runtime.extractor.entity_normalizer.normalize(
        document_context.get("entity_hint"),
        document_context.get("document_context"),
    )
    memory_context = runtime.memory_retriever.retrieve(
        entity_id=entity_resolution.entity_id,
        filing_type=filing_type,
    )
    runtime.extractor.set_memory_context(
        memory_context.model_dump(),
        context_hash=sha256_text(dump_json(memory_context.model_dump())),
    )
    doc_metadata = {
        "doc_id": document.doc_id,
        "entity_hint": entity_resolution.entity,
        "entity_id": entity_resolution.entity_id,
        "filing_type": filing_type,
        "publish_time": document.publish_time,
    }
    allowed_metric_codes = sorted({row["metric_code"] for row in runtime.stage_repo.list_metric_registry() if row.get("status") == "active"})
    runtime.stage_repo.insert_blocks(blocks)
    tree_result = runtime.document_tree_builder.build(document, blocks)
    runtime.stage_repo.replace_document_nodes(document.doc_id, tree_result.nodes)
    runtime.stage_repo.replace_document_references(document.doc_id, tree_result.references)
    financial_selected = runtime.node_selector.select(
        doc_tree=tree_result.nodes,
        blocks=blocks,
        extraction_task="financial_facts",
        memory_context=memory_context.model_dump(),
    )
    event_selected = runtime.node_selector.select(
        doc_tree=tree_result.nodes,
        blocks=blocks,
        extraction_task="events",
        memory_context=memory_context.model_dump(),
    )
    financial_block_context = runtime.node_selector.blocks_for_selection(financial_selected, blocks)
    event_block_context = runtime.node_selector.blocks_for_selection(event_selected, blocks)

    all_chunks = []
    all_embeddings = []
    fact_candidates: list[FinancialFactCandidate] = []
    event_candidates: list[EventCandidate] = []
    pattern_usage_run = runtime.structure_pattern_service.start_usage_run(document.doc_id) if any(
        block.block_type == "table" for block in blocks
    ) else None

    try:
        for block in blocks:
            if block.block_type == "table":
                table_payload, normalized_table = runtime.extractor.prepare_table_payload(block, document_context)
                observation = runtime.structure_pattern_service.observe_table_block(
                    block,
                    normalized_table,
                    persist=True,
                )
                if runtime.settings.structure_pattern_auto_apply and observation.suggestions:
                    runtime.structure_pattern_service.auto_apply(
                        pattern_type="all",
                        min_confidence=runtime.settings.structure_pattern_auto_apply_confidence,
                        min_frequency=runtime.settings.structure_pattern_auto_apply_min_frequency,
                        dry_run=False,
                        limit=len(observation.suggestions),
                        source_doc_id=block.doc_id,
                    )
                block_context = _candidate_block_context(financial_block_context.get(block.block_id))
                table_outcome = runtime.extractor.extract_table_block_with_hints(
                    block,
                    document_context,
                    table_payload=table_payload,
                    normalized_table=normalized_table,
                    structure_hints=observation.hints,
                    block_context=block_context,
                )
                fact_candidates.extend(table_outcome.candidates)
                if block.block_id in financial_block_context:
                    llm_facts, _ = runtime.llm_extractor.extract_block(
                        doc_metadata=doc_metadata,
                        block=block,
                        memory_context=memory_context.model_dump(),
                        allowed_metric_codes=allowed_metric_codes,
                        block_context=_candidate_block_context(financial_block_context[block.block_id]),
                    )
                    fact_candidates.extend(llm_facts)
                if block.block_id in event_block_context:
                    _, llm_events = runtime.llm_extractor.extract_block(
                        doc_metadata=doc_metadata,
                        block=block,
                        memory_context=memory_context.model_dump(),
                        allowed_metric_codes=allowed_metric_codes,
                        block_context=_candidate_block_context(event_block_context[block.block_id]),
                    )
                    event_candidates.extend(llm_events)
                if pattern_usage_run is not None:
                    usage_summary = runtime.structure_pattern_service.log_pattern_usage(
                        run_id=pattern_usage_run.run_id,
                        block=block,
                        matches=observation.matches,
                        candidates=table_outcome.candidates,
                        pattern_effects=table_outcome.pattern_effects,
                    )
                    runtime.structure_pattern_service.log_block_run_stats(
                        run_id=pattern_usage_run.run_id,
                        block=block,
                        summary=usage_summary,
                    )
                continue
            if block.block_type != "paragraph":
                continue
            text_facts, text_events = runtime.extractor.process_text_block(
                block,
                document_context,
                block_context=_candidate_block_context(financial_block_context.get(block.block_id) or event_block_context.get(block.block_id)),
            )
            fact_candidates.extend(text_facts)
            event_candidates.extend(text_events)
            if block.block_id in financial_block_context:
                llm_facts, _ = runtime.llm_extractor.extract_block(
                    doc_metadata=doc_metadata,
                    block=block,
                    memory_context=memory_context.model_dump(),
                    allowed_metric_codes=allowed_metric_codes,
                    block_context=_candidate_block_context(financial_block_context[block.block_id]),
                )
                fact_candidates.extend(llm_facts)
            if block.block_id in event_block_context:
                _, llm_events = runtime.llm_extractor.extract_block(
                    doc_metadata=doc_metadata,
                    block=block,
                    memory_context=memory_context.model_dump(),
                    allowed_metric_codes=allowed_metric_codes,
                    block_context=_candidate_block_context(event_block_context[block.block_id]),
                )
                event_candidates.extend(llm_events)
            chunks = runtime.chunker.chunk_block(block)
            all_chunks.extend(chunks)
    finally:
        if pattern_usage_run is not None:
            runtime.structure_pattern_service.finish_usage_run(pattern_usage_run.run_id)

    runtime.stage_repo.insert_chunks(all_chunks)
    all_embeddings = runtime.embedding_service.embed_chunks(all_chunks)
    runtime.stage_repo.insert_embeddings(all_embeddings)
    runtime.stage_repo.insert_financial_fact_candidates(fact_candidates)
    runtime.stage_repo.insert_event_candidates(event_candidates)

    validated_facts, validated_events = runtime.validator.validate(fact_candidates, event_candidates)
    financial_facts: list[FinancialFact] = []
    events: list[EventRecord] = []
    lineage: list[FinalizationLineage] = []
    registry_suggestions = runtime.registry_suggestion_service.suggest_for_document(document)
    if runtime.settings.registry_auto_apply:
        suggestion_ids = [
            *[item.suggestion_id for item in registry_suggestions.entity_suggestions],
            *[item.suggestion_id for item in registry_suggestions.metric_suggestions],
        ]
        auto_apply_summary = runtime.registry_auto_apply_service.run(
            suggestion_type="all",
            min_confidence=runtime.settings.registry_auto_apply_confidence,
            min_frequency=runtime.settings.registry_auto_apply_min_frequency,
            dry_run=False,
            source_doc_id=document.doc_id,
            suggestion_ids=suggestion_ids,
        )
        registry_suggestions.applied_entity_aliases = sum(
            1
            for item in auto_apply_summary.evaluations
            if item.suggestion_type == "entity" and item.eligible
        )
        registry_suggestions.applied_metric_aliases = sum(
            1
            for item in auto_apply_summary.evaluations
            if item.suggestion_type == "metric" and item.eligible
        )
    if registry_suggestions.applied_entity_aliases or registry_suggestions.applied_metric_aliases:
        runtime.extractor.refresh_registries(
            runtime.stage_repo.list_entity_registry(),
            runtime.stage_repo.list_metric_registry(),
        )

    return PipelineResult(
        document=document,
        blocks=blocks,
        fact_candidates=fact_candidates,
        event_candidates=event_candidates,
        validated_fact_candidates=validated_facts,
        validated_event_candidates=validated_events,
        financial_facts=financial_facts,
        events=events,
        lineage=lineage,
        entity_registry_suggestions=registry_suggestions.entity_suggestions,
        metric_registry_suggestions=registry_suggestions.metric_suggestions,
    )


def persist_final(
    runtime: Runtime,
    fact_candidates: list[FinancialFactCandidate],
    event_candidates: list[EventCandidate],
) -> tuple[list[FinancialFact], list[EventRecord], list[FinalizationLineage]]:
    financial_facts = [
        FinancialFact(
            fact_id=make_id("fact"),
            entity_id=candidate.entity_id,
            entity=candidate.entity,
            metric=candidate.metric,
            metric_code=candidate.metric_code,
            value=candidate.value,
            unit=candidate.unit,
            period=candidate.period,
            event_time=candidate.event_time,
            event_time_precision=candidate.event_time_precision,
            event_time_source=candidate.event_time_source,
            publish_time=candidate.publish_time,
            ingestion_time=candidate.ingestion_time,
            version=candidate.version,
            source_doc_id=candidate.source_doc_id,
            source_block_id=candidate.source_block_id,
            source_chunk_id=candidate.source_chunk_id,
            confidence=candidate.confidence,
            extractor_version=candidate.extractor_version,
        )
        for candidate in fact_candidates
    ]
    events = [
        EventRecord(
            event_id=make_id("event"),
            entity_id=candidate.entity_id,
            entity=candidate.entity,
            event_type=candidate.event_type,
            description=candidate.description,
            event_time=candidate.event_time,
            event_time_precision=candidate.event_time_precision,
            event_time_source=candidate.event_time_source,
            publish_time=candidate.publish_time,
            ingestion_time=candidate.ingestion_time,
            version=candidate.version,
            source_doc_id=candidate.source_doc_id,
            source_block_id=candidate.source_block_id,
            source_chunk_id=candidate.source_chunk_id,
            confidence=candidate.confidence,
            extractor_version=candidate.extractor_version,
        )
        for candidate in event_candidates
    ]
    runtime.final_repo.insert_financial_facts(financial_facts)
    runtime.final_repo.insert_events(events)

    lineage = [
        FinalizationLineage(
            lineage_id=make_id("lin"),
            final_table="financial_facts",
            final_record_id=record.fact_id,
            candidate_id=candidate.candidate_id,
            source_doc_id=candidate.source_doc_id,
            source_block_id=candidate.source_block_id,
            source_chunk_id=candidate.source_chunk_id,
            source_page=candidate.source_page,
            source_text=candidate.source_text,
            node_id=candidate.node_id,
            retrieval_path_json=candidate.retrieval_path_json,
            ingestion_time=utc_now_iso(),
            created_at=utc_now_iso(),
            version=candidate.version,
        )
        for record, candidate in zip(financial_facts, fact_candidates, strict=False)
    ]
    lineage.extend(
        FinalizationLineage(
            lineage_id=make_id("lin"),
            final_table="events",
            final_record_id=record.event_id,
            candidate_id=candidate.candidate_id,
            source_doc_id=candidate.source_doc_id,
            source_block_id=candidate.source_block_id,
            source_chunk_id=candidate.source_chunk_id,
            source_page=candidate.source_page,
            source_text=candidate.source_text,
            node_id=candidate.node_id,
            retrieval_path_json=candidate.retrieval_path_json,
            ingestion_time=utc_now_iso(),
            created_at=utc_now_iso(),
            version=candidate.version,
        )
        for record, candidate in zip(events, event_candidates, strict=False)
    )
    runtime.final_repo.insert_lineage(lineage)
    return financial_facts, events, lineage


def _candidate_block_context(selection: dict[str, object] | None) -> dict[str, object] | None:
    if not selection:
        return None
    return {
        "node_id": selection.get("node_id"),
        "section_path_json": dump_json(selection.get("section_path") or []),
        "retrieval_path_json": dump_json(selection),
    }
