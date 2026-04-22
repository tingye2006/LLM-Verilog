# Verilog Risk Review

一个面向 Verilog / RTL 代码的风险发现原型。这个项目的目标不是判断“能不能编译”，而是尽量提前发现“虽然能跑，但存在工程风险”的代码问题，并输出适合阅读和展示的结构化报告。

当前主链路是：

`Verible lint -> LLM 文件级审查 -> JSON / Markdown 报告 -> Streamlit 展示`

## 项目特点

- 面向 Verilog / RTL 风险发现，而不只是语法检查
- 保留 Verible 工具诊断，同时增加 LLM 的工程风险审查
- 输出 `report.json` 和 `report.md` 两种结果
- 支持命令行批量扫描，也支持 Streamlit 轻量界面
- Verible 不可用时会降级到内置规则 / fallback 路径

## 当前能力范围

项目当前包含三层能力：

1. Python 内置候选检查
包括 `latch_risk`、`blocking_nonblocking`、`sensitivity_list`、`multi_driver`、`procedural_assignment_to_wire`、`async_timing_candidate` 等单文件候选检查，以及 `undefined_module_instance`、`duplicate_module_definition`、`missing_input_connection`、`instance_port_width_mismatch`、`parameter_width_boundary` 等跨文件结构检查。

2. Verible 工具诊断
Verible 的结果会被保留在报告中，作为 `diagnostic` 和辅助上下文，而不是直接等价于“新增工程风险”。

3. LLM 文件级审查
LLM 会结合整份源码、Verible 输出和本地 hints，对 reset、FSM、CDC、握手协议、位宽/符号位、参数化边界、FIFO/RAM、X 传播等问题做补充判断。

## 目录结构

```text
.
|-- pyproject.toml
|-- README.md
|-- config.example.yaml
|-- streamlit_app.py
|-- src/
|   `-- verilog_review/
|       |-- cli.py
|       |-- config.py
|       |-- cross_file.py
|       |-- models.py
|       |-- pipeline.py
|       |-- prefilter.py
|       |-- prompt_pack.py
|       |-- reporting.py
|       |-- reviewer.py
|       `-- streamlit_app.py
`-- tests/
```

核心模块说明：

- `config.py`: 默认配置与 YAML 配置加载
- `prefilter.py`: 本地候选提取与兜底规则
- `cross_file.py`: 跨文件结构检查
- `reviewer.py`: LLM 调用与结果约束
- `pipeline.py`: 主流程编排
- `reporting.py`: JSON / Markdown 报告生成
- `cli.py`: 命令行入口
- `streamlit_app.py`: UI 入口

## 安装

要求：

- Python 3.11+

安装命令行依赖：

```bash
pip install -e .
```

如果需要 Streamlit 界面：

```bash
pip install -e .[ui]
```

## 使用方式

查看帮助：

```bash
python -m verilog_review --help
```

扫描单个文件：

```bash
python -m verilog_review path/to/file.v
```

扫描目录：

```bash
python -m verilog_review path/to/rtl_dir
```

安装后也可以直接使用命令：

```bash
verilog-risk-review path/to/rtl_dir
```

运行 Streamlit 界面：

```bash
streamlit run streamlit_app.py
```

## 配置

仓库中只保留公开示例配置：[config.example.yaml](E:/university%20learning%20resource/1026/isc/config.example.yaml)。

推荐做法：

1. 复制一份 `config.example.yaml` 为本地的 `config.yaml`
2. 不要把真实密钥写入仓库
3. 优先通过环境变量提供 API Key

推荐配置示例：

```yaml
openai:
  model: gpt-4.1-mini
  api_key:
  api_key_env: OPENAI_API_KEY
  base_url: https://api.openai.com
  wire_api: responses
  timeout_seconds: 30
  max_retries: 2
  temperature: 0.1
```

PowerShell 示例：

```powershell
$env:OPENAI_API_KEY="your_key_here"
python -m verilog_review path\to\rtl_dir
```

## 输出结果

每次运行通常会生成：

- `report.json`
- `report.md`

在 Streamlit 上传模式下，结果默认写到：

```text
outputs/ui_runs/<run_id>/
```

其中包含上传的输入副本和对应报告。

## 当前边界

这个项目更适合：

- 课程项目
- 原型验证
- 教学演示
- 人工复查前的智能辅助筛查

它目前还不是：

- 形式化验证工具
- 完整工业级静态分析器
- 完整 CDC / STA / 等价性检查器

## 仓库公开说明

为了保证公开仓库安全：

- 不提交真实 API Key
- 不提交本地 `config.yaml`
- 不提交 `outputs/`、缓存文件和临时目录

如果你发现历史提交里曾出现真实密钥，请立即废弃并更换该密钥。
