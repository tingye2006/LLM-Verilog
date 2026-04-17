from __future__ import annotations

import os
import shutil
import subprocess
import re
from pathlib import Path
from typing import Any, Callable

from .config import AppConfig
from .models import CandidateFinding, FileScanResult, ReviewedFinding
from .prefilter import detect_module_name, iter_verilog_files, scan_verilog_file
from .prompt_pack import FILE_REVIEW_PROMPT, SYSTEM_PROMPT
from .reporting import write_reports
from .reviewer import OpenAIReviewer, coerce_confidence, normalize_finding_kind


class VeribleLintUnavailable(RuntimeError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def run_review(
    source_path: str | Path,
    config: AppConfig,
    *,
    reviewer_provider: Callable[[], Callable[[CandidateFinding], dict[str, Any]] | OpenAIReviewer]
    | None = None,
) -> Any:
    root = Path(source_path)
    findings: list[ReviewedFinding] = []
    degraded_files: list[dict[str, Any]] = []
    failed_files: list[dict[str, str]] = []
    files = iter_verilog_files(root)
    reviewer = build_reviewer(config, reviewer_provider)
    file_level_reviewer = build_file_level_reviewer(config, reviewer_provider)
    verible_runner = resolve_verible_runner(config)

    for file_path in files:
        try:
            verible_candidates: list[CandidateFinding] = []
            if config.verible.enabled and config.verible.prefer_lint:
                try:
                    verible_candidates = normalize_verible_candidates(
                        collect_verible_lint_findings(file_path, config)
                    )
                except VeribleLintUnavailable as exc:
                    degraded_files.append(
                        {
                            "file_path": str(file_path),
                            "mode": "verible_lint",
                            "reasons": [exc.reason],
                        }
                    )
                except subprocess.TimeoutExpired:
                    degraded_files.append(
                        {
                            "file_path": str(file_path),
                            "mode": "verible_lint",
                            "reasons": ["verible_timeout"],
                        }
                    )
                except OSError as exc:
                    degraded_files.append(
                        {
                            "file_path": str(file_path),
                            "mode": "verible_lint",
                            "reasons": [f"verible_invocation_failed:{exc}"],
                        }
                    )
            scan_result = scan_verilog_file(file_path, config, verible_runner=verible_runner)
            if verible_candidates:
                findings.extend(review_verible_findings(verible_candidates, reviewer))
            if scan_result.mode != "verible":
                degraded_files.append(
                    {
                        "file_path": scan_result.file_path,
                        "mode": scan_result.mode,
                        "reasons": scan_result.degraded_reasons,
                    }
                )
            residual_candidates = filter_residual_candidates(
                scan_result.candidates, verible_candidates
            )
            findings.extend(
                review_residual_candidates(
                    residual_candidates,
                    reviewer,
                    file_level_reviewer=file_level_reviewer,
                    file_path=file_path,
                    module_name=infer_module_name(
                        file_path, scan_result, residual_candidates, verible_candidates
                    ),
                    verible_candidates=verible_candidates,
                )
            )
        except Exception as exc:
            failed_files.append({"file_path": str(file_path), "reason": str(exc)})

    report_dir = Path(config.output.output_dir)
    return write_reports(
        report_dir,
        str(root),
        findings,
        degraded_files,
        failed_files,
        len(files),
    )


def build_reviewer(
    config: AppConfig,
    reviewer_provider: Callable[[], Callable[[CandidateFinding], dict[str, Any]] | OpenAIReviewer]
    | None,
) -> Callable[[CandidateFinding], ReviewedFinding]:
    if reviewer_provider is not None:
        reviewer_or_callable = reviewer_provider()
        if isinstance(reviewer_or_callable, OpenAIReviewer):
            return lambda candidate: reviewer_or_callable.review_candidate(candidate, SYSTEM_PROMPT)
        return lambda candidate: normalize_review(candidate, reviewer_or_callable(candidate))

    reviewer = OpenAIReviewer(
        model=config.openai.model,
        api_key=config.openai.api_key or os.getenv(config.openai.api_key_env),
        base_url=config.openai.base_url,
        wire_api=config.openai.wire_api,
        timeout_seconds=config.openai.timeout_seconds,
        max_retries=config.openai.max_retries,
    )
    return lambda candidate: reviewer.review_candidate(candidate, SYSTEM_PROMPT)


def build_file_level_reviewer(
    config: AppConfig,
    reviewer_provider: Callable[[], Callable[[CandidateFinding], dict[str, Any]] | OpenAIReviewer]
    | None,
) -> OpenAIReviewer | None:
    if reviewer_provider is not None:
        reviewer_or_callable = reviewer_provider()
        if isinstance(reviewer_or_callable, OpenAIReviewer):
            return reviewer_or_callable
        return None
    return OpenAIReviewer(
        model=config.openai.model,
        api_key=config.openai.api_key or os.getenv(config.openai.api_key_env),
        base_url=config.openai.base_url,
        wire_api=config.openai.wire_api,
        timeout_seconds=config.openai.timeout_seconds,
        max_retries=config.openai.max_retries,
    )


def review_candidate(
    candidate: CandidateFinding, reviewer: Callable[[CandidateFinding], ReviewedFinding]
) -> ReviewedFinding:
    try:
        return reviewer(candidate)
    except Exception as exc:
        return fallback_review(candidate, str(exc))


def review_residual_candidates(
    candidates: list[CandidateFinding],
    reviewer: Callable[[CandidateFinding], ReviewedFinding],
    *,
    file_level_reviewer: OpenAIReviewer | None = None,
    file_path: Path | None = None,
    module_name: str = "unknown_module",
    verible_candidates: list[CandidateFinding] | None = None,
) -> list[ReviewedFinding]:
    if file_level_reviewer is not None and file_path is not None:
        try:
            source_text = file_path.read_text(encoding="utf-8")
            return file_level_reviewer.review_file_residuals(
                file_path=str(file_path),
                module_name=module_name,
                source_text=source_text,
                verible_findings=verible_candidates or [],
                residual_candidates=candidates,
                system_prompt=FILE_REVIEW_PROMPT,
            )
        except Exception as exc:
            return [fallback_review(candidate, str(exc)) for candidate in candidates]

    findings: list[ReviewedFinding] = []
    for candidate in candidates:
        finding = review_candidate(candidate, reviewer)
        if finding.review_source == "stub":
            finding.review_source = "llm_discovered"
        elif finding.review_source == "fallback":
            finding.review_source = "fallback"
        findings.append(finding)
    return findings


def infer_module_name(
    file_path: Path,
    scan_result: FileScanResult,
    residual_candidates: list[CandidateFinding],
    verible_candidates: list[CandidateFinding],
) -> str:
    for candidate in residual_candidates or scan_result.candidates or verible_candidates:
        if candidate.module_name and candidate.module_name != "unknown_module":
            return candidate.module_name
    try:
        return detect_module_name(file_path.read_text(encoding="utf-8"))
    except OSError:
        return "unknown_module"


def review_verible_findings(
    candidates: list[CandidateFinding],
    reviewer: Callable[[CandidateFinding], ReviewedFinding],
) -> list[ReviewedFinding]:
    findings: list[ReviewedFinding] = []
    for raw_candidate in candidates:
        candidate = normalize_candidate(raw_candidate)
        try:
            finding = reviewer(candidate)
            finding.review_source = "tool_explained_by_llm"
            finding.finding_kind = "diagnostic"
        except Exception:
            finding = ReviewedFinding(
                file_path=candidate.file_path,
                module_name=candidate.module_name,
                rule_id=candidate.rule_id,
                risk_type=candidate.rule_id,
                severity=candidate.metadata.get("severity", "medium"),
                confidence=0.9,
                evidence=candidate.rule_evidence if candidate.rule_evidence in candidate.snippet else "",
                evidence_status=(
                    "verified"
                    if candidate.rule_evidence and candidate.rule_evidence in candidate.snippet
                    else "missing"
                ),
                explanation_cn=candidate.metadata.get("message", "Verible lint detected an issue."),
                suggestion_cn="请结合 Verible 诊断检查并修正对应代码。",
                candidate_only=False,
                line_start=candidate.line_start,
                line_end=candidate.line_end,
                context_scope=candidate.context_scope,
                snippet=candidate.snippet,
                review_source="verible_lint",
                finding_kind="diagnostic",
            )
        findings.append(finding)
    return findings


def normalize_verible_candidates(
    candidates: list[CandidateFinding | dict[str, Any]],
) -> list[CandidateFinding]:
    normalized: list[CandidateFinding] = []
    for candidate in candidates:
        if isinstance(candidate, CandidateFinding):
            normalized.append(candidate)
            continue
        normalized.append(
            CandidateFinding(
                file_path=str(candidate.get("file_path", "")),
                module_name=str(candidate.get("module_name", "unknown_module")),
                rule_id=str(candidate.get("rule_id", "verible_lint_issue")),
                line_start=int(candidate.get("line_start", 1)),
                line_end=int(candidate.get("line_end", 1)),
                anchor_span=list(candidate.get("anchor_span", [1, 1])),
                snippet=str(candidate.get("snippet", "")),
                rule_evidence=str(candidate.get("rule_evidence", "")),
                context_scope=str(candidate.get("context_scope", "line")),
                context_text=str(candidate.get("context_text", candidate.get("snippet", ""))),
                metadata=dict(candidate.get("metadata", {}) or {}),
            )
        )
    return normalized


def normalize_review(candidate: CandidateFinding, payload: dict[str, Any]) -> ReviewedFinding:
    evidence = payload.get("evidence", "") or ""
    evidence_status = "verified" if evidence and evidence in candidate.snippet else "missing"
    explanation = payload.get("explanation_cn", "")
    if evidence and evidence not in candidate.snippet:
        evidence = ""
        evidence_status = "invalid_outside_snippet"
        explanation = f"{explanation} 未提供可验证引文。".strip()
    return ReviewedFinding(
        file_path=candidate.file_path,
        module_name=candidate.module_name,
        rule_id=candidate.rule_id,
        risk_type=payload.get("risk_type", candidate.rule_id),
        severity=payload.get("severity", "medium"),
        confidence=coerce_confidence(payload.get("confidence", 0.5)),
        evidence=evidence,
        evidence_status=evidence_status,
        explanation_cn=explanation,
        suggestion_cn=payload.get("suggestion_cn", ""),
        candidate_only=bool(payload.get("candidate_only", False)),
        line_start=candidate.line_start,
        line_end=candidate.line_end,
        context_scope=candidate.context_scope,
        snippet=candidate.snippet,
        review_source="stub",
        finding_kind=normalize_finding_kind(payload.get("finding_kind"), default="risk"),
    )


def fallback_review(candidate: CandidateFinding, reason: str) -> ReviewedFinding:
    explanation = (
        f"已命中本地规则候选 `{candidate.rule_id}`，但 LLM 复审未完成：{reason}。"
        " 当前结果为规则层兜底结论，请优先检查证据片段。"
    )
    return ReviewedFinding(
        file_path=candidate.file_path,
        module_name=candidate.module_name,
        rule_id=candidate.rule_id,
        risk_type=candidate.rule_id,
        severity="medium",
        confidence=0.6,
        evidence=candidate.rule_evidence if candidate.rule_evidence in candidate.snippet else "",
        evidence_status=(
            "verified" if candidate.rule_evidence and candidate.rule_evidence in candidate.snippet else "missing"
        ),
        explanation_cn=explanation,
        suggestion_cn="请先根据证据片段修正代码，随后再配置 OpenAI API 进行复审。",
        candidate_only=(candidate.rule_id == "async_timing_candidate"),
        line_start=candidate.line_start,
        line_end=candidate.line_end,
        context_scope=candidate.context_scope,
        snippet=candidate.snippet,
        review_source="fallback",
        finding_kind="risk",
    )


def resolve_verible_lint_binary(config: AppConfig) -> str | None:
    if not config.verible.enabled:
        return None
    if config.verible.lint_binary:
        return config.verible.lint_binary
    binary = shutil.which("verible-verilog-lint")
    if not binary:
        return None
    return binary


VERIBLE_LINT_RE = re.compile(
    r"^(?P<file>.*?):(?P<line>\d+)(?::(?P<column>\d+))?:\s*(?P<message>.*?)(?:\s+\[(?P<rule>[^\]]+)\])?$"
)


def collect_verible_lint_findings(path: Path, config: AppConfig) -> list[CandidateFinding]:
    binary = resolve_verible_lint_binary(config)
    if not binary:
        raise VeribleLintUnavailable("verible_not_configured")

    completed = subprocess.run(
        [binary, str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=config.verible.timeout_seconds,
    )
    output = "\n".join(part for part in [completed.stdout, completed.stderr] if part).strip()
    if not output:
        return []
    return parse_verible_lint_output(path, output)


def parse_verible_lint_output(path: Path, output: str) -> list[CandidateFinding]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    module_name = "unknown_module"
    for line in lines:
        match = re.search(r"\bmodule\s+([A-Za-z_][A-Za-z0-9_]*)", line)
        if match:
            module_name = match.group(1)
            break

    findings: list[CandidateFinding] = []
    for raw_line in output.splitlines():
        match = VERIBLE_LINT_RE.match(raw_line.strip())
        if not match:
            continue
        line_no = int(match.group("line"))
        snippet = lines[line_no - 1] if 0 < line_no <= len(lines) else raw_line.strip()
        findings.append(
            CandidateFinding(
                file_path=str(path),
                module_name=module_name,
                rule_id=match.group("rule") or "verible_lint_issue",
                line_start=line_no,
                line_end=line_no,
                anchor_span=[line_no, line_no],
                snippet=snippet,
                rule_evidence=snippet,
                context_scope="line",
                context_text=snippet,
                metadata={
                    "source": "verible_lint",
                    "message": match.group("message").strip(),
                    "severity": "medium",
                },
            )
        )
    return findings


def filter_residual_candidates(
    text_candidates: list[CandidateFinding], verible_candidates: list[CandidateFinding]
) -> list[CandidateFinding]:
    normalized_tools = [normalize_candidate(tool) for tool in verible_candidates]
    return [
        candidate
        for candidate in text_candidates
        if not any(is_duplicate_candidate(candidate, tool) for tool in normalized_tools)
    ]


def is_duplicate_candidate(candidate: CandidateFinding, tool_candidate: CandidateFinding) -> bool:
    same_file = (
        Path(candidate.file_path).name == Path(tool_candidate.file_path).name
        or candidate.file_path == tool_candidate.file_path
    )
    line_overlap = not (
        candidate.line_end < tool_candidate.line_start
        or tool_candidate.line_end < candidate.line_start
    )
    same_snippet = candidate.snippet.strip() == tool_candidate.snippet.strip()
    return same_file and (line_overlap or same_snippet)


def normalize_candidate(candidate: CandidateFinding | dict[str, Any]) -> CandidateFinding:
    if isinstance(candidate, CandidateFinding):
        return candidate
    return CandidateFinding(
        file_path=candidate["file_path"],
        module_name=candidate["module_name"],
        rule_id=candidate["rule_id"],
        line_start=candidate["line_start"],
        line_end=candidate["line_end"],
        anchor_span=candidate["anchor_span"],
        snippet=candidate["snippet"],
        rule_evidence=candidate["rule_evidence"],
        context_scope=candidate["context_scope"],
        context_text=candidate["context_text"],
        metadata=candidate.get("metadata", {}),
    )


def resolve_verible_runner(config: AppConfig) -> Callable[[Path], str] | None:
    binary = resolve_verible_lint_binary(config)
    if not binary:
        return None

    def runner(path: Path) -> str:
        completed = subprocess.run(
            [binary, str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=config.verible.timeout_seconds,
        )
        return "\n".join(part for part in [completed.stdout, completed.stderr] if part).strip()

    return runner
