import json
import sys
from pathlib import Path

import pytest

from verilog_review import streamlit_app


class FakeUploadedFile:
    def __init__(self, name: str, content: str) -> None:
        self.name = name
        self._content = content.encode("utf-8")

    def getbuffer(self) -> bytes:
        return self._content


class FakeColumn:
    def metric(self, *_args, **_kwargs):
        return None


class FakeExpander:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        del exc_type, exc, tb
        return False


class FakeSpinner:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        del exc_type, exc, tb
        return False


class FakeStreamlit:
    def __init__(
        self,
        *,
        mode: str = "查看已有报告",
        selected_path: str = "",
        uploaded_files: list[FakeUploadedFile] | None = None,
        button_clicked: bool = False,
    ) -> None:
        self.mode = mode
        self.selected_path = selected_path
        self.uploaded_files = uploaded_files or []
        self.button_clicked = button_clicked
        self.sidebar = self
        self.rendered_sections: list[str] = []

    def set_page_config(self, **_kwargs):
        return None

    def radio(self, _label, options, **_kwargs):
        assert self.mode in options
        return self.mode

    def text_input(self, *_args, **_kwargs):
        return self.selected_path

    def file_uploader(self, *_args, **_kwargs):
        return self.uploaded_files

    def button(self, *_args, **_kwargs):
        return self.button_clicked

    def spinner(self, *_args, **_kwargs):
        return FakeSpinner()

    def selectbox(self, _label, options, **_kwargs):
        return options[0]

    def title(self, text):
        self.rendered_sections.append(text)

    def caption(self, text):
        self.rendered_sections.append(text)

    def write(self, text):
        self.rendered_sections.append(str(text))

    def columns(self, count):
        return [FakeColumn() for _ in range(count)]

    def subheader(self, text):
        self.rendered_sections.append(text)

    def markdown(self, text, **_kwargs):
        self.rendered_sections.append(text)

    def code(self, text, **_kwargs):
        self.rendered_sections.append(text)

    def success(self, text):
        self.rendered_sections.append(text)

    def dataframe(self, *_args, **_kwargs):
        return None

    def expander(self, *_args, **_kwargs):
        return FakeExpander()

    def json(self, *_args, **_kwargs):
        return None

    def info(self, text, **_kwargs):
        self.rendered_sections.append(str(text))

    def warning(self, text, **_kwargs):
        self.rendered_sections.append(str(text))

    def error(self, text, **_kwargs):
        self.rendered_sections.append(str(text))


def test_load_report_reads_report_json_shape(tmp_path: Path) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "files_scanned": 2,
                    "findings_total": 3,
                    "source_counts": {"verible": 1, "llm": 1, "fallback": 1},
                },
                "findings_by_source": {
                    "verible": [{"risk_type": "always-ff-non-blocking"}],
                    "llm": [{"risk_type": "cdc_risk"}],
                    "fallback": [{"risk_type": "latch_risk"}],
                },
                "degraded_files": [],
                "failed_files": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = streamlit_app.load_report(report_path)

    assert payload["summary"]["files_scanned"] == 2
    assert payload["findings_by_source"]["verible"][0]["risk_type"] == "always-ff-non-blocking"


def test_split_findings_falls_back_to_legacy_findings_shape() -> None:
    payload = {
        "findings": [
            {"finding_kind": "risk", "risk_type": "reset_partial_state"},
            {"finding_kind": "diagnostic", "risk_type": "module-filename"},
            {"risk_type": "implicit_risk_kind"},
        ]
    }

    grouped = streamlit_app.split_findings_by_kind(payload)

    assert [item["risk_type"] for item in grouped["risk"]] == [
        "reset_partial_state",
        "implicit_risk_kind",
    ]
    assert grouped["diagnostic"][0]["risk_type"] == "module-filename"


def test_evidence_status_label_marks_invalid_evidence_for_review() -> None:
    assert streamlit_app.evidence_status_label("verified") == "可信证据"
    assert streamlit_app.evidence_status_label("invalid_outside_snippet") == "证据需复核"


