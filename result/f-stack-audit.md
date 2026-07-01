# codei-agent 审计报告

## 摘要

- mode: `balanced`
- repo: `..\..\f-stack`
- high confidence issues: 1
- review issues: 6
- merged duplicates: 7
- guard adjusted candidates: 13
- schema conflicts: 0
- guard categories: `{'semantic_downgrade': 8, 'optional_capability': 2, 'false_positive': 3}`
- optional capability issues: 1
- review candidates: 10
- filtered candidates: 9
- evaluated candidates: 33
- skipped candidates: 0

## 高置信 Issue

### ISSUE-001 Proxy NA random delay

- topic: `proxy_na_random_delay`
- issue_type: `normative_violation`
- severity: `medium`
- confidence: `0.8`
- evidence_quality: `partial`
- normative_strength: `MUST`
- optional_capability: `False`

**结论**

代码可能在响应 Proxy Neighbor Solicitation 时立即发送 NA，而未实现 RFC 4861 建议的随机延迟。

**规范要求**

RFC 4861 Section 7.2.8 建议（SHOULD）在响应代理请求时延迟随机时间 0 到 MAX_ANYCAST_DELAY_TIME 秒。

**代码行为**

代码在 nd6_ns_input 中处理代理 NS 后直接发送 NA，未发现任何随机延迟处理。

**规范证据**

- RFC 4861 7.2.8 Proxy Neighbor Advertisements lines 3830-3858
- RFC 2461 7.2.8 Proxy Neighbor Advertisements lines 3680-3714
- RFC 2461 7.2.8 Proxy Neighbor Advertisements..................   65 lines 106-106

**代码证据**

- `freebsd/netinet6/nd6_nbr.c` `ndopts` lines 133-137
- `freebsd/netinet6/nd6_nbr.c` `nd6_ns_input` lines 126-370
- `freebsd/netinet6/nd6_nbr.c` `nd6_na_input` lines 653-959
- `freebsd/netinet6/nd6_nbr.c` `nd6_dad_start` lines 1277-1348
- `freebsd/netinet6/nd6_nbr.c` `nd6_dad_starttimer` lines 1243-1249

**上下文证据**

- `freebsd/netinet6/nd6_nbr.c` `proxydl` lines 132-136 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `ip6bufs` lines 134-138 (proxy_detection_path)
- `freebsd/netinet6/in6.c` `ifa2ia6` lines 179-183 (proxy_detection_path)
- `freebsd/netinet6/in6.c` `et` lines 2714-2718 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `SDL` lines 77-81 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `dadq` lines 79-83 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `dad_enhanced` lines 99-103 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `V_dad_enhanced` lines 100-104 (proxy_detection_path)

**Absence Evidence**

- `repository-scoped-search` `proxy_na_random_delay:absence-summary` searched=5 hits=6 protocol_hits=6

**证据槽位**

- `proxy_detection_path`: filled
- `na_send_path`: filled
- `delay_or_unsolicited_path`: filled
- `absence_summary`: absence_supported

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=issue, adjusted_final=issue

**判断过程**

提供的代码片段和 absence 搜索均未显示随机延迟实现，与 SHOULD 要求不一致。

**Verifier**

代码片段未显示随机延迟，absence搜索未找到相关实现。Judge结论合理，但缺失完整NA发送路径的代码，confidence略降。无反证。

**反证检查**

未发现反证。

## 中高置信待复核 Issue

### REVIEW-001 Neighbor Discovery option parsing

- topic: `nd_option_parsing`
- issue_type: `normative_violation`
- severity: `medium`
- confidence: `1.0`
- evidence_quality: `complete`
- normative_strength: `MUST`
- optional_capability: `False`

**结论**

代码可能对合法 Neighbor Discovery options 施加非规范的解析上限或丢弃策略。

**规范要求**

根据 RFC 3122 和 RFC 4861，ND 消息中的选项必须逐个处理；规范要求所有包含的选项（包括未识别的选项）必须被忽略或处理，但未规定选项数量上限。具体地，RFC 3122 第 4.3.1 节要求所有包含的选项长度大于 0，未知选项必须忽略；RFC 4861 第 4.6.2 节对前缀信息选项也有类似处理要求。规范未授权实现施加任意上限。

