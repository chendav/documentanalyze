from __future__ import annotations

from dataclasses import replace

from src.config import load_settings
from src.llm.service import LLMResponse
from src.models import Document, PromptRegistryRecord
from src.pipeline.service import build_runtime, initialize_storage
from src.registry import RegistrySuggestionService
from src.storage import SQLiteStageRepository
from src.utils import utc_now_iso
from src.models import Block


class FakeLLMClient:
    configured = True
    provider = "fake"
    model = "fake-model"

    def __init__(self, responses: list[str]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []
        self.calls: list[dict[str, object]] = []

    def generate(self, prompt: str, **kwargs: object) -> LLMResponse:
        self.prompts.append(prompt)
        self.calls.append({"prompt": prompt, **kwargs})
        return LLMResponse(provider=self.provider, model=self.model, content=self.responses.pop(0))


def _make_document() -> Document:
    return Document(
        doc_id="doc_test_registry",
        source_type="pdf",
        title="Adobe 2024 Annual Report",
        raw_path="D:/aiinvestment/data/raw/doc_test_registry.pdf",
        file_hash="hash",
        publish_time=None,
        ingestion_time=utc_now_iso(),
        version=1,
        parser_version="test-parser",
    )


def test_registry_suggestions_stage_without_auto_apply(tmp_path):
    settings = replace(
        load_settings(),
        sqlite_path=tmp_path / "stage.sqlite",
        duckdb_path=tmp_path / "final.duckdb",
        raw_storage_dir=tmp_path / "raw",
        registry_auto_apply=False,
        registry_auto_apply_confidence=0.95,
    )
    runtime = build_runtime(settings)
    initialize_storage(runtime)

    document = _make_document()
    runtime.stage_repo.upsert_document(document)
    runtime.stage_repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "Adobe",
                "sales revenue",
                None,
                10.0,
                "USD",
                "2024Q4",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            )
        ],
    )

    service = RegistrySuggestionService(
        stage_repo=runtime.stage_repo,
        llm_client=FakeLLMClient(
            [
                '{"suggestions":[{"alias":"Adobe","action":"create_new","entity_id":"adobe_inc","canonical_name":"Adobe Inc.","confidence":0.93,"reason":"Company name in annual report title."}]}',
                '{"suggestions":[{"alias":"sales revenue","action":"map_existing","metric_code":"revenue","canonical_name":"Revenue","tier":"core","category":"income_statement","confidence":0.98,"reason":"Equivalent to revenue."}]}',
            ]
        ),
        enabled=True,
        suggestion_limit=10,
        auto_apply=False,
        auto_apply_confidence=0.95,
    )

    result = service.suggest_for_document(document)

    entity_suggestions = runtime.stage_repo.list_entity_registry_suggestions(source_doc_id=document.doc_id)
    metric_suggestions = runtime.stage_repo.list_metric_registry_suggestions(source_doc_id=document.doc_id)

    assert len(result.entity_suggestions) == 1
    assert len(result.metric_suggestions) == 1
    assert entity_suggestions[0].action == "create_new"
    assert entity_suggestions[0].status == "validated"
    assert metric_suggestions[0].action == "map_existing"
    assert metric_suggestions[0].status == "validated"
    assert result.applied_metric_aliases == 0
    assert not any(row["alias"] == "sales revenue" for row in runtime.stage_repo.list_metric_registry())


def test_registry_suggestions_skip_when_llm_disabled(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = _make_document()
    repo.upsert_document(document)

    class DisabledClient:
        configured = False
        provider = "none"
        model = "none"

    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=DisabledClient(),
        enabled=True,
    )
    result = service.suggest_for_document(document)

    assert result.entity_suggestions == []
    assert result.metric_suggestions == []


