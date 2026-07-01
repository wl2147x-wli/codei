# codei-agent 优化策略：兼顾正确率与运行时间

## 1. 目标与当前状态

本策略面向“识别代码实现和设计文档中的不一致问题”赛题，优化目标是在 6 小时验收上限内尽可能多地发现代码实现相对 RFC/设计文档的不一致问题，同时将误报率控制在 50% 以下。默认运行模式应以 `balanced` 为主，目标在 2-4 小时内完成 `f-stack` 基准工程审计，并至少输出 4 个经过复核的高置信 issue。

当前项目已经具备以下基础：

- `references/rfc/` 已保存 23 份 RFC 原文，并由 `manifest.json` 记录下载状态、URL、文件大小和校验信息。
- `docs/RFC_RAG_MULTI_AGENT_PLAN.md` 已描述 RFC-RAG 与多 Agent 检视系统的总体方向。
- 当前 `Reasoner` 只支持一轮工具调用，现有 subagent 更适合作为轻量判定、总结和复核组件，不适合直接无人值守漫游整个大型仓库。
- `f-stack` 的 IPv6 核心审计应优先收敛到 `freebsd/netinet6` 与少量 `lib/ff_*` 适配层，避免对 DPDK、Redis、FreeBSD 全量源码做无差别 LLM 分析。

因此，后续优化应采用“静态候选生成 + RFC 证据召回 + 小证据包 LLM 判定 + 独立 verifier 过滤”的流水线，而不是让 LLM 直接阅读全仓并自由推理。

## 2. 分阶段优化路线

### 阶段 0：基线与观测

先补齐审计过程的可观测性，否则无法判断优化是否真的提升了正确率或缩短了运行时间。

必须记录以下指标：

- 总耗时、各阶段耗时、开始/结束时间。
- LLM 调用次数、失败次数、重试次数、平均耗时。
- token 或上下文长度估算。
- RFC chunk 数、代码候选数、候选 issue 数。
- 进入 `Judge` 的候选数、进入 `Verifier` 的候选数、最终输出 issue 数。
- 被过滤候选的原因：缺 RFC 证据、缺代码证据、证据不匹配、置信度不足、疑似误报。

运行模式建议：

| 模式 | 用途 | 时间目标 | 候选规模 | LLM 并发 |
| --- | --- | --- | --- | --- |
| `fast` | 快速冒烟、调试流程 | 30-60 分钟 | 每主题 8 个候选 | 1-2 |
| `balanced` | 默认验收模式 | 2-4 小时 | 每主题 20 个候选 | 2-4 |
| `deep` | 赛前深度挖掘 | 4-6 小时 | 每主题 40 个候选 | 3-5 |

默认选择 `balanced`，并设置硬性墙钟上限 6 小时。到达时间预算时，系统应停止新增候选，只完成已进入 verifier 的候选复核并生成报告。

### 阶段 1：RFC 语料优化

RFC 语料必须从纯文本升级为可引用、可检索、可复核的结构化证据库。

处理步骤：

1. 逐个读取 `references/rfc/rfc*.txt`，按 RFC 编号、章节标题、段落边界切分。
2. 标注规范强度：`MUST`、`MUST NOT`、`SHOULD`、`SHOULD NOT`、`MAY`、描述性文本。
3. 抽取协议对象和消息类型，例如 Fragment Header、Router Advertisement、Neighbor Solicitation、MLD Query、Flow Label、Hop-by-Hop Options。
4. 为每个 chunk 保留稳定元数据：

```json
{
  "rfc": "RFC 8200",
  "section": "4.5 Fragment Header",
  "line_start": 540,
  "line_end": 566,
  "normative_level": ["MUST", "MUST NOT"],
  "keywords": ["fragment", "overlap", "reassembly"],
  "text": "..."
}
```

索引策略：

