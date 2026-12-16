#!/usr/bin/env python3
"""AI Tech Daily collector: new and rising tools from public APIs.

Writes data/tech.json (today's list) and data/tech/YYYY-MM-DD.json (daily archive, listed in
data/tech/index.json). Python 3 standard library only.

Sources (official, documented APIs):
  - GitHub search API      repositories created in the last 30 days, ranked by stars gained since
                           the previous run (star counts are kept in data/tech_stars.json)
  - Hugging Face API       trending models and trending Spaces (apps)
  - Hacker News (Algolia)  "Show HN" posts from the last two days

Set GITHUB_TOKEN for a higher GitHub rate limit (the Actions token is enough).
"""
import argparse, datetime as dt, json, os, re, sys, time, urllib.parse, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
UA = "AIPrizeBoardBot/0.1 (daily list of new open-source tools; links to the projects)"
JST = dt.timezone(dt.timedelta(hours=9))
AI_RE = re.compile(r"\b(ai|llms?|gpt|agents?|agentic|diffusion|ml|neural|transformers?|rag|mcp|claude|openai|gemini|"
                   r"ollama|embeddings?|tts|asr|whisper|stable[- ]diffusion|comfyui|lora|vlm|copilot|chatbot|"
                   r"machine learning|deep learning|inference|fine-?tun\w*|prompts?|qwen|llama|deepseek|mistral)\b", re.I)
# kept off a public list
BLOCK_RE = re.compile(r"nsfw|porn|hentai|nude|naked|nudify|undress|deepnude|onlyfans|xxx|\bcum\b|erotic|lewd|sexy|\br-?18\b|18\+|"
                      r"fetish|casino|gambl|airdrop", re.I)


# what a project is for; an item can be in up to three categories (checked in this order)
CATS = [
    ("agent", r"\bagents?\b|agentic|\bmcp\b|\bautomat(?:e[ds]?|ion|ions|ing)\b|workflow|computer[- ]use|browser[- ]use|autonomous|\bskills?\b"),
    ("code", r"\bcod(e|ing)\b|\bide\b|terminal|\bcli\b|compiler|devtool|developer|programming|vscode|neovim|\bvim\b|copilot|\blsp\b|\bgit\b|debug|refactor|\brust\b|typescript|python library"),
    ("vision", r"image|photo|vision|\bocr\b|diffusion|comfyui|\blora\b|segment|detection|\bface\b|avatar|upscal|\bsvg\b|illustrat|\bdrawing|\bpaint(?:ing|er|s)?\b|\bdesign\b|text-to-image|image-to-image"),
    ("video", r"video|animation|\bfilm\b|movie|\banime\b|text-to-video|image-to-video|lip-?sync"),
    ("audio", r"audio|speech|\bvoices?\b|\btts\b|\basr\b|whisper|music|\bsongs?\b|\bsounds?\b|podcast|text-to-speech|automatic-speech-recognition|text-to-audio|transcri"),
    ("3d", r"\b3d\b|\bgames?\b|gaming|\bunity\b|unreal|blender|\bcad\b|\bmesh\b|gaussian|nerf|robot|image-to-3d|text-to-3d|emulat|xbox|nintendo"),
    ("knowledge", r"\brag\b|knowledge|\bpdf\b|document|\bdocs\b|\bnotes?\b|retriev|embedding|feature-extraction|sentence-similarity|\bwiki\b|markdown|obsidian|notion|\bsearch\b|research|paper"),
    ("data", r"\bdata\b|dataset|analytic|database|\bsql\b|dashboard|spreadsheet|\betl\b|scrap|crawl|finance|trading|stock"),
    ("infra", r"\blocal\b|self-host|inference|\bgguf\b|ollama|llama\.cpp|\bvllm\b|quantiz|\bgpu\b|cuda|\brocm\b|serving|kubernetes|docker|\bcloud\b|\bserver\b|post-training|fine-?tun|training"),
    ("security", r"secur|privacy|vulnerab|pentest|malware|encrypt|\bauth\b|firewall|\bctf\b|exploit"),
    ("productivity", r"productiv|macos|\bmac\b|windows|desktop|launcher|clipboard|screenshot|extension|\btodo\b|calendar|\bemail\b|menu ?bar|keyboard|\bios\b|android|\bapp\b"),
    ("chat", r"\bllms?\b|\bchat|\bgpt|language model|\bqwen|llama|deepseek|mistral|gemma|text-generation|image-text-to-text|assistant|claude|gemini|openai"),
]
CATS = [(k, re.compile(v, re.I)) for k, v in CATS]


