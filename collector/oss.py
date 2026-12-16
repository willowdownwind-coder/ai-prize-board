#!/usr/bin/env python3
"""Open-source project finder: a growing catalog of useful GitHub projects, by industry and by use.

Writes data/oss.json. Python 3 standard library only.

  python3 collector/oss.py          add today's rising repositories (from data/tech.json) to the catalog
  python3 collector/oss.py --full   also run the GitHub topic searches below (about 70 requests; done weekly)

A project stays in the catalog once found. A full run refreshes stars, activity and description of
every project its searches return; projects that leave the searches keep their last known numbers.
The first run always does a full run. Set GITHUB_TOKEN for the higher search rate limit (the Actions
token is enough).
"""
import argparse, datetime as dt, hashlib, json, os, re, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tech import BLOCK_RE, CATS, JST, clip, get_json  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
OUT = os.path.join(DATA, "oss.json")
I18N = os.path.join(DATA, "oss_i18n.json")  # translated descriptions, see enrich.py oss
MIN_STARS = 300

# GitHub topics searched for each industry and each use; the most-starred projects of each are taken.
# A project that carries one of an industry's topics belongs to that industry even if another search found it.
IND_TOPICS = {
    "commerce": ["e-commerce", "ecommerce", "shopify", "point-of-sale", "woocommerce"],
    "education": ["education", "edtech", "lms", "flashcards", "language-learning"],
    "finance": ["finance", "accounting", "personal-finance", "quantitative-finance", "invoice", "trading-bot"],
    "health": ["healthcare", "medical", "medical-imaging", "fitness", "mental-health"],
    "media": ["marketing", "cms", "headless-cms", "social-media", "seo", "newsletter"],
    "office": ["crm", "erp", "project-management", "helpdesk", "hrms", "collaboration"],
}
USE_TOPICS = {
    "agent": ["ai-agents", "mcp", "workflow-automation"], "chat": ["llm", "chatbot"],
    "code": ["developer-tools", "cli", "code-editor"], "vision": ["image-generation", "computer-vision", "ocr"],
    "video": ["video-generation", "video-editing"], "audio": ["text-to-speech", "speech-recognition", "music"],
    "3d": ["game-engine", "gaussian-splatting"], "knowledge": ["rag", "knowledge-base", "note-taking"],
    "data": ["data-visualization", "web-scraping", "analytics"], "infra": ["self-hosted", "llm-inference"],
    "security": ["security", "privacy"], "productivity": ["productivity", "macos-app"],
}
# phrases in a description that clearly name an industry (single words such as "learning" or "trading"
# are too loose: "machine learning", "trading card game")
IND_RE = {
    "commerce": r"e-?commerce|online (?:store|shop)|shopping cart|storefront|point of sale|\bpos system|inventory management|order management|shopify|woocommerce|电商|商城",
    "education": r"\beducation(?!al purpose)|e-learning|learning management|online courses? platform|for (?:students|teachers)|flashcards?|language learning|classroom|教育",
    "finance": r"\bfinance|financial|(?<!cost )accounting|invoic|bookkeeping|algorithmic trading|quantitative trading|stock (?:market|analysis)|trading (?:bot|engine|strateg|platform)|portfolio track|personal budget|金融|量化(?:交易|投资)|股票",
    "health": r"healthcare|medical|health records|\bclinic|hospital|fitness|workout|mental health|\bpatients?\b|医疗|健康",
    "media": r"marketing|\bseo\b|social media (?:management|schedul|marketing|automation)|headless cms|\bcms\b|newsletter|blogging|自媒体",
    "office": r"\bcrm\b|project management|\berp\b|kanban|collaboration (?:suite|platform for teams)|helpdesk|time track|human resources|办公|协同",
}
IND_RE = {k: re.compile(v, re.I) for k, v in IND_RE.items()}


def industries(desc, topics, found_by=None):
    tset = set(topics or [])
    got = {k for k, ts in IND_TOPICS.items() if tset & set(ts)}
    got |= {k for k, rx in IND_RE.items() if rx.search(desc or "")}
    if found_by:
        got.add(found_by)
    return sorted(got)


# kept out of the catalog on top of the site-wide BLOCK_RE: tools for watching people without their knowledge,
# and the kinds of projects the post drafts (posts.html POST_SKIP) also leave out
EXTRA_BLOCK = re.compile(r"\bstalk|spy on|doxx|track (?:your|someone'?s) (?:partner|girlfriend|boyfriend|wife|husband)|"
                         r"uncensor|abliterat|jailbreak|face ?swap|deepfake|\bcrack(?:ed|ing)? (?:software|license)|pirat", re.I)


