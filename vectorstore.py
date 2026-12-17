"""OpenAI Vector Store sync. Delta state lives in each file's `attributes`
(article_id + content_hash), so the daily job needs no database or volume."""
from __future__ import annotations

import logging
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from openai import OpenAI

from plan import CHUNK_OVERLAP_TOKENS, MAX_CHUNK_TOKENS, Plan, Remote, estimate_chunks, make_plan  # noqa: F401
from scraper import Doc

log = logging.getLogger("vectorstore")

CHUNKING = {"type": "static",
            "static": {"max_chunk_size_tokens": MAX_CHUNK_TOKENS,
                       "chunk_overlap_tokens": CHUNK_OVERLAP_TOKENS}}


def get_or_create_store(client: OpenAI, name: str, store_id: str | None = None) -> str:
    if store_id:
        return store_id
    for vs in client.vector_stores.list(limit=100):
        if vs.name == name:
            return vs.id
    vs = client.vector_stores.create(name=name)
    log.info("created vector store %s (%s)", name, vs.id)
    return vs.id


def list_remote(client: OpenAI, store_id: str) -> dict[str, list[Remote]]:
    out: dict[str, list[Remote]] = defaultdict(list)
    for vf in client.vector_stores.files.list(vector_store_id=store_id, limit=100):
        attrs = vf.attributes or {}
        if "article_id" in attrs:
            out[str(attrs["article_id"])].append(Remote(vf.id, str(attrs.get("content_hash", ""))))
    return out


def _delete_files(client: OpenAI, store_id: str, file_ids: list[str]) -> None:
    for fid in file_ids:
        try:
            client.vector_stores.files.delete(fid, vector_store_id=store_id)
            client.files.delete(fid)
        except Exception as e:  # noqa: BLE001 - best effort cleanup
            log.warning("could not delete %s: %s", fid, e)


def _upload(client: OpenAI, store_id: str, doc: Doc) -> bool:
    try:
        f = client.files.create(file=(doc.filename, doc.markdown.encode()), purpose="assistants")
        vf = client.vector_stores.files.create_and_poll(
            vector_store_id=store_id,
            file_id=f.id,
            chunking_strategy=CHUNKING,
            attributes={"article_id": doc.article_id, "content_hash": doc.content_hash,
                        "url": doc.url, "updated_at": doc.updated_at},
        )
        if vf.status != "completed":
            log.error("%s ended with status %s: %s", doc.filename, vf.status, vf.last_error)
            return False
        return True
    except Exception as e:  # noqa: BLE001
        log.error("upload failed for %s: %s", doc.filename, e)
        return False


def apply_plan(client: OpenAI, store_id: str, plan: Plan, workers: int = 4) -> dict:
    jobs = [(d, []) for d in plan.add] + list(plan.update)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda j: _upload(client, store_id, j[0]), jobs))
    added = updated = failed = chunks = 0
    n_add = len(plan.add)
    for i, ((doc, old_ids), ok) in enumerate(zip(jobs, results)):
        if not ok:
            failed += 1
            continue
        chunks += estimate_chunks(doc.markdown)
        if i < n_add:
            added += 1
        else:
            updated += 1
            _delete_files(client, store_id, old_ids)  # old version removed only after new one is live
    _delete_files(client, store_id, plan.delete)
    return {"added": added, "updated": updated, "skipped": len(plan.skip),
            "deleted": len(plan.delete), "failed": failed,
            "files_embedded": added + updated, "est_chunks_embedded": chunks}
