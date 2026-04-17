from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .models import ReviewReport, ReviewedFinding


def write_reports(
    report_dir: Path,
    root_path: str,
    findings: list[ReviewedFinding],
    degraded_files: list[dict],
    failed_files: list[dict[str, str]],
    files_scanned: int,
) -> ReviewReport:
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "report.json"
    md_path = report_dir / "report.md"

    payload = build_payload(root_path, findings, degraded_files, failed_files, files_scanned)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(build_markdown(payload), encoding="utf-8")

    review_groups = group_reviewed_findings(findings)
    kind_groups = group_reviewed_findings_by_kind(findings)
    return ReviewReport(
        root_path=root_path,
        files_scanned=files_scanned,
        findings=findings,
        risk_findings=kind_groups["risk"],
        diagnostic_findings=kind_groups["diagnostic"],
        verible_findings=review_groups["verible"],
        llm_findings=review_groups["llm"],
        fallback_findings=review_groups["fallback"],
        degraded_files=degraded_files,
        failed_files=failed_files,
        json_report_path=str(json_path),
        markdown_report_path=str(md_path),
    )


def build_payload(
    root_path: str,
    findings: list[ReviewedFinding],
    degraded_files: list[dict],
    failed_files: list[dict[str, str]],
    files_scanned: int,
) -> dict[str, Any]:
    severity_counts = Counter(finding.severity for finding in findings)
    risk_counts = Counter(finding.risk_type for finding in findings)
    findings_by_source = group_findings_by_source(findings)
    findings_by_kind = group_findings_by_kind(findings)
    return {
        "root_path": root_path,
        "summary": {
            "files_scanned": files_scanned,
            "findings_total": len(findings),
            "risk_findings_total": len(findings_by_kind["risk"]),
            "diagnostic_findings_total": len(findings_by_kind["diagnostic"]),
            "verible_findings_total": len(findings_by_source["verible"]),
            "llm_findings_total": len(findings_by_source["llm"]),
            "fallback_findings_total": len(findings_by_source["fallback"]),
            "source_counts": {
                name: len(items) for name, items in findings_by_source.items()
            },
            "severity_counts": dict(severity_counts),
            "risk_type_counts": dict(risk_counts),
            "failed_files": len(failed_files),
        },
        "findings": [finding.to_dict() for finding in findings],
        "risk_findings": findings_by_kind["risk"],
        "diagnostic_findings": findings_by_kind["diagnostic"],
        "findings_by_source": findings_by_source,
        "verible_findings": findings_by_source["verible"],
        "llm_findings": findings_by_source["llm"],
        "fallback_findings": findings_by_source["fallback"],
        "degraded_files": degraded_files,
        "failed_files": failed_files,
    }


def group_findings_by_source(findings: list[ReviewedFinding]) -> dict[str, list[dict[str, Any]]]:
    reviewed_groups = group_reviewed_findings(findings)
    return {
        source_name: [finding.to_dict() for finding in source_findings]
        for source_name, source_findings in reviewed_groups.items()
    }


def group_reviewed_findings(findings: list[ReviewedFinding]) -> dict[str, list[ReviewedFinding]]:
    grouped = {"verible": [], "llm": [], "fallback": []}
    for finding in findings:
        source_bucket = classify_finding_source(finding.review_source)
        grouped[source_bucket].append(finding)
    return grouped


def group_findings_by_kind(findings: list[ReviewedFinding]) -> dict[str, list[dict[str, Any]]]:
    reviewed_groups = group_reviewed_findings_by_kind(findings)
    return {
        kind_name: [finding.to_dict() for finding in kind_findings]
        for kind_name, kind_findings in reviewed_groups.items()
    }


def group_reviewed_findings_by_kind(
    findings: list[ReviewedFinding],
) -> dict[str, list[ReviewedFinding]]:
    grouped = {"risk": [], "diagnostic": []}
    for finding in findings:
        bucket = "diagnostic" if finding.finding_kind == "diagnostic" else "risk"
        grouped[bucket].append(finding)
    return grouped


def classify_finding_source(review_source: str) -> str:
    if review_source in {"verible_lint", "tool_explained_by_llm"}:
        return "verible"
    if review_source in {"fallback", "fallback_text_rule"}:
        return "fallback"
    return "llm"


def build_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    risk_findings = payload["risk_findings"]
    diagnostic_findings = payload["diagnostic_findings"]
    lines = [
        "# Verilog 风险审查报告",
        "",
        "## 扫描概览",
        f"- 扫描文件数：{summary['files_scanned']}",
        f"- 总发现数：{summary['findings_total']}",
        f"- 工程风险数：{summary['risk_findings_total']}",
        f"- 工具诊断数：{summary['diagnostic_findings_total']}",
        f"- Verible 相关发现：{summary['verible_findings_total']}",
        f"- LLM 发现/解释：{summary['llm_findings_total']}",
        f"- Fallback 结果：{summary['fallback_findings_total']}",
        f"- 失败文件数：{summary['failed_files']}",
        "",
        "## 风险摘要",
    ]
    for risk_type, count in sorted(summary["risk_type_counts"].items()):
        lines.append(f"- {risk_type}: {count}")

    lines.extend(["", "## 工程风险"])
    if risk_findings:
        lines.extend(render_findings(risk_findings))
    else:
        lines.extend(["", "未检出工程风险"])

    if diagnostic_findings:
        lines.extend(["", "## 工具诊断"])
        lines.extend(render_findings(diagnostic_findings))

    lines.extend(
        [
            "",
            "## 候选风险免责声明",
            "异步/多时序类结果属于候选风险提示，不等同于形式化 CDC 证明。",
        ]
    )
    return "\n".join(lines)


def render_findings(findings: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for finding in findings:
        evidence = finding["evidence"] or finding["snippet"].splitlines()[0]
        candidate_text = "是" if finding["candidate_only"] else "否"
        lines.extend(
            [
                "",
                f"### {finding['risk_type']} ({finding['severity']})",
                f"- 文件：`{finding['file_path']}`",
                f"- 行号：{finding['line_start']}-{finding['line_end']}",
                f"- 类型：{finding['finding_kind']}",
                f"- 候选风险：{candidate_text}",
                f"- 证据：`{evidence}`",
                f"- 说明：{finding['explanation_cn']}",
                f"- 建议：{finding['suggestion_cn']}",
                "",
                "```verilog",
                finding["snippet"],
                "```",
            ]
        )
    return lines
