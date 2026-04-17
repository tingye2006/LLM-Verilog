# Verilog 风险审查报告

## 扫描概览
- 扫描文件数：1
- 总发现数：1
- 工程风险数：0
- 工具诊断数：1
- Verible 相关发现：1
- LLM 发现/解释：0
- Fallback 结果：0
- 失败文件数：0

## 风险摘要
- module-filename: 1

## 工程风险

未检出工程风险

## 工具诊断

### module-filename (medium)
- 文件：`E:\university learning resource\1026\isc\outputs\ui_runs\0608777972d74b738b1658b70481eb88\input\01_clean_sync_counter.v`
- 行号：2-2
- 类型：diagnostic
- 候选风险：否
- 证据：`module clean_sync_counter (`
- 说明：8-25: Declared module does not match the first dot-delimited component of file name: "01_clean_sync_counter" [Style: file-names]
- 建议：请结合 Verible 诊断检查并修正对应代码。

```verilog
module clean_sync_counter (
```

## 候选风险免责声明
异步/多时序类结果属于候选风险提示，不等同于形式化 CDC 证明。