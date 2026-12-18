#!/usr/bin/env python3
"""AI steps for AI Prize Board, run around collect.py in the daily job.

  python3 enrich.py pr          read Japanese press releases on PR TIMES, ask Claude which ones are
                                open AI contest calls, and store the extracted details in
                                data/pr_cache.json (collect.py merges the open ones)
  python3 enrich.py translate   translate name / summary / prize / eligibility of every listed
                                contest into zh, ja and en; stored in data/i18n.json
  python3 enrich.py oss         translate open-source project descriptions (data/oss.json) that have
                                no translation yet into zh, ja and en; stored in data/oss_i18n.json
  python3 enrich.py papers      translate the titles and one-line summaries of the daily papers
                                (data/papers/) into zh and ja; stored in data/papers_i18n.json

Both steps cache their results in the repo, so each release is judged once and each contest is
translated once (again only if its text changes). Without ANTHROPIC_API_KEY both steps do nothing.
The model is set by APB_MODEL (default claude-opus-5-5).
"""
import argparse, datetime as dt, hashlib, json, os, re, sys, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collect import Fetcher, JST, text_of  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
MODEL = os.environ.get("APB_MODEL") or "claude-opus-5-5"
# server-side refusal fallback is offered on these models (not on Haiku)
FALLBACK_OK = ("claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(p, obj):
    tmp = p + ".tmp"
    json.dump(obj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, p)


class Claude:
    """Thin wrapper: one JSON-schema-constrained request -> parsed dict, or None on any failure."""

    def __init__(self):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(max_retries=4, timeout=180.0)
        self.used_in = self.used_out = 0

    def ask(self, system, user, schema, max_tokens=16000):
        a = self.anthropic
        kw = dict(model=MODEL, max_tokens=max_tokens, system=system,
                  messages=[{"role": "user", "content": user}],
                  output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}})
        try:
            if MODEL in FALLBACK_OK:
                r = self.client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
            else:
                r = self.client.messages.create(**kw)
        except a.AuthenticationError:
            print("  ! API key rejected; stopping AI steps", file=sys.stderr)
            raise SystemExit(0)
        except a.RateLimitError:
            print("  ! rate limited after retries; skipping", file=sys.stderr)
            return None
        except a.APIStatusError as e:
            print(f"  ! API error {e.status_code}: {e.message[:200]}", file=sys.stderr)
            return None
        except a.APIConnectionError:
            print("  ! network error reaching the API; skipping", file=sys.stderr)
            return None
        self.used_in += r.usage.input_tokens
        self.used_out += r.usage.output_tokens
        if r.stop_reason != "end_turn":
            print(f"  ! stop_reason={r.stop_reason}; skipping", file=sys.stderr)
            return None
        txt = next((b.text for b in r.content if b.type == "text"), "")
        try:
            return json.loads(txt)
        except ValueError:
            return None

    def report(self):
        print(f"  tokens: in {self.used_in}, out {self.used_out} ({MODEL})", file=sys.stderr)


def claude_or_none():
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY not set: AI step skipped", file=sys.stderr)
        return None
    try:
        return Claude()
    except ImportError:
        print("anthropic package not installed: AI step skipped", file=sys.stderr)
        return None


# ===================== press releases (PR TIMES) =====================
PR_QUERIES = ["生成AI コンテスト", "AI コンテスト 募集", "AIアート コンテスト", "AI動画 コンテスト",
              "AIイラスト 募集", "AI 作品募集", "AI アワード 募集", "AI ハッカソン 参加者募集",
              "生成AI 公募", "AI 賞金"]
PR_POS = re.compile(r"募集|開催|応募|エントリー|コンテスト|アワード|AWARD|Award|コンペ|ハッカソン|グランプリ|チャレンジ|公募|賞")
PR_NEG = re.compile(r"受賞|決定|発表|入賞|結果|表彰|授賞|選出|ノミネート|採択|登壇|講義|最優秀|グランプリが|に参加|出展|"
                    r"提供開始|発売|導入|セミナー|ウェビナー|講座|調査|最終審査|ファイナリスト|レポート|記者会見|面談|研修|受講")
PR_DAYS = 120          # only releases this recent can still be open
PR_MAX_NEW = 40        # cap on releases sent to Claude per run

