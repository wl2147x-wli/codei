"""Evidence context expansion for audit candidates."""

from __future__ import annotations

from typing import Any


MAX_CONTEXT_REFS = 8


def expand_candidate_context(
    candidate: dict[str, Any],
    code_map: dict[str, Any],
    topic: dict[str, Any],
) -> dict[str, Any]:
    """Attach related context/counter evidence required by topic slots."""

    code_refs = list(candidate.get("code_refs", []))
    context_refs: list[dict[str, Any]] = []
    counter_refs: list[dict[str, Any]] = []
    slots = topic.get("evidence_slots", {})

    for slot_name, keywords in slots.items():
        refs = _find_slot_refs(code_map, code_refs, keywords, slot_name)
        if slot_name.startswith("counter"):
            counter_refs.extend(refs)
        else:
            context_refs.extend(refs)

    context_refs = _filter_topic_context_refs(
        _dedupe_refs(context_refs, code_refs),
        str(topic.get("id", "")),
    )[:MAX_CONTEXT_REFS]
    counter_refs = _dedupe_refs(counter_refs, code_refs + context_refs)[:MAX_CONTEXT_REFS]

    expanded = dict(candidate)
    expanded["context_refs"] = context_refs
    expanded["counter_refs"] = counter_refs
    absence_refs = list(candidate.get("absence_refs", []))
    expanded["evidence_slots"] = _slot_summary(
        slots,
        code_refs,
        context_refs,
        counter_refs,
        absence_refs,
    )
    expanded["evidence_completeness"] = _evidence_completeness(expanded, topic)
    if expanded["evidence_completeness"] == "incomplete":
        expanded["status"] = "evidence_incomplete"
    return expanded


def _find_slot_refs(
    code_map: dict[str, Any],
    primary_refs: list[dict[str, Any]],
    keywords: list[str],
    slot_name: str,
) -> list[dict[str, Any]]:
    scored: list[tuple[int, dict[str, Any]]] = []
    primary_paths = {str(ref.get("path", "")) for ref in primary_refs}
    for file_entry in code_map.get("files", []):
        path = str(file_entry.get("path", ""))
        path_score = 4 if path in primary_paths else _related_path_score(path, primary_paths)
        if path_score <= 0 and not slot_name.startswith("counter"):
            continue
        refs = _entry_refs(file_entry)
        for ref in refs:
            score = path_score + _keyword_score(ref, keywords) + _ref_quality_score(ref)
            if score <= 0:
                continue
            item = _compact_ref(ref, slot_name)
            item["path"] = path
            scored.append((score, item))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [ref for _score, ref in scored]