def uses(name, desc, topics, found_by=()):
    """Up to three uses. A use whose topic search found the project comes first; the others need
    two keyword hits, a hit in the project's own topics counting twice (topics are chosen by the
    authors, a single word in a description often is not what the project is for)."""
    words = re.sub(r":[a-z0-9_+-]+:", " ", f"{name.replace('-', ' ')} {desc or ''}")  # :video_game: emoji codes
    ttext = " ".join(topics or []).replace("-", " ")
    score = {k: 2 * len(rx.findall(ttext)) + len(rx.findall(words)) for k, rx in CATS}
    kw = [k for k, _ in sorted(((k, v) for k, v in score.items() if v >= 2), key=lambda kv: -kv[1])]
    got = list(dict.fromkeys(list(found_by) + kw))[:3]
    return got or ["other"]


def desc_hash(d):
    return hashlib.sha1((d or "").encode("utf-8")).hexdigest()[:12]


def blocked(name, desc, topics):
    t = " ".join([name, desc or ""] + list(topics or []))
    return bool(BLOCK_RE.search(t) or EXTRA_BLOCK.search(t))


def from_api(r, ind=None, use=None):
    """A catalog entry from a GitHub search result."""
    topics = r.get("topics") or []
    nm = r["full_name"]
    return {
        "n": nm, "d": clip(r.get("description"), 220), "s": r["stargazers_count"],
        "f": r.get("forks_count", 0), "l": r.get("language") or "",
        "lic": ((r.get("license") or {}).get("spdx_id") or "").replace("NOASSERTION", ""),
        "p": (r.get("pushed_at") or "")[:10], "c": (r.get("created_at") or "")[:10], "a": bool(r.get("archived")),
        "h": r.get("homepage") or "", "t": topics[:8],
        "ind": industries(r.get("description"), topics, ind), "ind_src": [ind] if ind else [],
        "use": uses(nm, r.get("description"), topics, [use] if use else []), "use_src": [use] if use else [],
    }


def merge(cat, new, today):
    old = cat.get(new["n"])
    if old:
        # industries from any earlier topic search stay; keyword guesses are recomputed from the new text
        new["ind_src"] = sorted(set(new.get("ind_src", [])) | set(old.get("ind_src", [])))
        new["ind"] = sorted(set(new["ind"]) | set(new["ind_src"]))
        new["use_src"] = sorted(set(new.get("use_src", [])) | set(old.get("use_src", [])))
        new["added"] = old.get("added") or today
        if old.get("rise"):
            new["rise"] = old["rise"]
    else:
        new["added"] = today
    cat[new["n"]] = new


def search_topics(cat, today, hdr):
    pause = 2.2 if "Authorization" in hdr else 6.5  # search API: 30 or 10 requests a minute
    jobs = [(t, k, None) for k, ts in IND_TOPICS.items() for t in ts] + \
           [(t, None, k) for k, ts in USE_TOPICS.items() for t in ts]
    for i, (topic, ind, use) in enumerate(jobs):
        q = f"topic:{topic} stars:>{MIN_STARS} archived:false"
        res = get_json("https://api.github.com/search/repositories?" +
                       urllib.parse.urlencode({"q": q, "sort": "stars", "order": "desc", "per_page": 40}), hdr)
        got = 0
        for r in (res or {}).get("items", []):
            if r.get("fork") or blocked(r["full_name"], r.get("description"), r.get("topics")):
                continue
            merge(cat, from_api(r, ind, use), today)
            got += 1
        print(f"  [{i + 1}/{len(jobs)}] topic:{topic} -> {got}", file=sys.stderr)
        time.sleep(pause)


def refresh_thin(cat, today, hdr, limit=150):
    """Entries that came only from the daily list lack licence, forks and activity; fill them in,
    several repositories per search request (repo:a/b repo:c/d ...)."""
    thin = [p["n"] for p in cat.values() if p.get("rise") and not p.get("f") and not p.get("lic")][:limit]
    pause = 2.2 if "Authorization" in hdr else 6.5
    done = 0
    for i in range(0, len(thin), 10):
        q = " ".join("repo:" + n for n in thin[i:i + 10])
        res = get_json("https://api.github.com/search/repositories?" +
                       urllib.parse.urlencode({"q": q, "per_page": 100}), hdr)
        for r in (res or {}).get("items", []):
            if r["full_name"] not in cat:
                continue
            if r.get("fork") or blocked(r["full_name"], r.get("description"), r.get("topics")):
                cat.pop(r["full_name"], None)
                continue
            merge(cat, from_api(r), today)
            done += 1
        time.sleep(pause)
    print(f"  filled in {done} of {len(thin)} entries from the daily list", file=sys.stderr)