PR_SYSTEM = """You read Japanese press releases for a public index of open AI contests (AI video, image, music, writing, app/dev, idea contests).
Decide whether the release announces a contest, award or hackathon that the public (individuals or teams) can still enter on the given date, and whether it is about AI.
Rules:
- is_open_call is false for results/winner announcements, events without entries, product launches, seminars, recruiting jobs, or calls whose entry period has ended before the given date.
- ai is "focus" when AI or generative AI is the theme or a named category; "allowed" when AI-made entries are explicitly allowed; "none" when AI is not involved or AI-made entries are banned.
- deadline is the last day to submit entries (YYYY-MM-DD). If the year is omitted, infer it from the release date. Empty string if not stated.
- entry_url: the official entry or guidelines page, chosen only from the provided link list; empty string if none fits.
- prize: the prizes in brief as written (Japanese, max 80 chars), e.g. "グランプリ20万円ほか 総額150万円". Empty if none.
- eligibility: who may enter, brief (Japanese, max 60 chars). Empty if not stated.
- summary: one or two Japanese sentences (max 120 chars) on what to make and how to enter.
- free: "yes" if entry is free, "no" if there is a fee, "unknown" otherwise.
Use only facts written in the release."""

PR_SCHEMA = {
    "type": "object",
    "properties": {
        "is_open_call": {"type": "boolean"},
        "ai": {"type": "string", "enum": ["focus", "allowed", "none"]},
        "name": {"type": "string"},
        "organizer": {"type": "string"},
        "deadline": {"type": "string"},
        "entry_url": {"type": "string"},
        "prize": {"type": "string"},
        "eligibility": {"type": "string"},
        "summary": {"type": "string"},
        "categories": {"type": "array", "items": {"type": "string", "enum": ["video", "image", "music", "writing", "dev", "idea", "multi"]}},
        "free": {"type": "string", "enum": ["yes", "no", "unknown"]},
    },
    "required": ["is_open_call", "ai", "name", "organizer", "deadline", "entry_url", "prize", "eligibility", "summary", "categories", "free"],
    "additionalProperties": False,
}


def pr_title_ok(title):
    t = re.sub(r"(開催|実施|募集)決定", "開催", title)
    if re.search(r"応募受付|募集中|募集開始|募集スタート|エントリー受付|参加者募集|作品募集|を募集|応募締切", t):
        return True  # an explicit call for entries outweighs words like 表彰 or 受賞 in the same headline
    return bool(PR_POS.search(t)) and not PR_NEG.search(t)


def pr_candidates(f, today):
    """Release URL -> (title, date) from PR TIMES keyword searches, pre-filtered by title."""
    out, oldest = {}, (dt.date.fromisoformat(today) - dt.timedelta(days=PR_DAYS)).isoformat()
    for q in PR_QUERIES:
        url = "https://prtimes.jp/main/action.php?run=html&page=searchkey&search_word=" + urllib.parse.quote(q)
        h = f.get(url)
        for m in re.finditer(r'<a[^>]*href="(/main/html/rd/p/[0-9.]+\.html)"[^>]*>(.*?)</a>', h, re.S):
            t = text_of(m.group(2))
            if not t:
                continue
            d = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*\d{1,2}時\d{1,2}分$", t)
            date = f"{d.group(1)}-{int(d.group(2)):02d}-{int(d.group(3)):02d}" if d else today
            title = re.sub(r"(\d{4}年\d{1,2}月\d{1,2}日\s*\d{1,2}時\d{1,2}分|\d+\s*(?:分|時間)前)$", "", t).strip()
            if date < oldest or not pr_title_ok(title):
                continue
            out["https://prtimes.jp" + m.group(1)] = (title, date)
    return out


def pr_release(f, url):
    """(headline, date, organizer, body text, outbound links) of one release."""
    h = f.get(url)
    if not h:
        return None
    art = next((b for b in re.findall(r'<script[^>]*ld\+json[^>]*>(.*?)</script>', h, re.S) if "NewsArticle" in b), "")
    try:
        meta = json.loads(art)
        meta = next(x for x in (meta if isinstance(meta, list) else [meta]) if x.get("@type") == "NewsArticle")
    except (ValueError, StopIteration):
        meta = {}
    i = h.find("<article")
    body_h = h[i:] if i >= 0 else h
    body = text_of(body_h)
    head = meta.get("headline") or ""
    j = body.find(head[:30]) if head else -1
    body = body[j:] if j >= 0 else body
    body = re.split(r"\n(?:すべての画像|会社概要|このプレスリリース内で紹介|記事掲載数)", body)[0][:5000]
    links = []
    for u in re.findall(r'href="(https?://[^"]+)"', body_h):
        u = u.replace("&amp;", "&")
        host = urllib.parse.urlparse(u).netloc
        if any(x in host for x in ("prtimes.jp", "prcdn", "line.me", "hatena")) or re.search(r"/sharer|/intent/|/share\?", u):
            continue
        if u not in links:
            links.append(u)
    return head, (meta.get("datePublished") or "")[:10], (meta.get("author") or {}).get("name"), body, links[:40]


