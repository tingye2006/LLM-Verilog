from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from .config import default_config, load_config
from .pipeline import run_review


DEFAULT_REPORT_CANDIDATES = [
    Path("outputs/report.json"),
    Path("report.json"),
]
UI_RUNS_DIR = Path("outputs/ui_runs")


def load_report(path: str | Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def find_default_report_path() -> str:
    for candidate in DEFAULT_REPORT_CANDIDATES:
        if candidate.exists():
            return str(candidate)
    return ""


def resolve_streamlit_config() -> tuple[Any, str]:
    config_path = Path("config.yaml")
    if config_path.exists():
        return load_config(config_path), str(config_path)
    return default_config(), "default_config"


def stage_uploaded_files(uploaded_files: list[Any], run_dir: str | Path) -> Path:
    base_dir = Path(run_dir)
    input_dir = base_dir / "input"
    input_dir.mkdir(parents=True, exist_ok=True)

    staged_paths: list[Path] = []
    for uploaded_file in uploaded_files:
        file_name = Path(getattr(uploaded_file, "name", "uploaded.v")).name
        target_path = input_dir / file_name
        target_path.write_bytes(bytes(uploaded_file.getbuffer()))
        staged_paths.append(target_path)

    if len(staged_paths) == 1:
        return staged_paths[0]
    return input_dir


def run_uploaded_review(uploaded_files: list[Any]) -> tuple[dict[str, Any], Any]:
    run_dir = (Path.cwd() / UI_RUNS_DIR / uuid4().hex).resolve()
    source_path = stage_uploaded_files(uploaded_files, run_dir)
    config, _config_source = resolve_streamlit_config()
    config = replace(config)
    config.output = replace(config.output)
    config.output.output_dir = str(run_dir)
    report = run_review(source_path, config)
    return load_report(report.json_report_path), report


def split_findings_by_kind(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    if "risk_findings" in payload or "diagnostic_findings" in payload:
        return {
            "risk": list(payload.get("risk_findings", [])),
            "diagnostic": list(payload.get("diagnostic_findings", [])),
        }

    grouped = {"risk": [], "diagnostic": []}
    for finding in payload.get("findings", []):
        kind = "diagnostic" if finding.get("finding_kind") == "diagnostic" else "risk"
        grouped[kind].append(finding)
    return grouped


def classify_source(review_source: str | None) -> str:
    if review_source in {"verible_lint", "tool_explained_by_llm"}:
        return "Verible"
    if review_source in {"fallback", "fallback_text_rule"}:
        return "Fallback"
    return "LLM"


def evidence_status_label(status: str | None) -> str:
    labels = {
        "verified": "可信证据",
        "invalid_outside_snippet": "证据需复核",
        "missing": "缺少直接证据",
    }
    return labels.get(status or "", status or "未知")


def collect_file_options(findings: list[dict[str, Any]]) -> list[str]:
    files = sorted({str(finding.get("file_path", "unknown")) for finding in findings})
    return ["全部文件"] + files


def filter_findings(
    findings: list[dict[str, Any]],
    *,
    kind_filter: str,
    source_filter: str,
    file_filter: str,
) -> list[dict[str, Any]]:
    filtered = findings
    if kind_filter == "工程风险":
        filtered = [finding for finding in filtered if finding.get("finding_kind", "risk") != "diagnostic"]
    elif kind_filter == "工具诊断":
        filtered = [finding for finding in filtered if finding.get("finding_kind") == "diagnostic"]

    if source_filter != "全部来源":
        filtered = [
            finding
            for finding in filtered
            if classify_source(finding.get("review_source")) == source_filter
        ]

    if file_filter != "全部文件":
        filtered = [
            finding for finding in filtered if str(finding.get("file_path", "unknown")) == file_filter
        ]
    return filtered


def render_report(st: Any, payload: dict[str, Any]) -> None:
    summary = payload.get("summary", {})
    grouped = split_findings_by_kind(payload)
    all_findings = grouped["risk"] + grouped["diagnostic"]

    st.title("Verilog Review Dashboard")
    st.caption(f"数据来源：`{payload.get('root_path', 'unknown')}`")

    metrics = st.columns(5)
    metrics[0].metric("Files", summary.get("files_scanned", 0))
    metrics[1].metric("工程风险", summary.get("risk_findings_total", len(grouped["risk"])))
    metrics[2].metric("工具诊断", summary.get("diagnostic_findings_total", len(grouped["diagnostic"])))
    metrics[3].metric("LLM", summary.get("llm_findings_total", 0))
    metrics[4].metric("Failed", summary.get("failed_files", 0))

    if summary.get("failed_files", 0) == 0 and summary.get("llm_findings_total", 0) > 0:
        st.success("审查链路成功跑通：LLM 已产生文件级发现。")
    elif summary.get("llm_findings_total", 0) == 0:
        st.info("当前报告没有 LLM 新发现；可检查 OpenAI 配置或确认样例是否确实无新增工程风险。")

    kind_filter = st.sidebar.selectbox("Finding 类型", ["全部", "工程风险", "工具诊断"])
    source_filter = st.sidebar.selectbox("来源", ["全部来源", "Verible", "LLM", "Fallback"])
    file_filter = st.sidebar.selectbox("文件", collect_file_options(all_findings))
    visible = filter_findings(
        all_findings,
        kind_filter=kind_filter,
        source_filter=source_filter,
        file_filter=file_filter,
    )

    visible_risks = [finding for finding in visible if finding.get("finding_kind", "risk") != "diagnostic"]
    visible_diagnostics = [finding for finding in visible if finding.get("finding_kind") == "diagnostic"]

    st.subheader("工程风险")
    if visible_risks:
        render_finding_cards(st, visible_risks)
    else:
        st.info("暂未发现工程风险，或当前筛选条件下没有工程风险。")

    st.subheader("工具诊断")
    if visible_diagnostics:
        render_finding_cards(st, visible_diagnostics)
    else:
        st.info("当前筛选条件下没有工具诊断。")

    degraded_files = payload.get("degraded_files", [])
    if degraded_files:
        with st.expander("Degraded Files"):
            st.json(degraded_files)

    failed_files = payload.get("failed_files", [])
    if failed_files:
        with st.expander("Failed Files"):
            st.json(failed_files)


def render_finding_cards(st: Any, findings: list[dict[str, Any]]) -> None:
    for finding in findings:
        title = (
            f"{finding.get('risk_type', 'unknown')} "
            f"({finding.get('severity', 'unknown')}) - "
            f"{finding.get('file_path', 'unknown')}:{finding.get('line_start', '?')}"
        )
        with st.expander(title):
            source = classify_source(finding.get("review_source"))
            evidence_status = evidence_status_label(finding.get("evidence_status"))
            st.markdown(
                "**来源：** {source}  |  **行号：** {start}-{end}  |  **证据状态：** {status}".format(
                    source=source,
                    start=finding.get("line_start", "?"),
                    end=finding.get("line_end", "?"),
                    status=evidence_status,
                )
            )
            st.markdown(f"**说明：** {finding.get('explanation_cn', '')}")
            st.markdown(f"**建议：** {finding.get('suggestion_cn', '')}")
            snippet = finding.get("snippet") or finding.get("evidence") or ""
            if snippet:
                st.code(snippet, language="verilog")


def main() -> None:
    try:
        import streamlit as st
    except ModuleNotFoundError as exc:  # pragma: no cover - exercised by runtime
        raise RuntimeError(
            "streamlit 未安装。请使用 `pip install -e .[ui]` 或 `pip install streamlit` 后再运行。"
        ) from exc

    st.set_page_config(page_title="Verilog Review Dashboard", layout="wide")
    mode = st.sidebar.radio("模式", ["上传并诊断", "查看已有报告"])

    if mode == "上传并诊断":
        st.title("Verilog Review Dashboard")
        _config, config_source = resolve_streamlit_config()
        uploaded_files = st.file_uploader(
            "选择待诊断的 Verilog 文件",
            type=["v", "sv", "vh", "svh"],
            accept_multiple_files=True,
        ) or []
        file_names = [uploaded_file.name for uploaded_file in uploaded_files]
        st.caption(f"配置来源：`{config_source}`")
        if file_names:
            st.write(f"已选择 {len(file_names)} 个文件：{', '.join(file_names)}")
        else:
            st.info("请先上传至少一个 Verilog 文件。")

        if not st.button("开始诊断"):
            return
        if not uploaded_files:
            st.info("请先上传至少一个 Verilog 文件。")
            return

        with st.spinner("正在运行 Verilog 诊断..."):
            try:
                payload, report = run_uploaded_review(uploaded_files)
            except Exception as exc:  # pragma: no cover - runtime guard
                st.error(f"诊断执行失败：{exc}")
                return

        st.write(f"本次报告 JSON：`{report.json_report_path}`")
        st.write(f"本次报告 Markdown：`{report.markdown_report_path}`")
        render_report(st, payload)
        return

    report_path = st.sidebar.text_input("report.json path", value=find_default_report_path())
    if not report_path:
        st.info("请提供 report.json 路径。")
        return

    payload = load_report(report_path)
    render_report(st, payload)
