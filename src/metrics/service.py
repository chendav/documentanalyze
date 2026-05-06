from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from src.tables import clean_label, infer_financial_label_domain


@dataclass(slots=True)
class MetricResolution:
    metric: str
    metric_code: str | None
    metric_tier: str
    status: str


METRIC_REGISTRY = [
    {"metric_code": "revenue", "canonical_name": "Revenue", "alias": "revenue", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "revenue", "canonical_name": "Revenue", "alias": "net sales", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "gross_profit", "canonical_name": "Gross profit", "alias": "gross profit", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "operating_expenses", "canonical_name": "Operating expenses", "alias": "operating expenses", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "research_and_development", "canonical_name": "Research and development", "alias": "research and development", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "research_and_development", "canonical_name": "Research and development", "alias": "research & development", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "research_and_development", "canonical_name": "Research and development", "alias": "r&d", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "selling_general_and_administrative", "canonical_name": "Selling, general and administrative", "alias": "selling, general and administrative", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "selling_general_and_administrative", "canonical_name": "Selling, general and administrative", "alias": "selling general and administrative", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "selling_general_and_administrative", "canonical_name": "Selling, general and administrative", "alias": "sg&a", "tier": "core", "category": "expense", "status": "active"},
    {"metric_code": "net_income", "canonical_name": "Net income", "alias": "net income", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "net_income", "canonical_name": "Net income", "alias": "net earnings", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "net_income", "canonical_name": "Net income", "alias": "profit", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "income_before_taxes", "canonical_name": "Income before taxes", "alias": "income before provision for income taxes", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "income_before_taxes", "canonical_name": "Income before taxes", "alias": "income before income taxes", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "income_before_taxes", "canonical_name": "Income before taxes", "alias": "income before taxes", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "income_before_taxes", "canonical_name": "Income before taxes", "alias": "earnings before income taxes", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "other_income_expense_net", "canonical_name": "Other income (expense), net", "alias": "other income (expense), net", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "other_income_expense_net", "canonical_name": "Other income (expense), net", "alias": "other income expense net", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "provision_for_income_taxes", "canonical_name": "Provision for income taxes", "alias": "provision for income taxes", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "provision_for_income_taxes", "canonical_name": "Provision for income taxes", "alias": "income tax provision", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "operating_income", "canonical_name": "Operating income", "alias": "operating income", "tier": "core", "category": "income_statement", "status": "active"},
    {"metric_code": "eps_basic", "canonical_name": "Basic EPS", "alias": "basic", "tier": "core", "category": "per_share", "status": "active"},
    {"metric_code": "eps_diluted", "canonical_name": "Diluted EPS", "alias": "diluted", "tier": "core", "category": "per_share", "status": "active"},
    {"metric_code": "cash_and_cash_equivalents", "canonical_name": "Cash and cash equivalents", "alias": "cash and cash equivalents", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "total_assets", "canonical_name": "Total assets", "alias": "total assets", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "total_liabilities", "canonical_name": "Total liabilities", "alias": "total liabilities", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "shareholders_equity", "canonical_name": "Shareholders' equity", "alias": "shareholders' equity", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "shareholders_equity", "canonical_name": "Shareholders' equity", "alias": "stockholders' equity", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "shareholders_equity", "canonical_name": "Shareholders' equity", "alias": "shareholders equity", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "shareholders_equity", "canonical_name": "Shareholders' equity", "alias": "stockholders equity", "tier": "core", "category": "balance_sheet", "status": "active"},
    {"metric_code": "operating_cash_flow", "canonical_name": "Operating cash flow", "alias": "operating cash flow", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "operating_cash_flow", "canonical_name": "Operating cash flow", "alias": "cash flow from operating activities", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "operating_cash_flow", "canonical_name": "Operating cash flow", "alias": "cash flows from operating activities", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "operating_cash_flow", "canonical_name": "Operating cash flow", "alias": "net cash provided by operating activities", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "operating_cash_flow", "canonical_name": "Operating cash flow", "alias": "cash generated by operating activities", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "free_cash_flow", "canonical_name": "Free cash flow", "alias": "free cash flow", "tier": "core", "category": "cash_flow", "status": "active"},
    {"metric_code": "deferred_revenue", "canonical_name": "Deferred revenue", "alias": "deferred revenue", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "stock_based_compensation", "canonical_name": "Stock-based compensation", "alias": "stock based compensation", "tier": "extended", "category": "expense", "status": "active"},
    {"metric_code": "stock_based_compensation", "canonical_name": "Stock-based compensation", "alias": "stock-based compensation", "tier": "extended", "category": "expense", "status": "active"},
    {"metric_code": "other_comprehensive_income", "canonical_name": "Other comprehensive income (loss)", "alias": "other comprehensive income (loss)", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "other_comprehensive_income", "canonical_name": "Other comprehensive income (loss)", "alias": "other comprehensive income", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "aoci_reclassification", "canonical_name": "Amounts reclassified from AOCI", "alias": "amounts reclassified from aoci", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "aoci_reclassification", "canonical_name": "Amounts reclassified from AOCI", "alias": "reclassified from aoci", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "capital_expenditures", "canonical_name": "Capital expenditures", "alias": "capital expenditures", "tier": "extended", "category": "cash_flow", "status": "active"},
    {"metric_code": "capital_expenditures", "canonical_name": "Capital expenditures", "alias": "purchases of property and equipment", "tier": "extended", "category": "cash_flow", "status": "active"},
    {"metric_code": "remaining_performance_obligation", "canonical_name": "Remaining performance obligation", "alias": "remaining performance obligation", "tier": "extended", "category": "revenue", "status": "active"},
    {"metric_code": "remaining_performance_obligation", "canonical_name": "Remaining performance obligation", "alias": "remaining performance obligations", "tier": "extended", "category": "revenue", "status": "active"},
    {"metric_code": "debt_securities", "canonical_name": "Debt securities", "alias": "debt securities", "tier": "extended", "category": "investments", "status": "active"},
    {"metric_code": "debt_securities", "canonical_name": "Debt securities", "alias": "corporate debt securities", "tier": "extended", "category": "investments", "status": "active"},
    {"metric_code": "debt_securities", "canonical_name": "Debt securities", "alias": "mortgage-backed and asset-backed securities", "tier": "extended", "category": "investments", "status": "active"},
    {"metric_code": "marketable_securities", "canonical_name": "Marketable securities", "alias": "marketable securities", "tier": "extended", "category": "investments", "status": "active"},
    {"metric_code": "property_plant_equipment_net", "canonical_name": "Property, plant and equipment, net", "alias": "property, plant and equipment, net", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "deferred_income_tax_assets", "canonical_name": "Deferred income tax assets", "alias": "deferred income tax assets", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "investing_cash_flow", "canonical_name": "Investing cash flow", "alias": "cash generated by/(used in) investing activities", "tier": "extended", "category": "cash_flow", "status": "active"},
    {"metric_code": "investing_cash_flow", "canonical_name": "Investing cash flow", "alias": "net cash used in investing activities", "tier": "extended", "category": "cash_flow", "status": "active"},
    {"metric_code": "investing_cash_flow", "canonical_name": "Investing cash flow", "alias": "cash used in investing activities", "tier": "extended", "category": "cash_flow", "status": "active"},
    {"metric_code": "foreign_currency_exchange_gain_loss", "canonical_name": "Foreign currency exchange gain (loss), net", "alias": "foreign currency exchange gain (loss), net", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "gain_loss_on_equity_securities", "canonical_name": "Gain (loss) on equity securities, net", "alias": "gain (loss) on equity securities, net", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "equity_method_investments_net", "canonical_name": "Income (loss) and impairment from equity method investments, net", "alias": "income (loss) and impairment from equity method investments, net", "tier": "extended", "category": "income_statement", "status": "active"},
    {"metric_code": "common_stock", "canonical_name": "Common stock", "alias": "common stock", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "share_repurchases", "canonical_name": "Share repurchases", "alias": "shares repurchased", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "share_repurchases", "canonical_name": "Share repurchases", "alias": "repurchases of stock", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "share_repurchases", "canonical_name": "Share repurchases", "alias": "stock repurchases", "tier": "extended", "category": "equity", "status": "active"},
    {"metric_code": "accounts_payable", "canonical_name": "Accounts payable", "alias": "accounts payable", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "accounts_receivable", "canonical_name": "Accounts receivable", "alias": "accounts receivable", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "inventories", "canonical_name": "Inventories", "alias": "inventory", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "inventories", "canonical_name": "Inventories", "alias": "inventories", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "goodwill", "canonical_name": "Goodwill", "alias": "goodwill", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "intangible_assets", "canonical_name": "Intangible assets", "alias": "intangible assets", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "intangible_assets", "canonical_name": "Intangible assets", "alias": "acquisition-related intangible assets", "tier": "extended", "category": "balance_sheet", "status": "active"},
    {"metric_code": "contract_liabilities", "canonical_name": "Contract liabilities", "alias": "contract liabilities", "tier": "extended", "category": "balance_sheet", "status": "active"},
]