def run_pr(f, today):
    cache_p = os.path.join(DATA, "pr_cache.json")
    cache = load(cache_p, {})
    cands = pr_candidates(f, today)
    new = [u for u in sorted(cands, key=lambda u: cands[u][1], reverse=True) if u not in cache]
    print(f"PR TIMES: {len(cands)} candidate releases, {len(new)} not judged yet", file=sys.stderr)
    cl = claude_or_none() if new else None
    if cl:
        for u in new[:PR_MAX_NEW]:
            rel = pr_release(f, u)
            if not rel:
                continue
            head, pub, org, body, links = rel
            if head and not pr_title_ok(head):  # full headline shows it is a result/report: no need to ask
                cache[u] = {"is_open_call": False, "ai": "none", "name": head, "judged": today, "by": "headline"}
                continue
            user = (f"Today: {today}\nRelease date: {pub or cands[u][1]}\nPublisher: {org or ''}\nHeadline: {head}\n\n"
                    f"Links in the release:\n" + "\n".join(links) + f"\n\nRelease text:\n{body}")
            res = cl.ask(PR_SYSTEM, user, PR_SCHEMA, max_tokens=4000)
            if res is None:
                continue
            res["pub"] = pub or cands[u][1]
            res["publisher"] = org
            res["judged"] = today
            if res["entry_url"] and res["entry_url"] not in links:  # only accept links that are in the release
                res["entry_url"] = ""
            cache[u] = res
            ok = res["is_open_call"] and res["ai"] != "none"
            print(f"  {'+' if ok else '-'} {res['deadline'] or '?':10} {res['name'][:50] or head[:50]}", file=sys.stderr)
        cl.report()
    # forget judgements older than a year so the file stays small
    old = (dt.date.fromisoformat(today) - dt.timedelta(days=365)).isoformat()
    cache = {u: r for u, r in cache.items() if r.get("judged", today) >= old}
    save(cache_p, cache)


# ===================== translation =====================
LANGS = ("zh", "ja", "en")
FIELDS = ("name", "summary", "prize_text", "elig")
TR_BATCH = 12

TR_SYSTEM = """You translate listings on a trilingual index of AI contests (zh = Simplified Chinese, ja = Japanese, en = English).
For each item, translate every non-empty field into all three languages; for the item's own language, return the text unchanged.
Keep contest titles recognisable: keep brand, product and tool names, hashtags and quoted titles in their original script, and translate only the descriptive words around them.
Keep every number, amount and currency exactly as written (do not convert currencies). Keep it concise and natural. Empty input fields stay empty strings."""

_TF = {"type": "object", "properties": {k: {"type": "string"} for k in FIELDS},
       "required": list(FIELDS), "additionalProperties": False}
TR_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"}, **{l: _TF for l in LANGS}},
        "required": ["id", *LANGS], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}


def src_hash(c):
    return hashlib.sha1(json.dumps([c.get("lang")] + [c.get(k) or "" for k in FIELDS], ensure_ascii=False).encode()).hexdigest()[:12]


def run_translate():
    contests = load(os.path.join(DATA, "contests.json"), {}).get("contests", [])
    i18n_p = os.path.join(DATA, "i18n.json")
    i18n = load(i18n_p, {})
    if not contests:
        print("translate: no contests.json yet; nothing to do", file=sys.stderr)
        return
    todo = [c for c in contests if i18n.get(c["id"], {}).get("h") != src_hash(c)]
    print(f"translate: {len(contests)} contests, {len(todo)} need translation", file=sys.stderr)
    cl = claude_or_none() if todo else None
    if cl:
        for i in range(0, len(todo), TR_BATCH):
            batch = todo[i:i + TR_BATCH]
            items = [{"id": c["id"], "lang": c.get("lang") or "en", **{k: c.get(k) or "" for k in FIELDS}} for c in batch]
            res = cl.ask(TR_SYSTEM, json.dumps({"items": items}, ensure_ascii=False), TR_SCHEMA)
            if not res:
                continue
            got = {x["id"]: x for x in res.get("items", [])}
            for c in batch:
                x = got.get(c["id"])
                if not x:
                    continue
                e = {"h": src_hash(c)}
                for l in LANGS:
                    if l == c.get("lang"):
                        continue
                    e[l] = {k: v.strip() for k, v in x[l].items() if v.strip() and c.get(k)}
                i18n[c["id"]] = e
            print(f"  translated {min(i + TR_BATCH, len(todo))}/{len(todo)}", file=sys.stderr)
        cl.report()
    live = {c["id"] for c in contests}
    save(i18n_p, {k: v for k, v in i18n.items() if k in live})


