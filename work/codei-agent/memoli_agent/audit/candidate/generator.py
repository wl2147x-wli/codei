"""候选 issue 生成。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from memoli_agent.audit.candidate.absence import absence_code_ref, build_absence_refs
from memoli_agent.audit.candidate.context import expand_candidate_context
from memoli_agent.audit.candidate.topics import TOPICS
from memoli_agent.audit.config import AuditMode
from memoli_agent.audit.io import write_jsonl
from memoli_agent.audit.spec.retriever import SpecRetriever


def generate_candidates(
    retriever: SpecRetriever,
    code_map: dict[str, Any],
    mode: AuditMode,
    out: Path,
) -> list[dict[str, Any]]:
    """按审计主题生成候选证据包。"""

    candidates: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    for topic in TOPICS[: mode.max_topics]:
        spec_refs = _compact_spec_refs(_search_spec_refs(retriever, topic))
        if not spec_refs:
            continue
        if _topic_requires_absence(topic):
            absence_refs = build_absence_refs(code_map, topic)
            candidate_no = len(candidates) + 1
            candidate = {
                "candidate_id": f"CAND-{candidate_no:04d}",
                "topic": topic["id"],
                "title": topic["title"],
                "hypothesis": topic["hypothesis"],
                "required_evidence": topic.get("required_evidence", []),
                "optional_capability": topic.get("optional_capability", False),
                "spec_refs": spec_refs,
                "code_refs": [absence_code_ref(absence_refs, topic)],
                "absence_refs": absence_refs,
                "status": "ready_for_judge",
            }
            candidates.append(
                expand_candidate_context(candidate, code_map=code_map, topic=topic)
            )
            continue
        code_refs = _rank_code_refs(code_map, topic)
        for code_ref in code_refs:
            if not code_ref:
                continue
            key = (
                str(topic["id"]),
                str(code_ref.get("path", "")),
                str(code_ref.get("symbol", "")),
            )
            if key in seen:
                continue
            seen.add(key)
            candidate_no = len(candidates) + 1
            candidate = {
                "candidate_id": f"CAND-{candidate_no:04d}",
                "topic": topic["id"],
                "title": topic["title"],
                "hypothesis": topic["hypothesis"],
                "required_evidence": topic.get("required_evidence", []),
                "optional_capability": topic.get("optional_capability", False),
                "spec_refs": spec_refs,
                "code_refs": _augment_code_refs([code_ref], code_map, topic),
                "absence_refs": (
                    build_absence_refs(code_map, topic)
                    if _topic_has_absence_slot(topic)
                    else []
                ),
                "status": "ready_for_judge",
            }
            candidates.append(
                expand_candidate_context(candidate, code_map=code_map, topic=topic)
            )
            if len([c for c in candidates if c["topic"] == topic["id"]]) >= min(
                4, mode.max_code_candidates_per_topic
            ):
                break
    ranked = _rank_candidates(candidates)
    write_jsonl(out, ranked)
    return ranked


def _search_spec_refs(
    retriever: SpecRetriever,
    topic: dict[str, Any],
) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    queries = list(topic.get("spec_queries", []))
    if not queries and topic.get("spec_query"):
        queries.append(str(topic["spec_query"]))
    code_query = " ".join(str(item) for item in topic.get("code_keywords", []))
    if code_query:
        queries.append(code_query)
    for query in queries:
        for chunk in retriever.search(query, top_k=4):
            key = str(chunk.get("id", ""))
            current = merged.get(key)
            if current is None or float(chunk.get("score", 0)) > float(
                current.get("score", 0)
            ):
                merged[key] = chunk
    ranked = sorted(
        merged.values(),
        key=lambda chunk: (
            _spec_boost(chunk),
            float(chunk.get("score", 0)),
        ),
        reverse=True,
    )
    return ranked[:3]


def _compact_spec_refs(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for chunk in chunks:
        refs.append(
            {
                "id": chunk.get("id"),
                "rfc": chunk.get("rfc"),
                "section": chunk.get("section"),
                "section_title": chunk.get("section_title"),
                "line_start": chunk.get("line_start"),
                "line_end": chunk.get("line_end"),
                "normative_level": chunk.get("normative_level", []),
                "message_types": chunk.get("message_types", []),
                "option_types": chunk.get("option_types", []),
                "protocol_keywords": chunk.get("protocol_keywords", []),
                "keywords": chunk.get("keywords", []),
                "text": _trim(str(chunk.get("text", "")), 1800),
            }
        )
    return refs


def _rank_code_refs(code_map: dict[str, Any], topic: dict[str, Any]) -> list[dict[str, Any]]:
    scored: list[tuple[int, dict[str, Any]]] = []
    for file_entry in code_map.get("files", []):
        file_path = str(file_entry.get("path", ""))
        refs = (
            list(file_entry.get("functions", []))
            + list(file_entry.get("declarations", []))
            + list(file_entry.get("file_snippets", []))
        )
        if _topic_requires_absence(topic):
            score = _score_file_absence(file_entry, topic)
            if score > 0:
                scored.append(
                    (
                        score,
                        {
                            "path": file_path,
                            "symbol": "file-level-absence-signal",
                            "line_start": 1,
                            "line_end": file_entry.get("line_count", 1),
                            "keywords": file_entry.get("keywords", []),
                            "text": _trim(_file_summary(file_entry), 3200),
                            "evidence_kind": "absence_signal",
                        },
                    )
                )
            continue
        for ref_item in refs:
            score = _score_code_ref(file_path, ref_item, topic)
            if score < int(topic.get("min_code_score", 4)):
                continue
            ref = {
                "path": file_path,
                "symbol": ref_item.get("symbol"),
                "line_start": ref_item.get("line_start"),
                "line_end": ref_item.get("line_end"),
                "keywords": ref_item.get("keywords", []),
                "text": _trim(str(ref_item.get("text", "")), 3200),
                "evidence_kind": ref_item.get("evidence_kind", "code"),
            }
            scored.append((score, ref))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [ref for _score, ref in scored]


def _score_code_ref(file_path: str, function: dict[str, Any], topic: dict[str, Any]) -> int:
    haystack = " ".join(
        [
            file_path,
            str(function.get("symbol", "")),
            " ".join(function.get("keywords", [])),
            str(function.get("text", ""))[:2000],
        ]
    ).lower()
    score = 0
    for hint in topic.get("path_hints", []):
        if str(hint).lower() in file_path.lower():
            score += 5
    keyword_hits = 0
    for keyword in topic.get("code_keywords", []):
        if str(keyword).lower() in haystack:
            keyword_hits += 1
            score += 2
    for keyword in topic.get("negative_keywords", []):
        if str(keyword).lower() in haystack:
            score -= 1
    return score if keyword_hits > 0 else 0


def _rank_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    order = {"complete": 3, "partial": 2, "incomplete": 1}
    return sorted(
        candidates,
        key=lambda candidate: (
            order.get(str(candidate.get("evidence_completeness", "")), 0),
            len(candidate.get("context_refs", [])),
            len(candidate.get("counter_refs", [])),
        ),
        reverse=True,
    )


def _augment_code_refs(
    primary_refs: list[dict[str, Any]],
    code_map: dict[str, Any],
    topic: dict[str, Any],
) -> list[dict[str, Any]]:
    refs = list(primary_refs)
    seen = {
        (str(ref.get("path")), str(ref.get("symbol")), str(ref.get("line_start")))
        for ref in refs
    }
    slot_keywords = topic.get("evidence_slots", {})
    for _slot_name, keywords in slot_keywords.items():
        best = _best_ref_for_keywords(code_map, topic, keywords)
        if best is None:
            continue
        key = (str(best.get("path")), str(best.get("symbol")), str(best.get("line_start")))
        if key in seen:
            continue
        seen.add(key)
        refs.append(best)
        if len(refs) >= 6:
            break
    return refs


def _best_ref_for_keywords(
    code_map: dict[str, Any],
    topic: dict[str, Any],
    keywords: list[str],
) -> dict[str, Any] | None:
    scored: list[tuple[int, dict[str, Any]]] = []
    for file_entry in code_map.get("files", []):
        file_path = str(file_entry.get("path", ""))
        path_score = 0
        for hint in topic.get("path_hints", []):
            if str(hint).lower() in file_path.lower():
                path_score += 5
        if path_score <= 0 and not any(
            part in file_path for part in ("ff_dpdk", "mld6", "icmp6", "nd6_nbr")
        ):
            continue
        refs = (
            list(file_entry.get("functions", []))
            + list(file_entry.get("declarations", []))
            + list(file_entry.get("file_snippets", []))
        )
        for ref_item in refs:
            haystack = " ".join(
                [
                    file_path,
                    str(ref_item.get("symbol", "")),
                    " ".join(ref_item.get("keywords", [])),
                    str(ref_item.get("text", ""))[:2400],
                ]
            ).lower()
            hits = sum(1 for keyword in keywords if str(keyword).lower() in haystack)
            if hits <= 0:
                continue
            quality = 2 if not str(ref_item.get("symbol", "")).startswith("file-scope:") else 0
            ref = {
                "path": file_path,
                "symbol": ref_item.get("symbol"),
                "line_start": ref_item.get("line_start"),
                "line_end": ref_item.get("line_end"),
                "keywords": ref_item.get("keywords", []),
                "text": _trim(str(ref_item.get("text", "")), 3200),
                "evidence_kind": ref_item.get("evidence_kind", "slot_code"),
            }
            scored.append((path_score + hits * 4 + quality, ref))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def _topic_requires_absence(topic: dict[str, Any]) -> bool:
    return "absence" in topic.get("required_evidence", [])


def _topic_has_absence_slot(topic: dict[str, Any]) -> bool:
    return any("absence" in str(slot) for slot in topic.get("evidence_slots", {}))


def _score_file_absence(file_entry: dict[str, Any], topic: dict[str, Any]) -> int:
    file_path = str(file_entry.get("path", ""))
    score = 0
    for hint in topic.get("path_hints", []):
        if str(hint).lower() in file_path.lower():
            score += 4
    haystack = " ".join(
        [
            file_path,
            " ".join(file_entry.get("keywords", [])),
            " ".join(file_entry.get("macros", [])),
            " ".join(file_entry.get("static_symbols", [])),
        ]
    ).lower()
    if any(str(keyword).lower() in haystack for keyword in topic.get("code_keywords", [])):
        score += 2
    if any(
        str(keyword).lower() in haystack for keyword in topic.get("negative_keywords", [])
    ):
        score -= 6
    return score


def _file_summary(file_entry: dict[str, Any]) -> str:
    return "\n".join(
        [
            f"path: {file_entry.get('path')}",
            f"macros: {', '.join(file_entry.get('macros', [])[:40])}",
            f"static_symbols: {', '.join(file_entry.get('static_symbols', [])[:40])}",
            f"keywords: {', '.join(file_entry.get('keywords', [])[:40])}",
            "This file was selected as an absence/capability signal; verifier must "
            "check whether other files provide the missing protocol behavior.",
        ]
    )


def _spec_boost(chunk: dict[str, Any]) -> float:
    text = " ".join(
        [
            " ".join(chunk.get("normative_level", [])),
            " ".join(chunk.get("protocol_keywords", [])),
            str(chunk.get("text", "")),
        ]
    ).lower()
    boost = 0.0
    for term in ("must", "should", "may"):
        if term in text:
            boost += 0.5
    for action in ("silently discard", "process", "ignore", "send", "receive"):
        if action in text:
            boost += 0.4
    return boost


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n..."
