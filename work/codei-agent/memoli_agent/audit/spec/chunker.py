"""RFC/Markdown 规范文档切分。"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from memoli_agent.audit.io import write_json, write_jsonl


_SECTION_RE = re.compile(r"^\s*(\d+(?:\.\d+)*\.?)\s+([A-Z][^\n]{2,100})\s*$")
_RFC_RE = re.compile(r"rfc(\d+)", re.IGNORECASE)
_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9_\-]*")
_NORMATIVE_TERMS = ("MUST NOT", "SHOULD NOT", "MUST", "SHOULD", "MAY")
_PROTOCOL_TERMS = (
    "Neighbor Discovery",
    "Router Advertisement",
    "Router Solicitation",
    "Neighbor Advertisement",
    "Neighbor Solicitation",
    "Prefix Information",
    "Fragment Header",
    "extension header",
    "DHCPv6",
    "MLD",
    "Multicast Listener Discovery",
    "ICMPv6",
)
_MESSAGE_TYPE_RE = re.compile(
    r"\b(?:Router|Neighbor|Multicast Listener|DHCPv6)?\s*"
    r"(?:Solicitation|Advertisement|Query|Report|Done|Reply|Request|Solicit|Advertise)\b",
    re.IGNORECASE,
)
_OPTION_TYPE_RE = re.compile(
    r"\b(?:Prefix Information|MTU|Route Information|RDNSS|DNSSL|Source Link-Layer Address|"
    r"Target Link-Layer Address|Fragment Header|Hop-by-Hop Options|Destination Options)\b",
    re.IGNORECASE,
)
_STOPWORDS = {
    "the",
    "and",
    "for",
    "that",
    "with",
    "this",
    "from",
    "are",
    "shall",
    "must",
    "should",
    "may",
    "not",
    "section",
    "rfc",
}


def build_spec_index(docs: Path, out_dir: Path) -> list[dict[str, Any]]:
    """解析规范文档并写入 chunk 索引。"""

    files = _collect_doc_files(docs)
    chunks: list[dict[str, Any]] = []
    for path in files:
        chunks.extend(chunk_file(path))

    out_dir.mkdir(parents=True, exist_ok=True)
    write_jsonl(out_dir / "spec_chunks.jsonl", chunks)
    write_json(
        out_dir / "spec_index.json",
        {
            "schema_version": 2,
            "chunk_count": len(chunks),
            "source_count": len(files),
            "sources": [str(path) for path in files],
        },
    )
    return chunks


def chunk_file(path: Path, max_chars: int = 2200) -> list[dict[str, Any]]:
    """把单个规范文件切成带行号的 chunk。"""

    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    rfc_name = _rfc_name(path)
    section = "preamble"
    chunks: list[dict[str, Any]] = []
    buffer: list[str] = []
    start_line = 1
    last_content_line = 1

    for line_no, line in enumerate(lines, start=1):
        heading = _detect_section(line)
        if heading is not None:
            if buffer:
                chunks.append(
                    _make_chunk(path, rfc_name, section, start_line, last_content_line, buffer)
                )
                buffer = []
            section = heading
            start_line = line_no

        if line.strip():
            if not buffer:
                start_line = line_no
            buffer.append(line.rstrip())
            last_content_line = line_no
        elif buffer and sum(len(item) + 1 for item in buffer) >= max_chars:
            chunks.append(
                _make_chunk(path, rfc_name, section, start_line, last_content_line, buffer)
            )
            buffer = []

        if buffer and sum(len(item) + 1 for item in buffer) >= max_chars:
            chunks.append(
                _make_chunk(path, rfc_name, section, start_line, last_content_line, buffer)
            )
            buffer = []

    if buffer:
        chunks.append(
            _make_chunk(path, rfc_name, section, start_line, last_content_line, buffer)
        )
    return chunks


def tokenize(text: str) -> list[str]:
    """规范化分词。"""

    return [token.lower() for token in _TOKEN_RE.findall(text)]


def _collect_doc_files(docs: Path) -> list[Path]:
    if docs.is_file():
        return [docs]
    return sorted(
        path
        for path in docs.rglob("*")
        if path.suffix.lower() in {".txt", ".md"} and path.is_file()
    )


def _rfc_name(path: Path) -> str:
    match = _RFC_RE.search(path.stem)
    if match:
        return f"RFC {match.group(1)}"
    return path.stem


def _detect_section(line: str) -> str | None:
    match = _SECTION_RE.match(line)
    if match is None:
        return None
    return f"{match.group(1).rstrip('.')} {match.group(2).strip()}"


def _make_chunk(
    path: Path,
    rfc_name: str,
    section: str,
    start_line: int,
    end_line: int,
    lines: list[str],
) -> dict[str, Any]:
    text = "\n".join(lines).strip()
    chunk_id = _chunk_id(rfc_name, section, start_line, end_line, text)
    return {
        "id": chunk_id,
        "source": str(path),
        "rfc": rfc_name,
        "section": section,
        "section_title": _section_title(section),
        "line_start": start_line,
        "line_end": end_line,
        "normative_level": _normative_terms(text),
        "message_types": _message_types(text),
        "option_types": _option_types(text),
        "protocol_keywords": _protocol_keywords(text),
        "keywords": _keywords(text),
        "text": text,
    }


def _chunk_id(rfc_name: str, section: str, start_line: int, end_line: int, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:8]
    clean_rfc = re.sub(r"\W+", "", rfc_name)
    clean_section = re.sub(r"\W+", "-", section).strip("-")[:40] or "section"
    return f"{clean_rfc}-{clean_section}-{start_line:04d}-{end_line:04d}-{digest}"


def _normative_terms(text: str) -> list[str]:
    upper = text.upper()
    return [term for term in _NORMATIVE_TERMS if term in upper]


def _section_title(section: str) -> str:
    return re.sub(r"^\d+(?:\.\d+)*\s*", "", section).strip()


def _message_types(text: str) -> list[str]:
    return sorted(set(match.group(0).strip() for match in _MESSAGE_TYPE_RE.finditer(text)))


def _option_types(text: str) -> list[str]:
    return sorted(set(match.group(0).strip() for match in _OPTION_TYPE_RE.finditer(text)))


def _protocol_keywords(text: str) -> list[str]:
    lowered = text.lower()
    return sorted({term for term in _PROTOCOL_TERMS if term.lower() in lowered})


def _keywords(text: str, limit: int = 12) -> list[str]:
    counts: dict[str, int] = {}
    for token in tokenize(text):
        if token in _STOPWORDS or len(token) < 3:
            continue
        counts[token] = counts.get(token, 0) + 1
    return [
        token
        for token, _count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[
            :limit
        ]
    ]