- BM25 作为第一优先索引，覆盖 RFC 编号、章节标题、协议术语、MUST/SHOULD 关键词。
- 向量索引用于语义补召回，例如“重叠分片必须丢弃”匹配代码里的 overlap/reassembly 逻辑。
- 检索后统一重排，优先返回规范强度高、章节匹配强、关键词覆盖完整的 chunk。
- 每个候选 issue 默认最多携带 2 个 RFC chunk，避免证据包过大。

### 阶段 2：代码地图与候选生成

代码分析先由静态扫描完成，LLM 不负责全仓找文件。这样可以显著降低运行时间，也能减少幻觉。

代码地图字段建议：

```json
{
  "path": "freebsd/netinet6/frag6.c",
  "language": "c",
  "functions": ["frag6_input", "frag6_slowtimo"],
  "macros": ["IP6_EXTHDR_GET"],
  "keywords": ["fragment", "reassembly", "overlap"],
  "includes": ["netinet6/ip6_var.h"],
  "call_edges": []
}
```

`f-stack` 默认优先扫描范围：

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
- `lib/ff_*` 适配层

主题到代码的关键词矩阵：

| 审计主题 | RFC 侧关键词 | 代码侧关键词/文件 |
| --- | --- | --- |
| IPv6 分片重组 | fragment, reassembly, overlap, offset | `frag6.c`, `ip6_input.c`, `IPPROTO_FRAGMENT` |
| ND 分片限制 | Neighbor Discovery, fragmented packet, RFC 6980 | `nd6*.c`, `icmp6.c`, `frag6.c` |
| RA/RS/NS/NA | Router Advertisement, Solicitation, Prefix Information | `nd6_rtr.c`, `nd6_nbr.c` |
| MLD/MLDv2 | Multicast Listener, Query, Report | `mld6.c`, `in6_mcast.c` |
| Flow Label | flow label, random, zero, forwarding | `ip6_output.c`, `ip6_forward.c`, `in6_pcb.c` |
| 扩展头处理 | extension header, hop-by-hop, destination options | `ip6_input.c`, `dest6.c`, `route6.c` |
| ICMPv6 错误 | Parameter Problem, Packet Too Big, Time Exceeded | `icmp6.c`, `ip6_forward.c` |
| Socket API | IPV6_*, ancillary data, recvmsg, setsockopt | `raw_ip6.c`, `in6_pcb.c`, `udp6_usrreq.c` |

候选生成规则：

- 每个主题先通过关键词和代码地图定位候选文件与函数。
- 每个候选函数截取最小代码片段，通常为函数体或关键分支附近 80-160 行。
- 每个候选必须同时绑定 RFC chunk 和代码片段。
- 缺 RFC 证据或缺代码证据的候选不得进入 LLM 判定。

### 阶段 3：候选 issue 发现

候选 issue 不直接等同于最终 issue，而是给 `Judge` 的证据包。证据包应尽量小、结构稳定、可复核。

候选证据包建议 schema：

```json
{
  "candidate_id": "CAND-0001",
  "topic": "ipv6_fragment_overlap",
  "hypothesis": "代码可能未按 RFC 要求丢弃重叠 IPv6 分片。",
  "spec_refs": [
    {
      "rfc": "RFC 5722",
      "section": "4. Handling Overlapping Fragments",
      "line_start": 120,
      "line_end": 145,
      "text": "..."
    }
  ],
  "code_refs": [
    {
      "path": "freebsd/netinet6/frag6.c",
      "line_start": 300,
      "line_end": 430,
      "symbol": "frag6_input",
      "text": "..."
    }
  ]
}
```

候选主题优先级：

1. IPv6 分片与重叠分片。
2. Neighbor Discovery 对分片包的限制。
3. RA/RS/NS/NA 处理逻辑。
4. MLD/MLDv2 行为。
5. Flow Label 生成、保留和转发。
6. IPv6 扩展头处理顺序与丢弃规则。
7. ICMPv6 错误生成规则。
8. Socket API 行为与 RFC/标准接口差异。

默认 `balanced` 模式最多处理 8 个主题，每主题最多 20 个代码候选。优先级靠前的主题先运行，确保时间不足时仍能覆盖最可能命中已知基准问题的区域。