def test_prompt_registry_defaults_seeded(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()

    active_entity = repo.get_active_prompt_registry_record("entity_normalization")
    active_metric = repo.get_active_prompt_registry_record("metric_normalization")

    assert active_entity is not None
    assert active_metric is not None
    assert "Only normalize company" in active_entity.constraints_json
    assert "UNITED STATES" in active_entity.negative_constraints_json
    assert active_metric.version == 1


def test_registry_suggestions_use_active_prompt_registry(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = _make_document()
    repo.upsert_document(document)
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "Adobe",
                "revenue",
                None,
                10.0,
                "USD",
                "2024",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            )
        ],
    )
    now = utc_now_iso()
    repo.upsert_prompt_registry_record(
        PromptRegistryRecord(
            prompt_id="pr_entity_normalization_v2",
            prompt_type="entity_normalization",
            version=2,
            system_prompt="Custom entity system prompt.",
            goal="Custom goal for entity normalization.",
            constraints_json='["Custom entity constraint."]',
            negative_constraints_json='["Reject geography such as UNITED STATES."]',
            response_schema_json='{"suggestions":[{"alias":"string"}]}',
            examples_json='[{"alias":"Adobe","action":"map_existing"}]',
            status="active",
            created_at=now,
            updated_at=now,
        )
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"Adobe","action":"no_match","entity_id":null,"canonical_name":null,"confidence":0.1,"reason":"test"}]}',
            '{"suggestions":[]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    service.suggest_for_document(document)

    assert fake_llm.calls[0]["system_prompt"] == "Custom entity system prompt."
    assert "Custom goal for entity normalization." in fake_llm.prompts[0]
    assert "Custom entity constraint." in fake_llm.prompts[0]
    assert "Reject geography such as UNITED STATES." in fake_llm.prompts[0]


def test_registry_suggestion_filters_entity_and_metric_noise(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = _make_document()
    repo.upsert_document(document)
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "Microsoft",
                "Year Ended June 30",
                None,
                10.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            ),
            (
                "cand_2",
                None,
                "The components of intangible assets",
                "June 30 | Corporate notes and bonds",
                None,
                11.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_2",
                None,
                0.8,
                "test",
            ),
        ],
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"Microsoft","action":"create_new","entity_id":"microsoft_corporation","canonical_name":"Microsoft Corporation","confidence":0.99,"reason":"Company alias."}]}',
            '{"suggestions":[{"alias":"Corporate notes and bonds","action":"no_match","metric_code":null,"confidence":0.1,"reason":"Security type, not canonical metric."}]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    service.suggest_for_document(document)

    assert len(fake_llm.prompts) == 2
    assert "The components of intangible assets" not in fake_llm.prompts[0]
    assert '"entity": "Microsoft"' in fake_llm.prompts[0]
    assert '"label": "Year Ended June 30"' not in fake_llm.prompts[1]
    assert '"label": "Corporate notes and bonds"' in fake_llm.prompts[1]


def test_entity_map_existing_without_target_falls_back_to_create_new(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = _make_document()
    repo.upsert_document(document)
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "Microsoft",
                "revenue",
                None,
                10.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            ),
        ],
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"Microsoft","action":"map_existing","entity_id":"microsoft_corporation","canonical_name":null,"confidence":0.9,"reason":"Looks like a known issuer."}]}',
            '{"suggestions":[]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    result = service.suggest_for_document(document)

    assert len(result.entity_suggestions) == 1
    suggestion = result.entity_suggestions[0]
    assert suggestion.alias == "Microsoft"
    assert suggestion.action == "map_existing"
    assert suggestion.status == "rejected"
    assert suggestion.suggested_entity_id == "microsoft_corporation"
    assert suggestion.suggested_canonical_name == "Microsoft Corporation"


def test_registry_suggestion_filters_brookfield_style_noise(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = _make_document()
    repo.upsert_document(document)
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "2025",
                "Total | FOR THE US OtherYEAR ENDED The BFI BFL BF BF LLC Subsidiaries ofConsolidatingDEC.31, 2025 (MILIONS) Corporation",
                None,
                10.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            ),
            (
                "cand_2",
                None,
                "BWS",
                "Class A Preferred Shares | FOR THE PERIODS ENDED (MILLIONS, EXCEPT PER SHARE AMOUNTS)",
                None,
                11.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_2",
                None,
                0.8,
                "test",
            ),
        ],
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"BWS","action":"no_match","entity_id":null,"canonical_name":null,"confidence":0.1,"reason":"Too ambiguous."}]}',
            '{"suggestions":[{"alias":"Class A Preferred Shares","action":"no_match","metric_code":null,"canonical_name":null,"tier":null,"category":null,"confidence":0.1,"reason":"Display-only label."}]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    service.suggest_for_document(document)

    assert len(fake_llm.prompts) == 2
    assert '"entity": "2025"' not in fake_llm.prompts[0]
    assert '"entity": "BWS"' in fake_llm.prompts[0]
    assert "FOR THE US OtherYEAR ENDED" not in fake_llm.prompts[1]
    assert '"label": "Class A Preferred Shares"' in fake_llm.prompts[1]


