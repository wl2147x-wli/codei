# RFC-RAG 多 Agent 检视系统实施计划

## 1. 系统目标

本项目面向“识别代码实现和设计文档中的不一致问题”赛题，构建一个强制依赖 LLM 的多 agent 协作检视工具。系统输入为代码仓库和设计/RFC 文档，输出代码实现相对规范或设计文档的不一致问题，并给出可复核的证据链。

当前文档记录 codei-agent 的资料准备和后续实施计划：

- 下载 `标准文档.md` 中列出的 RFC 官方 txt 原文。
- 保存多 Agent + RFC-RAG 的后续实施计划。
- 当前暂不做 `memoli_agent/` 包名迁移，优先完成赛题审计能力。
- 不移动 `f-stack/`。
- 不构建 RAG 索引。
- 不运行 agent 审计。

## 2. 当前目录结构

```text
codei-agent/
  标准文档.md
  赛题要求.md
  references/
    rfc/
      manifest.json
      rfc2119.txt
      rfc2460.txt
      ...
      rfc9098.txt
  docs/
    RFC_RAG_MULTI_AGENT_PLAN.md
```

后续代码实现阶段建议新增：

```text
codei-agent/
  reports/
    f-stack-audit.md
    f-stack-audit.json
  workspace/
    indexes/
      rfc_bm25/
      rfc_vector/
```

## 3. RFC 下载策略

RFC 下载源固定为 RFC Editor 官方 txt 地址：

```text
https://www.rfc-editor.org/rfc/rfcXXXX.txt
```

其中 `XXXX` 为 RFC 编号，例如：

```text
https://www.rfc-editor.org/rfc/rfc8200.txt
```

下载后的文件保存在：

```text
references/rfc/rfcXXXX.txt
```

`references/rfc/manifest.json` 记录每个 RFC 的下载状态，字段包括：

- `rfc`
- `number`
- `url`
- `local_path`
- `status`
- `downloaded_at`
- `sha256`
- `size_bytes`
- `error`

如下载失败，`status` 应记录为 `failed`，并在 `error` 中保存失败原因，方便后续重试。

## 4. RAG 设计

后续实现采用 BM25 + 向量检索的混合 RAG：

- BM25 用于 RFC 编号、章节名、协议术语和 MUST/SHOULD 等关键词精确召回。
- 向量检索用于规范语义召回，例如“IPv6 重叠分片必须丢弃”与代码中的 overlap handling 逻辑匹配。
- 混合召回结果统一重排，优先返回带明确 RFC 章节和行号范围的证据块。

RFC 分块原则：

- 按章节标题和段落边界切分。
- 保留 RFC 编号、章节标题、起止行号。
- 每个 chunk 控制在适合 LLM 上下文窗口的大小。
- 检索结果必须可引用，例如 `RFC 8200 Section 4.5 lines 540-566`。

建议索引目录：

```text
workspace/indexes/rfc_bm25/
workspace/indexes/rfc_vector/
```

## 5. 多 Agent 分工

系统采用动态 LLM 派发的多 agent 协作模式，由协调 agent 根据当前检视主题决定调用哪些子 agent。

建议角色：

- `CoordinatorAgent`：读取任务、拆解审计方向、派发子任务、合并结果。
- `SpecRetrieverAgent`：使用 RAG 检索 RFC 规范依据。
- `CodeInspectorAgent`：定位代码实现、调用关系和关键条件分支。
- `ConsistencyJudgeAgent`：判断代码实现与 RFC 条款是否存在不一致。
- `EvidenceVerifierAgent`：复核证据链，过滤缺少规范依据或代码依据的问题。
- `ReportAgent`：生成 Markdown 和 JSON 结果。

每个输出 issue 必须经过 `EvidenceVerifierAgent` 复核后才能进入最终报告。

## 6. CLI 形态

后续实现建议提供三个 CLI 子命令：

```powershell
python -m memoli_agent.audit download-rfcs --docs 标准文档.md
python -m memoli_agent.audit build-index --rfc-dir references/rfc
python -m memoli_agent.audit run --repo f-stack --docs 标准文档.md --out reports/f-stack-audit.md --json-out reports/f-stack-audit.json
```

LLM 是硬性依赖。运行 `audit run` 时，如果 `[llm]` 未配置有效模型、API key 或 base URL，应直接失败并给出清晰错误提示。

建议配置项：

```toml
[audit.rag]
backend = "hybrid"
chunk_size = 1200
chunk_overlap = 150
top_k_bm25 = 8
top_k_vector = 8

[audit.multi_agent]
enabled = true
mode = "dynamic"
max_rounds = 8
verifier_required = true
```

## 7. 输出格式

Markdown 报告应包含：

- 任务输入
- RFC 语料与索引状态
- 检视摘要
- issue 列表
- 每个 issue 的规范依据、代码证据、判断过程、置信度和建议

JSON 输出建议 schema：

```json
{
  "issues": [
    {
      "id": "ISSUE-001",
      "title": "",
      "severity": "high",
      "confidence": 0.9,
      "spec_refs": [],
      "code_refs": [],
      "evidence": "",
      "reasoning": "",
      "recommendation": "",
      "verified": true
    }
  ]
}
```

## 8. 测试验收标准

资料准备阶段：

- `references/rfc/` 下存在 23 个 `rfc*.txt` 文件。
- 每个 RFC txt 文件非空。
- `manifest.json` 包含全部 23 个 RFC 的 URL、本地路径、状态和文件大小。
- 本计划文档已保存到 `docs/RFC_RAG_MULTI_AGENT_PLAN.md`。

后续实现阶段：

- 查询 “IPv6 overlapping fragments” 能召回 RFC 5722 或 RFC 8200 相关段落。
- 查询 “Neighbor Discovery fragmented packet” 能召回 RFC 6980 或 RFC 4861 相关段落。
- 对 `f-stack` 执行完整审计时，至少输出 4 个高置信度不一致问题。
- 每个 issue 必须同时包含 RFC 证据和代码证据。
- 最终报告中通过 verifier 的 issue 误报率不高于 50%。