### 阶段 4：LLM 判定与独立复核

LLM 只处理小证据包，不读取大文件，不自行搜索仓库。

`Judge` 输入：

- 候选 hypothesis。
- 最多 2 个 RFC chunk。
- 最多 2 个代码片段。
- 明确要求判断：一致、不一致、证据不足。

`Judge` 输出：

```json
{
  "candidate_id": "CAND-0001",
  "decision": "inconsistent",
  "confidence": 0.82,
  "reasoning": "...",
  "missing_evidence": [],
  "issue_title": "...",
  "severity": "high"
}
```

`Verifier` 输入：

- 原始候选证据包。
- `Judge` 输出。

`Verifier` 只做三件事：

1. 检查 RFC 证据是否真的支持该规范要求。
2. 检查代码证据是否真的体现了被指认的实现行为。
3. 寻找明显反证或替代路径，过滤误报。

最终分流规则：

- `confidence >= 0.75` 且 verifier 通过：进入主报告的高置信 issue。
- `0.55 <= confidence < 0.75` 或 verifier 认为证据偏弱：进入“待复核候选”，不计入主报告。
- `confidence < 0.55`、证据缺失、证据不匹配、存在明确反证：进入“被过滤候选”。

### 阶段 5：运行时间控制

默认 `balanced` 模式预算：

| 阶段 | 目标耗时 | 上限 |
| --- | --- | --- |
| RFC 解析与索引加载 | 5-15 分钟 | 30 分钟 |
| 代码地图构建 | 10-30 分钟 | 45 分钟 |
| 候选生成 | 20-45 分钟 | 60 分钟 |
| LLM Judge | 60-120 分钟 | 180 分钟 |
| Verifier | 30-75 分钟 | 120 分钟 |
| 报告生成 | 5-15 分钟 | 30 分钟 |

并发策略：

- RFC 解析、BM25 检索、代码静态扫描可以并发执行。
- LLM 判定默认限制为 3 并发，允许配置为 2-4。
- 同一主题内可以并发，不同主题按优先级分批推进，避免低优先级主题挤占时间预算。

缓存策略：

- RFC chunk 与索引缓存到 `workspace/indexes/`。
- 代码地图缓存到 `workspace/audit/code_map.json`。
- 候选证据包缓存到 `workspace/audit/candidates.jsonl`。
- LLM 判定结果按候选证据包 hash 缓存，重复运行只重算变更部分。

超时降级策略：

- 剩余时间不足 90 分钟时，停止生成新候选。
- 剩余时间不足 60 分钟时，只复核 `Judge` 置信度最高的候选。
- 剩余时间不足 30 分钟时，停止 LLM 调用，直接生成已完成结果报告。

## 3. 建议公共接口

后续实现应补充审计专用 CLI，而不是复用交互式 `main.py`：

```powershell
python -m memoli_agent.audit build-index --docs references/rfc --out workspace/indexes
python -m memoli_agent.audit map-code --repo f-stack --out workspace/audit/code_map.json
python -m memoli_agent.audit run --repo f-stack --docs references/rfc --mode balanced --out reports/f-stack-audit.md --json-out reports/f-stack-audit.json
```

建议配置新增：

```toml
[audit]
mode = "balanced"
max_wall_clock_hours = 6
cache_enabled = true

[audit.retrieval]
top_k_bm25 = 8
top_k_vector = 6
rerank_top_k = 6

[audit.candidates]
max_topics = 8
max_code_candidates_per_topic = 20
max_spec_chunks_per_candidate = 2
max_code_snippets_per_candidate = 2

[audit.judge]
min_report_confidence = 0.75
review_confidence_floor = 0.55
max_llm_concurrency = 3
verifier_required = true
```

报告 JSON 建议 schema：

