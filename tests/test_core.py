import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scraper import article_to_doc, html_to_markdown, slugify
from vectorstore import Remote, estimate_chunks, make_plan

HTML = """<nav>menu</nav><script>x()</script>
<h2>Add a video</h2><p>See <a href="/hc/en-us/articles/1-foo">this</a>.</p>
<pre><code>npm install</code></pre><ul><li>one</li><li>two</li></ul>"""


def test_slugify():
    assert slugify("How to Add a YouTube Video?", 42) == "how-to-add-a-youtube-video-42"
    assert slugify("???", 7) == "7"


def test_markdown_cleaning():
    md = html_to_markdown(HTML)
    assert "menu" not in md and "x()" not in md
    assert "## Add a video" in md
    assert "(/hc/en-us/articles/1-foo)" in md          # relative link preserved
    assert "```" in md and "npm install" in md        # code block preserved
    assert "- one" in md


def _article(**kw):
    return {"id": 1, "title": "T", "body": "<p>hello</p>", "html_url": "https://x/1", **kw}


def test_doc_has_article_url_and_stable_hash():
    d1, d2 = article_to_doc(_article()), article_to_doc(_article(updated_at="2030"))
    assert "Article URL: https://x/1" in d1.markdown
    assert d1.content_hash == d2.content_hash           # timestamp alone doesn't trigger re-upload
    assert article_to_doc(_article(body="")) is None


def test_plan_add_update_skip_delete():
    a, b, c = (article_to_doc(_article(id=i, body=f"<p>{i}</p>")) for i in (1, 2, 3))
    remote = {"1": [Remote("f1", a.content_hash)],      # unchanged -> skip
              "2": [Remote("f2", "old")],               # changed   -> update
              "9": [Remote("f9", "zzz")]}               # gone      -> delete
    p = make_plan([a, b, c], remote)
    assert [d.article_id for d in p.skip] == ["1"]
    assert [d.article_id for d, _ in p.update] == ["2"] and p.update[0][1] == ["f2"]
    assert [d.article_id for d in p.add] == ["3"]
    assert p.delete == ["f9"]
    assert make_plan([a], remote, prune=False).delete == []


def test_estimate_chunks():
    assert estimate_chunks("a" * 400) == 1
    assert estimate_chunks("a" * 40000) > 10


def test_main_rejects_missing_key(monkeypatch):
    import main
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PROVIDER", "gemini")
    monkeypatch.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert main.main() == 1
