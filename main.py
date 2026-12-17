"""Daily job: scrape -> Markdown -> detect delta -> upload only the delta. Exits 0 on success."""
from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from plan import make_plan
from scraper import fetch_articles

log = logging.getLogger("main")


def main() -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    provider = os.getenv("PROVIDER", "openai").lower()
    if provider == "gemini":
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            log.error("GEMINI_API_KEY is not set")
            return 1
        from google import genai
        import gemini_store as backend
        client = genai.Client()
        store_id_env = os.getenv("FILE_SEARCH_STORE_NAME")
    elif provider == "openai":
        if not os.getenv("OPENAI_API_KEY"):
            log.error("OPENAI_API_KEY is not set")
            return 1
        from openai import OpenAI
        import vectorstore as backend
        client = OpenAI()
        store_id_env = os.getenv("VECTOR_STORE_ID")
    else:
        log.error("PROVIDER must be 'openai' or 'gemini'")
        return 1

    max_articles = int(os.getenv("MAX_ARTICLES", "0"))
    out_dir = Path(os.getenv("OUT_DIR", "out"))
    dry_run = os.getenv("DRY_RUN", "0") == "1"
    (out_dir / "articles").mkdir(parents=True, exist_ok=True)

    # 1. Scrape -> Markdown
    docs = fetch_articles(max_articles)
    for d in docs:
        (out_dir / "articles" / d.filename).write_text(d.markdown, encoding="utf-8")
    log.info("scraped %d articles -> %s/articles/*.md", len(docs), out_dir)

    # 2. Delta detection against the vector store
    store_id = backend.get_or_create_store(client, os.getenv("VECTOR_STORE_NAME", "kb-sync-store"),
                                           store_id_env)
    remote = backend.list_remote(client, store_id)
    plan = make_plan(docs, remote, prune=not max_articles)
    log.info("plan: add=%d update=%d skip=%d delete=%d",
             len(plan.add), len(plan.update), len(plan.skip), len(plan.delete))

    # 3. Upload only the delta
    if dry_run:
        stats = {"added": 0, "updated": 0, "skipped": len(plan.skip), "deleted": 0,
                 "failed": 0, "files_embedded": 0, "est_chunks_embedded": 0}
    else:
        stats = backend.apply_plan(client, store_id, plan)

    log.info("RESULT added=%(added)d updated=%(updated)d skipped=%(skipped)d deleted=%(deleted)d "
             "failed=%(failed)d | files_embedded=%(files_embedded)d est_chunks=%(est_chunks_embedded)d", stats)
    artefact = {"provider": provider, "run_at": datetime.now(timezone.utc).isoformat(), "vector_store_id": store_id,
                "dry_run": dry_run, **stats}
    (out_dir / "last_run.json").write_text(json.dumps(artefact, indent=2))
    return 1 if stats["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
