from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class RuleConfig:
    enabled: bool = True
    severity: str = "medium"
    confidence_threshold: float = 0.7
    candidate_only: bool = False


@dataclass
class OpenAIConfig:
    model: str = "gpt-4.1-mini"
    api_key: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    base_url: str = "https://api.openai.com"
    wire_api: str = "responses"
    timeout_seconds: int = 30
    max_retries: int = 2
    temperature: float = 0.1


@dataclass
class OutputConfig:
    output_dir: str = "outputs"


@dataclass
class VeribleConfig:
    enabled: bool = True
    lint_binary: str | None = None
    timeout_seconds: int = 15
    prefer_lint: bool = True


@dataclass
class AppConfig:
    openai: OpenAIConfig
    output: OutputConfig
    verible: VeribleConfig
    rules: dict[str, RuleConfig]


@dataclass
class CandidateFinding:
    file_path: str
    module_name: str
    rule_id: str
    line_start: int
    line_end: int
    anchor_span: list[int]
    snippet: str
    rule_evidence: str
    context_scope: str
    context_text: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReviewedFinding:
    file_path: str
    module_name: str
    rule_id: str
    risk_type: str
    severity: str
    confidence: float
    evidence: str
    evidence_status: str
    explanation_cn: str
    suggestion_cn: str
    candidate_only: bool
    line_start: int
    line_end: int
    context_scope: str
    snippet: str
    review_source: str = "llm"
    finding_kind: str = "risk"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FileScanResult:
    file_path: str
    mode: str
    candidates: list[CandidateFinding]
    degraded_reasons: list[str] = field(default_factory=list)


@dataclass
class ReviewReport:
    root_path: str
    files_scanned: int
    findings: list[ReviewedFinding]
    risk_findings: list[ReviewedFinding]
    diagnostic_findings: list[ReviewedFinding]
    verible_findings: list[ReviewedFinding]
    llm_findings: list[ReviewedFinding]
    fallback_findings: list[ReviewedFinding]
    degraded_files: list[dict[str, Any]]
    failed_files: list[dict[str, str]]
    json_report_path: str
    markdown_report_path: str
