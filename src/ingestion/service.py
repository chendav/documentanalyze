from __future__ import annotations

from pathlib import Path

from src.config import Settings
from src.models import Document
from src.storage.sqlite_stage import SQLiteStageRepository
from src.utils import copy_raw_file, infer_filing_type, make_id, normalize_datetime, sha256_file, slugify_name, utc_now_iso


class IngestionService:
    SUPPORTED_EXTENSIONS = {".pdf", ".html", ".csv", ".txt", ".docx"}

    def __init__(self, settings: Settings, stage_repo: SQLiteStageRepository) -> None:
        self.settings = settings
        self.stage_repo = stage_repo

    def ingest_file(self, path: str, publish_time: str | None = None, source_type: str | None = None) -> Document:
        source_path = Path(path).resolve()
        suffix = source_path.suffix.lower()
        if suffix not in self.SUPPORTED_EXTENSIONS:
            raise ValueError(f"Unsupported file type: {suffix}")
        if not source_path.exists():
            raise FileNotFoundError(source_path)

        ingestion_time = utc_now_iso()
        doc_id = make_id("doc")
        file_hash = sha256_file(source_path)
        dated_dir = self.settings.raw_storage_dir / ingestion_time[:4] / ingestion_time[5:7] / ingestion_time[8:10]
        raw_name = f"{doc_id}_{slugify_name(source_path.name)}"
        raw_path = copy_raw_file(source_path, dated_dir, raw_name)
        document = Document(
            doc_id=doc_id,
            source_type=source_type or suffix.lstrip("."),
            title=source_path.stem,
            raw_path=str(raw_path),
            file_hash=file_hash,
            filing_type=infer_filing_type(source_path.name, source_path.stem),
            event_time=None,
            publish_time=normalize_datetime(publish_time),
            ingestion_time=ingestion_time,
            version=1,
            parser_version=self.settings.parser_version,
        )
        self.stage_repo.upsert_document(document)
        return document