def test_resolve_streamlit_config_prefers_local_config_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "config.yaml").write_text(
        """
openai:
  model: gpt-5.4
  api_key: sk-demo
        """.strip(),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    config, source = streamlit_app.resolve_streamlit_config()

    assert source.endswith("config.yaml")
    assert config.openai.model == "gpt-5.4"
    assert config.openai.api_key == "sk-demo"


def test_resolve_streamlit_config_falls_back_to_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    config, source = streamlit_app.resolve_streamlit_config()

    assert source == "default_config"
    assert config.openai.model == "gpt-4.1-mini"


def test_stage_uploaded_files_writes_single_uploaded_file(tmp_path: Path) -> None:
    staged_path = streamlit_app.stage_uploaded_files(
        [FakeUploadedFile("demo.v", "module demo; endmodule")],
        tmp_path,
    )

    assert staged_path.is_file()
    assert staged_path.name == "demo.v"
    assert staged_path.read_text(encoding="utf-8") == "module demo; endmodule"


def test_stage_uploaded_files_writes_multiple_uploaded_files_to_input_dir(tmp_path: Path) -> None:
    staged_path = streamlit_app.stage_uploaded_files(
        [
            FakeUploadedFile("a.v", "module a; endmodule"),
            FakeUploadedFile("b.sv", "module b; endmodule"),
        ],
        tmp_path,
    )

    assert staged_path == tmp_path / "input"
    assert staged_path.is_dir()
    assert (staged_path / "a.v").read_text(encoding="utf-8") == "module a; endmodule"
    assert (staged_path / "b.sv").read_text(encoding="utf-8") == "module b; endmodule"


def test_run_uploaded_review_uses_single_uploaded_file_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class FixedUuid:
        hex = "single-run"

    def fake_run_review(source, config, **_kwargs):
        captured["source"] = Path(source)
        captured["output_dir"] = config.output.output_dir
        report_dir = Path(config.output.output_dir)
        report_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "root_path": str(source),
            "summary": {"files_scanned": 1, "llm_findings_total": 0, "failed_files": 0},
            "risk_findings": [],
            "diagnostic_findings": [],
            "degraded_files": [],
            "failed_files": [],
        }
        (report_dir / "report.json").write_text(json.dumps(payload), encoding="utf-8")

        class Report:
            json_report_path = str(report_dir / "report.json")
            markdown_report_path = str(report_dir / "report.md")

        return Report()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(streamlit_app, "uuid4", lambda: FixedUuid())
    monkeypatch.setattr(streamlit_app, "run_review", fake_run_review)

    payload, report = streamlit_app.run_uploaded_review(
        [FakeUploadedFile("one.v", "module one; endmodule")]
    )

    assert captured["source"] == tmp_path / "outputs" / "ui_runs" / "single-run" / "input" / "one.v"
    assert str(captured["output_dir"]).endswith("outputs\\ui_runs\\single-run")
    assert payload["summary"]["files_scanned"] == 1
    assert report.json_report_path.endswith("report.json")


def test_run_uploaded_review_uses_directory_for_multiple_uploaded_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class FixedUuid:
        hex = "multi-run"

    def fake_run_review(source, config, **_kwargs):
        captured["source"] = Path(source)
        report_dir = Path(config.output.output_dir)
        report_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "root_path": str(source),
            "summary": {"files_scanned": 2, "llm_findings_total": 0, "failed_files": 0},
            "risk_findings": [],
            "diagnostic_findings": [],
            "degraded_files": [],
            "failed_files": [],
        }
        (report_dir / "report.json").write_text(json.dumps(payload), encoding="utf-8")

        class Report:
            json_report_path = str(report_dir / "report.json")
            markdown_report_path = str(report_dir / "report.md")

        return Report()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(streamlit_app, "uuid4", lambda: FixedUuid())
    monkeypatch.setattr(streamlit_app, "run_review", fake_run_review)

    payload, _report = streamlit_app.run_uploaded_review(
        [
            FakeUploadedFile("one.v", "module one; endmodule"),
            FakeUploadedFile("two.sv", "module two; endmodule"),
        ]
    )

    assert captured["source"] == tmp_path / "outputs" / "ui_runs" / "multi-run" / "input"
    assert payload["summary"]["files_scanned"] == 2


