import json
import subprocess
from pathlib import Path

from verilog_review.config import default_config
from verilog_review.pipeline import collect_verible_lint_findings, run_review


def test_collect_verible_lint_findings_prefers_configured_binary(
    tmp_path: Path, monkeypatch
) -> None:
    verilog_path = tmp_path / "sample.v"
    verilog_path.write_text(
        """
module sample(input wire clk, input wire d, output reg q);
always_ff @(posedge clk) begin
  q = d;
end
endmodule
        """.strip(),
        encoding="utf-8",
    )

    config = default_config()
    config.verible.lint_binary = "C:/tools/verible-verilog-lint.exe"
    calls = []

    def fake_run(command, check, capture_output, text, timeout):
        del check, capture_output, text
        calls.append((command, timeout))
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr=(
                f"{verilog_path}:3:3: Use non-blocking assignments inside always_ff blocks "
                "[always-ff-non-blocking]"
            ),
        )

    monkeypatch.setattr("verilog_review.pipeline.subprocess.run", fake_run)
    monkeypatch.setattr("verilog_review.pipeline.shutil.which", lambda _name: None)

    findings = collect_verible_lint_findings(verilog_path, config)

    assert calls == [([config.verible.lint_binary, str(verilog_path)], config.verible.timeout_seconds)]
    assert len(findings) == 1
    assert findings[0].rule_id == "always-ff-non-blocking"
    assert findings[0].metadata["source"] == "verible_lint"
    assert "Use non-blocking assignments" in findings[0].metadata["message"]


def test_run_review_records_verible_unavailable_and_uses_text_fallback(
    tmp_path: Path, monkeypatch
) -> None:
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

    from verilog_review import pipeline

    monkeypatch.setattr(pipeline, "resolve_verible_lint_binary", lambda _config: None)
    monkeypatch.setattr(pipeline, "resolve_verible_runner", lambda _config: None)

    config = default_config()
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config)
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["failed_files"] == 0
    assert payload["summary"]["fallback_findings_total"] >= 1
    assert any(
        "verible_not_configured" in degraded["reasons"]
        for degraded in payload["degraded_files"]
    )


def test_run_review_records_verible_timeout_and_keeps_fallback_flow(
    tmp_path: Path, monkeypatch
) -> None:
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

    from verilog_review import pipeline

    def fake_collect(_path, _config):
        raise subprocess.TimeoutExpired(
            cmd="verible-verilog-lint bad.v",
            timeout=12,
        )

    monkeypatch.setattr(pipeline, "collect_verible_lint_findings", fake_collect)
    monkeypatch.setattr(pipeline, "resolve_verible_runner", lambda _config: None)

    config = default_config()
    config.verible.lint_binary = "C:/tools/verible-verilog-lint.exe"
    config.output.output_dir = str(tmp_path / "reports")
    report = run_review(source_dir, config)
    payload = json.loads(Path(report.json_report_path).read_text(encoding="utf-8"))

    assert payload["summary"]["failed_files"] == 0
    assert payload["summary"]["fallback_findings_total"] >= 1
    assert any(
        "verible_timeout" in degraded["reasons"]
        for degraded in payload["degraded_files"]
    )
