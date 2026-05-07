from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(slots=True)
class Settings:
    raw_storage_dir: Path
    sqlite_path: Path
    duckdb_path: Path
    mineru_output_root: Path
    mineru_script_path: Path
    mineru_lang: str
    mineru_method: str
    parser_version: str
    extractor_version: str
    embedding_model: str
    vector_dim: int
    llm_provider: str = "openai"
    llm_model: str = "gpt-4o-mini"
    openai_api_key: str | None = None
    llm_base_url: str | None = None
    llm_temperature: float = 0.0
    llm_timeout_seconds: float = 60.0
    enable_llm: bool = True
    registry_suggestions_enabled: bool = True
    registry_suggestion_limit: int = 20
    registry_auto_apply: bool = False
    registry_auto_apply_confidence: float = 0.90
    registry_auto_apply_min_frequency: int = 3
    structure_pattern_auto_apply: bool = False
    structure_pattern_auto_apply_confidence: float = 0.95
    structure_pattern_auto_apply_min_frequency: int = 3


def load_settings() -> Settings:
    load_dotenv()
    raw_storage_dir = Path(os.path.abspath(os.getenv("RAW_STORAGE_DIR", "./data/raw")))
    sqlite_path = Path(os.path.abspath(os.getenv("SQLITE_PATH", "./data/m1.sqlite")))
    duckdb_path = Path(os.path.abspath(os.getenv("DUCKDB_PATH", "./data/final.duckdb")))
    mineru_output_root = Path(os.path.abspath(os.getenv("MINERU_OUTPUT_ROOT", "./data/mineru-output")))
    mineru_script_path = Path(os.path.abspath(os.getenv("MINERU_SCRIPT_PATH", "D:/funsoccer12/.codex/skills/mineru-pdf-ingest/scripts/run_mineru_pdf.ps1")))
    mineru_lang = os.getenv("MINERU_LANG", "en")
    mineru_method = os.getenv("MINERU_METHOD", "auto")
    parser_version = os.getenv("PARSER_VERSION", "m1-parser-v1")
    extractor_version = os.getenv("EXTRACTOR_VERSION", "m1-extractor-v1")
    embedding_model = os.getenv("EMBEDDING_MODEL", "mock-embedding-v1")
    vector_dim = int(os.getenv("VECTOR_DIM", "8"))
    llm_provider = os.getenv("LLM_PROVIDER", "openai")
    llm_model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    openai_api_key = os.getenv("OPENAI_API_KEY")
    llm_base_url = os.getenv("LLM_BASE_URL")
    llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0"))
    llm_timeout_seconds = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
    enable_llm = os.getenv("ENABLE_LLM", "true").lower() in {"1", "true", "yes", "on"}
    registry_suggestions_enabled = os.getenv("REGISTRY_SUGGESTIONS_ENABLED", "true").lower() in {"1", "true", "yes", "on"}
    registry_suggestion_limit = int(os.getenv("REGISTRY_SUGGESTION_LIMIT", "20"))
    registry_auto_apply = os.getenv("REGISTRY_AUTO_APPLY", "false").lower() in {"1", "true", "yes", "on"}
    registry_auto_apply_confidence = float(os.getenv("REGISTRY_AUTO_APPLY_CONFIDENCE", "0.90"))
    registry_auto_apply_min_frequency = int(os.getenv("REGISTRY_AUTO_APPLY_MIN_FREQUENCY", "3"))
    structure_pattern_auto_apply = os.getenv("STRUCTURE_PATTERN_AUTO_APPLY", "false").lower() in {"1", "true", "yes", "on"}
    structure_pattern_auto_apply_confidence = float(os.getenv("STRUCTURE_PATTERN_AUTO_APPLY_CONFIDENCE", "0.95"))
    structure_pattern_auto_apply_min_frequency = int(os.getenv("STRUCTURE_PATTERN_AUTO_APPLY_MIN_FREQUENCY", "3"))
    return Settings(
        raw_storage_dir=raw_storage_dir,
        sqlite_path=sqlite_path,
        duckdb_path=duckdb_path,
        mineru_output_root=mineru_output_root,
        mineru_script_path=mineru_script_path,
        mineru_lang=mineru_lang,
        mineru_method=mineru_method,
        parser_version=parser_version,
        extractor_version=extractor_version,
        embedding_model=embedding_model,
        vector_dim=vector_dim,
        llm_provider=llm_provider,
        llm_model=llm_model,
        openai_api_key=openai_api_key,
        llm_base_url=llm_base_url,
        llm_temperature=llm_temperature,
        llm_timeout_seconds=llm_timeout_seconds,
        enable_llm=enable_llm,
        registry_suggestions_enabled=registry_suggestions_enabled,
        registry_suggestion_limit=registry_suggestion_limit,
        registry_auto_apply=registry_auto_apply,
        registry_auto_apply_confidence=registry_auto_apply_confidence,
        registry_auto_apply_min_frequency=registry_auto_apply_min_frequency,
        structure_pattern_auto_apply=structure_pattern_auto_apply,
        structure_pattern_auto_apply_confidence=structure_pattern_auto_apply_confidence,
        structure_pattern_auto_apply_min_frequency=structure_pattern_auto_apply_min_frequency,
    )
