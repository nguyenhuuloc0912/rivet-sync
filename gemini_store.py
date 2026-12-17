"""Gemini File Search Store backend. Same delta idea as the OpenAI backend:
article_id + content_hash live in each document's custom_metadata, so the job is stateless."""
from __future__ import annotations

import logging
import os
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from google import genai
from plan import Plan, Remote, estimate_chunks
from scraper import Doc

log = logging.getLogger("gemini_store")
MAX_TOKENS, OVERLAP = 400, 80   # Gemini caps max_tokens_per_chunk at 512


def get_or_create_store(client: genai.Client, name: str, store_name: str | None = None) -> str:
    if store_name:
        return store_name
    for s in client.file_search_stores.list():
        if s.display_name == name:
            return s.name
    s = client.file_search_stores.create(config={"display_name": name})
    log.info("created file search store %s (%s)", name, s.name)
    return s.name


def _meta(d) -> dict[str, str]:
    return {m.key: m.string_value for m in (d.custom_metadata or []) if m.string_value is not None}


def list_remote(client: genai.Client, store: str) -> dict[str, list[Remote]]:
    out: dict[str, list[Remote]] = defaultdict(list)
    for d in client.file_search_stores.documents.list(parent=store):
        m = _meta(d)
        if "article_id" in m:
            out[m["article_id"]].append(Remote(d.name, m.get("content_hash", "")))
    return out


def _delete_docs(client: genai.Client, names: list[str]) -> None:
    for n in names:
        try:
            client.file_search_stores.documents.delete(name=n, config={"force": True})
        except Exception as e:  # noqa: BLE001
            log.warning("could not delete %s: %s", n, e)


def _upload(client: genai.Client, store: str, doc: Doc) -> bool:
    path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(doc.markdown)
            path = f.name
        op = client.file_search_stores.upload_to_file_search_store(
            file_search_store_name=store,
            file=path,
            config={
                "display_name": doc.filename,
                "mime_type": "text/markdown",
                "custom_metadata": [
                    {"key": "article_id", "string_value": doc.article_id},
                    {"key": "content_hash", "string_value": doc.content_hash},
                    {"key": "url", "string_value": doc.url},
                ],
                "chunking_config": {"white_space_config": {
                    "max_tokens_per_chunk": MAX_TOKENS,
                    "max_overlap_tokens": OVERLAP}},
            },
        )
        deadline = time.time() + 300
        while not op.done:
            if time.time() > deadline:
                log.error("%s: timed out waiting for indexing", doc.filename)
                return False
            time.sleep(3)
            op = client.operations.get(op)
        if getattr(op, "error", None):
            log.error("%s: indexing error %s", doc.filename, op.error)
            return False
        return True
    except Exception as e:  # noqa: BLE001
        log.error("upload failed for %s: %s", doc.filename, e)
        return False
    finally:
        if path and os.path.exists(path):
            os.remove(path)


def apply_plan(client: genai.Client, store: str, plan: Plan, workers: int = 4) -> dict:
    jobs = [(d, []) for d in plan.add] + list(plan.update)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(lambda j: _upload(client, store, j[0]), jobs))
    added = updated = failed = chunks = 0
    n_add = len(plan.add)
    for i, ((doc, old), ok) in enumerate(zip(jobs, results)):
        if not ok:
            failed += 1
            continue
        chunks += estimate_chunks(doc.markdown, MAX_TOKENS, OVERLAP)
        if i < n_add:
            added += 1
        else:
            updated += 1
            _delete_docs(client, old)  # old version removed only after new one is indexed
    _delete_docs(client, plan.delete)
    return {"added": added, "updated": updated, "skipped": len(plan.skip),
            "deleted": len(plan.delete), "failed": failed,
            "files_embedded": added + updated, "est_chunks_embedded": chunks}
