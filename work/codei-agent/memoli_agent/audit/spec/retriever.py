"""轻量 BM25 规范检索。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from memoli_agent.audit.io import read_jsonl
from memoli_agent.audit.spec.chunker import tokenize


@dataclass(slots=True)
class SpecRetriever:
    """基于 chunk 文本和关键词的 BM25 检索器。"""

    chunks: list[dict[str, Any]]
    documents: list[list[str]]
    idf: dict[str, float]
    avgdl: float

    @classmethod
    def from_chunks(cls, chunks: list[dict[str, Any]]) -> "SpecRetriever":
        documents = [
            tokenize(
                " ".join(
                    [
                        str(chunk.get("rfc", "")),
                        str(chunk.get("section", "")),
                        str(chunk.get("section_title", "")),
                        " ".join(chunk.get("keywords", [])),
                        " ".join(chunk.get("normative_level", [])),
                        " ".join(chunk.get("message_types", [])),
                        " ".join(chunk.get("option_types", [])),
                        " ".join(chunk.get("protocol_keywords", [])),
                        str(chunk.get("text", "")),
                    ]
                )
            )
            for chunk in chunks
        ]
        idf = _idf(documents)
        avgdl = sum(len(doc) for doc in documents) / max(1, len(documents))
        return cls(chunks=chunks, documents=documents, idf=idf, avgdl=avgdl)

    @classmethod
    def from_index_dir(cls, index_dir: Path) -> "SpecRetriever":
        return cls.from_chunks(read_jsonl(index_dir / "spec_chunks.jsonl"))

    def search(self, query: str, top_k: int = 8) -> list[dict[str, Any]]:
        """返回 top_k 个 chunk。"""

        query_terms = tokenize(query)
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk, doc in zip(self.chunks, self.documents, strict=False):
            score = _bm25(query_terms, doc, self.idf, self.avgdl)
            score += _metadata_boost(query_terms, chunk)
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, chunk in scored[:top_k]:
            item = dict(chunk)
            item["score"] = round(score, 4)
            results.append(item)
        return results


def _idf(documents: list[list[str]]) -> dict[str, float]:
    doc_count = max(1, len(documents))
    frequencies: dict[str, int] = {}
    for doc in documents:
        for term in set(doc):
            frequencies[term] = frequencies.get(term, 0) + 1
    return {
        term: math.log(1 + (doc_count - freq + 0.5) / (freq + 0.5))
        for term, freq in frequencies.items()
    }


def _bm25(
    query_terms: list[str],
    document: list[str],
    idf: dict[str, float],
    avgdl: float,
    k1: float = 1.5,
    b: float = 0.75,
) -> float:
    if not document:
        return 0.0
    counts: dict[str, int] = {}
    for term in document:
        counts[term] = counts.get(term, 0) + 1
    score = 0.0
    doc_len = len(document)
    for term in query_terms:
        freq = counts.get(term, 0)
        if freq <= 0:
            continue
        denom = freq + k1 * (1 - b + b * doc_len / max(avgdl, 1.0))
        score += idf.get(term, 0.0) * (freq * (k1 + 1)) / denom
    return score


def _metadata_boost(query_terms: list[str], chunk: dict[str, Any]) -> float:
    metadata = tokenize(
        " ".join(
            [
                str(chunk.get("section_title", "")),
                " ".join(chunk.get("normative_level", [])),
                " ".join(chunk.get("message_types", [])),
                " ".join(chunk.get("option_types", [])),
                " ".join(chunk.get("protocol_keywords", [])),
            ]
        )
    )
    metadata_set = set(metadata)
    score = 0.0
    for term in query_terms:
        if term in metadata_set:
            score += 0.35
    text = str(chunk.get("text", "")).lower()
    for action in ("silently discard", "process", "ignore", "send", "receive"):
        if action in text and any(part in query_terms for part in action.split()):
            score += 0.25
    return score