```json
{
  "summary": {
    "mode": "balanced",
    "repo": "f-stack",
    "issue_count": 4,
    "review_candidate_count": 3,
    "filtered_candidate_count": 12,
    "runtime_seconds": 7200
  },
  "issues": [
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
      },
      "runtime_cost": {
        "judge_seconds": 25,
        "verify_seconds": 18
      }
    }
  ]
}
```

Markdown 报告结构：

1. 任务输入与运行模式。
2. RFC 语料与索引状态。
3. 代码扫描范围与候选统计。
4. 高置信 issue 列表。
5. 待复核候选。
6. 被过滤候选摘要。
7. 运行耗时与 LLM 调用统计。

每个高置信 issue 必须包含：

- 问题标题和严重级别。
- RFC 证据：RFC 编号、章节、行号范围、简短摘录。
- 代码证据：文件、函数或符号、行号范围、简短摘录。
- 不一致判断过程。
- verifier 复核结论。
- 修复建议或进一步人工验证建议。

## 4. 验收与回归测试

### RFC 索引测试

- `references/rfc/` 下 23 个 RFC 文件均能解析为 chunk。
- 每个 chunk 具备 RFC 编号、章节、起止行号和文本。
- 查询 `IPv6 overlapping fragments` 能召回 RFC 5722 或 RFC 8200 相关段落。
- 查询 `Neighbor Discovery fragmented packet` 能召回 RFC 6980 或 RFC 4861 相关段落。

### 代码地图测试

- 能识别 `freebsd/netinet6` 下关键 C 文件。
- 能抽取函数名、宏名、include、关键词命中。
- 对 `frag6.c` 查询 `fragment`/`overlap` 能返回相关函数片段。
- 对 `nd6_nbr.c`、`nd6_rtr.c` 查询 `Neighbor Discovery`/`Router Advertisement` 能返回相关候选。

### 证据包测试

- 每个候选 issue 必须同时具备 RFC 行号和代码行号。
- 缺少 RFC 证据或代码证据的候选必须被过滤，不能进入 `Judge`。
- 单个证据包大小应受控，避免超过 LLM 上下文预算。

### 基准运行测试

- `balanced` 模式对 `f-stack` 至少输出 4 个 verifier 通过的高置信 issue。
- 主报告中的 issue 必须能通过证据链人工复核。
- 待复核候选不计入主报告命中数，但保留给人工挖掘。

### 误报控制测试

- 人工抽样复核主报告 issue。
- 目标误报率低于 50%。
- 若误报率偏高，优先提高 `min_report_confidence` 或收紧 verifier 通过条件，而不是盲目减少候选生成。

### 时间测试

- 记录完整运行耗时。
- 默认 `balanced` 模式必须低于 6 小时。
- 目标耗时为 2-4 小时。
- 重复运行应命中缓存，耗时明显低于首次运行。

## 5. 实施优先级

建议按以下顺序推进，确保每一步都能独立带来收益：

1. 增加运行观测和报告统计字段。
2. 建立 RFC chunk 与 BM25 检索，先不接向量索引。
3. 建立 `f-stack` 代码地图和关键词矩阵。
4. 生成结构化候选证据包。
5. 接入 `Judge`，只处理小证据包。
6. 接入 `Verifier`，过滤误报。
7. 增加缓存、时间预算和三档运行模式。
8. 增加向量检索与重排，提升泛化召回。

如果实现时间有限，最小可交付版本应优先完成 1-6。相比直接构建复杂多 Agent，自顶向下的候选证据包流水线更容易在验收中稳定命中，并且更容易解释误报率和运行耗时。

## 6. 明确假设

- 本文档是优化策略，不表示 CLI、索引、候选生成器或审计器已经实现。
- 本策略只新增文档，不修改现有源码。
- 由于当前仓库内未发现题面提到的 `Difference/issues` 目录，策略不依赖已知答案清单，而以 RFC 证据链和代码证据链为核心。
- 后续如接入公司内部算力或模型服务，应保持 OpenAI-compatible provider 可配置，且在审计 CLI 中对缺失模型配置直接失败，避免 EchoProvider 生成无效审计结果。
