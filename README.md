# kb-sync — support docs → Gemini File Search (daily delta job)

Scrapes Help Center articles (Zendesk API) → clean Markdown → uploads them via API to a Gemini File Search Store.
Each daily run uploads only new or changed articles. The store backs an "OptiBot" support assistant (system prompt in `prompt.py`).
An OpenAI Vector Store backend is also included (`PROVIDER=openai`), but Gemini is the one used and deployed here.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # only needed to run tests
cp .env.sample .env      # set PROVIDER=gemini and GEMINI_API_KEY (never commit .env)
```

## Run locally
```bash
python main.py                       # full run (scrape → delta → upload)
MAX_ARTICLES=40 python main.py       # quick test
DRY_RUN=1 python main.py             # scrape + plan only, no upload
python scripts/ask_gemini.py "How do I add a YouTube video?"   # sanity check
python -m pytest -q                  # unit tests
```
Docker (runs once, exits 0):
`docker build -t kb-sync . && docker run --rm -e PROVIDER=gemini -e GEMINI_API_KEY=... kb-sync`

Output: `out/articles/<slug>.md` (one file per article) and `out/last_run.json` (counts of the last run).

## How it works
- **Scrape:** paginated `GET /api/v2/help_center/en-us/articles.json` with retries; ~400 articles fetched. Drafts and empty bodies are skipped.
  HTML → Markdown (`markdownify`): nav, scripts, footers, etc. are removed; headings, code fences, lists and **relative links are preserved**.
  Every file starts with `# Title` and an `Article URL: <url>` line, so the assistant can cite sources exactly as the system prompt requires.
- **Chunking:** whitespace chunking, **max 400 tokens, 80 overlap** (Gemini caps a chunk at 512 tokens; the OpenAI backend uses 800/200).
  Articles are short and heading-structured, so most produce a few focused chunks; the overlap keeps multi-step instructions from being cut mid-step.
  Neither API returns chunk counts, so the run log shows an *estimate*.
- **Delta detection:** a SHA-256 of title + body is stored in each document's `custom_metadata` (`article_id`, `content_hash`).
  Every run lists the store and compares hashes → **added / updated / skipped** (plus *deleted* for articles removed upstream).
  An updated article is uploaded first and the old version deleted afterwards. The job is stateless: no database or volume needed.
- **Log line per run:** `RESULT added=… updated=… skipped=… deleted=… failed=… | files_embedded=… est_chunks=…`
  Exit code is 0 on success and 1 if any upload failed.

## Daily job
Platform: **GitHub Actions** — schedule: daily at 02:00 UTC.
Job logs / last run: https://github.com/nguyenhuuloc0912/rivet-sync/actions/runs/50069179091
Verified behaviour: first run uploaded all articles; the second run reported `skipped=399` (nothing re-uploaded).
Fallback included: `.github/workflows/daily.yml` builds the Docker image and runs it on a cron.

## Assistant & sample answer
The assistant is Gemini (`GEMINI_MODEL` in `.env`) with the File Search tool pointed at this store and the verbatim OptiBot system prompt.
Sample question: "How do I add a YouTube video?" → 5 bullets plus an `Article URL:` line citing the YouTube article.

![OptiBot answering "How do I add a YouTube video?"](docs/screenshot.png)

## Tests
`python -m pytest -q` — 6 unit tests (Markdown cleaning, hashing, delta planner, chunk estimate, missing-key handling).

## Cut / next
Hybrid re-ranking, smarter backoff on upload rate limits, alerting when `failed > 0`.# rivet-sync
