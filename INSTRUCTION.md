# opencode Subagent 运行指令

## 任务

本文件是 opencode 的启动指令。opencode 读取本文件后，应调用本作品提供的 subagent 完成代码实现与 RFC/设计文档一致性审计，并把结果写入指定目录。

不要把本文件当作普通说明文档；请按下面步骤执行。

## Subagent

```text
名称：codei-rfc-auditor
文件：work/skills/codei-rfc-auditor.md
```

## 输入

默认输入：

```text
代码仓：f-stack
规范文档：work/codei-agent/references/rfc
```

路径均以本作品根目录为基准。如果评测平台提供了新的代码仓或规范文档路径，使用平台提供的路径替换默认输入。

## 执行步骤

1. 加载 `work/skills/codei-rfc-auditor.md`。
2. 启动 `codei-rfc-auditor` subagent。
3. 向 subagent 传入代码仓路径 `f-stack` 和规范文档路径 `work/codei-agent/references/rfc`。
4. 要求 subagent 读取目标代码仓、RFC/设计文档和已有本地证据文件。
5. 要求 subagent 生成或复用候选证据包。证据包至少包含 RFC 证据、代码证据、上下文证据和 absence evidence。
6. 要求 subagent 对候选证据包执行 Judge 式判断，判断代码行为是否与规范要求不一致。
7. 要求 subagent 对 Judge 结论执行 Verifier 式复核，检查规范证据、代码证据、反证、配置开关和替代路径。
8. 要求 subagent 过滤证据不足、被反证或自相矛盾的候选。
9. 要求 subagent 将高置信问题写入 JSON 的 `issues`，将需要人工复核的问题写入 JSON 的 `review_issues`。
10. 要求 subagent 生成 Markdown 报告和 JSON 报告，并写入 `result/`。
11. 要求 subagent 更新运行摘要和日志，并写入 `result/output.md`、`logs/interaction.md`、`logs/trace/`。

## 必须输出

运行完成后必须存在：

```text
result/f-stack-audit.md
result/f-stack-audit.json
result/output.md
logs/interaction.md
logs/trace/
```

如果存在 `result/issues/`，则额外生成：

```text
result/golden-eval.md
result/golden-eval.json
```

## 可选本地证据工具

本作品主入口不是 Python CLI，而是 `codei-rfc-auditor` subagent。

subagent 如需刷新本地证据包，可把下面命令作为内部辅助工具使用。该命令不调用外部 API：

```powershell
cd work/codei-agent
python -m memoli_agent.audit run --repo ../../f-stack --docs references/rfc --mode balanced --out ../../result/f-stack-audit-offline.md --json-out ../../result/f-stack-audit-offline.json --golden ../../result/issues
```

该命令只用于生成本地证据和离线辅助报告，不是作品运行入口。最终 `result/f-stack-audit.md` 与 `result/f-stack-audit.json` 必须由 subagent 复核后写出。

## 禁止事项

- 不要修改目标代码仓。
- 不要修改 `result/issues/`。
- 不要把 `result/issues/` 中的 golden 答案硬编码为审计规则。
- 不要调用外部模型 API。
- 不要要求配置 `api_key`、`base_url` 或远程模型名称。
- 不要把证据不足的问题写成高置信 issue。

## 完成条件

只有当以下条件全部满足时，任务才算完成：

1. `result/f-stack-audit.md` 存在。
2. `result/f-stack-audit.json` 存在。
3. `result/output.md` 存在。
4. `logs/interaction.md` 存在。
5. `logs/trace/` 存在。
6. 报告中的每个 issue 或 review issue 都包含规范证据、代码证据、判断理由和复核结论。