def categorize(*texts):
    t = " ".join(x for x in texts if x)
    # most keyword hits first; ties keep the list order
    hits = [(len(rx.findall(t)), i, k) for i, (k, rx) in enumerate(CATS)]
    got = [k for n, i, k in sorted(hits, key=lambda h: (-h[0], h[1])) if n]
    return got[:3] or ["other"]


def get_json(url, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            print(f"  ! {e.code} {url}", file=sys.stderr)
            if e.code in (403, 429) and attempt < 2:
                time.sleep(20)
                continue
            return None
        except Exception as e:  # network error: try again, then give up on this source
            print(f"  ! {type(e).__name__} {url}", file=sys.stderr)
            time.sleep(3)
    return None


def clip(s, n=200):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def ok(*texts):
    return not BLOCK_RE.search(" ".join(t or "" for t in texts))


# ---------- GitHub ----------
def src_github(today, stars_path):
    hdr = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GITHUB_TOKEN"):
        hdr["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    d = dt.date.fromisoformat(today)
    repos = {}
    for q in (f"created:>{d - dt.timedelta(days=30)} stars:>200", f"created:>{d - dt.timedelta(days=7)} stars:>30"):
        res = get_json("https://api.github.com/search/repositories?" +
                       urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": 100}), hdr)
        for r in (res or {}).get("items", []):
            repos[r["full_name"]] = r
    hist = {}
    try:
        hist = json.load(open(stars_path, encoding="utf-8"))
    except (OSError, ValueError):
        pass
    rows = []
    for name, r in repos.items():
        if r.get("fork") or r.get("archived") or not ok(name, r.get("description"), " ".join(r.get("topics") or [])):
            continue
        stars = r["stargazers_count"]
        created = r["created_at"][:10]
        age = max(1, (d - dt.date.fromisoformat(created)).days)
        # stars gained per day since the last snapshot taken on an earlier day
        prev = [(day, s) for day, s in hist.get(name, []) if day < today]
        gain = None
        if prev:
            pday, ps = prev[-1]
            gap = max(1, (d - dt.date.fromisoformat(pday)).days)
            gain = round((stars - ps) / gap)
        h = [x for x in hist.get(name, []) if x[0] != today] + [[today, stars]]
        hist[name] = h[-8:]
        topics = r.get("topics") or []
        rows.append({
            "id": "gh:" + name, "src": "github", "name": name, "url": r["html_url"],
            "desc": clip(r.get("description")), "lang": "en",
            "stars": stars, "gain": gain, "per_day": round(stars / age), "created": created,
            "tags": ([r["language"]] if r.get("language") else []) + topics[:4],
            "homepage": r.get("homepage") or None,
            "ai": bool(AI_RE.search(" ".join([name, r.get("description") or ""] + topics))),
            "cats": categorize(name.replace("-", " "), r.get("description"), " ".join(topics).replace("-", " ")),
        })
    # rank by today's gain; repos seen for the first time use their average stars per day
    rows.sort(key=lambda x: x["gain"] if x["gain"] is not None else x["per_day"], reverse=True)
    # forget repos that dropped out of the searches a week ago
    keep = {k: v for k, v in hist.items() if v and v[-1][0] >= str(d - dt.timedelta(days=7))}
    json.dump(keep, open(stars_path, "w", encoding="utf-8"), separators=(",", ":"))
    print(f"github: {len(rows)} repos ({sum(1 for x in rows if x['gain'] is not None)} with a daily gain)", file=sys.stderr)
    return rows[:60]


# ---------- Hugging Face ----------
def src_hf_models():
    res = get_json("https://huggingface.co/api/models?sort=trendingScore&limit=40") or []
    rows = []
    for m in res:
        tags = m.get("tags") or []
        if m.get("private") or not ok(m["id"], " ".join(tags)) or "not-for-all-audiences" in tags:
            continue
        rows.append({
            "id": "hfm:" + m["id"], "src": "hf_model", "name": m["id"], "url": "https://huggingface.co/" + m["id"],
            "desc": "", "lang": "en", "likes": m.get("likes", 0), "downloads": m.get("downloads", 0),
            "trend": m.get("trendingScore", 0), "task": m.get("pipeline_tag"), "created": (m.get("createdAt") or "")[:10],
            "tags": [t for t in tags if t.startswith("license:")][:1], "ai": True,
            "cats": categorize(m.get("pipeline_tag"), m["id"].split("/")[-1].replace("-", " "), " ".join(tags)),
        })
    print(f"hf models: {len(rows)}", file=sys.stderr)
    return rows[:30]


def src_hf_spaces():
    res = get_json("https://huggingface.co/api/spaces?sort=trendingScore&limit=40&full=true") or []
    rows = []
    for s in res:
        c = s.get("cardData") or {}
        desc = c.get("short_description") or ""
        if s.get("private") or not ok(s["id"], c.get("title"), desc) or "not-for-all-audiences" in (s.get("tags") or []):
            continue
        rows.append({
            "id": "hfs:" + s["id"], "src": "hf_space", "name": c.get("title") or s["id"].split("/")[-1],
            "full": s["id"], "url": "https://huggingface.co/spaces/" + s["id"], "emoji": c.get("emoji"),
            "desc": clip(desc), "lang": "en", "likes": s.get("likes", 0), "trend": s.get("trendingScore", 0),
            "created": (s.get("createdAt") or "")[:10], "tags": [s.get("sdk")] if s.get("sdk") else [], "ai": True,
            "cats": categorize(c.get("title"), desc, " ".join(t for t in s.get("tags") or [] if not t.startswith("region:"))),
        })
    print(f"hf spaces: {len(rows)}", file=sys.stderr)
    return rows[:30]


# ---------- Hacker News: Show HN ----------
def src_show_hn():
    since = int(time.time()) - 2 * 86400
    res = get_json("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(
        {"tags": "show_hn", "numericFilters": f"created_at_i>{since},points>20", "hitsPerPage": 60})) or {}
    rows = []
    for h in res.get("hits", []):
        title = re.sub(r"^Show HN:\s*", "", h.get("title") or "")
        if not title or not ok(title, h.get("url")):
            continue
        name, _, desc = title.partition(" – ") if " – " in title else title.partition(" - ")
        rows.append({
            "id": "hn:" + h["objectID"], "src": "show_hn", "name": name.strip(), "desc": clip(desc), "lang": "en",
            "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
            "discuss": f"https://news.ycombinator.com/item?id={h['objectID']}",
            "points": h.get("points", 0), "comments": h.get("num_comments", 0),
            "created": (h.get("created_at") or "")[:10], "tags": [], "ai": bool(AI_RE.search(title)),
            "cats": categorize(title),
        })
    rows.sort(key=lambda x: x["points"], reverse=True)
    print(f"show hn: {len(rows)}", file=sys.stderr)
    return rows[:30]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default=dt.datetime.now(JST).date().isoformat())
    a = ap.parse_args()
    out = {"updated": dt.datetime.now(JST).isoformat(timespec="minutes"), "date": a.today}
    old = {}
    try:
        old = json.load(open(os.path.join(DATA, "tech.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    for key, fn in (("github", lambda: src_github(a.today, os.path.join(DATA, "tech_stars.json"))),
                    ("hf_models", src_hf_models), ("hf_spaces", src_hf_spaces), ("show_hn", src_show_hn)):
        try:
            out[key] = fn()
        except Exception as e:  # one broken source must not stop the others
            print(f"source {key} failed: {e!r}", file=sys.stderr)
            out[key] = []
        if not out[key] and old.get(key):  # keep yesterday's list rather than show an empty section
            out[key] = old[key]
    os.makedirs(os.path.join(DATA, "tech"), exist_ok=True)
    json.dump(out, open(os.path.join(DATA, "tech.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(out, open(os.path.join(DATA, "tech", a.today + ".json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    days = sorted((f[:-5] for f in os.listdir(os.path.join(DATA, "tech")) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f)), reverse=True)
    json.dump(days, open(os.path.join(DATA, "tech", "index.json"), "w", encoding="utf-8"))
    print(f"wrote tech.json for {a.today}; archive has {len(days)} days", file=sys.stderr)


if __name__ == "__main__":
    main()
