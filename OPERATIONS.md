# Data Pipeline Operations

This document describes the operational steps for processing a new file through the pipeline, inspecting outputs, and operating the registries.

## 1. Initialize Storage

Create the raw storage directory, SQLite staging database, DuckDB final database, and seed registries.

```powershell
python -m src.cli.init_storage
```

Output:
- `raw_storage_dir=<path>`
- `sqlite_path=<path>`
- `duckdb_path=<path>`

Artifacts created:
- Local raw storage directory
- SQLite staging tables:
  - `documents`
  - `blocks`
  - `chunks`
  - `embedding_records`
  - `financial_fact_candidates`
  - `event_candidates`
  - `entity_registry`
  - `metric_registry`
  - `entity_registry_suggestions`
  - `metric_registry_suggestions`
- DuckDB final tables:
  - `financial_facts`
  - `events`
  - `finalization_lineage`

## 2. Ingest A New File

Run the full pipeline on a file. Supported formats:
- `pdf`
- `html`
- `csv`
- `txt`
- `docx`

Command:

```powershell
python -m src.cli.ingest <file_path>
```

Optional publish time:

```powershell
python -m src.cli.ingest <file_path> --publish-time 2026-03-20T00:00:00Z
```

Optional explicit source type:

```powershell
python -m src.cli.ingest <file_path> --source-type filing
```

Output:
- `doc_id=<doc_id>`
- `blocks=<count>`
- `fact_candidates=<count>`
- `event_candidates=<count>`
- `final_financial_facts=<count>`
- `final_events=<count>`

Artifacts produced:
- Raw file copied to `data/raw/...`
- One `document` record
- Multiple `block` records
- Optional `chunk` records for text blocks
- `financial_fact_candidates`
- `event_candidates`
- `financial_facts`
- `events`
- `finalization_lineage`
- If LLM is enabled:
  - `entity_registry_suggestions`
  - `metric_registry_suggestions`

## 3. Internal Processing Steps

The `ingest` command triggers the following internal steps.

### 3.1 ingest_file

Operation:
- Copy original file into raw storage
- Compute file hash
- Create `document`

Produces:
- `documents` row
- Raw file on local filesystem

### 3.2 parse_document

Operation:
- Parse the file into first-class `block` objects
- PDF uses MinerU
- HTML/TXT/CSV/DOCX use local parsers

Produces:
- `blocks`

Block types currently include:
- `heading`
- `paragraph`
- `table`

### 3.3 process_table_block

Operation:
- Keep each table intact
- Convert it into `normalized_table`
- Expand structured facts from the table

Produces:
- `table` block payload with structure
- `financial_fact_candidates` from table cells

Important behavior:
- Table blocks do not go through generic chunking

### 3.4 process_text_block

Operation:
- Extract text candidates
- Generate chunks in parallel

Produces:
- `financial_fact_candidates` from text
- `event_candidates`
- `chunks`

### 3.5 embed_chunks

Operation:
- Generate mock embeddings for text chunks

Produces:
- `embedding_records`

### 3.6 validate_candidates

Operation:
- Validate fields
- Normalize time
- Resolve `entity_id`
- Resolve `metric_code`
- Deduplicate records

Produces:
- Validated candidate set used for final persistence

### 3.7 persist_final

Operation:
- Write validated candidates to DuckDB final layer
- Write lineage mapping

Produces:
- `financial_facts`
- `events`
- `finalization_lineage`

### 3.8 registry suggestion flow

Only runs when the LLM layer is enabled.

Operation:
- Collect unresolved entity and metric labels
- Generate LLM suggestions
- Write suggestions to staging
- Optionally auto-apply high-confidence `map_existing`

Produces:
- `entity_registry_suggestions`
- `metric_registry_suggestions`

## 4. Inspect One Document Across All Layers

Display all stored records for a document.

```powershell
python -m src.cli.show_doc <doc_id>
```

Output sections:
- `document`
- `blocks`
- `chunks`
- `financial_fact_candidates`
- `event_candidates`
- `financial_facts`
- `events`
- `finalization_lineage`

Use this when validating:
- block structure
- table handling
- candidate extraction
- final truth persistence
- lineage traceability

## 5. Query Final Facts

Query final financial facts by normalized keys.

By entity and metric code:

```powershell
python -m src.cli.query_facts --entity-id apple_inc --metric-code revenue --limit 10
```

By metric tier:

```powershell
python -m src.cli.query_facts --entity-id apple_inc --metric-tier core --limit 10
```

Optional filters supported include:
- `--doc-id`
- `--metric-tier`
- `--limit`

Produces:
- Final fact rows including:
  - `entity_id`
  - `metric_code`
  - `event_time`
  - `source_block_id`

## 6. Inspect Time Resolution Quality

Show event time source and precision distributions.

```powershell
python -m src.cli.query_time_stats --doc-id <doc_id>
```

To inspect unresolved time breakdown:

```powershell
python -m src.cli.query_time_stats --doc-id <doc_id> --include-unresolved-breakdown
```

