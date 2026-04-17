import json
import os
from pathlib import Path

from verilog_review.config import default_config
from verilog_review.models import CandidateFinding
from verilog_review.pipeline import build_reviewer, run_review
from verilog_review.cli import main


def test_pipeline_writes_json_and_markdown_reports(tmp_path: Path) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "good.v").write_text(
        """
module good(input wire clk, input wire d, output reg q);
always @(posedge clk) begin
  q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )
    (source_dir / "bad.v").write_text(
        """
module bad(input wire clk, input wire en, input wire d, output reg q);
always @(*) begin
  if (en)
    q = d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")

    report = run_review(
        source_dir,
        config,
        reviewer_provider=lambda: lambda candidate: {
            "finding_kind": "risk" if candidate.rule_id == "async_timing_candidate" else "diagnostic",
            "risk_type": candidate.rule_id,
            "severity": "medium",
            "confidence": 0.75,
            "evidence": candidate.rule_evidence,
            "explanation_cn": "检测到风险。",
            "suggestion_cn": "请检查相应逻辑。",
            "candidate_only": candidate.rule_id == "async_timing_candidate",
        },
    )

    json_path = Path(report.json_report_path)
    md_path = Path(report.markdown_report_path)
    assert json_path.exists()
    assert md_path.exists()

    payload = json.loads(json_path.read_text(encoding="utf-8"))
    summary = payload["summary"]
    assert summary["files_scanned"] == 2
    assert "risk_findings_total" in summary
    assert "diagnostic_findings_total" in summary
    assert "risk_findings" in payload
    assert "diagnostic_findings" in payload
    assert all(
        finding["finding_kind"] in {"risk", "diagnostic"}
        for finding in payload["risk_findings"] + payload["diagnostic_findings"]
    )
    assert "风险摘要" in md_path.read_text(encoding="utf-8")

def test_pipeline_emits_scan_stats_when_no_findings(tmp_path: Path) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "clean.v").write_text(
        """
module clean(input wire clk, input wire d, output reg q);
always @(posedge clk) begin
  q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    config.verible.enabled = False

    report = run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {})
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["risk_findings_total"] == 0
    assert payload["summary"]["diagnostic_findings_total"] == 0
    assert payload["risk_findings"] == []
    assert payload["diagnostic_findings"] == []

def test_pipeline_records_failed_files_and_continues(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "ok.v").write_text("module ok; endmodule", encoding="utf-8")
    (source_dir / "broken.v").write_text("module broken; endmodule", encoding="utf-8")

    from verilog_review import pipeline

    original_scan = pipeline.scan_verilog_file

    def flaky_scan(path, config, verible_runner=None):
        if path.name == "broken.v":
            raise RuntimeError("synthetic failure")
        return original_scan(path, config, verible_runner=verible_runner)

    monkeypatch.setattr(pipeline, "scan_verilog_file", flaky_scan)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {})
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["files_scanned"] == 2
    assert payload["summary"]["failed_files"] == 1
    assert payload["failed_files"][0]["file_path"].endswith("broken.v")


def test_pipeline_passes_resolved_verible_runner_to_scan(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "one.v").write_text("module one; endmodule", encoding="utf-8")

    from verilog_review import pipeline
    from verilog_review.models import FileScanResult

    received = []

    def fake_runner(_path: Path) -> str:
        return "{}"

    def fake_scan(path, config, verible_runner=None):
        received.append(verible_runner)
        return FileScanResult(file_path=str(path), mode="verible", candidates=[])

    monkeypatch.setattr(pipeline, "resolve_verible_runner", lambda _config: fake_runner)
    monkeypatch.setattr(pipeline, "scan_verilog_file", fake_scan)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {})

    assert received == [fake_runner]


def test_pipeline_normalizes_invalid_evidence_from_stub_reviewer(tmp_path: Path) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "bad.v").write_text(
        """
module bad(input wire en, input wire d, output reg q);
always @(*) begin
  if (en)
    q = d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(
        source_dir,
        config,
        reviewer_provider=lambda: lambda candidate: {
            "risk_type": candidate.rule_id,
            "severity": "medium",
            "confidence": 0.8,
            "evidence": "outside snippet",
            "explanation_cn": "模型给了一个越界引文。",
            "suggestion_cn": "请修正。",
            "candidate_only": False,
        },
    )

    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))
    finding = payload["findings"][0]
    assert finding["evidence"] == ""
    assert finding["evidence_status"] == "invalid_outside_snippet"


