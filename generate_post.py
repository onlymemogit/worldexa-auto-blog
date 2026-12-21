#!/usr/bin/env python3
"""
Worldexa Auto-Blog Generator (Zero external dependencies - Python 3 stdlib only).

Fetches live USA Google Trends RSS (with Google News US RSS fallback),
generates a clean 1,000-1,300 word SEO article via Gemini API (gemini-3.1-flash-lite),
optionally attaches a copyright-free HD photo from Pixabay API,
writes a responsive mobile-first HTML article page, and rebuilds:
  - index.html
  - sitemap.xml
  - robots.txt
  - data/posts.json
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = ROOT / "posts"
DATA_FILE = ROOT / "data" / "posts.json"
ADS_CONFIG_FILE = ROOT / "config" / "ads_config.json"

SITE_NAME = "Worldexa"
SITE_TAGLINE = "Trending U.S. News, Tech, Sports & Culture"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")

TRENDS_RSS_URL = "https://trends.google.com/trending/rss?geo=US"
NEWS_RSS_URL = "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"

USER_AGENT = "Mozilla/5.0 (compatible; WorldexaAutoBlog/1.0; +https://github.com)"


def get_base_url() -> str:
    custom = os.environ.get("SITE_URL", "").strip().rstrip("/")
    if custom:
        return custom
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if repo and "/" in repo:
        owner, name = repo.split("/", 1)
        if name.lower() == f"{owner.lower()}.github.io":
            return f"https://{owner}.github.io"
        return f"https://{owner}.github.io/{name}"
    return "https://example.github.io/worldexa-auto-blog"


def http_get_text(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_post_json(url: str, payload: dict, headers: dict[str, str] | None = None, timeout: int = 90) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req_headers = {"Content-Type": "application/json", "User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=body, headers=req_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def slugify(text: str, max_len: int = 68) -> str:
    s = text.lower().strip()
    s = re.sub(r"[^a-z0-9\s-]", "", s)
    s = re.sub(r"[\s_-]+", "-", s).strip("-")
    if len(s) > max_len:
        s = s[:max_len].rsplit("-", 1)[0]
    return s or f"post-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M')}"


def load_posts() -> list[dict]:
    if not DATA_FILE.exists():
        return []
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_posts(posts: list[dict]) -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(posts, indent=2, ensure_ascii=False), encoding="utf-8")


def load_ads_config() -> dict:
    defaults = {"native_banner_html": "", "footer_ad_html": ""}
    if not ADS_CONFIG_FILE.exists():
        return defaults
    try:
        data = json.loads(ADS_CONFIG_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "native_banner_html": str(data.get("native_banner_html", "")),
                "footer_ad_html": str(data.get("footer_ad_html", "")),
            }
    except Exception:
        pass
    return defaults


def fetch_trending_candidates() -> list[dict]:
    candidates: list[dict] = []

    # 1. Primary: Google Trends USA RSS
    try:
        xml_text = http_get_text(TRENDS_RSS_URL, timeout=20)
        root = ET.fromstring(xml_text)
        for item in root.findall(".//item"):
            title_el = item.find("title")
            if title_el is None or not title_el.text:
                continue
            topic = title_el.text.strip()
            traffic = ""
            news_context: list[str] = []
            for child in item:
                tag = child.tag.split("}")[-1]
                if tag == "approx_traffic" and child.text:
                    traffic = child.text.strip()
                elif tag == "news_item":
                    nt = None
                    ns = None
                    for sub in child:
                        stag = sub.tag.split("}")[-1]
                        if stag == "news_item_title" and sub.text:
                            nt = sub.text.strip()
                        elif stag == "news_item_snippet" and sub.text:
                            ns = sub.text.strip()
                    if nt:
                        news_context.append(f"{nt}" + (f" — {ns}" if ns else ""))
            candidates.append(
                {
                    "topic": topic,
                    "traffic": traffic,
                    "context": " | ".join(news_context[:4]),
                    "source": "Google Trends US",
                }
            )
    except Exception as exc:
        print(f"[WARN] Google Trends RSS failed: {exc}", file=sys.stderr)

    # 2. Fallback: Google News US RSS
    if not candidates:
        try:
            xml_text = http_get_text(NEWS_RSS_URL, timeout=20)
            root = ET.fromstring(xml_text)
            for item in root.findall(".//item")[:20]:
                title_el = item.find("title")
                desc_el = item.find("description")
                if title_el is None or not title_el.text:
                    continue
                topic = re.sub(r"\s+-\s+[^-]+$", "", title_el.text.strip())
                desc = re.sub(r"<[^>]+>", " ", (desc_el.text if desc_el is not None and desc_el.text else ""))
                desc = re.sub(r"\s+", " ", desc).strip()
                candidates.append(
                    {
                        "topic": topic,
                        "traffic": "Trending",
                        "context": desc[:350],
                        "source": "Google News US",
                    }
                )
        except Exception as exc:
            print(f"[WARN] Google News RSS failed: {exc}", file=sys.stderr)

    return candidates


def pick_fresh_topic(candidates: list[dict], existing_posts: list[dict]) -> dict | None:
    seen_topics = {p.get("topic_key", "").lower().strip() for p in existing_posts}
    seen_slugs = {p.get("slug", "").lower().strip() for p in existing_posts}
    for cand in candidates:
        key = cand["topic"].lower().strip()
        if not key or key in seen_topics or slugify(cand["topic"]) in seen_slugs:
            continue
        return cand
    return None


def fetch_pixabay_image(query: str, api_key: str) -> str:
    if not api_key:
        return ""
    clean_q = re.sub(r"[^a-zA-Z0-9\s]", " ", query)
    clean_q = " ".join(clean_q.split()[:4]) or "breaking news"
    params = urllib.parse.urlencode(
        {
            "key": api_key,
            "q": clean_q,
            "image_type": "photo",
            "orientation": "horizontal",
            "safesearch": "true",
            "per_page": "5",
        }
    )
    url = f"https://pixabay.com/api/?{params}"
    try:
        raw = json.loads(http_get_text(url, timeout=20))
        hits = raw.get("hits", [])
        if hits:
            return str(hits[0].get("largeImageURL") or hits[0].get("webformatURL") or "")
    except Exception as exc:
        print(f"[WARN] Pixabay image lookup failed: {exc}", file=sys.stderr)
    return ""


def generate_article_with_gemini(candidate: dict, api_key: str) -> dict:
    today_str = dt.datetime.now(dt.timezone.utc).strftime("%B %d, %Y")
    prompt = f"""You are a senior American news journalist writing for Worldexa (a US trending news, tech, sports, entertainment & culture publication).