Produces:
- `event_time_source_breakdown`
- `event_time_precision_breakdown`
- Optional unresolved diagnostics:
  - `unresolved_block_type_breakdown`
  - `unresolved_table_semantics_breakdown`
  - `top_unresolved_blocks`

Use this to identify:
- unresolved time concentration in tables vs paragraphs
- problematic note or rollforward tables
- opportunities for document-context time inference

## 7. Find Unresolved Metrics

List unresolved metric labels for registry operations.

```powershell
python -m src.cli.registry_unresolved_metrics --group-by metric --limit 20
```

Recent unresolved metrics:

```powershell
python -m src.cli.registry_unresolved_metrics --group-by metric --recent --limit 20
```

Other groupings:

```powershell
python -m src.cli.registry_unresolved_metrics --group-by doc --limit 20
python -m src.cli.registry_unresolved_metrics --group-by entity --limit 20
```

Produces:
- High-frequency unresolved metric labels
- Document/entity spread
- Recent additions for registry maintenance

## 8. Inspect Display-Only Metrics

List unresolved or non-normalized display labels from final facts.

```powershell
python -m src.cli.query_display_only_metrics --limit 20
```

Use this to prioritize new ontology additions without over-normalizing low-confidence labels.

## 9. Inspect Metric Alias Usage

Show the most common raw labels for an existing canonical metric.

```powershell
python -m src.cli.query_metric_alias_stats --metric-code revenue --limit 20
```

Produces:
- Top raw aliases
- Frequency distribution

Use this to:
- refine registry aliases
- monitor drift in source labels

## 10. View Registry Suggestions

List staged entity suggestions generated by the LLM.

```powershell
python -m src.cli.registry_list_entity_suggestions --status validated --action create_new --limit 20
```

Optional filters:
- `--doc-id`
- `--status`
- `--action`
- `--limit`

Produces:
- `suggestion_id`
- `alias`
- `suggested_entity_id`
- `suggested_canonical_name`
- `action`
- `status`
- `confidence`
- `reason`

Use this to review pending entity suggestions before applying them.

## 11. Apply An Entity Suggestion

Manually confirm a staged entity suggestion and write it into the formal entity registry.

```powershell
python -m src.cli.registry_apply_entity_suggestion <suggestion_id>
```

Produces:
- Suggestion status updated to `applied`
- Canonical entity alias written to `entity_registry`
- Original alias written to `entity_registry`

For a `create_new` suggestion this writes:
- canonical alias itself, e.g. `Microsoft Corporation`
- original alias, e.g. `Microsoft`

## 12. Add Registry Aliases Manually

You can also bypass suggestions and add aliases directly.

Add entity alias:

```powershell
python -m src.cli.registry_add_entity_alias microsoft_corporation "Microsoft Corporation" Microsoft
```

Add metric alias:

```powershell
python -m src.cli.registry_add_metric_alias revenue Revenue "Net sales" --tier core --category income_statement
```

Produces:
- Direct updates to the formal SQLite registries

## 13. Example End-To-End Runbook

Typical workflow for a new file:

```powershell
python -m src.cli.init_storage
python -m src.cli.ingest "D:\aiinvestment\samples\microsoft_2025_AnnualReport.docx"
python -m src.cli.show_doc <doc_id>
python -m src.cli.query_time_stats --doc-id <doc_id> --include-unresolved-breakdown
python -m src.cli.registry_list_entity_suggestions --doc-id <doc_id> --status validated --action create_new
python -m src.cli.registry_apply_entity_suggestion <suggestion_id>
```

## 14. Run Convergence Benchmarks

Run the fixed benchmark corpus in an isolated evaluation workspace:

```powershell
python -m src.cli.benchmark
```

Persist a benchmark snapshot:

```powershell
python -m src.cli.benchmark --save --label baseline
```

Compare the current run with the latest saved snapshot:

```powershell
python -m src.cli.benchmark --compare-latest
```

Persist a new snapshot and attach the previous saved run as baseline:

```powershell
python -m src.cli.benchmark --save --label after_registry_update --compare-latest
```

Inspect benchmark history:

```powershell
python -m src.cli.benchmark --history --history-limit 10
```

Inspect a saved benchmark run and its recorded delta:

```powershell
python -m src.cli.benchmark --run-id <run_id>
```

## 15. Where Each Artifact Lives

Raw files:
- Local filesystem under `data/raw/...`

Staging:
- SQLite database

Final truth:
- DuckDB database

Registry suggestions:
- SQLite:
  - `entity_registry_suggestions`
  - `metric_registry_suggestions`

Formal registries:
- SQLite:
  - `entity_registry`
  - `metric_registry`

Benchmark snapshots:
- SQLite:
  - `benchmark_runs`

## 16. Operational Notes

- On Windows, DuckDB can hold file locks; avoid opening several writers against the same database in parallel.
- Registry operation CLIs for entity suggestions only initialize SQLite stage storage and do not need DuckDB.
- The safest registry strategy remains:
  - stage suggestions first
  - review them
  - then apply to formal registries
