"""Provider-agnostic delta planning (shared by the OpenAI and Gemini backends)."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from scraper import Doc

MAX_CHUNK_TOKENS = 800
CHUNK_OVERLAP_TOKENS = 200


@dataclass
class Remote:
    file_id: str
    content_hash: str


@dataclass
class Plan:
    add: list[Doc] = field(default_factory=list)
    update: list[tuple[Doc, list[str]]] = field(default_factory=list)  # (doc, old file ids)
    skip: list[Doc] = field(default_factory=list)
    delete: list[str] = field(default_factory=list)  # file ids


def make_plan(docs: list[Doc], remote: dict[str, list[Remote]], prune: bool = True) -> Plan:
    """Pure function: compare scraped docs with what's already in the vector store."""
    plan, seen = Plan(), set()
    for d in docs:
        seen.add(d.article_id)
        existing = remote.get(d.article_id, [])
        if not existing:
            plan.add.append(d)
            continue
        same = [r for r in existing if r.content_hash == d.content_hash]
        if same:
            plan.skip.append(d)
            plan.delete += [r.file_id for r in existing if r is not same[0]]  # dupes from crashed runs
        else:
            plan.update.append((d, [r.file_id for r in existing]))
    if prune:
        for aid, rs in remote.items():
            if aid not in seen:
                plan.delete += [r.file_id for r in rs]
    return plan


def estimate_chunks(text: str, max_tokens: int = MAX_CHUNK_TOKENS,
                    overlap: int = CHUNK_OVERLAP_TOKENS) -> int:
    """Neither API exposes chunk counts; estimate from ~4 chars/token."""
    tokens = max(1, len(text) // 4)
    step = max_tokens - overlap
    return max(1, math.ceil(max(tokens - overlap, 1) / step))