def test_pipeline_falls_back_to_candidate_finding_when_openai_unavailable(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "bad.v").write_text(
        """
module bad(input wire clk, input wire rst_n, input wire d, output wire q);
always @(posedge clk or negedge rst_n) begin
  if (!rst_n)
    q <= 1'b0;
  else
    q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config)
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["failed_files"] == 0
    assert payload["summary"]["diagnostic_findings_total"] >= 1
    assert payload["summary"]["risk_findings_total"] >= 1
    assert payload["diagnostic_findings"][0]["finding_kind"] == "diagnostic"
    assert payload["risk_findings"][0]["finding_kind"] == "risk"

def test_build_reviewer_prefers_direct_api_key_from_config() -> None:
    config = default_config()
    config.openai.api_key = "sk-config-key"
    config.openai.api_key_env = "OPENAI_API_KEY"
    os.environ.pop("OPENAI_API_KEY", None)

    reviewer = build_reviewer(config, reviewer_provider=None)

    payload = reviewer.__closure__[0].cell_contents
    assert payload.api_key == "sk-config-key"


def test_cli_uses_local_config_yaml_when_flag_is_omitted(
    tmp_path: Path, monkeypatch
) -> None:
    (tmp_path / "config.yaml").write_text(
        """
openai:
  model: gpt-5.4
  api_key: sk-demo
        """.strip(),
        encoding="utf-8",
    )
    (tmp_path / "sample.v").write_text("module sample; endmodule", encoding="utf-8")

    captured = {}

    def fake_run_review(source, config, **_kwargs):
        captured["source"] = source
        captured["model"] = config.openai.model
        captured["api_key"] = config.openai.api_key

        class Report:
            json_report_path = "outputs/report.json"
            markdown_report_path = "outputs/report.md"

        return Report()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("verilog_review.cli.run_review", fake_run_review)
    monkeypatch.setattr("sys.argv", ["verilog_review", "sample.v"])

    assert main() == 0
    assert captured["source"] == "sample.v"
    assert captured["model"] == "gpt-5.4"
    assert captured["api_key"] == "sk-demo"


def test_pipeline_groups_verible_and_llm_findings_separately(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "sample.v").write_text("module sample; endmodule", encoding="utf-8")

    from verilog_review import pipeline

    def fake_collect_verible(path, config):
        del config
        if path.name != "sample.v":
            return []
        return [
            {
                "file_path": str(path),
                "module_name": "sample",
                "rule_id": "always-ff-non-blocking",
                "line_start": 1,
                "line_end": 1,
                "anchor_span": [1, 1],
                "snippet": "always_ff @(posedge clk) q = d;",
                "rule_evidence": "always_ff @(posedge clk) q = d;",
                "context_scope": "always_block",
                "context_text": "always_ff @(posedge clk) q = d;",
                "metadata": {"source": "verible_lint", "message": "Use nonblocking assignments."},
            }
        ]

    def fake_scan(path, config, verible_runner=None):
        del path, config, verible_runner
        return pipeline.FileScanResult(file_path="sample.v", mode="fallback_text", candidates=[], degraded_reasons=[])

    def fake_review_residuals(*args, **kwargs):
        del args, kwargs
        return [
            pipeline.ReviewedFinding(
                file_path="sample.v",
                module_name="sample",
                rule_id="llm_clock_domain_risk",
                risk_type="llm_clock_domain_risk",
                severity="high",
                confidence=0.83,
                evidence="assign x = y;",
                evidence_status="verified",
                explanation_cn="LLM 发现潜在跨时钟域问题。",
                suggestion_cn="增加同步器。",
                candidate_only=False,
                line_start=1,
                line_end=1,
                context_scope="custom",
                snippet="assign x = y;",
                review_source="llm_discovered",
            )
        ]

    monkeypatch.setattr(pipeline, "collect_verible_lint_findings", fake_collect_verible)
    monkeypatch.setattr(pipeline, "scan_verilog_file", fake_scan)
    monkeypatch.setattr(pipeline, "review_residual_candidates", fake_review_residuals)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config)
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["diagnostic_findings_total"] == 1
    assert payload["summary"]["risk_findings_total"] == 1
    assert payload["diagnostic_findings"][0]["finding_kind"] == "diagnostic"
    assert payload["risk_findings"][0]["finding_kind"] == "risk"

def test_pipeline_excludes_llm_duplicate_of_verible_issue(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "sample.v").write_text("module sample; endmodule", encoding="utf-8")

    from verilog_review import pipeline

    def fake_collect_verible(path, config):
        del config
        return [
            {
                "file_path": str(path),
                "module_name": "sample",
                "rule_id": "always-ff-non-blocking",
                "line_start": 3,
                "line_end": 5,
                "anchor_span": [3, 5],
                "snippet": "always_ff @(posedge clk) q = d;",
                "rule_evidence": "always_ff @(posedge clk) q = d;",
                "context_scope": "always_block",
                "context_text": "always_ff @(posedge clk) q = d;",
                "metadata": {"source": "verible_lint", "message": "Use nonblocking assignments."},
            }
        ]

    duplicate = CandidateFinding(
        file_path="sample.v",
        module_name="sample",
        rule_id="blocking_nonblocking",
        line_start=3,
        line_end=5,
        anchor_span=[3, 5],
        snippet="always_ff @(posedge clk) q = d;",
        rule_evidence="always_ff @(posedge clk) q = d;",
        context_scope="always_block",
        context_text="always_ff @(posedge clk) q = d;",
    )

    def fake_scan(path, config, verible_runner=None):
        del path, config, verible_runner
        return pipeline.FileScanResult(file_path="sample.v", mode="fallback_text", candidates=[duplicate], degraded_reasons=[])

    monkeypatch.setattr(pipeline, "collect_verible_lint_findings", fake_collect_verible)
    monkeypatch.setattr(pipeline, "scan_verilog_file", fake_scan)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {
        "finding_kind": "diagnostic",
        "risk_type": candidate.rule_id,
        "severity": "medium",
        "confidence": 0.8,
        "evidence": candidate.rule_evidence,
        "explanation_cn": "重复问题",
        "suggestion_cn": "修正",
        "candidate_only": False,
    })
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["diagnostic_findings_total"] == 1
    assert payload["summary"]["risk_findings_total"] == 0
    assert payload["diagnostic_findings"][0]["finding_kind"] == "diagnostic"
    assert payload["risk_findings"] == []

def test_pipeline_uses_file_level_llm_review_for_residual_candidates(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "sample.v").write_text(
        """
module sample(input wire clk, input wire rst_n, input wire en, input wire d, output reg q);
always @(posedge clk or negedge rst_n or en) begin
  if (!rst_n)
    q = 1'b0;
  else if (en)
    q = d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    from verilog_review import pipeline
    from verilog_review.models import FileScanResult

    residual = CandidateFinding(
        file_path=str(source_dir / "sample.v"),
        module_name="sample",
        rule_id="blocking_nonblocking",
        line_start=2,
        line_end=7,
        anchor_span=[2, 7],
        snippet="always @(posedge clk or negedge rst_n or en) begin\n  if (!rst_n)\n    q = 1'b0;\nend",
        rule_evidence="q = 1'b0;",
        context_scope="always_block",
        context_text="always @(posedge clk or negedge rst_n or en) begin\n  if (!rst_n)\n    q = 1'b0;\nend",
    )

    class FakeFileReviewer:
        def review_file_residuals(
            self,
            *,
            file_path,
            module_name,
            source_text,
            verible_findings,
            residual_candidates,
            system_prompt,
        ):
            del source_text, system_prompt
            assert file_path.endswith("sample.v")
            assert module_name == "sample"
            assert verible_findings == []
            assert len(residual_candidates) == 1
            return [
                pipeline.ReviewedFinding(
                    file_path=file_path,
                    module_name=module_name,
                    rule_id="timing_control_risk",
                    risk_type="timing_control_risk",
                    severity="high",
                    confidence=0.86,
                    evidence="always @(posedge clk or negedge rst_n or en) begin",
                    evidence_status="verified",
                    explanation_cn="LLM 发现额外的事件控制风险。",
                    suggestion_cn="移除 en。",
                    candidate_only=False,
                    line_start=2,
                    line_end=2,
                    context_scope="always_block",
                    snippet=residual_candidates[0].snippet,
                    review_source="llm_discovered",
                )
            ]

    monkeypatch.setattr(pipeline, "build_file_level_reviewer", lambda *_args, **_kwargs: FakeFileReviewer())
    monkeypatch.setattr(pipeline, "collect_verible_lint_findings", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        pipeline,
        "scan_verilog_file",
        lambda path, config, verible_runner=None: FileScanResult(
            file_path=str(path),
            mode="fallback_text",
            candidates=[residual],
            degraded_reasons=[],
        ),
    )

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {})
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["risk_findings_total"] == 1
    assert payload["summary"]["diagnostic_findings_total"] == 0
    assert payload["risk_findings"][0]["finding_kind"] == "risk"


