# Verilog 风险发现系统

这是一个面向 Verilog / RTL 代码的智能审查原型，目标不是检查“能不能编译”，而是发现“能编译但存在工程风险”的代码问题，并输出结构化报告与中文解释。

当前版本的主链路已经调整为：

`Verible lint 基础诊断 -> LLM 文件级主审查 -> JSON / Markdown 报告 -> Streamlit 轻量展示`

如果本机没有安装或无法调用 `verible-verilog-lint`，系统会自动降级到文本规则辅助模式，并在报告中标注降级原因。

## 1. 当前能力

当前版本已经实现：
- 单文件或目录级批量扫描
- YAML 配置加载与规则覆盖
- Verible lint 配置入口与分来源报告骨架
- LLM 文件级主审查：即使没有文本 residual 候选，也会审查整份文件
- OpenAI 复审接口封装
- evidence 越界防护
- `report.json` 与 `report.md` 双报告输出
- 单文件失败不中断整批任务
- 未安装 Verible 时的自动降级
- `Streamlit` 双模式入口：上传文件直接诊断 / 查看已有报告

当前已接入并在默认链路中使用的风险类型是 `5+1`：
- `latch_risk`
- `blocking_nonblocking`
- `procedural_assignment_to_wire`
- `sensitivity_list`
- `multi_driver`
- `async_timing_candidate`

说明：
- `async_timing_candidate` 明确是“候选风险”，不是形式化 CDC 证明
- `case_default_missing` 目前不应视为已实现能力，因此 README 与 `config.example.yaml` 不再把它作为默认示例

## 2. 目录结构

当前项目的主要结构如下：

```text
.
├─ pyproject.toml
├─ README.md
├─ src/
│  └─ verilog_review/
│     ├─ __init__.py
│     ├─ cli.py
│     ├─ config.py
│     ├─ models.py
│     ├─ pipeline.py
│     ├─ prefilter.py
│     ├─ prompt_pack.py
│     ├─ reporting.py
│     ├─ reviewer.py
│     └─ streamlit_app.py
├─ streamlit_app.py
├─ verilog_review/
│  ├─ __init__.py
│  └─ __main__.py
└─ tests/
   ├─ test_config.py
   ├─ test_pipeline.py
   ├─ test_prefilter.py
   ├─ test_reviewer.py
   ├─ test_streamlit_app.py
   └─ test_verible.py
```

各模块职责：

- `config.py`：默认配置与 YAML 配置合并
- `models.py`：配置、候选结果、复审结果、任务报告等数据结构
- `prefilter.py`：Verilog 文件枚举、文本辅助候选提取与兜底
- `reviewer.py`：OpenAI 调用与 evidence 防护
- `pipeline.py`：主流程编排
- `reporting.py`：JSON / Markdown 报告生成
- `cli.py`：命令行入口
- `prompt_pack.py`：项目内置审查提示词
- `src/verilog_review/streamlit_app.py`：展示逻辑
- `streamlit_app.py`：根目录轻量启动入口

## 3. 运行方式

### 3.1 直接从仓库运行

查看帮助：

```bash
python -m verilog_review --help
```

如果当前目录存在 `config.yaml`，程序会自动读取；也可以继续通过 `--config` 显式指定。

扫描单个文件：

```bash
python -m verilog_review path/to/file.v
```

扫描整个目录：

```bash
python -m verilog_review path/to/rtl_dir
```

指定配置文件：

```bash
python -m verilog_review path/to/rtl_dir --config config.yaml
```

### 3.2 安装后运行

如果后续需要安装成命令行工具，可以使用：

```bash
pip install -e .
verilog-risk-review path/to/rtl_dir
```

如果要运行轻量展示界面：

```bash
pip install -e .[ui]
streamlit run streamlit_app.py
```

当前 Streamlit 页面支持两种模式：

- `上传并诊断`：在页面中上传一个或多个 `.v/.sv/.vh/.svh` 文件，前端会将文件暂存到一次运行专属目录，再直接复用后端 `run_review(...)` 主链路执行诊断。
- `查看已有报告`：继续支持手动填写 `report.json` 路径，适合调试已有输出或展示历史结果。

UI 触发的诊断结果默认会写入：

```text
outputs/ui_runs/<run_id>/
├─ input/
├─ report.json
└─ report.md
```

这样既可以在页面里即时查看结果，也可以保留每次演示或调试的落盘报告。

`streamlit` 是可选依赖；未安装时不影响 `python -m verilog_review ...` 的核心后端能力与测试。

## 4. 配置说明

当前支持 YAML 配置，核心项包括：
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

output:
  output_dir: outputs

verible:
  enabled: true
  lint_binary:
  timeout_seconds: 15
  prefer_lint: true

rules:
  multi_driver:
    enabled: true
    severity: high
    confidence_threshold: 0.8
  procedural_assignment_to_wire:
    enabled: true
    severity: high
    confidence_threshold: 0.85
  async_timing_candidate:
    enabled: true
    severity: medium
    confidence_threshold: 0.7
    candidate_only: true
