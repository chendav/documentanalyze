from __future__ import annotations

import html
import json
from typing import Any

from src.ui import services


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="AIInvestment Workflow Workbench", layout="wide")
    _inject_styles(st)
    st.title("AIInvestment Workflow Workbench")
    st.caption(
        "推荐顺序：1. 初始化系统  2. 导入文件  3. 查看本次处理结果  4. 查看最终事实  5. 查看时间/质量问题  6. 处理 registry 建议  7. 处理 structure pattern 建议"
    )
    last_doc_id = st.session_state.get("last_doc_id") or "未选择"
    st.markdown(f"<div class='flow-note'>当前最近 doc_id：<code>{last_doc_id}</code></div>", unsafe_allow_html=True)
    tabs = st.tabs(
        [
            "1. 初始化系统",
            "2. 导入文件",
            "3. 查看本次处理结果",
            "4. 查看最终事实",
            "5. 查看时间/质量问题",
            "6. 处理 Registry 建议",
            "7. 处理 Structure Pattern 建议",
        ]
    )
    with tabs[0]:
        render_system_setup_tab(st)
    with tabs[1]:
        render_ingest_tab(st)
    with tabs[2]:
        render_document_workbench_tab(st)
    with tabs[3]:
        render_facts_query_tab(st)
    with tabs[4]:
        render_time_quality_tab(st)
    with tabs[5]:
        render_registry_tab(st)
    with tabs[6]:
        render_structure_patterns_tab(st)
    review_tab = st.tabs(["8. Review"])[0]
    with review_tab:
        render_review_tab(st)
    render_advanced_prompt_registry(st)