**代码行为**

在 FreeBSD nd6.c 的 nd6_options 函数中，循环解析选项时使用硬编码的 nd6_maxndopt = 10 限制（defined at line 121-125）。当循环计数 i 超过 V_nd6_maxndopt 时，函数停止解析（break at line 530）并递增 icp6s_nd_toomanyopt 统计计数器。这意味着包含超过 10 个选项的合法 ND 消息将只处理前 10 个（或前 10 次循环），后续选项被静默忽略。

**规范证据**

- RFC 3122 4.3.1 Validation of Inverse Neighbor Discovery Solicitations lines 540-589
- RFC 3122 4.3.2 Validation of Inverse Neighbor Discovery Advertisements lines 591-640
- RFC 4861 4.6.2 Prefix Information lines 1723-1739

**代码证据**

- `freebsd/netinet6/nd6.c` `V_nd6_gctimer` lines 118-122
- `freebsd/netinet6/nd6.c` `nd6_maxndopt` lines 121-125
- `freebsd/netinet6/nd6.c` `nd6_options` lines 452-534

**上下文证据**

- `freebsd/netinet6/nd6.c` `nd6_maxqueuelen` lines 123-127 (constant_definition)
- `freebsd/netinet6/nd6.c` `V_nd6_maxndopt` lines 125-129 (constant_definition)
- `freebsd/netinet6/nd6.c` `nd6_prune` lines 92-96 (constant_definition)
- `freebsd/netinet6/nd6.c` `V_nd6_prune` lines 93-97 (constant_definition)
- `freebsd/netinet6/nd6.c` `nd6_delay` lines 98-102 (constant_definition)
- `freebsd/netinet6/nd6.c` `V_nd6_delay` lines 99-103 (constant_definition)
- `freebsd/netinet6/nd6.c` `nd6_umaxtries` lines 104-108 (constant_definition)
- `freebsd/netinet6/nd6.c` `V_nd6_umaxtries` lines 105-109 (constant_definition)

**证据槽位**

- `constant_definition`: filled
- `enforcement_branch`: filled
- `affected_option`: filled

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=review_issue, adjusted_final=review_issue

**判断过程**

规范未定义选项数量上限，而代码强制限制最多解析 10 个选项。这种限制可能导致有效消息中的选项被丢弃，与规范中要求处理所有选项（或忽略不识别选项但不应静默丢弃）的意图相悖。

**Verifier**

代码在 nd6_options 中限制选项数量为10，规范未明确要求数量上限。但是规范要求处理所有已知选项，而限制可能导致合法消息中后续已知选项被忽略。该限制可能是合理的防御措施，但严格来说与规范意图不一致，存在争议。

**反证检查**

nd6_maxndopt 可通过 sysctl 调整，但默认值10仍为限制。注释 'preventing too many loops' 说明是防御性限制，并非故意违反规范。

### REVIEW-002 Neighbor Discovery fragmented packet handling

- topic: `nd_fragmented_packet`
- issue_type: `normative_violation`
- severity: `none`
- confidence: `1.0`
- evidence_quality: `complete`
- normative_strength: `MUST`
- optional_capability: `False`

**结论**

代码可能接受了 RFC 禁止的分片 Neighbor Discovery 报文。

**规范要求**

RFC 6980 Section 5 规定节点必须默默忽略包含 IPv6 Fragmentation Header 的 Neighbor Solicitation、Neighbor Advertisement、Router Solicitation、Router Advertisement 和 Redirect 消息。

**代码行为**

代码在 nd6_rs_input、nd6_ns_input、nd6_na_input、nd6_ra_input 和 icmp6_redirect_input 中均检查 M_FRAGMENTED 标志，并在发现分片时直接跳转到 freeit 释放 mbuf，实现丢弃。

**规范证据**