```

说明：
- YAML 中未出现的字段会保留默认值
- 推荐把 `api_key` 留空，并通过 `api_key_env` 指向环境变量中的 OpenAI API Key
- `api_key` 仅适合临时调试或封闭环境，不建议作为常规示例
- `base_url + wire_api` 用于兼容 OpenAI 官方和中转站
- `verible.lint_binary` 可以显式指定 lint 可执行文件路径
- `verible.prefer_lint` 控制是否优先采用 Verible 结果
- `case_default_missing` 目前不应作为已实现规则写入示例配置

## 5. 输出结果

每次运行后会在输出目录下生成两份文件：
- `report.json`
- `report.md`

### 5.1 report.json

适合给前端、后续工具或实验统计使用，包含：
- 扫描摘要
- `risk_findings` 与 `diagnostic_findings`
- `summary.risk_findings_total` 与 `summary.diagnostic_findings_total`
- `findings_by_source.verible / llm / fallback`
- `verible_findings`、`llm_findings`、`fallback_findings` 三组扁平数组
- 所有 finding 的结构化字段
- degraded 文件信息
- failed 文件信息

### 5.2 report.md

适合直接阅读、发给老师或贴到 PPT 中，包含：
- 扫描概览
- 风险摘要
- 先展示工程风险，再展示工具诊断
- 如果没有工程风险，会明确显示“未检出工程风险”
- 证据片段
- 中文解释和建议
- 候选风险免责声明

## 6. 当前实现边界

当前版本是“可展示原型”，不是完整工业级静态分析器，主要边界如下：

### 6.1 Verible 已接入配置层，但真实效果依赖本地可执行路径

- 当前正式目标入口是 `verible-verilog-lint`
- 如果 PATH 中找不到 lint，可通过 `config.yaml` 显式指定 `lint_binary`
- 当前并未做 `verible-verilog-syntax` AST 深集成

### 6.2 文本规则现在定位为辅助层与兜底层

当前 `prefilter.py` 仍基于简单结构提取和规则匹配，它的定位不再是主发现引擎，而是：

- Verible 不可用时的兜底
- 给 LLM 提供 residual hints 与局部上下文
- 补充 Verible 未覆盖的简单模式

对以下场景仍然不够稳：

- 复杂宏
- `generate` / 条件生成
- 更复杂的嵌套块
- SystemVerilog 较新语法
- 工程级跨文件关联分析

### 6.3 异步/多时序风险是候选提示

`async_timing_candidate` 只做显式模式候选发现，例如：

- 信号从一个时钟域进入另一个时钟域
- 异步输入直接进入时序逻辑
- 复位结构看起来可疑

它的定位是“帮助老师和同学快速聚焦可疑点”，不是代替 CDC 证明工具。

### 6.4 evidence 防护采用保守策略

LLM 如果返回的 `evidence` 不在给定 `snippet` 中，会被自动清空，并标记为：

- `invalid_outside_snippet`

这样做的好处是演示更稳，坏处是会拒绝一些“意思对但引用不完全一致”的证据。

## 7. OpenAI 与 LLM 说明

推荐通过环境变量提供 API Key，并在配置里使用 `api_key_env` 指向它：
```yaml
openai:
  api_key:
  api_key_env: OPENAI_API_KEY
```

Windows `cmd` 示例：
```bash
set OPENAI_API_KEY=your_key_here
```

PowerShell 示例：
```powershell
$env:OPENAI_API_KEY="your_key_here"
```

之后再运行：

```powershell
python -m verilog_review path\to\rtl_dir
```

LLM 在当前项目中的定位是：
- 对工具结果做解释
- 作为文件级主审查者发现 Verible 未报出的高价值工程风险
- 将 Verible finding 作为辅助诊断输入，而不是简单重复 Verible 已报问题
- 生成中文说明与建议

而不是简单重复 Verible 已报问题。

## 8. 已完成验证

当前已经完成的基础验证包括：

- 配置合并测试
- 文本降级扫描测试
- Verible 成功/失败分支测试
- reviewer 的 evidence 越界防护测试
- pipeline 报告输出测试
- 无风险扫描统计测试
- 单文件失败不中断批处理测试
- pipeline 传递 Verible runner 测试
- stub reviewer 的越界 evidence 归一化测试

当前测试结果：

```text
pytest -q
35 passed
```

另外还验证了：

- `import verilog_review`
- `python -m verilog_review --help`

## 9. 下一步建议

如果接下来继续完善，建议优先按下面顺序推进：

1. 增加更多 Verilog 样例，特别是老师可能给出的课程设计片段
2. 评估 LLM 文件级主审查的召回率与误报率
3. 对超长文件引入“全局结构摘要 + 局部精审”
4. 细化 Verible style/tool diagnostic 的展示策略
5. 补充 JSON / Markdown / Streamlit 三者的一致性测试

## 10. 适合展示时怎么讲

向老师展示时，可以把项目定位成：

“一个面向 Verilog 代码审查的 LLM 辅助风险发现系统，不关注编译错误翻译，而聚焦能编译但有工程风险的 RTL 代码问题。”

建议强调三个点：

- Verible 负责稳定的基础诊断
- LLM 负责文件级主审查、解释、归因、中文建议
- evidence 防护和失败兜底保证展示时不容易翻车

如果后面你愿意，我还可以继续在这个 README 基础上，再帮你补一份更像“给老师展示用”的项目说明书，或者补一份“开发者使用文档”。