OSS_BATCH = 40
OSS_MAX = 400          # descriptions sent per run at most
OSS_SYSTEM = """You translate one-line descriptions of open-source GitHub projects for a trilingual catalog.
For each item give natural, concise Simplified Chinese (zh), Japanese (ja) and English (en) versions.
Keep product names, code names and technical terms as they are. Keep the meaning; do not add claims.
If the source is already in one of the languages, return it lightly cleaned for that language. Max 120 characters each."""
OSS_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"n": {"type": "string"}, "zh": {"type": "string"}, "ja": {"type": "string"}, "en": {"type": "string"}},
        "required": ["n", "zh", "ja", "en"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}


def run_oss():
    import oss
    doc = load(oss.OUT, {})
    projects = doc.get("projects", [])
    tr = oss.load_i18n()
    todo = [p for p in projects if p.get("d") and tr.get(p["n"], {}).get("h") != oss.desc_hash(p["d"])][:OSS_MAX]
    print(f"oss: {len(projects)} projects, {len(todo)} descriptions to translate this run", file=sys.stderr)
    cl = claude_or_none() if todo else None
    if cl:
        for i in range(0, len(todo), OSS_BATCH):
            batch = todo[i:i + OSS_BATCH]
            res = cl.ask(OSS_SYSTEM, json.dumps({"items": [{"n": p["n"], "d": p["d"]} for p in batch]}, ensure_ascii=False), OSS_SCHEMA)
            got = {x["n"]: x for x in (res or {}).get("items", [])}
            for p in batch:
                x = got.get(p["n"])
                if x and all(x[l].strip() for l in LANGS):
                    tr[p["n"]] = {"h": oss.desc_hash(p["d"]), **{l: x[l].strip() for l in LANGS}}
            print(f"  translated {min(i + OSS_BATCH, len(todo))}/{len(todo)}", file=sys.stderr)
        cl.report()
    live = {p["n"] for p in projects}
    oss.save_i18n({k: v for k, v in tr.items() if k in live})
    if projects:
        oss.save(doc)


PAP_BATCH = 30
PAP_MAX = 300          # papers sent per run at most (newest first)
PAP_SYSTEM = """You translate the titles and one-line summaries of new AI research papers for a trilingual daily list.
For each item give a natural Simplified Chinese (zh) and Japanese (ja) title and summary.
Keep model names, method names, dataset names and other technical terms as they are when there is no settled translation.
Keep the meaning exactly; do not add claims or results that are not in the English. Title max 80 characters, summary max 120."""
PAP_SCHEMA = {
    "type": "object",
    "properties": {"items": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "string"},
                       "zh": {"type": "object", "properties": {"t": {"type": "string"}, "s": {"type": "string"}}, "required": ["t", "s"], "additionalProperties": False},
                       "ja": {"type": "object", "properties": {"t": {"type": "string"}, "s": {"type": "string"}}, "required": ["t", "s"], "additionalProperties": False}},
        "required": ["id", "zh", "ja"], "additionalProperties": False}}},
    "required": ["items"], "additionalProperties": False,
}


def run_papers():
    import papers
    tr = papers.load_i18n()
    todo, seen = [], set()
    for d in papers.days_on_disk():
        for x in load(os.path.join(papers.DIR, d + ".json"), {}).get("papers", []):
            if x["id"] in seen:
                continue
            seen.add(x["id"])
            if tr.get(x["id"], {}).get("h") != papers.text_hash(x):
                todo.append(x)
    todo = todo[:PAP_MAX]
    print(f"papers: {len(seen)} papers, {len(todo)} to translate this run", file=sys.stderr)
    cl = claude_or_none() if todo else None
    if cl:
        for i in range(0, len(todo), PAP_BATCH):
            batch = todo[i:i + PAP_BATCH]
            res = cl.ask(PAP_SYSTEM, json.dumps({"items": [{"id": x["id"], "title": x["title"], "summary": x["sum"]} for x in batch]}, ensure_ascii=False), PAP_SCHEMA)
            got = {x["id"]: x for x in (res or {}).get("items", [])}
            for x in batch:
                y = got.get(x["id"])
                if y and all(y[l]["t"].strip() for l in ("zh", "ja")):
                    tr[x["id"]] = {"h": papers.text_hash(x), **{l: {k: v.strip() for k, v in y[l].items()} for l in ("zh", "ja")}}
            print(f"  translated {min(i + PAP_BATCH, len(todo))}/{len(todo)}", file=sys.stderr)
        cl.report()
    save(papers.I18N, {k: v for k, v in tr.items() if k in seen})
    papers.refresh_tr()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["pr", "translate", "oss", "papers"])
    ap.add_argument("--cache", default=os.path.join(HERE, ".cache"))
    ap.add_argument("--today", default=dt.datetime.now(JST).date().isoformat())
    a = ap.parse_args()
    if a.step == "pr":
        run_pr(Fetcher(a.cache), a.today)
    elif a.step == "oss":
        run_oss()
    elif a.step == "papers":
        run_papers()
    else:
        run_translate()


if __name__ == "__main__":
    main()