- RFC 3122 4.3.1 Validation of Inverse Neighbor Discovery Solicitations lines 540-589
- RFC 3122 4.3.2 Validation of Inverse Neighbor Discovery Advertisements lines 591-640
- RFC 6980 5 Specification lines 315-371

**代码证据**

- `freebsd/netinet6/nd6_rtr.c` `nd6_rs_input` lines 158-245
- `freebsd/netinet6/icmp6.c` `icmp6_redirect_input` lines 2161-2360
- `freebsd/netinet6/nd6_nbr.c` `nd6_ns_input` lines 126-370

**上下文证据**

- `freebsd/netinet6/nd6_nbr.c` `nd6_na_input` lines 653-959 (fragment_check)
- `freebsd/netinet6/nd6_rtr.c` `nd6_ra_input` lines 358-609 (fragment_check)
- `freebsd/netinet6/icmp6.c` `icmp6_error` lines 267-401 (fragment_check)
- `freebsd/netinet6/icmp6.c` `icmp6_input` lines 450-918 (fragment_check)
- `freebsd/netinet6/icmp6.c` `icmp6_notify_error` lines 920-1132 (fragment_check)
- `freebsd/netinet6/frag6.c` `ip6_deletefraghdr` lines 271-289 (fragment_check)
- `freebsd/netinet6/icmp6.c` `MBUF_PRIVATE` lines 62-66 (fragment_check)
- `freebsd/netinet6/icmp6.c` `icmp6_rediraccept` lines 123-127 (fragment_check)

**证据槽位**

- `fragment_check`: filled
- `message_handlers`: filled

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=review_issue, adjusted_final=review_issue

**判断过程**

未发现任何接受分片 ND 报文的代码路径，实现与规范完全一致。

**Verifier**

Judge结论的decision字段与mismatch_reason矛盾：decision为'inconsistent'（不一致），但mismatch_reason明确指出实现与规范完全一致。实际代码证据（fragment_check槽位）显示所有ND消息处理函数均检查M_FRAGMENTED并丢弃分片，无任何接受分片的路径。因此Judge结论是误报。

**反证检查**

无反证；Judge的decision字段错误本身就是反证。

### REVIEW-003 MLD packet routing through KNI

- topic: `mld_kni_routing`
- issue_type: `routing_behavior_review`
- severity: `medium`
- confidence: `0.95`
- evidence_quality: `complete`
- normative_strength: `MUST`
- optional_capability: `False`

**结论**

代码可能把 MLD/ICMPv6 control traffic 路由到 KNI，导致协议栈自身无法处理。

**规范要求**

RFC 3810 Section 5 要求 MLDv2 消息必须以链路本地源地址、Hop Limit 1 和 IPv6 Router Alert 选项发送，路由器必须检查这些消息。

**代码行为**

在 `protocol_filter`（lib/ff_dpdk_if.c:1543-1593）中，对于以太网多播地址（`rte_is_multicast_ether_addr`）直接返回 `FILTER_MULTI`，不进入 IPv6 协议过滤。随后通过 `ff_kni_enqueue`（lib/ff_dpdk_kni.c:502-535）将包送入 KNI 环，并受 console_packets 速率限制（可能丢弃）。`protocol_filter_icmp6`（lib/ff_dpdk_kni.c:281-294）仅处理 ND 消息，MLD 消息返回 `FILTER_UNKNOWN`。内核 `mld_input`（freebsd/netinet6/mld6.c:1218-1290）仅在包通过 KNI 进入内核后才可能被调用。

**规范证据**

- RFC 3810 5 Message Formats lines 733-779
- RFC 3542 3.2 ICMPv6 Type Filtering lines 1053-1108
- RFC 2710 5 Node State Transition Diagram lines 496-552

**代码证据**

- `freebsd/netinet6/mld6.c` `mld_v1_transmit_report` lines 1771-1843
- `lib/ff_dpdk_if.c` `protocol_filter` lines 1543-1593
- `lib/ff_dpdk_kni.c` `protocol_filter_icmp6` lines 281-294
- `lib/ff_dpdk_kni.c` `ff_kni_enqueue` lines 502-535
- `freebsd/netinet6/mld6.c` `mld_input` lines 1218-1290