def test_registry_suggestion_adds_document_entity_hint_and_filters_stopwords(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = Document(
        doc_id="doc_brookfield_registry",
        source_type="pdf",
        title="brookfield_Full Annual Report_2025",
        raw_path="D:/aiinvestment/data/raw/doc_brookfield_registry.pdf",
        file_hash="hash",
        publish_time=None,
        ingestion_time=utc_now_iso(),
        version=1,
        parser_version="test-parser",
    )
    repo.upsert_document(document)
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "and",
                "revenue",
                None,
                10.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            ),
            (
                "cand_2",
                None,
                "both",
                "revenue",
                None,
                11.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_2",
                None,
                0.8,
                "test",
            ),
        ],
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"Brookfield","action":"create_new","entity_id":"brookfield_corporation","canonical_name":"Brookfield Corporation","confidence":0.95,"reason":"Derived from document title."}]}',
            '{"suggestions":[]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    service.suggest_for_document(document)

    assert len(fake_llm.prompts) == 1
    assert '"entity": "Brookfield"' in fake_llm.prompts[0]
    assert '"entity": "and"' not in fake_llm.prompts[0]
    assert '"entity": "both"' not in fake_llm.prompts[0]


def test_registry_suggestion_links_title_alias_to_legal_name_hint(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = Document(
        doc_id="doc_brookfield_legal_hint",
        source_type="pdf",
        title="brookfield_Full Annual Report_2025",
        raw_path="D:/aiinvestment/data/raw/doc_brookfield_legal_hint.pdf",
        file_hash="hash",
        publish_time=None,
        ingestion_time=utc_now_iso(),
        version=1,
        parser_version="test-parser",
    )
    repo.upsert_document(document)
    repo.insert_blocks(
        [
            Block(
                block_id="block_1",
                doc_id=document.doc_id,
                block_type="heading",
                block_index=0,
                raw_content="Brookfield Corporation",
                ingestion_time=document.ingestion_time,
                version=1,
            )
        ]
    )
    repo._executemany(
        """
        INSERT INTO financial_fact_candidates (
            candidate_id, entity_id, entity, metric, metric_code, value, unit, period,
            event_time, event_time_precision, event_time_source, publish_time, ingestion_time, version,
            source_doc_id, source_block_id, source_chunk_id, confidence, extractor_version
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                "cand_1",
                None,
                "Brookfield",
                "revenue",
                None,
                10.0,
                "USD",
                "2025",
                None,
                None,
                None,
                None,
                utc_now_iso(),
                1,
                document.doc_id,
                "block_1",
                None,
                0.8,
                "test",
            ),
        ],
    )
    fake_llm = FakeLLMClient(
        [
            '{"suggestions":[{"alias":"Brookfield","action":"create_new","entity_id":"brookfield_asset_management_inc","canonical_name":"Brookfield Asset Management Inc.","confidence":0.5,"reason":"No existing match found, suggesting new entity."}]}',
            '{"suggestions":[]}',
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=fake_llm,
        enabled=True,
        suggestion_limit=10,
    )

    result = service.suggest_for_document(document)

    suggestion = result.entity_suggestions[0]
    assert '"legal_name_hints": ["Brookfield Corporation"]' in fake_llm.prompts[0]
    assert suggestion.alias == "Brookfield"
    assert suggestion.suggested_canonical_name == "Brookfield Corporation"
    assert suggestion.suggested_entity_id == "brookfield_corporation"
    assert suggestion.confidence == 0.85


def test_document_legal_name_hints_reject_section_headings(tmp_path):
    repo = SQLiteStageRepository(tmp_path / "stage.sqlite")
    repo.initialize()
    document = Document(
        doc_id="doc_legal_name_filter",
        source_type="pdf",
        title="brookfield_Full Annual Report_2025",
        raw_path="D:/aiinvestment/data/raw/doc_legal_name_filter.pdf",
        file_hash="hash",
        publish_time=None,
        ingestion_time=utc_now_iso(),
        version=1,
        parser_version="test-parser",
    )
    repo.upsert_document(document)
    repo.insert_blocks(
        [
            Block(
                block_id="block_1",
                doc_id=document.doc_id,
                block_type="heading",
                block_index=0,
                raw_content="Brookfield Corporation",
                ingestion_time=document.ingestion_time,
                version=1,
            ),
            Block(
                block_id="block_2",
                doc_id=document.doc_id,
                block_type="heading",
                block_index=1,
                raw_content="Management’s Discussion & Analysis 25",
                ingestion_time=document.ingestion_time,
                version=1,
            ),
        ]
    )
    service = RegistrySuggestionService(
        stage_repo=repo,
        llm_client=FakeLLMClient(['{"suggestions":[]}']),
        enabled=True,
        suggestion_limit=10,
    )

    hints = service._document_legal_name_hints(document)

    assert "Brookfield Corporation" in hints
    assert not any("Discussion" in hint or "Analysis" in hint for hint in hints)