def add_rising(cat, today):
    """Repositories on today's tech list join once they pass MIN_STARS; ones already in get today's stars."""
    try:
        tech = json.load(open(os.path.join(DATA, "tech.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    added = 0
    for x in tech.get("github", []):
        nm, desc, tags = x["name"], x.get("desc") or "", x.get("tags") or []
        if blocked(nm, desc, tags):
            continue
        if nm in cat:
            cat[nm]["s"] = max(cat[nm]["s"], x.get("stars", 0))
            cat[nm]["rise"] = today
            continue
        if x.get("stars", 0) < MIN_STARS:
            continue
        # tech.json keeps the language first, then up to four topics
        lang = tags[0] if tags and not re.fullmatch(r"[a-z0-9-]+", tags[0]) else ""
        topics = tags[1:] if lang else tags
        cat[nm] = {"n": nm, "d": clip(desc, 220), "s": x["stars"], "f": 0, "l": lang, "lic": "", "p": today,
                   "c": x.get("created", ""), "a": False, "h": x.get("homepage") or "", "t": topics,
                   "ind": industries(desc, topics), "ind_src": [],
                   "use": uses(nm, desc, topics), "use_src": [], "added": today, "rise": today}
        added += 1
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="also run the GitHub topic searches")
    a = ap.parse_args()
    today = dt.datetime.now(JST).date().isoformat()
    try:
        doc = json.load(open(OUT, encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    cat = {p["n"]: p for p in doc.get("projects", [])}
    full = a.full or not cat
    hdr = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if os.environ.get("GITHUB_TOKEN"):
        hdr["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    before = len(cat)
    if full:
        search_topics(cat, today, hdr)
    n_rising = add_rising(cat, today)
    if full:
        refresh_thin(cat, today, hdr)
    # entries saved before a rule was changed are re-checked on every run
    cat = {k: p for k, p in cat.items() if not blocked(p["n"], p.get("d"), p.get("t"))}
    for p in cat.values():
        p["d"] = clip(p.get("d"), 220)
        p["ind"] = sorted(set(industries(p.get("d"), p.get("t"))) | set(p.get("ind_src", [])))
        p["use"] = uses(p["n"], p.get("d"), p.get("t"), p.get("use_src", []))
    projects = sorted(cat.values(), key=lambda p: -p["s"])
    if not projects:
        print("oss: nothing collected; keeping the old file", file=sys.stderr)
        return
    save({"updated": dt.datetime.now(JST).isoformat(timespec="minutes"),
          "full": today if full else doc.get("full", ""), "count": len(projects), "projects": projects})
    by = {k: sum(1 for p in projects if k in p["ind"]) for k in IND_TOPICS}
    print(f"oss: {len(projects)} projects ({len(projects) - before:+d}; {n_rising} from today's rising list)"
          f"{' after a full refresh' if full else ''}; by industry {by}", file=sys.stderr)


def load_i18n():
    try:
        return json.load(open(I18N, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_i18n(tr):
    """Write data/oss_i18n.json, one project per line."""
    with open(I18N + ".tmp", "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(json.dumps(k, ensure_ascii=False) + ":" + json.dumps(v, ensure_ascii=False, separators=(",", ":"))
                                    for k, v in sorted(tr.items())) + "\n}\n")
    os.replace(I18N + ".tmp", I18N)


def save(out):
    """Write data/oss.json, with each description's zh/ja/en translation attached while it still
    matches the current description (otherwise the page shows the original text)."""
    tr = load_i18n()
    n_tr = 0
    for p in out["projects"]:
        e = tr.get(p["n"])
        if e and p.get("d") and e.get("h") == desc_hash(p["d"]):
            p["tr"] = {l: e[l] for l in ("zh", "ja", "en") if e.get(l)}
            n_tr += 1
        else:
            p.pop("tr", None)
    projects = out["projects"]
    # one project per line keeps the daily commits small and readable as diffs
    with open(OUT, "w", encoding="utf-8") as f:
        head = json.dumps({k: v for k, v in out.items() if k != "projects"}, ensure_ascii=False)[:-1]
        f.write(head + ',"projects":[\n')
        f.write(",\n".join(json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in projects))
        f.write("\n]}\n")
    print(f"oss: {n_tr} of {len(projects)} descriptions have translations", file=sys.stderr)


if __name__ == "__main__":
    main()
