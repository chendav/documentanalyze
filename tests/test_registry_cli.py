from __future__ import annotations

import json
import sys
from dataclasses import replace

from src.config import load_settings
from src.models import EntityRegistrySuggestion
from src.pipeline.service import build_runtime, initialize_storage
from src.utils import utc_now_iso


def test_registry_entity_suggestion_cli_flow(tmp_path, monkeypatch, capsys):
    settings = replace(
        load_settings(),
        sqlite_path=tmp_path / "stage.sqlite",
        duckdb_path=tmp_path / "final.duckdb",
        raw_storage_dir=tmp_path / "raw",
    )
    runtime = build_runtime(settings)
    initialize_storage(runtime)

    suggestion = EntityRegistrySuggestion(
        suggestion_id="ers_test_1",
        alias="Microsoft",
        suggested_entity_id="microsoft_corporation",
        suggested_canonical_name="Microsoft Corporation",
        action="create_new",
        confidence=0.9,
        status="validated",
        reason="Company alias from title.",
        source_doc_id="doc_msft",
        evidence_json="{}",
        llm_provider="fake",
        llm_model="fake",
        created_at=utc_now_iso(),
        applied_at=None,
    )
    runtime.stage_repo.insert_entity_registry_suggestions([suggestion])

    monkeypatch.setenv("SQLITE_PATH", str(settings.sqlite_path))
    monkeypatch.setenv("DUCKDB_PATH", str(settings.duckdb_path))
    monkeypatch.setenv("RAW_STORAGE_DIR", str(settings.raw_storage_dir))

    from src.cli.registry_list_entity_suggestions import main as list_main

    monkeypatch.setattr(
        sys,
        "argv",
        ["registry_list_entity_suggestions", "--status", "validated", "--action", "create_new"],
    )
    list_main()
    listed = json.loads(capsys.readouterr().out)
    assert len(listed) == 1
    assert listed[0]["suggestion_id"] == "ers_test_1"

    from src.cli.registry_apply_entity_suggestion import main as apply_main

    monkeypatch.setattr(sys, "argv", ["registry_apply_entity_suggestion", "ers_test_1"])
    apply_main()
    applied = json.loads(capsys.readouterr().out)
    assert applied["applied"] is True
    assert applied["entity_id"] == "microsoft_corporation"

    rows = runtime.stage_repo.list_entity_registry()
    aliases = {(row["entity_id"], row["alias"]) for row in rows}
    assert ("microsoft_corporation", "Microsoft Corporation") in aliases
    assert ("microsoft_corporation", "Microsoft") in aliases

    refreshed = runtime.stage_repo.get_entity_registry_suggestion("ers_test_1")
    assert refreshed is not None
    assert refreshed.status == "applied"
    assert refreshed.apply_mode == "manual"
    assert refreshed.apply_run_id is not None
    assert refreshed.apply_reason == "Manual apply via registry_apply_entity_suggestion CLI."