def _entry_refs(file_entry: dict[str, Any]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    refs.extend(file_entry.get("functions", []))
    refs.extend(file_entry.get("declarations", []))
    refs.extend(file_entry.get("file_snippets", []))
    for symbol in file_entry.get("static_symbols", []):
        if str(symbol).lower() in {"null", "true", "false"}:
            continue
        refs.append(
            {
                "path": file_entry.get("path"),
                "symbol": f"static:{symbol}",
                "line_start": 1,
                "line_end": file_entry.get("line_count", 1),
                "keywords": [symbol],
                "text": _file_symbol_summary(file_entry, symbol),
            }
        )
    return refs


def _file_symbol_summary(file_entry: dict[str, Any], symbol: str) -> str:
    snippets = [
        ref.get("text", "")
        for ref in file_entry.get("file_snippets", [])
        if symbol.lower() in str(ref.get("text", "")).lower()
    ]
    text = "\n\n".join(snippets[:2])
    if text:
        return text
    return "\n".join(
        [
            f"path: {file_entry.get('path')}",
            f"static symbol: {symbol}",
            f"macros: {', '.join(file_entry.get('macros', [])[:30])}",
            f"keywords: {', '.join(file_entry.get('keywords', [])[:30])}",
        ]
    )


def _related_path_score(path: str, primary_paths: set[str]) -> int:
    for primary in primary_paths:
        primary_dir = primary.rsplit("/", 1)[0] if "/" in primary else ""
        if primary_dir and path.startswith(primary_dir):
            return 2
        if _basename(path).startswith(_basename(primary).split(".")[0]):
            return 2
    if any(part in path for part in ("ff_dpdk", "mld6", "ip_frag", "nd6")):
        return 1
    return 0


def _keyword_score(ref: dict[str, Any], keywords: list[str]) -> int:
    haystack = " ".join(
        [
            str(ref.get("path", "")),
            str(ref.get("symbol", "")),
            " ".join(ref.get("keywords", [])),
            str(ref.get("text", "")),
        ]
    ).lower()
    score = 0
    for keyword in keywords:
        keyword_text = str(keyword).lower()
        if keyword_text in haystack:
            score += 3 if len(keyword_text) > 8 else 2
    return score


def _ref_quality_score(ref: dict[str, Any]) -> int:
    kind = str(ref.get("evidence_kind", ""))
    symbol = str(ref.get("symbol", ""))
    if kind in {"declaration", "macro_definition"}:
        return 4
    if symbol and not symbol.startswith(("file-scope:", "static:")):
        return 3
    if symbol.startswith("file-scope:"):
        return -2
    if symbol.startswith("static:"):
        return -3
    return 0


def _compact_ref(ref: dict[str, Any], slot_name: str) -> dict[str, Any]:
    return {
        "path": ref.get("path"),
        "symbol": ref.get("symbol"),
        "line_start": ref.get("line_start"),
        "line_end": ref.get("line_end"),
        "keywords": ref.get("keywords", []),
        "evidence_kind": slot_name,
        "text": _trim(str(ref.get("text", "")), 2400),
    }


def _dedupe_refs(
    refs: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    seen = {
        (str(ref.get("path")), str(ref.get("symbol")), str(ref.get("line_start")))
        for ref in existing
    }
    deduped: list[dict[str, Any]] = []
    for ref in refs:
        key = (str(ref.get("path")), str(ref.get("symbol")), str(ref.get("line_start")))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(ref)
    return deduped


def _filter_topic_context_refs(refs: list[dict[str, Any]], topic_id: str) -> list[dict[str, Any]]:
    if topic_id != "dhcpv6_capability":
        return refs
    filtered: list[dict[str, Any]] = []
    for ref in refs:
        haystack = " ".join(
            [
                str(ref.get("path", "")),
                str(ref.get("symbol", "")),
                " ".join(str(keyword) for keyword in ref.get("keywords", [])),
                str(ref.get("text", "")),
            ]
        ).lower()
        if any(term in haystack for term in ("dhcp", "dhcp6", "dhcpv6", "udp_port_dhcpv6")):
            filtered.append(ref)
    return filtered


def _slot_summary(
    slots: dict[str, list[str]],
    code_refs: list[dict[str, Any]],
    context_refs: list[dict[str, Any]],
    counter_refs: list[dict[str, Any]],
    absence_refs: list[dict[str, Any]],
) -> dict[str, str]:
    all_refs = code_refs + context_refs + counter_refs + absence_refs
    summary: dict[str, str] = {}
    for slot_name, keywords in slots.items():
        if "absence" in slot_name and absence_refs:
            summary[slot_name] = "absence_supported"
            continue
        summary[slot_name] = "filled" if any(
            _keyword_score(ref, keywords) > 0 for ref in all_refs
        ) else "missing"
    return summary


def _evidence_completeness(candidate: dict[str, Any], topic: dict[str, Any]) -> str:
    required = topic.get("required_evidence", [])
    if "absence" in required:
        return "partial"
    slots = candidate.get("evidence_slots", {})
    if not slots:
        return "partial"
    filled = sum(1 for value in slots.values() if value in {"filled", "absence_supported"})
    if filled == len(slots):
        return "complete"
    if filled >= max(1, len(slots) // 2):
        return "partial"
    return "incomplete"


def _basename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def _trim(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n..."