**上下文证据**

- `lib/ff_dpdk_kni.c` `ff_kni_proto_filter` lines 370-374 (dispatch_path)
- `lib/ff_dpdk_kni.c` `proto` lines 298-302 (dispatch_path)
- `lib/ff_dpdk_kni.c` `protocol_filter_ip` lines 297-368 (dispatch_path)
- `lib/ff_dpdk_kni.c` `protocol_filter_l4` lines 196-204 (dispatch_path)
- `lib/ff_dpdk_kni.c` `protocol_filter_tcp` lines 206-216 (dispatch_path)
- `lib/ff_dpdk_kni.c` `protocol_filter_udp` lines 218-228 (dispatch_path)
- `freebsd/netinet6/mld6.c` `KTR_MLD` lines 98-102 (dispatch_path)
- `freebsd/netinet6/mld6.c` `mld_mtx` lines 192-196 (dispatch_path)

**证据槽位**

- `dispatch_path`: filled
- `icmp6_filter_path`: filled
- `interface_path`: filled
- `stack_handler`: filled

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=review_issue, adjusted_final=review_issue

**判断过程**

MLD 包被直接路由到 KNI 而非由 FreeBSD 内核 MLD 处理程序直接处理，且可能因速率限制被丢弃，导致协议栈无法按规范处理所有 MLD 消息。

**Verifier**

代码中 protocol_filter 将多播以太网包返回 FILTER_MULTI，注释明确说明 'Multicast protocol ... is forwarded to kni'。但该路径是否导致 MLD 包无法被 FreeBSD 内核协议栈处理存在争议：包经 KNI 环进入内核后仍可能由 mld_input 处理，且速率限制为配置问题而非架构缺陷。RFC 3810 要求路由器检查 MLD 消息，但未规定内部处理路径。静态证据不足以证明必然违反规范，需人工复核设计意图和实际流量路径。

**反证检查**

协议注释指出多播包转发到 KNI 是设计行为；KNI 环最终将包交付内核网络栈，mld_input 仍可能被调用。

### REVIEW-004 IPv6 Fragment Header chain walk

- topic: `ipv6_fragment_header_walk`
- issue_type: `normative_violation`
- severity: `medium`
- confidence: `0.9`
- evidence_quality: `complete`
- normative_strength: `MUST`
- optional_capability: `False`

**结论**

代码可能只检查固定 IPv6 header 后的第一个扩展头，而未遍历完整扩展头链。

**规范要求**

RFC 8200 要求 IPv6节点必须接受并处理任意顺序和任意次数的扩展头。

**代码行为**

DPDK 中的 rte_ipv6_frag_get_ipv6_fragment_header 只检查第一个扩展头（IPv6头之后的第一个），没有遍历扩展头链；FreeBSD 代码中存在遍历链的路径，但 DPDK 在片段处理中假设没有其他扩展头。

**规范证据**

- RFC 2460 4.1 Extension Header Order lines 387-440
- RFC 8200 4.1 Extension Header Order lines 520-574
- RFC 2460 4 IPv6 Extension Headers lines 292-336

**代码证据**

- `dpdk/lib/ip_frag/rte_ipv6_fragmentation.c` `file-scope:23` lines 23-32
- `dpdk/lib/ip_frag/rte_ip_frag.h` `rte_ipv6_frag_get_ipv6_fragment_header` lines 142-150
- `freebsd/netinet6/icmp6.c` `icmp6_input` lines 450-918
- `freebsd/netinet6/icmp6.c` `icmp6_notify_error` lines 920-1132

**上下文证据**

- `dpdk/lib/ip_frag/rte_ip_frag.h` `_RTE_IP_FRAG_H_` lines 4-8 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `rte_mbuf` lines 26-30 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `RTE_IP_FRAG_DEATH_ROW_LEN` lines 29-33 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `RTE_IP_FRAG_DEATH_ROW_MBUF_LEN` lines 32-36 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `cnt` lines 37-41 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `IP_FRAG_DEATH_ROW_LEN` lines 296-300 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `IP_FRAG_DEATH_ROW_MBUF_LEN` lines 298-302 (helper_definition)
- `dpdk/lib/ip_frag/rte_ip_frag.h` `ipv6_extension_fragment` lines 300-304 (helper_definition)

