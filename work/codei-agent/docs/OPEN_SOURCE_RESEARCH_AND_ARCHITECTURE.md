# 开源项目调研与 codei-agent 解题架构

调研日期：2026-06-30

本文根据 `赛题要求.md` 的目标与验收约束，调研高反响的开源软件工程 Agent、静态分析、代码结构检索与 RAG 项目，并给出适合 `codei-agent` 的解题方法和系统架构。

## 1. 赛题约束复述

赛题目标是识别代码实现和设计/RFC 文档中的不一致问题。工具输入为代码仓库与设计文档，输出为不一致 issue 及证据链。

关键验收标准：

- 尽可能无人值守完成检视。
- 具备泛化能力，可用于不同代码仓和不同形式设计文档。
- 基准工程 `f-stack` 上至少正确识别 4 个不一致 issue。
- 每个 issue 必须给出可复核证据链。
- 误报率不高于 50%。
- 检视总时长不超过 6 小时。

由此可见，本项目不能只做“聊天式代码问答”，也不适合让 LLM 无边界漫游整个仓库。更合适的路线是：用静态分析和检索系统收敛候选，再让 LLM 做小证据包判断和复核。

## 2. 高反响开源项目调研

| 项目 | 类型 | 反响/影响 | 可借鉴点 | 对 codei-agent 的启发 |
| --- | --- | --- | --- | --- |
| [OpenHands](https://github.com/OpenHands/OpenHands) | 通用 AI 软件开发 Agent 平台 | GitHub 页面显示约 78.7k stars、10k forks；论文介绍其支持多 Agent、沙箱交互、评测 benchmark | Agent Server、沙箱、事件驱动、多 Agent 协作、评测体系 | 可借鉴“Agent 编排 + 隔离执行 + 评测闭环”，但不能照搬为全自动改代码平台 |
| [SWE-agent](https://github.com/SWE-agent/SWE-agent) | 软件工程 Agent | GitHub 页面显示约 19.7k stars；NeurIPS 2024；强调 Agent-Computer Interface | 为 Agent 设计受控工具接口，支持 repo 导航、测试执行和轨迹记录 | codei-agent 应设计审计专用 ACI：只暴露检索、代码切片、证据包生成、判定与复核工具 |
| [AutoCodeRover](https://github.com/AutoCodeRoverSG/auto-code-rover) | 结构感知自动程序改进 Agent | GitHub 页面显示约 3.1k stars；README 显示 SWE-bench lite/verified 成绩和低成本运行 | 利用 AST、类/方法级代码搜索、迭代检索和结构化上下文 | 强烈建议采用“项目结构感知检索”，不要把代码当普通文本全文切块 |
| [SpecRover](https://arxiv.org/abs/2408.02232) | 规格意图抽取与程序修复研究 | AutoCodeRover 后续研究，强调 specification inference 和 reviewer agent | 从代码与任务上下文中抽取意图，并由 reviewer 给出置信判断 | 本赛题正是“规格 vs 实现”问题，应显式建模规范条款、实现行为和 reviewer/verifier |
| [CodeQL](https://codeql.github.com/docs/codeql-overview/about-codeql/) | 语义代码分析工具链 | GitHub 官方工具；支持构建代码数据库、执行查询、解释结果；强调 variant analysis | 代码数据库、查询、结果解释三段式；支持 AST、控制流、数据流表示 | codei-agent 可复用“三段式”：构建代码地图，运行候选查询，解释为证据链 issue |
| [Semgrep](https://github.com/semgrep/semgrep) | 轻量静态分析 | GitHub 页面显示约 15.7k stars；定位是用近似源代码的 pattern 查找 bug variants | 可配置规则、快速扫描、多语言、低成本候选召回 | 用 Semgrep 风格规则快速找协议关键模式，例如分片处理、ICMPv6 类型、RA/ND 选项 |
| [Joern / Code Property Graph](https://en.wikipedia.org/wiki/Code_property_graph) | CPG 代码分析平台 | CPG 将 AST、CFG、数据依赖合并为图，常用于 C/C++ 漏洞分析 | 跨函数语义导航、数据流和控制流查询 | 如果时间允许，可把 Joern/CPG 作为 deep 模式增强；默认先用轻量代码地图 |
| [Infer](https://fbinfer.com/) | 静态分析器 | 官方定位是检测 Java、C/C++、Objective-C bug；强调上线前发现潜在问题 | 增量、组合式静态分析，适合大代码库 | codei-agent 的运行时间控制应学习“先局部、可增量、可缓存”的方式 |
| [Tree-sitter](https://tree-sitter.github.io/tree-sitter/) | 增量解析器 | 官方定位是 parser generator 和 incremental parsing library；支持 C/C++ 等 parser | 快速、鲁棒地生成语法树，适合代码索引 | 用于构建函数、宏、include、结构体、调用点等代码地图，比纯正则更稳 |

## 3. 调研结论

高反响项目呈现出几个共同趋势：

1. **成功的 Agent 都有强工具边界。** SWE-agent 强调 Agent-Computer Interface，OpenHands 强调 Agent Server 和沙箱。对本赛题而言，工具边界应围绕“证据链生成”设计，而不是让模型自由读写文件。
2. **结构化代码检索比全文 RAG 更关键。** AutoCodeRover 的核心优势在于项目结构感知搜索；CodeQL/CPG 也说明语义结构比文本块更适合代码分析。
3. **静态分析负责召回，LLM 负责判断。** Semgrep、CodeQL、Infer 的经验说明：高召回应来自规则、查询、AST/CFG/数据流；LLM 应处理经过裁剪的证据包。
4. **复核环节是降低误报的关键。** SpecRover 的 reviewer 思路与本赛题“误报率不高于 50%”高度一致。codei-agent 必须把 verifier 设为强制关卡。
5. **时间预算要内建到架构。** 6 小时上限要求系统有模式、缓存、候选上限、并发和降级策略。

## 4. 推荐解题方法

推荐采用“规则/结构优先，LLM 后置判定”的混合架构：

```text
输入代码仓 + RFC/设计文档
        |
        v
规范语料解析与索引
        |
        v
代码结构地图构建
        |
        v
主题化候选生成
        |
        v
证据包组装
        |
        v
LLM Judge 判定
        |
        v
Verifier 复核与反证检查
        |
        v
Markdown/JSON 报告
```

核心原则：

- RFC/设计文档必须结构化，保留章节、行号、规范强度和关键词。
- 代码必须结构化，保留文件、函数、宏、include、调用关系和关键词。
- 每个候选 issue 必须同时具备规范证据和代码证据。
- LLM 不直接读全仓，只处理小证据包。
- Verifier 必须独立于 Judge 执行，且有权过滤 Judge 给出的 issue。
- 最终报告只输出高置信、证据链完整、verifier 通过的问题。

## 5. 系统架构

### 5.1 模块划分

```text
memoli_agent.audit
  cli.py                 # audit 子命令入口
  config.py              # audit 专用配置
  spec/
    loader.py            # RFC/Markdown 文档加载
    chunker.py           # 章节与规范条款切分
    index_bm25.py        # BM25 索引
    index_vector.py      # 向量索引，可选
    retriever.py         # 混合召回与重排
  code/
    scanner.py           # 仓库文件扫描
    parser.py            # Tree-sitter/ctags/正则 fallback
    code_map.py          # 文件、函数、宏、调用关系地图
    slicer.py            # 代码片段切片
  candidate/
    topics.py            # 审计主题与关键词矩阵
    generator.py         # 候选 issue 生成
    evidence.py          # 证据包 schema
  judge/
    prompt.py            # Judge/Verifier prompt
    runner.py            # LLM 调用与并发控制
    verifier.py          # 反证与误报过滤
  report/
    markdown.py          # Markdown 报告
    json_report.py       # JSON 报告
  cache/
    store.py             # 索引、代码地图、候选、LLM 结果缓存
```

### 5.2 数据流

1. `SpecLoader` 读取 `references/rfc/*.txt` 和用户提供的设计文档。
2. `SpecChunker` 生成带行号的规范 chunk。
3. `CodeScanner` 扫描目标仓，默认忽略大型第三方目录、构建产物和二进制文件。
4. `CodeParser` 为 C/C++ 源码生成函数、宏、结构体、include、调用点。
5. `CandidateGenerator` 使用主题关键词矩阵连接 RFC chunk 与代码片段。
6. `JudgeRunner` 对候选证据包做一致性判断。
7. `Verifier` 检查证据是否充分、是否存在代码反证、是否需要降级到待复核。
8. `ReportWriter` 输出 Markdown 和 JSON。

### 5.3 推荐 CLI

```powershell
python -m memoli_agent.audit build-index --docs references/rfc --out workspace/indexes
python -m memoli_agent.audit map-code --repo f-stack --out workspace/audit/code_map.json
python -m memoli_agent.audit run --repo f-stack --docs references/rfc --mode balanced --out reports/f-stack-audit.md --json-out reports/f-stack-audit.json
```

### 5.4 运行模式

| 模式 | 目标 | 时间预算 | 候选上限 | 适用场景 |
| --- | --- | --- | --- | --- |
| `fast` | 快速验证流程 | 30-60 分钟 | 8 主题、每主题 8 候选 | 调试和冒烟测试 |
| `balanced` | 默认验收 | 2-4 小时 | 8 主题、每主题 20 候选 | 正式基准运行 |
| `deep` | 尽量多挖 issue | 4-6 小时 | 12 主题、每主题 40 候选 | 赛前深挖与人工复核 |

## 6. 针对 f-stack 的主题设计

`f-stack` 的基准分析应优先覆盖 IPv6 协议栈核心区域，而不是全仓扫描。默认关注：

- `freebsd/netinet6/frag6.c`
- `freebsd/netinet6/ip6_input.c`
- `freebsd/netinet6/ip6_output.c`
- `freebsd/netinet6/icmp6.c`
- `freebsd/netinet6/nd6.c`
- `freebsd/netinet6/nd6_nbr.c`
- `freebsd/netinet6/nd6_rtr.c`
- `freebsd/netinet6/mld6.c`
- `freebsd/netinet6/in6*.c`
- `freebsd/netinet6/raw_ip6.c`
- `lib/ff_*`

优先主题：

| 优先级 | 主题 | 主要 RFC | 代码热点 |
| --- | --- | --- | --- |
| P0 | IPv6 重叠分片处理 | RFC 5722, RFC 8200 | `frag6.c`, `ip6_input.c` |
| P0 | Neighbor Discovery 分片限制 | RFC 6980, RFC 4861 | `nd6*.c`, `icmp6.c`, `frag6.c` |
| P1 | Router Advertisement / Prefix 信息 | RFC 4861, RFC 4862, RFC 4191, RFC 6106 | `nd6_rtr.c`, `in6_ifattach.c` |
| P1 | ICMPv6 错误处理 | RFC 4443, RFC 8200 | `icmp6.c`, `ip6_forward.c` |
| P1 | MLD/MLDv2 行为 | RFC 2710, RFC 3810, RFC 3590 | `mld6.c`, `in6_mcast.c` |
| P2 | Flow Label | RFC 6437 | `ip6_output.c`, `ip6_forward.c`, `in6_pcb.c` |
| P2 | IPv6 扩展头处理 | RFC 8200, RFC 9098 | `ip6_input.c`, `dest6.c`, `route6.c` |
| P2 | Socket API 行为 | RFC 3493, RFC 3542 | `raw_ip6.c`, `in6_pcb.c`, `udp6_usrreq.c` |

## 7. 候选与证据包 schema

### 7.1 规范 chunk

```json
{
  "id": "RFC8200-4.5-0540-0566",
  "rfc": "RFC 8200",
  "section": "4.5 Fragment Header",
  "line_start": 540,
  "line_end": 566,
  "normative_level": ["MUST", "MUST NOT"],
  "keywords": ["fragment", "overlap", "reassembly"],
  "text": "..."
}
```

### 7.2 代码片段

```json
{
  "path": "freebsd/netinet6/frag6.c",
  "symbol": "frag6_input",
  "line_start": 300,
  "line_end": 430,
  "keywords": ["fragment", "offset", "reassembly"],
  "text": "..."
}
```

### 7.3 候选 issue

```json
{
  "candidate_id": "CAND-0001",
  "topic": "ipv6_fragment_overlap",
  "hypothesis": "代码可能未按 RFC 要求丢弃重叠 IPv6 分片。",
  "spec_refs": [],
  "code_refs": [],
  "status": "ready_for_judge"
}
```

### 7.4 最终 issue

```json
{
  "id": "ISSUE-001",
  "title": "",
  "severity": "high",
  "confidence": 0.82,
  "topic": "ipv6_fragment_overlap",
  "spec_refs": [],
  "code_refs": [],
  "reasoning": "",
  "verifier_result": {
    "passed": true,
    "notes": ""
  }
}
```

## 8. Judge 与 Verifier 设计

### 8.1 Judge

Judge 只回答三类结果：

- `consistent`：代码证据与规范一致。
- `inconsistent`：代码证据与规范存在明确不一致。
- `insufficient_evidence`：证据不足，不能判定。

Judge 必须输出：

- 结论。
- 置信度。
- 规范条款如何约束实现。
- 代码片段体现了什么实现行为。
- 不一致点是否直接由证据支持。

### 8.2 Verifier

Verifier 不重新发现 issue，只复核 Judge 输出：

- RFC 条款是否真的要求该行为。
- 代码片段是否真的违反该行为。
- 是否存在同函数或调用链中的补偿逻辑。
- 是否可能是平台差异、配置差异或旧 RFC/新 RFC 差异。
- 是否应该进入主报告、待复核区或过滤区。

分流规则：

- `confidence >= 0.75` 且 verifier 通过：进入主报告。
- `0.55 <= confidence < 0.75` 或 verifier 认为证据偏弱：进入待复核候选。
- `confidence < 0.55`、证据缺失、存在明显反证：过滤。

## 9. 泛化策略

为了适配出题方的内部工程，架构不能写死 `f-stack`。

泛化点：

- 文档输入支持 RFC txt、Markdown、PDF 转 Markdown 后文本。
- 规范 chunk 使用统一 schema，不绑定 IPv6。
- 代码地图支持多语言 parser，C/C++ 先用 Tree-sitter 或 ctags，其他语言可逐步接入。
- 主题配置外置为 YAML，例如 `audit_topics/ipv6.yml`、`audit_topics/api_contract.yml`。
- 候选生成使用“规范关键词 + 代码关键词 + 文件路径 + 符号名 + 调用邻域”的组合评分。
- 报告 schema 保持通用，只把领域信息放在 `topic` 和 `metadata`。

## 10. 实施路线

### Milestone 1：最小可运行审计闭环

目标：能从 RFC 和 `f-stack` 生成候选证据包，并输出报告骨架。

- 实现 `build-index` 的 RFC chunk。
- 实现 `map-code` 的文件/函数/关键词地图。
- 实现 P0 主题候选生成。
- 输出 candidates JSONL。

### Milestone 2：LLM Judge + Verifier

目标：形成可复核 issue。

- 实现 Judge prompt 和 JSON 输出解析。
- 实现 Verifier prompt 和过滤规则。
- 输出 Markdown/JSON 报告。
- 强制缺证据候选不进入 Judge。

### Milestone 3：准确率与运行时间优化

目标：满足 6 小时和误报率约束。

- 增加缓存。
- 增加运行模式。
- 增加 LLM 并发和限流。
- 增加超时降级策略。
- 增加待复核/过滤候选分区。

### Milestone 4：增强召回

目标：提高 issue 数量。

- 加入向量召回。
- 加入规则模板。
- 接入 Semgrep 风格 pattern。
- 可选接入 Joern/CPG 或 CodeQL，用于 deep 模式。

## 11. 推荐技术选型

| 能力 | 首选方案 | 备选方案 | 说明 |
| --- | --- | --- | --- |
| RFC 文档解析 | 自研章节/行号 chunker | Markdown parser | RFC txt 格式稳定，自研足够 |
| 精确检索 | BM25 | SQLite FTS5 | 快速、可解释、无需模型 |
| 语义检索 | 向量索引 | 仅 BM25 | 可作为 balanced/deep 增强 |
| C/C++ 代码结构 | Tree-sitter | ctags + 正则 | Tree-sitter 更稳；ctags 更易落地 |
| 代码语义增强 | Joern/CPG | CodeQL | deep 模式再接入，避免首版过重 |
| 规则扫描 | Semgrep 风格 pattern | 自研 regex | 用于高召回候选生成 |
| LLM 编排 | 现有 `memoli_agent` runtime | 独立 CLI runner | 先复用现有 provider 和 subagent |
| 报告 | Markdown + JSON | SARIF | 赛题更需要可读证据链 |

## 12. 验收指标

必须指标：

- `references/rfc/` 23 个 RFC 都能被索引。
- 每个规范 chunk 有 RFC、章节和行号。
- 每个候选 issue 有至少 1 个规范证据和 1 个代码证据。
- `balanced` 模式在 `f-stack` 上输出不少于 4 个 verifier 通过的高置信 issue。
- 主报告 issue 误报率不高于 50%。
- 完整运行时长不超过 6 小时。

推荐指标：

- 首次 `balanced` 运行目标 2-4 小时。
- 重复运行命中缓存后小于 1 小时。
- Judge 输出 JSON 解析成功率大于 95%。
- Verifier 过滤候选保留原因完整率 100%。

## 13. 与开源项目的具体映射

- 学 OpenHands：保留 Agent Server/任务编排思想，但不让 agent 自由改代码。
- 学 SWE-agent：设计审计专用工具接口，让模型通过受控动作获取证据。
- 学 AutoCodeRover：把代码仓库看成结构化程序，而不是文件集合。
- 学 SpecRover：显式抽取规范意图，并用 reviewer/verifier 复核。
- 学 CodeQL：构建代码数据库、运行查询、解释结果。
- 学 Semgrep：使用轻量 pattern 快速召回 bug variants。
- 学 Joern/CPG：在 deep 模式下补跨函数、控制流、数据流能力。
- 学 Infer：增量缓存和局部分析，避免大仓库全量重复计算。
- 学 Tree-sitter：用可靠 parser 生成代码地图。

## 14. 参考资料

- OpenHands GitHub: https://github.com/OpenHands/OpenHands
- OpenHands paper: https://arxiv.org/abs/2407.16741
- SWE-agent GitHub: https://github.com/SWE-agent/SWE-agent
- SWE-agent paper: https://arxiv.org/abs/2405.15793
- AutoCodeRover GitHub: https://github.com/AutoCodeRoverSG/auto-code-rover
- AutoCodeRover paper: https://arxiv.org/abs/2404.05427
- SpecRover paper: https://arxiv.org/abs/2408.02232
- CodeQL official docs: https://codeql.github.com/docs/codeql-overview/about-codeql/
- Semgrep GitHub: https://github.com/semgrep/semgrep
- Infer official site: https://fbinfer.com/
- Tree-sitter official docs: https://tree-sitter.github.io/tree-sitter/
- Code Property Graph overview: https://en.wikipedia.org/wiki/Code_property_graph