def default_metric_registry_rows() -> list[dict[str, str]]:
    return list(METRIC_REGISTRY)


def group_metric_registry_rows(rows: list[dict[str, str]] | None = None) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows or default_metric_registry_rows():
        item = grouped.setdefault(
            row["metric_code"],
            {
                "metric_code": row["metric_code"],
                "canonical_name": row["canonical_name"],
                "tier": row["tier"],
                "category": row["category"],
                "status": row["status"],
                "aliases": [],
            },
        )
        item["aliases"].append(row["alias"])
    return sorted(grouped.values(), key=lambda item: (item["tier"], item["metric_code"]))


def metric_tier_for_code(metric_code: str | None, rows: list[dict[str, str]] | None = None) -> str:
    if not metric_code:
        return "display_only"
    for row in rows or default_metric_registry_rows():
        if row["metric_code"] == metric_code:
            return row["tier"]
    return "display_only"


def metric_codes_for_tier(tier: str, rows: list[dict[str, str]] | None = None) -> list[str]:
    registry_rows = rows or default_metric_registry_rows()
    return sorted({row["metric_code"] for row in registry_rows if row["tier"] == tier})


class MetricNormalizer:
    def __init__(self, registry: list[dict[str, str]] | None = None) -> None:
        self.registry = registry or default_metric_registry_rows()
        self._by_code: dict[str, dict[str, str]] = {}
        self._alias_patterns: list[tuple[re.Pattern[str], dict[str, str]]] = []
        ordered_rows = sorted(self.registry, key=lambda row: len(clean_label(row["alias"])), reverse=True)
        for row in ordered_rows:
            self._by_code.setdefault(row["metric_code"], row)
            alias = re.escape(clean_label(row["alias"]).lower())
            self._alias_patterns.append((re.compile(rf"(?<!\w){alias}(?!\w)", re.IGNORECASE), row))

    def normalize(self, metric_text: str, context: str | None = None) -> MetricResolution:
        cleaned_metric = clean_label(metric_text)
        lowered = cleaned_metric.lower()
        combined = " ".join(part for part in [cleaned_metric, clean_label(context)] if part).lower()

        if "net income per share" in combined or infer_financial_label_domain(cleaned_metric) == "share_eps":
            if re.search(r"\bbasic\b", combined):
                return MetricResolution(metric=cleaned_metric, metric_code="eps_basic", metric_tier="core", status="resolved")
            if re.search(r"\bdiluted\b", combined):
                return MetricResolution(metric=cleaned_metric, metric_code="eps_diluted", metric_tier="core", status="resolved")

        for pattern, row in self._alias_patterns:
            if pattern.search(lowered):
                return MetricResolution(
                    metric=cleaned_metric,
                    metric_code=row["metric_code"],
                    metric_tier=row["tier"],
                    status="resolved",
                )
        return MetricResolution(metric=cleaned_metric, metric_code=None, metric_tier="display_only", status="display_only")