def test_streamlit_main_renders_report_in_view_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "root_path": "rtl",
                "summary": {
                    "files_scanned": 2,
                    "findings_total": 3,
                    "risk_findings_total": 1,
                    "diagnostic_findings_total": 1,
                    "verible_findings_total": 1,
                    "llm_findings_total": 1,
                    "fallback_findings_total": 1,
                    "failed_files": 0,
                    "source_counts": {"verible": 1, "llm": 1, "fallback": 1},
                },
                "risk_findings": [
                    {
                        "file_path": "b.v",
                        "line_start": 2,
                        "line_end": 4,
                        "severity": "high",
                        "risk_type": "cdc_risk",
                        "review_source": "llm_discovered",
                        "evidence_status": "invalid_outside_snippet",
                        "explanation_cn": "存在 CDC 风险。",
                        "suggestion_cn": "增加同步器。",
                        "snippet": "assign x = y;",
                    }
                ],
                "diagnostic_findings": [
                    {
                        "file_path": "a.v",
                        "line_start": 1,
                        "line_end": 1,
                        "severity": "low",
                        "risk_type": "module-filename",
                        "review_source": "verible_lint",
                        "evidence_status": "verified",
                        "explanation_cn": "文件名风格问题。",
                        "suggestion_cn": "统一命名。",
                        "snippet": "module a;",
                    }
                ],
                "findings_by_source": {
                    "verible": [{"file_path": "a.v", "risk_type": "always-ff-non-blocking"}],
                    "llm": [{"file_path": "b.v", "risk_type": "cdc_risk"}],
                    "fallback": [{"file_path": "c.v", "risk_type": "latch_risk"}],
                },
                "degraded_files": [{"file_path": "b.v", "reasons": ["verible_timeout"]}],
                "failed_files": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    fake_streamlit = FakeStreamlit(mode="查看已有报告", selected_path=str(report_path))
    monkeypatch.setitem(sys.modules, "streamlit", fake_streamlit)

    streamlit_app.main()

    assert "Verilog Review Dashboard" in fake_streamlit.rendered_sections
    assert "工程风险" in fake_streamlit.rendered_sections
    assert "工具诊断" in fake_streamlit.rendered_sections
    assert any("证据需复核" in item for item in fake_streamlit.rendered_sections)
    assert any("审查链路成功跑通" in item for item in fake_streamlit.rendered_sections)


def test_streamlit_main_runs_uploaded_review_and_renders_report(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_streamlit = FakeStreamlit(
        mode="上传并诊断",
        uploaded_files=[FakeUploadedFile("demo.v", "module demo; endmodule")],
        button_clicked=True,
    )
    monkeypatch.setitem(sys.modules, "streamlit", fake_streamlit)
    monkeypatch.setattr(
        streamlit_app,
        "run_uploaded_review",
        lambda uploaded_files: (
            {
                "root_path": "demo.v",
                "summary": {
                    "files_scanned": len(uploaded_files),
                    "llm_findings_total": 1,
                    "risk_findings_total": 0,
                    "diagnostic_findings_total": 0,
                    "failed_files": 0,
                },
                "risk_findings": [],
                "diagnostic_findings": [],
                "degraded_files": [],
                "failed_files": [],
            },
            type(
                "Report",
                (),
                {
                    "json_report_path": "outputs/ui_runs/demo/report.json",
                    "markdown_report_path": "outputs/ui_runs/demo/report.md",
                },
            )(),
        ),
    )

    streamlit_app.main()

    assert any("本次报告 JSON" in item for item in fake_streamlit.rendered_sections)
    assert any("outputs/ui_runs/demo/report.json" in item for item in fake_streamlit.rendered_sections)
    assert "Verilog Review Dashboard" in fake_streamlit.rendered_sections


def test_streamlit_main_does_not_run_uploaded_review_without_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_streamlit = FakeStreamlit(mode="上传并诊断", uploaded_files=[], button_clicked=True)
    monkeypatch.setitem(sys.modules, "streamlit", fake_streamlit)

    called = {"value": False}

    def fake_run_uploaded_review(_uploaded_files):
        called["value"] = True
        raise AssertionError("should not be called")

    monkeypatch.setattr(streamlit_app, "run_uploaded_review", fake_run_uploaded_review)

    streamlit_app.main()

    assert called["value"] is False
    assert any("请先上传至少一个 Verilog 文件" in item for item in fake_streamlit.rendered_sections)


def test_render_report_tolerates_report_without_llm_findings() -> None:
    fake_streamlit = FakeStreamlit()
    streamlit_app.render_report(
        fake_streamlit,
        {
            "root_path": "rtl",
            "summary": {
                "files_scanned": 1,
                "findings_total": 0,
                "risk_findings_total": 0,
                "diagnostic_findings_total": 0,
                "verible_findings_total": 0,
                "llm_findings_total": 0,
                "failed_files": 0,
            },
            "risk_findings": [],
            "diagnostic_findings": [],
            "degraded_files": [],
            "failed_files": [],
        },
    )

    assert "Verilog Review Dashboard" in fake_streamlit.rendered_sections
    assert any("暂未发现工程风险" in item for item in fake_streamlit.rendered_sections)
