# codei-rfc-auditor 自验证输出

## 作品入口

- 类型：opencode subagent
- subagent 名称：`codei-rfc-auditor`
- subagent 文件：`work/skills/codei-rfc-auditor.md`
- 本地证据工具：`work/codei-agent`
- 外部 API 调用：不需要，不配置 API key/base_url/model

## 当前自验证结果

- golden 标准答案数量：6
- 报告 issue 数量：7
- 命中数量：6
- recall：1.0
- potential false positives：1

## 已知剩余风险

- `Neighbor Discovery fragmented packet handling` 仍作为 unmatched review issue 出现，后续应继续过滤或降级。

## 输出文件

- [f-stack-audit.md](f-stack-audit.md)
- [f-stack-audit.json](f-stack-audit.json)
- [golden-eval.md](golden-eval.md)
- [golden-eval.json](golden-eval.json)
- [code-review-logic.md](code-review-logic.md)