**候选反证/替代路径**

- `dpdk/lib/ip_frag/rte_ipv6_reassembly.c` `ipv6_frag_reassemble` lines 31-113 (counter_path)
- `freebsd/netinet6/ip6_input.c` `ip6_savecontrol` lines 1412-1579 (counter_path)
- `freebsd/netinet6/icmp6.c` `ni6_nametodns` lines 1501-1588 (counter_path)
- `freebsd/netinet6/icmp6.c` `icmp6_rip6_input` lines 1901-1998 (counter_path)
- `freebsd/netinet6/icmp6.c` `icmp6_reflect` lines 2004-2145 (counter_path)
- `dpdk/lib/ip_frag/rte_ipv6_fragmentation.c` `i` lines 38-42 (counter_path)
- `dpdk/lib/ip_frag/rte_ipv6_fragmentation.c` `more_out_segs` lines 112-116 (counter_path)
- `dpdk/lib/ip_frag/rte_ipv6_fragmentation.c` `len` lines 133-137 (counter_path)

**证据槽位**

- `helper_definition`: filled
- `helper_comment`: filled
- `caller_context`: filled
- `counter_path`: filled

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=review_issue, adjusted_final=review_issue

**判断过程**

DPDK 实现未按照 RFC 要求遍历扩展头链，仅检查第一个扩展头，导致无法正确处理位于 Fragment Header 之前的其他扩展头。

**Verifier**

规范要求 IPv6 节点必须接受任意顺序的扩展头，但 DPDK 的 rte_ipv6_frag_get_ipv6_fragment_header 仅检查第一个扩展头，且 ipv6_frag_reassemble 注释明确不支持其他头。然而 DPDK ip_frag 库并非完整 IPv6 节点实现，该限制可能通过上层处理弥补，存在 RFC 解释和影响范围争议，需人工评审。

**反证检查**

- DPDK 代码注释 'we currently don't support other headers' 表明这是设计限制而非疏忽
- 规范要求的是完整节点行为，库函数可能只负责特定子功能，用户可自行遍历扩展头链

### REVIEW-005 DHCPv6 protocol capability

- topic: `dhcpv6_capability`
- issue_type: `scope_dependent_feature_gap`
- severity: `medium`
- confidence: `0.95`
- evidence_quality: `partial`
- normative_strength: `scope_dependent_feature_gap`
- optional_capability: `False`

**结论**

仓库扫描范围内未发现 DHCPv6 client/server capability，需要确认产品范围是否要求内置支持。

**规范要求**

RFC 8415 定义 DHCPv6 client/server 配置交换能力；当前仓库范围内未发现对应实现。

**代码行为**

代码中未发现任何 DHCPv6 协议实现（dhcp6c/dhcp6s 等）；仅存在 incidental 的术语引用（如 icmp6.c 中的 DHCPv6 注释），无完整的 Solicit、Advertise、Request、Reply 等消息处理逻辑。

**规范证据**

- RFC 3315 17.2.2 Creation and Transmission of Advertise Messages lines 2039-2086
- RFC 8415 18 DHCP Configuration Exchanges lines 2877-2923
- RFC 6106 10.2 Informative References lines 880-936

**代码证据**

- `repository-scoped-search` `dhcpv6_capability:absence-summary` lines 1-1

**Absence Evidence**

- `repository-scoped-search` `dhcpv6_capability:absence-summary` searched=16 hits=22 protocol_hits=12

**候选反证/替代路径**