def _inject_styles(st) -> None:
    st.markdown(
        """
        <style>
        .flow-note,.summary-box,.action-box,.stage-box{border:1px solid #d0d5dd;border-radius:16px;background:#fff;box-shadow:0 4px 18px rgba(16,24,40,.05)}
        .flow-note{padding:12px 14px;margin-bottom:1rem;background:linear-gradient(180deg,#fff 0%,#f8fafc 100%)}
        .action-box,.summary-box,.stage-box{padding:16px 18px;margin-bottom:1rem}
        .section-kicker{color:#667085;text-transform:uppercase;letter-spacing:.06em;font-size:.74rem;margin-bottom:.35rem}
        .summary-title,.stage-title{font-size:1rem;font-weight:700;color:#101828;margin-bottom:.6rem}
        .summary-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
        .summary-item{border:1px solid #eaecf0;border-radius:12px;padding:10px 12px;background:#f8fafc}
        .summary-label{color:#667085;font-size:.8rem;margin-bottom:.2rem}
        .summary-value{color:#101828;font-size:1.05rem;font-weight:700;word-break:break-word}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_summary_box(st, title: str, summary: dict[str, Any]) -> None:
    items = []
    for key, value in summary.items():
        display = "-" if value is None or value == "" else value
        items.append(
            "<div class='summary-item'>"
            f"<div class='summary-label'>{html.escape(str(key))}</div>"
            f"<div class='summary-value'>{html.escape(str(display))}</div>"
            "</div>"
        )
    st.markdown(
        "<div class='summary-box'>"
        "<div class='section-kicker'>结果摘要</div>"
        f"<div class='summary-title'>{html.escape(str(title))}</div>"
        f"<div class='summary-grid'>{''.join(items)}</div>"
        "</div>",
        unsafe_allow_html=True,
    )


def _render_detail_expander(st, label: str, *, data: Any | None = None, json_payload: Any | None = None) -> None:
    with st.expander(label, expanded=False):
        if data is not None:
            if isinstance(data, list) and data:
                st.dataframe(data, use_container_width=True)
            elif isinstance(data, dict) and data:
                st.dataframe([data], use_container_width=True)
            else:
                st.caption("No rows.")
        if json_payload is not None:
            st.json(json_payload)


def _render_paginated_section(st, title: str, section: dict[str, Any]) -> None:
    rows = section.get("rows") or []
    total = int(section.get("total") or 0)
    _render_detail_expander(
        st,
        f"{title} 详情（当前 {len(rows)} / 总计 {total}）",
        data=rows,
        json_payload=section,
    )


def _render_stage_section(
    st,
    *,
    title: str,
    summary: dict[str, Any],
    detail_label: str,
    detail_data: Any | None = None,
    detail_json: Any | None = None,
) -> None:
    st.markdown("<div class='stage-box'>", unsafe_allow_html=True)
    st.markdown(f"<div class='stage-title'>{html.escape(str(title))}</div>", unsafe_allow_html=True)
    _render_summary_box(st, f"{title} 摘要", summary)
    _render_detail_expander(st, detail_label, data=detail_data, json_payload=detail_json)
    st.markdown("</div>", unsafe_allow_html=True)


def _format_option(row: dict[str, Any], *, label_key: str = "alias") -> str:
    primary = str(row.get(label_key) or row.get("signature") or row.get("suggestion_id") or "")
    target = (
        row.get("suggested_entity_id")
        or row.get("suggested_metric_code")
        or row.get("canonical_name")
        or row.get("suggested_canonical_name")
        or ""
    )
    status = str(row.get("status") or "")
    suffix = f" -> {target}" if target else ""
    if status:
        suffix += f" [{status}]"
    return f"{primary}{suffix}"


def _current_doc_id(st) -> str:
    return str(st.session_state.get("last_doc_id") or "").strip()


def _current_entity_id(st) -> str:
    return str(st.session_state.get("last_entity_id") or "").strip()


def _require_current_doc_id(st) -> str:
    doc_id = _current_doc_id(st)
    if not doc_id:
        raise ValueError("No active document. Process a file first.")
    return doc_id


def _render_current_context(st, *, require_doc: bool = True) -> str:
    doc_id = _current_doc_id(st)
    entity_id = _current_entity_id(st)
    _render_summary_box(
        st,
        "Current task context",
        {
            "doc_id": doc_id or "not selected",
            "entity_id": entity_id or "auto after ingest/review",
        },
    )
    if require_doc and not doc_id:
        st.info("Process a file first. This page will use the latest document automatically.")
    return doc_id


def _infer_entity_id_from_ingest_result(result: dict[str, Any] | None) -> str | None:
    if not result:
        return None
    raw = result.get("raw") or {}
    for collection_name in ("fact_candidates", "event_candidates", "validated_fact_candidates", "validated_event_candidates"):
        for row in raw.get(collection_name) or []:
            entity_id = row.get("entity_id") or row.get("entity_id_guess")
            if entity_id:
                return str(entity_id)
    for collection_name in ("financial_facts", "events"):
        for row in raw.get(collection_name) or []:
            entity_id = row.get("entity_id")
            if entity_id:
                return str(entity_id)
    return None


def _active_review_task_id(st, tasks: list[dict[str, Any]]) -> str:
    session_task = st.session_state.get("review_task") or {}
    session_task_id = session_task.get("review_task_id")
    if session_task_id:
        return str(session_task_id)
    for task in tasks:
        if task.get("status") != "completed":
            return str(task.get("review_task_id") or "")
    return str((tasks[0] if tasks else {}).get("review_task_id") or "")


def _default_add_candidate_payload(st, workspace: dict[str, Any], selected: dict[str, Any] | None) -> str:
    document = workspace.get("document") or {}
    blocks = workspace.get("blocks") or []
    source_block_id = (selected or {}).get("source_block_id") or (blocks[0].get("block_id") if blocks else "")
    payload = {
        "candidate_type": "financial_fact",
        "doc_id": document.get("doc_id") or _current_doc_id(st),
        "source_doc_id": document.get("doc_id") or _current_doc_id(st),
        "entity_id": (selected or {}).get("entity_id") or _current_entity_id(st) or None,
        "filing_type": document.get("filing_type"),
        "metric_code": "revenue",
        "metric": "Net sales",
        "raw_metric_label": "Net sales",
        "value": 0,
        "unit": None,
        "source_block_id": source_block_id,
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _execute_ingest(st, *, file_path: str, uploaded, publish_time: str, source_type: str) -> dict[str, Any] | None:
    try:
        ingest_path = file_path.strip()
        if uploaded is not None:
            ingest_path = services.save_uploaded_file(uploaded.name, uploaded.getvalue())
        if not ingest_path:
            st.error("请提供文件路径，或上传一个文件。")
            return None
        result = services.run_ingest(
            ingest_path,
            publish_time=publish_time.strip() or None,
            source_type=source_type.strip() or None,
        )
        st.session_state["last_doc_id"] = result["doc_id"]
        entity_id = _infer_entity_id_from_ingest_result(result)
        if entity_id:
            st.session_state["last_entity_id"] = entity_id
        st.session_state["last_ingest_path"] = ingest_path
        st.session_state["last_ingest_result"] = result
        st.session_state.pop("review_workspace", None)
        st.session_state.pop("review_task", None)
        return result
    except Exception as exc:  # pragma: no cover
        st.error(str(exc))
        return None


def _run_action_button(
    st,
    *,
    label: str,
    processing_label: str,
    key: str,
    pending_message: str,
    action,
    button_type: str = "secondary",
    use_container_width: bool = False,
) -> tuple[bool, Any]:
    action_slot = st.empty()
    status_slot = st.empty()
    if not action_slot.button(label, type=button_type, key=key, use_container_width=use_container_width):
        return False, None
    action_slot.button(
        processing_label,
        type=button_type,
        disabled=True,
        key=f"{key}__processing",
        use_container_width=use_container_width,
    )
    status_slot.info(pending_message)
    try:
        with st.spinner(f"{pending_message}..."):
            result = action()
    except Exception as exc:  # pragma: no cover
        status_slot.empty()
        st.error(str(exc))
        return False, None
    status_slot.empty()
    return True, result


def _raise_confirm_error() -> None:
    raise ValueError("正式执行前请勾选“确认写入 registry”。")


def render_system_setup_tab(st) -> None:
    st.subheader("系统初始化")
    current_info = services.get_system_info()
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    st.write("当前存储路径如下，点击按钮可初始化本地存储。")
    executed, result = _run_action_button(
        st,
        label="初始化存储",
        processing_label="正在初始化",
        key="initialize_storage_btn",
        pending_message="正在初始化存储",
        action=services.initialize_system,
        button_type="primary",
    )
    if executed:
        st.session_state["system_init_result"] = result
        st.success("初始化完成。")
    st.markdown("</div>", unsafe_allow_html=True)
    result = st.session_state.get("system_init_result", current_info)
    _render_summary_box(
        st,
        "系统路径",
        {
            "raw_storage_dir": result.get("raw_storage_dir"),
            "sqlite_path": result.get("sqlite_path"),
            "duckdb_path": result.get("duckdb_path"),
        },
    )
    _render_detail_expander(st, "初始化详情", json_payload=result)


def render_ingest_tab(st) -> None:
    st.subheader("导入文件")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    file_path = st.text_input("文件路径", value=st.session_state.get("last_ingest_path", ""), key="ingest_file_path")
    uploaded = st.file_uploader("或上传文件", type=None, key="ingest_upload")
    publish_time = st.text_input("publish_time（可选）", value="", key="ingest_publish_time")
    source_type = st.text_input("source_type（可选）", value="", key="ingest_source_type")
    executed, result = _run_action_button(
        st,
        label="开始处理",
        processing_label="正在处理",
        key="run_ingest_btn",
        pending_message="正在处理文件，请稍候",
        action=lambda: _execute_ingest(
            st,
            file_path=file_path,
            uploaded=uploaded,
            publish_time=publish_time,
            source_type=source_type,
        ),
        button_type="primary",
    )
    if executed and result is not None:
        st.success(f"处理完成，最近 doc_id 已更新为 {result['doc_id']}。")
    st.markdown("</div>", unsafe_allow_html=True)
    result = st.session_state.get("last_ingest_result")
    if not result:
        st.info("还没有本次处理结果。先输入文件路径并点击“开始处理”。")
        return
    _render_summary_box(
        st,
        "本次处理结果",
        {
            "doc_id": result.get("doc_id"),
            "blocks": result.get("blocks"),
            "fact_candidates": result.get("fact_candidates"),
            "event_candidates": result.get("event_candidates"),
            "final_financial_facts": result.get("final_financial_facts"),
            "final_events": result.get("final_events"),
        },
    )
    _render_detail_expander(st, "完整 ingest 返回 JSON", json_payload=result.get("raw", result))


def render_document_workbench_tab(st) -> None:
    st.subheader("查看本次处理结果")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    _render_current_context(st)
    doc_id = _current_doc_id(st)
    page_size = st.number_input("page_size", min_value=10, max_value=500, value=50, step=10, key="doc_workbench_page_size")
    page_number = st.number_input("page_number", min_value=1, max_value=10000, value=1, step=1, key="doc_workbench_page_number")
    executed, payload = _run_action_button(
        st,
        label="加载 doc",
        processing_label="正在加载",
        key="load_doc_workbench_btn",
        pending_message="正在加载文档处理结果",
        action=lambda: services.get_document_workbench(_require_current_doc_id(st), page_size=int(page_size), page_number=int(page_number)),
        button_type="primary",
    )
    if executed:
        st.session_state["document_workbench"] = payload
        st.success(f"已加载 {doc_id}。")
    st.markdown("</div>", unsafe_allow_html=True)
    payload = st.session_state.get("document_workbench")
    if not payload:
        st.info("输入 doc_id 后点击“加载 doc”，按阶段查看本次处理结果。")
        return
    _render_stage_section(
        st,
        title="阶段 1：Document",
        summary=payload["document_summary"],
        detail_label="Document 原始记录",
        detail_data=payload["document"],
        detail_json=payload["document"],
    )
    _render_stage_section(
        st,
        title="阶段 2：Blocks",
        summary={
            "total blocks": payload["blocks_summary"]["total_blocks"],
            "heading": payload["blocks_summary"]["heading_blocks"],
            "paragraph": payload["blocks_summary"]["paragraph_blocks"],
            "table": payload["blocks_summary"]["table_blocks"],
        },
        detail_label="Blocks breakdown",
        detail_data=payload["blocks_summary"]["block_type_breakdown"],
        detail_json=payload["blocks_summary"],
    )
    _render_paginated_section(st, "Blocks 列表", payload["blocks"])
    _render_stage_section(
        st,
        title="阶段 3：Chunks",
        summary={"chunks 数量": payload["chunks_summary"]["chunks_total"]},
        detail_label="Chunk 摘要",
        detail_json=payload["chunks_summary"],
    )
    _render_paginated_section(st, "Chunks 表格", payload["chunks"])
    _render_stage_section(
        st,
        title="阶段 4：Candidates",
        summary={
            "financial_fact_candidates": payload["candidates_summary"]["financial_fact_candidates"],
            "event_candidates": payload["candidates_summary"]["event_candidates"],
        },
        detail_label="Candidate 摘要",
        detail_json=payload["candidates_summary"],
    )
    _render_paginated_section(st, "Financial Fact Candidates", payload["financial_fact_candidates"])
    _render_paginated_section(st, "Event Candidates", payload["event_candidates"])
    _render_stage_section(
        st,
        title="阶段 5：Final",
        summary={
            "financial_facts": payload["final_summary"]["financial_facts"],
            "events": payload["final_summary"]["events"],
            "lineage": payload["final_summary"]["lineage"],
        },
        detail_label="Final 摘要",
        detail_json=payload["final_summary"],
    )
    _render_paginated_section(st, "Final Financial Facts", payload["financial_facts"])
    _render_paginated_section(st, "Final Events", payload["events"])
    _render_paginated_section(st, "Finalization Lineage", payload["finalization_lineage"])
    _render_detail_expander(st, "本次处理完整 JSON", json_payload=payload["raw"])


def render_facts_query_tab(st) -> None:
    st.subheader("查看最终事实")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    doc_id = _render_current_context(st, require_doc=False)
    with st.expander("Advanced filters", expanded=False):
        use_current_doc = st.checkbox("Limit to current document", value=bool(doc_id), key="facts_query_use_current_doc")
        entity_id = st.text_input("entity_id override", value=_current_entity_id(st), key="facts_query_entity_id")
        metric_code = st.text_input("metric_code", value="", key="facts_query_metric_code")
        metric_tier = st.selectbox("metric_tier", ["", "core", "extended", "display_only"], index=0, key="facts_query_metric_tier")
    limit = st.number_input("limit", min_value=1, max_value=5000, value=100, step=50, key="facts_query_limit")
    doc_filter = doc_id if use_current_doc and doc_id else None
    executed, rows = _run_action_button(
        st,
        label="查询 facts",
        processing_label="正在查询",
        key="query_facts_btn",
        pending_message="正在查询最终事实",
        action=lambda: services.query_facts(
            entity_id=entity_id or None,
            metric_code=metric_code or None,
            metric_tier=metric_tier or None,
            doc_id=doc_filter,
            limit=int(limit),
        ),
        button_type="primary",
    )
    if executed:
        st.session_state["facts_query_result"] = {
            "filters": {
                "entity_id": entity_id or None,
                "metric_code": metric_code or None,
                "metric_tier": metric_tier or None,
                "doc_id": doc_filter,
                "limit": int(limit),
            },
            "rows": rows,
        }
        st.success(f"查询完成，返回 {len(rows)} 条记录。")
    st.markdown("</div>", unsafe_allow_html=True)
    result = st.session_state.get("facts_query_result")
    if not result:
        st.info("设置查询条件后点击“查询 facts”。")
        return
    _render_summary_box(st, "事实查询结果", {"返回记录数": len(result["rows"])})
    _render_detail_expander(st, "Facts 查询详情", data=result["rows"], json_payload=result)


def render_time_quality_tab(st) -> None:
    st.subheader("查看时间 / 质量问题")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    _render_current_context(st, require_doc=False)
    executed, payload = _run_action_button(
        st,
        label="查看时间统计",
        processing_label="正在统计",
        key="load_time_quality_btn",
        pending_message="正在加载时间与质量统计",
        action=lambda: services.get_time_quality(doc_id=_current_doc_id(st) or None, include_unresolved_breakdown=True),
        button_type="primary",
    )
    if executed:
        st.session_state["time_quality_result"] = payload
        st.success("时间统计已加载。")
    st.markdown("</div>", unsafe_allow_html=True)
    payload = st.session_state.get("time_quality_result")
    if not payload:
        st.info("点击“查看时间统计”后，这里会显示摘要和详情。")
        return
    _render_summary_box(
        st,
        "时间与质量摘要",
        {
            "event_time_source_breakdown": len(payload.get("event_time_source_breakdown") or []),
            "event_time_precision_breakdown": len(payload.get("event_time_precision_breakdown") or []),
            "unresolved 总量": sum(int(row.get("record_count") or 0) for row in (payload.get("unresolved_block_type_breakdown") or [])),
        },
    )
    _render_detail_expander(
        st,
        "Event Time Source Breakdown",
        data=payload.get("event_time_source_breakdown") or [],
        json_payload=payload.get("event_time_source_breakdown") or [],
    )
    _render_detail_expander(
        st,
        "Event Time Precision Breakdown",
        data=payload.get("event_time_precision_breakdown") or [],
        json_payload=payload.get("event_time_precision_breakdown") or [],
    )
    _render_detail_expander(
        st,
        "Unresolved Breakdown",
        data=payload.get("unresolved_block_type_breakdown") or [],
        json_payload={
            "unresolved_block_type_breakdown": payload.get("unresolved_block_type_breakdown") or [],
            "unresolved_table_semantics_breakdown": payload.get("unresolved_table_semantics_breakdown") or [],
        },
    )
    _render_detail_expander(
        st,
        "Top Unresolved Blocks",
        data=payload.get("top_unresolved_blocks") or [],
        json_payload=payload.get("top_unresolved_blocks") or [],
    )
    _render_detail_expander(st, "原始 JSON", json_payload=payload)


def render_registry_tab(st) -> None:
    st.subheader("处理 Registry 建议")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    st.markdown("### A. Entity / Metric Suggestions")
    suggestions_doc_id = _render_current_context(st, require_doc=False)
    with st.expander("Advanced scope", expanded=False):
        registry_use_current_doc = st.checkbox("Limit suggestions to current document", value=bool(suggestions_doc_id), key="registry_use_current_doc")
    suggestions_doc_filter = suggestions_doc_id if registry_use_current_doc and suggestions_doc_id else None
    executed, payload = _run_action_button(
        st,
        label="加载建议",
        processing_label="正在加载",
        key="load_registry_suggestions_btn",
        pending_message="正在加载 registry 建议",
        action=lambda: {
            "entity_suggestions": services.list_entity_suggestions(source_doc_id=suggestions_doc_filter),
            "metric_suggestions": services.list_metric_suggestions(source_doc_id=suggestions_doc_filter),
        },
        button_type="primary",
    )
    if executed:
        st.session_state["registry_suggestions_result"] = payload
        st.success("Registry 建议已加载。")
    st.markdown("</div>", unsafe_allow_html=True)
    suggestion_result = st.session_state.get("registry_suggestions_result")
    if suggestion_result:
        _render_summary_box(
            st,
            "建议摘要",
            {
                "entity suggestions": len(suggestion_result["entity_suggestions"]),
                "metric suggestions": len(suggestion_result["metric_suggestions"]),
            },
        )
        _render_detail_expander(st, "Entity Suggestions 详情", data=suggestion_result["entity_suggestions"], json_payload=suggestion_result["entity_suggestions"])
        _render_detail_expander(st, "Metric Suggestions 详情", data=suggestion_result["metric_suggestions"], json_payload=suggestion_result["metric_suggestions"])
        entity_rows = suggestion_result["entity_suggestions"]
        metric_rows = suggestion_result["metric_suggestions"]
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("#### 手工 Apply Entity Suggestion")
            if entity_rows:
                selected_entity = st.selectbox("entity suggestion", options=entity_rows, format_func=lambda row: _format_option(row), key="registry_apply_entity_select")
                executed, result = _run_action_button(
                    st,
                    label="手工 apply entity suggestion",
                    processing_label="正在应用",
                    key="registry_apply_entity_btn",
                    pending_message="正在应用 entity suggestion",
                    action=lambda: services.apply_entity_suggestion(str(selected_entity["suggestion_id"])),
                    use_container_width=True,
                )
                if executed:
                    st.session_state["registry_manual_apply_result"] = result
                    st.success("Entity suggestion 已应用。")
            else:
                st.caption("没有可选的 entity suggestion。")
        with c2:
            st.markdown("#### 手工 Apply Metric Suggestion")
            if metric_rows:
                selected_metric = st.selectbox("metric suggestion", options=metric_rows, format_func=lambda row: _format_option(row), key="registry_apply_metric_select")
                executed, result = _run_action_button(
                    st,
                    label="手工 apply metric suggestion",
                    processing_label="正在应用",
                    key="registry_apply_metric_btn",
                    pending_message="正在应用 metric suggestion",
                    action=lambda: services.apply_metric_suggestion(str(selected_metric["suggestion_id"])),
                    use_container_width=True,
                )
                if executed:
                    st.session_state["registry_manual_apply_result"] = result
                    st.success("Metric suggestion 已应用。")
            else:
                st.caption("没有可选的 metric suggestion。")
    manual_apply_result = st.session_state.get("registry_manual_apply_result")
    if manual_apply_result:
        _render_detail_expander(st, "最近一次手工 apply 结果", json_payload=manual_apply_result)
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    st.markdown("### B. Auto Apply")
    auto_type = st.selectbox("type", ["all", "entity", "metric"], index=0, key="registry_auto_apply_type")
    min_confidence = st.number_input("min_confidence", min_value=0.0, max_value=1.0, value=0.9, step=0.01, key="registry_auto_apply_confidence")
    min_frequency = st.number_input("min_frequency", min_value=1, max_value=1000, value=2, step=1, key="registry_auto_apply_frequency")
    dry_run = st.checkbox("dry-run", value=True, key="registry_auto_apply_dry_run")
    confirm_write = st.checkbox("确认写入 registry", value=False, key="registry_auto_apply_confirm")
    executed, result = _run_action_button(
        st,
        label="执行",
        processing_label="正在执行",
        key="registry_auto_apply_execute_btn",
        pending_message="正在执行 registry auto-apply",
        action=lambda: services.run_registry_auto_apply(
            suggestion_type=auto_type,
            min_confidence=float(min_confidence),
            min_frequency=int(min_frequency),
            dry_run=dry_run,
            source_doc_id=st.session_state.get("last_doc_id") or None,
        ) if (dry_run or confirm_write) else (_raise_confirm_error()),
        button_type="primary",
    )
    if executed:
        st.session_state["registry_auto_apply_result"] = result
        st.success("Registry auto-apply 已执行。")
    st.markdown("</div>", unsafe_allow_html=True)
    auto_apply_result = st.session_state.get("registry_auto_apply_result")
    if auto_apply_result:
        _render_summary_box(
            st,
            "Auto Apply 摘要",
            {
                "scanned": auto_apply_result["scanned"],
                "eligible": auto_apply_result["eligible"],
                "applied": auto_apply_result["applied"],
                "skipped_conflict": auto_apply_result["skipped_conflict"],
                "skipped_low_confidence": auto_apply_result["skipped_low_confidence"],
                "skipped_low_frequency": auto_apply_result["skipped_low_frequency"],
            },
        )
        _render_detail_expander(st, "Auto Apply 完整返回 JSON", data=auto_apply_result.get("evaluations") or [], json_payload=auto_apply_result)


def render_structure_patterns_tab(st) -> None:
    st.subheader("处理 Structure Pattern 建议")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    pattern_type = st.selectbox("pattern_type", ["all", "period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"], index=0, key="pattern_overview_type")
    min_confidence = st.number_input("min_confidence", min_value=0.0, max_value=1.0, value=0.9, step=0.01, key="pattern_overview_confidence")
    min_frequency = st.number_input("min_frequency", min_value=1, max_value=1000, value=2, step=1, key="pattern_overview_frequency")
    source_doc_id = _render_current_context(st, require_doc=False)
    with st.expander("Advanced scope", expanded=False):
        pattern_use_current_doc = st.checkbox("Limit patterns to current document", value=bool(source_doc_id), key="pattern_use_current_doc")
    source_doc_filter = source_doc_id if pattern_use_current_doc and source_doc_id else None
    executed, payload = _run_action_button(
        st,
        label="加载 pattern review queue",
        processing_label="正在加载",
        key="load_pattern_overview_btn",
        pending_message="正在加载 structure pattern 概览",
        action=lambda: services.get_structure_pattern_overview(
            pattern_type=pattern_type,
            min_confidence=float(min_confidence),
            min_frequency=int(min_frequency),
            source_doc_id=source_doc_filter,
        ),
        button_type="primary",
    )
    if executed:
        st.session_state["pattern_overview_result"] = payload
        st.success("Structure pattern 概览已加载。")
    st.markdown("</div>", unsafe_allow_html=True)
    payload = st.session_state.get("pattern_overview_result")
    if payload:
        _render_summary_box(
            st,
            "Structure Pattern 摘要",
            {
                "review queue 数量": payload["summary"]["review_queue_count"],
                "conflicts 数量": payload["summary"]["conflicts_count"],
                "accepted_patterns_total": payload["summary"]["accepted_patterns_total"],
                "total_usage_runs": payload["summary"]["total_usage_runs"],
            },
        )
        _render_detail_expander(st, "Review Queue 详情", data=payload["review_queue"], json_payload=payload["review_queue"])
        _render_detail_expander(st, "Conflicts 详情", data=payload["conflicts"], json_payload=payload["conflicts"])
        _render_detail_expander(st, "Pattern Health JSON", json_payload=payload["health"])
        _render_detail_expander(st, "Pattern Stats JSON", json_payload=payload["stats"])
        _render_detail_expander(st, "Pattern Quality JSON", json_payload=payload["quality"])
        review_queue = payload["review_queue"]
        st.markdown("#### 手工 Apply Structure Pattern Suggestion")
        if review_queue:
            selected = st.selectbox("pattern suggestion", options=review_queue, format_func=lambda row: _format_option(row, label_key="signature"), key="pattern_manual_apply_select")
            executed, result = _run_action_button(
                st,
                label="正式 apply",
                processing_label="正在应用",
                key="pattern_manual_apply_btn",
                pending_message="正在应用 structure pattern suggestion",
                action=lambda: services.apply_structure_pattern_suggestion(str(selected["suggestion_id"])),
            )
            if executed:
                st.session_state["pattern_manual_apply_result"] = result
                st.success("Structure pattern suggestion 已应用。")
        else:
            st.caption("当前 review queue 为空。")
    manual_result = st.session_state.get("pattern_manual_apply_result")
    if manual_result:
        _render_detail_expander(st, "最近一次正式 apply 结果", json_payload=manual_result)
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    st.markdown("#### Auto Apply")
    auto_pattern_type = st.selectbox("auto pattern_type", ["all", "period_anchor_pattern", "header_shape_pattern", "table_semantic_pattern"], index=0, key="pattern_auto_apply_type")
    auto_min_confidence = st.number_input("auto min_confidence", min_value=0.0, max_value=1.0, value=0.9, step=0.01, key="pattern_auto_apply_confidence")
    auto_min_frequency = st.number_input("auto min_frequency", min_value=1, max_value=1000, value=2, step=1, key="pattern_auto_apply_frequency")
    auto_dry_run = st.checkbox("dry-run", value=True, key="pattern_auto_apply_dry_run")
    executed, result = _run_action_button(
        st,
        label="运行 auto-apply",
        processing_label="正在执行",
        key="pattern_auto_apply_btn",
        pending_message="正在执行 structure pattern auto-apply",
        action=lambda: services.run_structure_pattern_auto_apply(
            pattern_type=auto_pattern_type,
            min_confidence=float(auto_min_confidence),
            min_frequency=int(auto_min_frequency),
            dry_run=auto_dry_run,
            source_doc_id=st.session_state.get("last_doc_id") or None,
        ),
    )
    if executed:
        st.session_state["pattern_auto_apply_result"] = result
        st.success("Structure pattern auto-apply 已执行。")
    st.markdown("</div>", unsafe_allow_html=True)
    auto_result = st.session_state.get("pattern_auto_apply_result")
    if auto_result:
        _render_summary_box(
            st,
            "Structure Pattern Auto Apply 摘要",
            {
                "scanned": auto_result.get("scanned"),
                "eligible": auto_result.get("eligible"),
                "applied": auto_result.get("applied"),
                "skipped_conflict": auto_result.get("skipped_conflict"),
                "skipped_low_confidence": auto_result.get("skipped_low_confidence"),
                "skipped_low_frequency": auto_result.get("skipped_low_frequency"),
            },
        )
        _render_detail_expander(st, "Auto Apply 完整返回 JSON", json_payload=auto_result)


def render_review_tab(st) -> None:
    st.subheader("Human Review")
    st.markdown("<div class='action-box'>", unsafe_allow_html=True)
    doc_id = _render_current_context(st)
    reviewer = st.text_input("reviewer", value="", key="review_reviewer")
    c1, c2 = st.columns([1, 1])
    with c1:
        executed, payload = _run_action_button(
            st,
            label="Load review workspace",
            processing_label="Loading",
            key="load_review_workspace_btn",
            pending_message="Loading review workspace",
            action=lambda: services.get_review_workspace(_require_current_doc_id(st)),
            button_type="primary",
            use_container_width=True,
        )
        if executed:
            st.session_state["review_workspace"] = payload
    with c2:
        executed, task = _run_action_button(
            st,
            label="Create review task",
            processing_label="Creating",
            key="create_review_task_btn",
            pending_message="Creating review task",
            action=lambda: services.create_review_task(_require_current_doc_id(st), reviewer=reviewer or None),
            use_container_width=True,
        )
        if executed:
            st.session_state["review_task"] = task
            st.session_state["review_workspace"] = services.get_review_workspace(_require_current_doc_id(st))
            st.success(f"review_task_id={task['review_task_id']}")
    st.markdown("</div>", unsafe_allow_html=True)

    workspace = st.session_state.get("review_workspace")
    if _current_doc_id(st) and (not workspace or (workspace.get("document") or {}).get("doc_id") != _current_doc_id(st)):
        workspace = services.get_review_workspace(_current_doc_id(st))
        st.session_state["review_workspace"] = workspace
    if not workspace:
        st.info("Load a document to review candidates against source blocks.")
        return

    tasks = workspace.get("review_tasks") or []
    current_task = st.session_state.get("review_task") or (tasks[0] if tasks else None)
    review_task_id = _active_review_task_id(st, tasks)
    active_task = next((task for task in tasks if task.get("review_task_id") == review_task_id), current_task or {})
    _render_summary_box(
        st,
        "Active review task",
        {
            "review_task_id": review_task_id or "not created",
            "status": (active_task or {}).get("status") or "none",
        },
    )
    if not review_task_id:
        st.info("Create a review task for the current document before confirming candidates.")
    blocks = workspace.get("blocks") or []
    candidates = workspace.get("candidates") or []
    block_map = {row.get("block_id"): row for row in blocks}

    left, right = st.columns([1.15, 1])
    with right:
        st.markdown("#### Candidates")
        if not candidates:
            st.caption("No candidates.")
        selected = st.selectbox(
            "candidate",
            options=candidates,
            format_func=lambda row: _format_review_candidate(row),
            key="review_candidate_select",
        ) if candidates else None
        if selected:
            st.session_state["review_selected_block_id"] = selected.get("source_block_id")
            if selected.get("source_section_path"):
                st.markdown(f"**Source section:** `{selected['source_section_path']}`")
            if selected.get("retrieval_path"):
                st.caption(str(selected.get("retrieval_path", {}).get("reason") or ""))
            st.json(selected)
            if review_task_id:
                a1, a2, a3, a4 = st.columns(4)
                if a1.button("Confirm", key="review_confirm_btn", use_container_width=True):
                    st.session_state["review_last_action"] = services.review_confirm(
                        review_task_id,
                        selected["candidate_id"],
                        reviewer=reviewer or None,
                    )
                    st.rerun()
                if a2.button("Delete", key="review_delete_btn", use_container_width=True):
                    st.session_state["review_last_action"] = services.review_delete(
                        review_task_id,
                        selected["candidate_id"],
                        reviewer=reviewer or None,
                        reason="Deleted in UI",
                    )
                    st.rerun()
                if a3.button("Reject", key="review_reject_btn", use_container_width=True):
                    st.session_state["review_last_action"] = services.review_delete(
                        review_task_id,
                        selected["candidate_id"],
                        reviewer=reviewer or None,
                        reason="Rejected in UI",
                        reject=True,
                    )
                    st.rerun()
                if a4.button("Complete", key="review_complete_btn", use_container_width=True):
                    st.session_state["review_last_action"] = services.complete_review_task(
                        review_task_id,
                        reviewer=reviewer or None,
                    )
                    st.rerun()
                edited_json = st.text_area(
                    "edit after_json",
                    value=json.dumps(selected, ensure_ascii=False, sort_keys=True),
                    key="review_edit_json",
                    height=120,
                )
                if st.button("Save edit", key="review_edit_btn"):
                    st.session_state["review_last_action"] = services.review_edit(
                        review_task_id,
                        selected["candidate_id"],
                        json.loads(edited_json),
                        reviewer=reviewer or None,
                        reason="Edited in UI",
                    )
                    st.rerun()
        with st.expander("Add candidate", expanded=False):
            add_payload = st.text_area(
                "candidate JSON",
                value=_default_add_candidate_payload(st, workspace, selected),
                key="review_add_json",
                height=120,
            )
            if st.button("Add", key="review_add_btn") and review_task_id:
                st.session_state["review_last_action"] = services.review_add(
                    review_task_id,
                    json.loads(add_payload),
                    reviewer=reviewer or None,
                    reason="Added in UI",
                )
                st.rerun()
        if st.session_state.get("review_last_action"):
            _render_detail_expander(st, "Last review action", json_payload=st.session_state["review_last_action"])

    with left:
        st.markdown("#### Source Blocks")
        selected_block_id = st.session_state.get("review_selected_block_id")
        if selected_block_id and selected_block_id in block_map:
            block = block_map[selected_block_id]
            _render_summary_box(
                st,
                "Selected Source",
                {
                    "block_id": block.get("block_id"),
                    "page": block.get("page_no"),
                    "type": block.get("block_type"),
                },
            )
            st.code(str(block.get("raw_content") or "")[:5000])
        else:
            preview_rows = [
                {
                    "block_id": row.get("block_id"),
                    "type": row.get("block_type"),
                    "page": row.get("page_no"),
                    "text": str(row.get("raw_content") or "")[:240],
                }
                for row in blocks[:50]
            ]
            st.dataframe(preview_rows, use_container_width=True)


def _format_review_candidate(row: dict[str, Any]) -> str:
    if row.get("candidate_type") == "event":
        return f"{row.get('candidate_status')} | {row.get('event_type')} | page {row.get('source_page')} | {row.get('confidence')}"
    return (
        f"{row.get('candidate_status')} | {row.get('metric_code') or row.get('metric')} | "
        f"{row.get('value')} | page {row.get('source_page')} | {row.get('confidence')}"
    )


def render_advanced_prompt_registry(st) -> None:
    with st.expander("Advanced / Prompt Registry", expanded=False):
        st.caption("这里保留 Prompt Registry 相关能力，但不进入主流程。")
        active_rows = services.get_active_prompt_registry()
        _render_detail_expander(st, "Active Prompt Registry", data=active_rows, json_payload=active_rows)
        prompt_type = st.selectbox("prompt_type", ["", "entity_normalization", "metric_normalization"], index=0, key="advanced_prompt_registry_type")
        status = st.selectbox("status", ["", "active", "draft", "archived"], index=0, key="advanced_prompt_registry_status")
        all_rows = services.list_prompt_registry(prompt_type=prompt_type or None, status=status or None)
        _render_detail_expander(st, "Prompt Registry 全部版本", data=all_rows, json_payload=all_rows)
        prompt_id = st.text_input("prompt_id to activate", value="", key="advanced_prompt_activate_id")
        executed, result = _run_action_button(
            st,
            label="Activate prompt version",
            processing_label="Activating",
            key="advanced_prompt_activate_btn",
            pending_message="正在激活 prompt version",
            action=lambda: services.activate_prompt_version(prompt_id),
        )
        if executed:
            st.session_state["advanced_prompt_activate_result"] = result
            st.success("Prompt version 已激活。")
        activate_result = st.session_state.get("advanced_prompt_activate_result")
        if activate_result:
            _render_detail_expander(st, "Activate 结果", json_payload=activate_result)
        suggestion_status = st.selectbox("suggestion status", ["", "ready", "needs_review", "rejected", "applied"], index=0, key="advanced_prompt_suggestion_status")
        suggestion_rows = services.list_prompt_suggestions(prompt_type=prompt_type or None, status=suggestion_status or None)
        _render_detail_expander(st, "Prompt Suggestions", data=suggestion_rows, json_payload=suggestion_rows)


if __name__ == "__main__":
    main()