Today's date (UTC): {today_str}
Trending US topic: {candidate['topic']}
Search interest: {candidate.get('traffic', 'High')}
Headline context from RSS: {candidate.get('context', '')}

Write a complete, fresh, 100% human-style SEO article (1,000 to 1,350 words) in JSON format ONLY.
Rules:
- Be strictly accurate. Do NOT invent fake quotes, fabricated statistics, or unverified exact dates/scores beyond what is in the RSS context or widely established background facts. If specific breaking details are still developing, say so naturally.
- Use short, mobile-friendly paragraphs (2-4 sentences each) and crisp American English. Zero robotic AI filler phrases.
- Do NOT include any <script> tags, inline ads, or placeholder tokens inside content_html.
- In content_html, include:
  - Strong opening intro paragraphs
  - Clear <h2> and <h3> subheadings
  - One highlighted takeaway callout box (styled <div>)
  - One clean responsive HTML summary table (<table> with styled headers)
  - Four to five FAQ cards at the end answering real Google search questions

Return ONLY a valid JSON object with these exact keys:
{{
  "title": "Compelling SEO-friendly headline (55-80 chars)",
  "category": "One of: US News, Sports, Tech & AI, Entertainment, Business, Gaming, Culture",
  "meta_description": "Search description strictly under 150 characters",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "image_search_query": "2 to 3 simple English words for stock photo search",
  "content_html": "<p>...</p><h2>...</h2>..."
}}
"""
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={urllib.parse.quote(api_key)}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }
    resp = http_post_json(endpoint, payload, timeout=120)
    text = resp["candidates"][0]["content"]["parts"][0]["text"].strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    article = json.loads(text)
    for required in ("title", "content_html"):
        if not article.get(required):
            raise ValueError(f"Missing required field '{required}' in Gemini response")
    # Strip any accidental <script> tags as a safety guard
    article["content_html"] = re.sub(
        r"<script\b[^>]*>.*?</script>", "", article["content_html"], flags=re.IGNORECASE | re.DOTALL
    )
    return article


def render_article_page(post: dict, base_url: str, ads: dict) -> str:
    title = html.escape(post["title"])
    desc = html.escape(post["meta_description"])
    cat = html.escape(post["category"])
    date_display = html.escape(post["date_display"])
    canonical = f"{base_url}/posts/{post['slug']}/"
    tags_html = "".join(
        f'<span class="tag">{html.escape(t)}</span>' for t in post.get("tags", [])[:6]
    )

    if post.get("image_url"):
        hero_html = (
            f'<figure class="hero-media">'
            f'<img src="{html.escape(post["image_url"])}" alt="{title}" loading="eager" />'
            f'</figure>'
        )
        og_image_tag = f'<meta property="og:image" content="{html.escape(post["image_url"])}" />'
    else:
        hero_html = (
            f'<div class="hero-fallback">'
            f'<span class="hero-cat">{cat}</span>'
            f'<div class="hero-fallback-title">{title}</div>'
            f'</div>'
        )
        og_image_tag = ""

    schema = {
        "@context": "https://schema.org",
        "@type": "NewsArticle",
        "headline": post["title"],
        "description": post["meta_description"],
        "datePublished": post["published_iso"],
        "dateModified": post["published_iso"],
        "mainEntityOfPage": canonical,
        "publisher": {"@type": "Organization", "name": SITE_NAME},
    }
    if post.get("image_url"):
        schema["image"] = [post["image_url"]]

    native_ad = ads.get("native_banner_html", "").strip()
    footer_ad = ads.get("footer_ad_html", "").strip()
    native_block = f'<div class="ad-slot">{native_ad}</div>' if native_ad else ""
    footer_block = f'<div class="ad-slot">{footer_ad}</div>' if footer_ad else ""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title} | {SITE_NAME}</title>
  <meta name="description" content="{desc}" />
  <link rel="canonical" href="{canonical}" />
  <meta property="og:type" content="article" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{desc}" />
  <meta property="og:url" content="{canonical}" />
  <meta property="og:site_name" content="{SITE_NAME}" />
  {og_image_tag}
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title}" />
  <meta name="twitter:description" content="{desc}" />
  <script type="application/ld+json">{json.dumps(schema, ensure_ascii=False)}</script>
  <style>
    :root {{ --bg:#f8fafc; --surface:#ffffff; --ink:#0f172a; --muted:#475569; --accent:#2563eb; --border:#e2e8f0; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; background:var(--bg); color:var(--ink); line-height:1.72; }}
    header {{ background:#0f172a; color:#fff; padding:16px 20px; border-bottom:3px solid var(--accent); }}
    .nav {{ max-width:960px; margin:0 auto; display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }}
    .brand {{ font-size:22px; font-weight:800; color:#fff; text-decoration:none; letter-spacing:-0.02em; }}
    .tagline {{ font-size:12px; color:#cbd5e1; }}
    .home-link {{ color:#93c5fd; text-decoration:none; font-size:14px; font-weight:600; }}
    main {{ max-width:820px; margin:26px auto; padding:26px 22px; background:var(--surface); border-radius:14px; border:1px solid var(--border); box-shadow:0 6px 24px rgba(15,23,42,0.05); }}
    .badge {{ display:inline-block; background:#dbeafe; color:#1e40af; font-size:12px; font-weight:700; padding:4px 10px; border-radius:999px; text-transform:uppercase; letter-spacing:0.05em; }}
    h1 {{ font-size:clamp(26px,4vw,34px); line-height:1.22; margin:12px 0 10px; letter-spacing:-0.02em; }}
    .meta {{ color:#64748b; font-size:13.5px; margin-bottom:20px; }}
    .hero-media {{ margin:0 0 22px; }}
    .hero-media img {{ width:100%; height:auto; max-height:460px; object-fit:cover; border-radius:12px; display:block; }}
    .hero-fallback {{ background:linear-gradient(135deg,#0f172a,#1e3a8a); color:#fff; padding:42px 26px; border-radius:12px; margin-bottom:22px; }}
    .hero-cat {{ font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; color:#93c5fd; }}
    .hero-fallback-title {{ font-size:clamp(22px,3vw,28px); font-weight:800; line-height:1.25; margin-top:8px; }}
    .article-body {{ font-size:16.5px; color:#1e293b; }}
    .article-body h2 {{ font-size:23px; margin:28px 0 10px; color:#0f172a; }}
    .article-body h3 {{ font-size:18.5px; margin:22px 0 8px; color:#0f172a; }}
    .article-body table {{ width:100%; border-collapse:collapse; margin:18px 0; font-size:14.5px; display:block; overflow-x:auto; }}
    .article-body th, .article-body td {{ border:1px solid #cbd5e1; padding:10px 12px; text-align:left; }}
    .article-body th {{ background:#0f172a; color:#fff; }}
    .tags {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:28px; padding-top:18px; border-top:1px solid var(--border); }}
    .tag {{ background:#f1f5f9; color:#334155; padding:4px 10px; border-radius:6px; font-size:12.5px; font-weight:600; }}
    .ad-slot {{ margin:22px 0; text-align:center; overflow:hidden; }}
    footer {{ text-align:center; padding:26px 16px; color:#64748b; font-size:13.5px; }}
    @media (max-width:600px) {{ main {{ margin:14px 10px; padding:18px 14px; }} }}
  </style>
</head>
<body>
  <header>
    <div class="nav">
      <div>
        <a class="brand" href="../../">{SITE_NAME}</a>
        <div class="tagline">{SITE_TAGLINE}</div>
      </div>
      <a class="home-link" href="../../">&larr; All Trending Stories</a>
    </div>
  </header>
  <main>
    <span class="badge">{cat}</span>
    <h1>{title}</h1>
    <div class="meta">Published {date_display} &bull; {SITE_NAME} Editorial</div>
    {hero_html}
    {native_block}
    <div class="article-body">
      {post['content_html']}
    </div>
    {footer_block}
    <div class="tags">{tags_html}</div>
  </main>
  <footer>&copy; {dt.datetime.now(dt.timezone.utc).year} {SITE_NAME}. All Rights Reserved.</footer>
</body>
</html>
"""


