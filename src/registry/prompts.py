from __future__ import annotations

import json
from typing import Any


ENTITY_PROMPT_TYPE = "entity_normalization"
METRIC_PROMPT_TYPE = "metric_normalization"


def default_prompt_registry_rows(updated_at: str) -> list[dict[str, Any]]:
    return [
        {
            "prompt_id": "pr_entity_normalization_v1",
            "prompt_type": ENTITY_PROMPT_TYPE,
            "version": 1,
            "system_prompt": "You normalize issuer and legal-entity aliases for financial documents. Return strict JSON only.",
            "goal": (
                "Map unresolved entity aliases to an existing entity_id when safe. "
                "If no safe existing match exists, optionally suggest create_new with a canonical legal company name "
                "and snake_case entity_id."
            ),
            "constraints_json": json.dumps(
                [
                    "Return JSON only.",
                    "Prefer map_existing over create_new when a safe exact or near-exact match exists.",
                    "Use map_suspected when the alias looks like an existing entity but confidence is not high enough for direct mapping.",
                    "Use no_match when confidence is low.",
                    "Do not merge subsidiaries or business segments into a parent unless the alias itself clearly refers to the parent company.",
                    "Only normalize company, issuer, fund, trust, partnership, or other legal-entity names.",
                ]
            ),
            "negative_constraints_json": json.dumps(
                [
                    "Do not treat countries, states, cities, regions, exchanges, regulators, filing headers, or section headings as entities.",
                    "Reject obvious geography or filing-header aliases such as UNITED STATES, UNITED KINGDOM, CANADA, SEC, NASDAQ, and NYSE unless the alias explicitly names a legal entity.",
                    "Reject generic report headers such as UNITED STATES SECURITIES AND EXCHANGE COMMISSION or FORM 10-K.",
                ]
            ),
            "response_schema_json": json.dumps(
                {
                    "suggestions": [
                        {
                            "alias": "string",
                            "action": "map_existing|map_suspected|create_new|no_match",
                            "entity_id": "string|null",
                            "canonical_name": "string|null",
                            "confidence": "0..1",
                            "reason": "short string",
                        }
                    ]
                }
            ),
            "examples_json": json.dumps(
                [
                    {"alias": "Microsoft", "action": "map_existing", "entity_id": "microsoft_corporation"},
                    {"alias": "UNITED STATES", "action": "no_match", "entity_id": None},
                ]
            ),
            "status": "active",
            "created_at": updated_at,
            "updated_at": updated_at,
        },
        {
            "prompt_id": "pr_metric_normalization_v1",
            "prompt_type": METRIC_PROMPT_TYPE,
            "version": 1,
            "system_prompt": "You normalize financial metric aliases for financial documents. Return strict JSON only.",
            "goal": (
                "Map unresolved metric labels to an existing metric_code when safe. "
                "If there is no safe existing match, optionally suggest create_new for a stable snake_case metric_code."
            ),
            "constraints_json": json.dumps(
                [
                    "Return JSON only.",
                    "Prefer map_existing over create_new when a safe semantic match exists.",
                    "Use map_suspected when the alias looks related to an existing metric_code but confidence is not high enough for direct mapping.",
                    "Never force a display-only metric into an unrelated canonical metric.",
                    "Use no_match when confidence is low.",
                ]
            ),
            "negative_constraints_json": json.dumps(
                [
                    "Do not normalize pure dates, period headers, units, or narrative sentences as metrics.",
                    "Reject table headers and filing boilerplate that are not stable metric labels.",
                ]
            ),
            "response_schema_json": json.dumps(
                {
                    "suggestions": [
                        {
                            "alias": "string",
                            "action": "map_existing|map_suspected|create_new|no_match",
                            "metric_code": "string|null",
                            "canonical_name": "string|null",
                            "tier": "core|extended|display_only|null",
                            "category": "string|null",
                            "confidence": "0..1",
                            "reason": "short string",
                        }
                    ]
                }
            ),
            "examples_json": json.dumps(
                [
                    {"alias": "Net sales", "action": "map_existing", "metric_code": "revenue"},
                    {"alias": "Year Ended June 30", "action": "no_match", "metric_code": None},
                ]
            ),
            "status": "active",
            "created_at": updated_at,
            "updated_at": updated_at,
        },
    ]
