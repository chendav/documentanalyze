# AI Investment M1

Minimal data and storage foundation for the AI research pipeline.

- Local filesystem: raw layer
- SQLite: retrieval / staging
- DuckDB: final layer
- MinerU: PDF primary parsing path

## Install

```bash
python -m pip install -e .[dev]
```

## Initialize

```bash
python -m src.cli.init_storage
```

## Ingest

```bash
python -m src.cli.ingest samples/company_update.html --publish-time 2026-03-20T00:00:00Z
python -m src.cli.show_doc <doc_id>
```

## LLM Provider

LLM participation is on by default. If `OPENAI_API_KEY` is not set, the client safely disables itself and the deterministic rule pipeline still runs. To use OpenAI through env vars:

```bash
set ENABLE_LLM=true
set LLM_PROVIDER=openai
set LLM_MODEL=gpt-4o-mini
set OPENAI_API_KEY=your_key
python -m src.cli.llm_info
python -m src.cli.llm_generate "Return JSON with a hello field."
```

You can also override provider/model/key directly by CLI params:

```bash
python -m src.cli.llm_generate "Summarize unresolved metrics." --provider openai --model gpt-4o-mini --api-key your_key
```

## Test

```bash
pytest
```