def render_homepage(posts: list[dict], base_url: str) -> str:
    sorted_posts = sorted(posts, key=lambda p: p.get("published_iso", ""), reverse=True)
    cards = []
    for p in sorted_posts[:48]:
        t = html.escape(p["title"])
        d = html.escape(p.get("meta_description", ""))
        c = html.escape(p.get("category", "News"))
        dt_str = html.escape(p.get("date_display", ""))
        href = f"posts/{html.escape(p['slug'])}/"
        if p.get("image_url"):
            thumb = f'<img src="{html.escape(p["image_url"])}" alt="{t}" loading="lazy" />'
        else:
            thumb = f'<div class="thumb-placeholder"><span>{c}</span></div>'
        cards.append(
            f'<a class="card" href="{href}">'
            f'{thumb}'
            f'<div class="card-body">'
            f'<span class="badge">{c}</span>'
            f'<h2>{t}</h2>'
            f'<p>{d}</p>'
            f'<div class="card-date">{dt_str}</div>'
            f'</div></a>'
        )
    grid_html = "\n".join(cards) if cards else '<p class="empty">First automated USA trending article will appear after your first workflow run.</p>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{SITE_NAME} — {SITE_TAGLINE}</title>
  <meta name="description" content="Fresh automated U.S. trending news covering sports, Hollywood, AI, technology, business, and viral culture." />
  <link rel="canonical" href="{base_url}/" />
  <style>
    :root {{ --bg:#f8fafc; --surface:#ffffff; --ink:#0f172a; --muted:#475569; --accent:#2563eb; --border:#e2e8f0; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; background:var(--bg); color:var(--ink); }}
    header {{ background:#0f172a; color:#fff; padding:26px 20px; border-bottom:4px solid var(--accent); }}
    .wrap {{ max-width:1100px; margin:0 auto; }}
    .brand {{ font-size:28px; font-weight:800; letter-spacing:-0.02em; margin:0; }}
    .tagline {{ margin:4px 0 0; color:#cbd5e1; font-size:14px; }}
    main {{ max-width:1100px; margin:28px auto; padding:0 16px; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(300px,1fr)); gap:20px; }}
    .card {{ background:var(--surface); border:1px solid var(--border); border-radius:14px; overflow:hidden; text-decoration:none; color:inherit; display:flex; flex-direction:column; transition:transform .15s ease,box-shadow .15s ease; }}
    .card:hover {{ transform:translateY(-2px); box-shadow:0 10px 26px rgba(15,23,42,0.08); }}
    .card img {{ width:100%; height:190px; object-fit:cover; display:block; }}
    .thumb-placeholder {{ height:190px; background:linear-gradient(135deg,#0f172a,#1e3a8a); color:#93c5fd; display:flex; align-items:center; justify-content:center; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; font-size:13px; }}
    .card-body {{ padding:16px 18px; display:flex; flex-direction:column; gap:8px; flex:1; }}
    .badge {{ display:inline-block; align-self:flex-start; background:#dbeafe; color:#1e40af; font-size:11px; font-weight:700; padding:3px 9px; border-radius:999px; text-transform:uppercase; letter-spacing:0.05em; }}
    .card h2 {{ font-size:18px; line-height:1.3; margin:0; }}
    .card p {{ font-size:14px; color:var(--muted); margin:0; line-height:1.5; }}
    .card-date {{ font-size:12px; color:#64748b; margin-top:auto; padding-top:8px; }}
    .empty {{ background:#fff; padding:28px; border-radius:12px; border:1px solid var(--border); text-align:center; color:var(--muted); }}
    footer {{ text-align:center; padding:28px 16px; color:#64748b; font-size:13.5px; border-top:1px solid var(--border); margin-top:40px; }}
  </style>
</head>
<body>
  <header>
    <div class="wrap">
      <div class="brand">{SITE_NAME}</div>
      <div class="tagline">{SITE_TAGLINE}</div>
    </div>
  </header>
  <main>
    <div class="grid">
      {grid_html}
    </div>
  </main>
  <footer>&copy; {dt.datetime.now(dt.timezone.utc).year} {SITE_NAME}. All Rights Reserved.</footer>
</body>
</html>
"""


def render_sitemap(posts: list[dict], base_url: str) -> str:
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    urls = [
        f"  <url><loc>{html.escape(base_url)}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>"
    ]
    for p in sorted(posts, key=lambda x: x.get("published_iso", ""), reverse=True):
        lastmod = str(p.get("published_iso", today))[:10]
        urls.append(
            f"  <url><loc>{html.escape(base_url)}/posts/{html.escape(p['slug'])}/</loc>"
            f"<lastmod>{html.escape(lastmod)}</lastmod><priority>0.8</priority></url>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(urls)
        + "\n</urlset>\n"
    )


def render_robots(base_url: str) -> str:
    return f"User-agent: *\nAllow: /\nSitemap: {base_url}/sitemap.xml\n"


def main() -> int:
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not gemini_key:
        print("[ERROR] GEMINI_API_KEY secret is not set in GitHub Repository Secrets.", file=sys.stderr)
        return 1

    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    base_url = get_base_url()
    posts = load_posts()
    ads = load_ads_config()

    candidates = fetch_trending_candidates()
    if not candidates:
        print("[ERROR] Could not fetch any USA trending topics right now.", file=sys.stderr)
        return 1

    chosen = pick_fresh_topic(candidates, posts)
    if not chosen:
        print("[INFO] All current trending topics were already published. Skipping this run.")
        return 0

    print(f"[INFO] Selected trending topic: {chosen['topic']} ({chosen['source']})")
    article = generate_article_with_gemini(chosen, gemini_key)

    slug = slugify(article["title"])
    existing_slugs = {p.get("slug") for p in posts}
    if slug in existing_slugs:
        slug = f"{slug}-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H')}"

    img_query = article.get("image_search_query") or chosen["topic"]
    image_url = fetch_pixabay_image(img_query, pixabay_key)

    now_utc = dt.datetime.now(dt.timezone.utc)
    post_record = {
        "topic_key": chosen["topic"].lower().strip(),
        "slug": slug,
        "title": str(article["title"]).strip(),
        "category": str(article.get("category", "US News")).strip(),
        "meta_description": str(article.get("meta_description", ""))[:150].strip(),
        "tags": list(article.get("tags", []))[:6],
        "image_url": image_url,
        "published_iso": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date_display": now_utc.strftime("%B %d, %Y"),
    }

    page_data = {**post_record, "content_html": article["content_html"]}
    post_dir = POSTS_DIR / slug
    post_dir.mkdir(parents=True, exist_ok=True)
    (post_dir / "index.html").write_text(render_article_page(page_data, base_url, ads), encoding="utf-8")

    posts.insert(0, post_record)
    save_posts(posts)

    (ROOT / "index.html").write_text(render_homepage(posts, base_url), encoding="utf-8")
    (ROOT / "sitemap.xml").write_text(render_sitemap(posts, base_url), encoding="utf-8")
    (ROOT / "robots.txt").write_text(render_robots(base_url), encoding="utf-8")

    print(f"[SUCCESS] Published: {base_url}/posts/{slug}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())