- `freebsd/netinet6/in6_var.h` `ifs6_in_routersolicit` lines 221-225 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_in_routeradvert` lines 223-227 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_in_neighborsolicit` lines 225-229 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_in_neighboradvert` lines 227-231 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_out_routersolicit` lines 259-263 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_out_routeradvert` lines 261-265 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_out_neighborsolicit` lines 263-267 (counter_path)
- `freebsd/netinet6/in6_var.h` `ifs6_out_neighboradvert` lines 265-269 (counter_path)

**证据槽位**

- `capability_search`: filled
- `absence_summary`: absence_supported
- `counter_path`: filled

**ConsistencyGuard**

- triggered=False, schema_conflict=False, original_final=review_issue, adjusted_final=review_issue

**判断过程**

这是范围相关的 feature gap：静态 absence evidence 支持仓库内缺少 DHCPv6 能力，但是否必须内置仍取决于产品边界和外部组件假设。

**Verifier**

仓库核心路径未发现DHCPv6实现，但产品可能依赖外部用户空间程序实现DHCPv6，规范不一致可能不适用于内核栈。需要人工判断产品范围。

**反证检查**

仓库中未扫描的目录如freebsd/contrib可能包含外部DHCPv6实现，且产品整体可能依赖外部守护进程。该absence只覆盖核心路径，不足以证明产品缺乏DHCPv6能力。

### REVIEW-006 Proxy NA unsolicited advertisement

- topic: `proxy_na_unsolicited`
- issue_type: `optional_capability_gap`
- severity: `low`
- confidence: `0.8`
- evidence_quality: `partial`
- normative_strength: `MAY`
- optional_capability: `True`

**结论**

代码可能未利用 RFC 4861 允许的 unsolicited NA 来通告 proxy 服务状态变化。

**规范要求**

RFC 4861 §7.2.8 允许（MAY）proxy 发送 unsolicited NA，但非强制要求。

**代码行为**

根据 absence_refs 搜索，freebsd/netinet6 路径下未发现发送 unsolicited proxy NA 的具体实现，仅存在 incidental 引用。

**规范证据**

- RFC 2461 7.2.8 Proxy Neighbor Advertisements lines 3680-3714
- RFC 4861 7.2.8 Proxy Neighbor Advertisements lines 3830-3858
- RFC 4861 7.2.6 Sending Unsolicited Neighbor Advertisements lines 3737-3780

**代码证据**

- `freebsd/netinet6/nd6_nbr.c` `nd6_ns_input` lines 126-370
- `freebsd/netinet6/nd6_nbr.c` `nd6_na_input` lines 653-959
- `freebsd/netinet6/mld6.c` `dst` lines 645-649

**上下文证据**

- `freebsd/netinet6/nd6_nbr.c` `proxydl` lines 132-136 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `ndopts` lines 133-137 (proxy_detection_path)
- `freebsd/netinet6/nd6_nbr.c` `ip6bufs` lines 134-138 (proxy_detection_path)
- `freebsd/netinet6/in6.c` `ifa2ia6` lines 179-183 (proxy_detection_path)
- `freebsd/netinet6/in6.c` `et` lines 2714-2718 (proxy_detection_path)
- `freebsd/netinet6/mld6.c` `KTR_MLD` lines 98-102 (proxy_detection_path)
- `freebsd/netinet6/mld6.c` `mld_mtx` lines 192-196 (proxy_detection_path)
- `freebsd/netinet6/mld6.c` `MLD_EMBEDSCOPE` lines 195-199 (proxy_detection_path)

**Absence Evidence**

- `repository-scoped-search` `proxy_na_unsolicited:absence-summary` searched=5 hits=5 protocol_hits=5

**证据槽位**

- `proxy_detection_path`: filled
- `na_send_path`: filled
- `delay_or_unsolicited_path`: filled
- `absence_summary`: absence_supported

**ConsistencyGuard**

- triggered=True, schema_conflict=False, original_final=review, adjusted_final=review_issue
- reason: optional MAY capability omitted; reported as informational review only

**判断过程**

规范使用 MAY，不实现此可选功能不违反规范，代码未提供 unsolicited proxy NA 是允许的。

**Verifier**

Judge conclusion is correct: the specification uses MAY, and the absence of unsolicited proxy NA implementation in the scoped repository is not a violation. No false positives or counter-evidence found.