def test_pipeline_runs_file_level_llm_review_without_residual_candidates(
    tmp_path: Path, monkeypatch
) -> None:
    source_dir = tmp_path / "rtl"
    source_dir.mkdir()
    (source_dir / "sample.v").write_text(
        """
module sample(input wire clk, input wire d, output reg q);
always @(posedge clk) begin
  q <= d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    from verilog_review import pipeline
    from verilog_review.models import FileScanResult

    class FakeFileReviewer:
        def review_file_residuals(
            self,
            *,
            file_path,
            module_name,
            source_text,
            verible_findings,
            residual_candidates,
            system_prompt,
        ):
            assert file_path.endswith("sample.v")
            assert module_name == "sample"
            assert "module sample" in source_text
            assert verible_findings == []
            assert residual_candidates == []
            assert "整份文件代码" in system_prompt
            return [
                pipeline.ReviewedFinding(
                    file_path=file_path,
                    module_name=module_name,
                    rule_id="llm_reset_policy_risk",
                    risk_type="llm_reset_policy_risk",
                    severity="medium",
                    confidence=0.77,
                    evidence="output reg q",
                    evidence_status="verified",
                    explanation_cn="LLM 主审发现该寄存器没有可见复位策略。",
                    suggestion_cn="确认该寄存器是否需要复位或记录无复位设计意图。",
                    candidate_only=True,
                    line_start=1,
                    line_end=1,
                    context_scope="file",
                    snippet="module sample(input wire clk, input wire d, output reg q);",
                    review_source="llm_discovered",
                )
            ]

    monkeypatch.setattr(pipeline, "build_file_level_reviewer", lambda *_args, **_kwargs: FakeFileReviewer())
    monkeypatch.setattr(pipeline, "collect_verible_lint_findings", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(
        pipeline,
        "scan_verilog_file",
        lambda path, config, verible_runner=None: FileScanResult(
            file_path=str(path),
            mode="verible",
            candidates=[],
            degraded_reasons=[],
        ),
    )

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config, reviewer_provider=lambda: lambda candidate: {})
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["risk_findings_total"] == 1
    assert payload["summary"]["llm_findings_total"] == 1
    assert payload["risk_findings"][0]["review_source"] == "llm_discovered"