**反证检查**

未发现反证。

## Golden 回归评估

- matched: 6/6
- recall: 1.0
- potential false positives: 1

**命中标准答案**

- GOLDEN-001 `ND 10-Option Limit` -> REVIEW-001 `Neighbor Discovery option parsing`
- GOLDEN-002 `Proxy NA — No Random Delay` -> ISSUE-001 `Proxy NA random delay`
- GOLDEN-003 `Proxy NA — No Unsolicited NA` -> REVIEW-006 `Proxy NA unsolicited advertisement`
- GOLDEN-004 `Fragment Chain Not Walked` -> REVIEW-004 `IPv6 Fragment Header chain walk`
- GOLDEN-005 `No DHCPv6 Support` -> REVIEW-005 `DHCPv6 protocol capability`
- GOLDEN-006 `MLD Misrouted via KNI` -> REVIEW-003 `MLD packet routing through KNI`

## 语义冲突/降级候选

- `CAND-0013` IPv6 Fragment Header chain walk issue -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0033` IPv6 extension header processing review -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0001` Neighbor Discovery option parsing review_issue -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0002` Neighbor Discovery option parsing review_issue -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0009` Proxy NA unsolicited advertisement review -> review_issue: optional_capability / optional MAY capability omitted; reported as informational review only
- `CAND-0010` Proxy NA unsolicited advertisement review -> review_issue: optional_capability / optional MAY capability omitted; reported as informational review only
- `CAND-0011` Proxy NA unsolicited advertisement review -> filtered: false_positive / verifier or judge text explicitly marks the claim as false positive
- `CAND-0012` Proxy NA unsolicited advertisement review -> filtered: false_positive / verifier or judge text explicitly marks the claim as false positive
- `CAND-0021` MLD packet routing through KNI review_issue -> filtered: false_positive / verifier or judge text explicitly marks the claim as false positive
- `CAND-0022` Neighbor Discovery fragmented packet handling issue -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0023` Neighbor Discovery fragmented packet handling issue -> review: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0026` IPv6 overlapping fragment handling filtered -> filtered: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established
- `CAND-0029` IPv6 overlapping fragment handling filtered -> filtered: semantic_downgrade / verifier or judge text says the implementation is compliant or the hypothesis is not established

## 待复核候选

- `CAND-0013` IPv6 Fragment Header chain walk (inconsistent, confidence=0.85)
- `CAND-0014` IPv6 Fragment Header chain walk (consistent, confidence=0.8)
- `CAND-0030` IPv6 extension header processing (insufficient_evidence, confidence=0.6)
- `CAND-0032` IPv6 extension header processing (consistent, confidence=0.95)
- `CAND-0033` IPv6 extension header processing (insufficient_evidence, confidence=0.8)
- `CAND-0001` Neighbor Discovery option parsing (inconsistent, confidence=0.85)
- `CAND-0002` Neighbor Discovery option parsing (inconsistent, confidence=0.9)
- `CAND-0022` Neighbor Discovery fragmented packet handling (inconsistent, confidence=1.0)
- `CAND-0023` Neighbor Discovery fragmented packet handling (inconsistent, confidence=1.0)
- `CAND-0024` Neighbor Discovery fragmented packet handling (consistent, confidence=1.0)

## 被过滤候选

- `CAND-0031` IPv6 extension header processing (insufficient_evidence)
- `CAND-0005` Proxy NA random delay (insufficient_evidence)
- `CAND-0011` Proxy NA unsolicited advertisement (consistent)
- `CAND-0012` Proxy NA unsolicited advertisement (consistent)
- `CAND-0021` MLD packet routing through KNI (inconsistent)
- `CAND-0026` IPv6 overlapping fragment handling (insufficient_evidence)
- `CAND-0027` IPv6 overlapping fragment handling (insufficient_evidence)
- `CAND-0028` IPv6 overlapping fragment handling (insufficient_evidence)
- `CAND-0029` IPv6 overlapping fragment handling (insufficient_evidence)
