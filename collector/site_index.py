#!/usr/bin/env python3
"""RSS feeds and the site-wide search index, built from the data the other collectors wrote.

  feeds/tech-{zh,ja,en}.xml     one item per day: the top entries of the tech daily list
  feeds/papers-{zh,ja,en}.xml   one item per paper, the last few days of Hugging Face Daily Papers
  feeds/models-{zh,ja,en}.xml   one item per newly listed model and per price change
  data/search.json              compact index of every page's entries for search.html

Run last in the daily job, after the collectors and the translation steps. Standard library only.
The site's public address comes from SITE_URL (default: the GitHub Pages address).
"""
import datetime as dt, email.utils, html, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "data")
FEEDS = os.path.join(ROOT, "feeds")
SITE = (os.environ.get("SITE_URL") or "https://willowdownwind-coder.github.io/ai-prize-board/").rstrip("/") + "/"
JST = dt.timezone(dt.timedelta(hours=9))
LANGS = ("zh", "ja", "en")

TXT = {
    "tech": {"zh": ("AI黑科技日榜", "每天的 GitHub 新星项目、Hugging Face 热门模型和应用、Show HN 新作"),
             "ja": ("AIテック日報", "GitHub 注目の新作、Hugging Face 話題のモデルとアプリ、Show HN の新作を毎日"),
             "en": ("AI Tech Daily", "Rising GitHub repositories, trending Hugging Face models and apps, and Show HN launches, every day")},
    "papers": {"zh": ("每日 AI 论文", "Hugging Face 每日精选的 AI 论文，附一句话摘要和代码链接"),
               "ja": ("今日のAI論文", "Hugging Face が毎日選ぶAI論文。1行要約とコードへのリンク付き"),
               "en": ("Daily AI Papers", "AI papers picked on Hugging Face Daily Papers, with one-line summaries and code links")},
    "models": {"zh": ("AI 模型上新与调价", "OpenRouter 新收录的 AI 模型和 API 价格变动"),
               "ja": ("AIモデルの新着と価格変更", "OpenRouter に新しく登録されたAIモデルと API 価格の変更"),
               "en": ("New AI models and price changes", "AI models newly listed on OpenRouter and API price changes")},
}
SEC = {"github": ("GitHub 新星", "GitHub 注目の新作", "Rising on GitHub"), "hf_spaces": ("热门AI应用", "話題のAIアプリ", "Trending AI apps"),
       "hf_models": ("热门模型", "話題のモデル", "Trending models"), "show_hn": ("开发者新作", "開発者の新作", "Show HN")}
WORDS = {"day": ("{d} 的榜单", "{d} の一覧", "List for {d}"), "new": ("新模型：", "新モデル：", "New model: "),
         "down": ("降价：", "値下げ：", "Price cut: "), "up": ("涨价：", "値上げ：", "Price rise: "),
         "price": ("每百万 tokens 输入 / 输出（美元）", "100万トークンあたり 入力 / 出力（米ドル）", "per million tokens, input / output (USD)"),
         "was": ("原价", "旧価格", "was"), "code": ("代码", "コード", "Code"), "ii": ("智能指数", "知能指数", "Intelligence Index"),
         "more": ("完整榜单", "一覧をすべて見る", "Full list")}
PAPER_FEED_DAYS = 3
MODEL_FEED_DAYS = 60
TECH_FEED_DAYS = 14
SEARCH_PAPER_DAYS = 14


def load(p, default=None):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def li(l):
    return LANGS.index(l)


def rfc822(day, hour=6):
    d = dt.datetime.fromisoformat(day[:10]).replace(hour=hour, tzinfo=JST)
    return email.utils.format_datetime(d)


def esc(s):
    return html.escape(str(s or ""), quote=True)


def feed(name, lang, items):
    title, desc = TXT[name][lang]
    page = {"tech": "./", "papers": "papers.html", "models": "models.html?tab=time"}[name]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">', "<channel>",
           f"<title>{esc(title)}</title>", f"<link>{esc(SITE + page)}</link>", f"<description>{esc(desc)}</description>",
           f"<language>{'zh-cn' if lang == 'zh' else lang}</language>",
           f'<atom:link href="{esc(SITE)}feeds/{name}-{lang}.xml" rel="self" type="application/rss+xml"/>',
           f"<lastBuildDate>{email.utils.format_datetime(dt.datetime.now(dt.timezone.utc))}</lastBuildDate>"]
    for it in items:
        out += ["<item>", f"<title>{esc(it['title'])}</title>", f"<link>{esc(it['link'])}</link>",
                f'<guid isPermaLink="false">{esc(it["guid"])}</guid>', f"<pubDate>{it['date']}</pubDate>",
                f"<description>{esc(it['html'])}</description>", "</item>"]
    out += ["</channel>", "</rss>", ""]
    with open(os.path.join(FEEDS, f"{name}-{lang}.xml"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def a(url, text):
    return f'<a href="{esc(url)}">{esc(text)}</a>'


# ---------------------------------------------------------------- tech
def tech_items(lang):
    days = (load(os.path.join(DATA, "tech", "index.json"), []) or [])[:TECH_FEED_DAYS]
    items = []
    for d in days:
        doc = load(os.path.join(DATA, "tech", d + ".json"), {})
        if not doc:
            continue
        parts = []
        for k in ("github", "hf_spaces", "hf_models", "show_hn"):
            rows = (doc.get(k) or [])[:10 if k == "github" else 5]
            if not rows:
                continue
            parts.append(f"<h3>{esc(SEC[k][li(lang)])}</h3><ol>" + "".join(
                f"<li>{a(x.get('url'), x.get('name'))}{(' — ' + esc(x['desc'])) if x.get('desc') else ''}</li>" for x in rows) + "</ol>")
        parts.append(f"<p>{a(SITE + '#' + lang, WORDS['more'][li(lang)])}</p>")
        items.append({"title": f"{TXT['tech'][lang][0]} · " + WORDS["day"][li(lang)].format(d=d), "link": SITE + "#" + lang,
                      "guid": f"tech-{d}", "date": rfc822(d), "html": "".join(parts)})
    return items


# ---------------------------------------------------------------- papers
def paper_days(n):
    days = (load(os.path.join(DATA, "papers", "index.json"), []) or [])[:n]
    seen, out = set(), []
    for d in days:
        for x in (load(os.path.join(DATA, "papers", d + ".json"), {}) or {}).get("papers", []):
            if x["id"] not in seen:
                seen.add(x["id"])
                out.append(x)
    return out


def ptext(x, lang):
    tr = (x.get("tr") or {}).get(lang) or {}
    return tr.get("t") or x["title"], tr.get("s") or x.get("sum") or ""


def paper_items(lang):
    items = []
    for x in paper_days(PAPER_FEED_DAYS):
        t, s = ptext(x, lang)
        hf = "https://huggingface.co/papers/" + x["id"]
        body = [f"<p>{esc(s)}</p>"] if s else []
        if t != x["title"]:
            body.append(f"<p><i>{esc(x['title'])}</i></p>")
        links = [a("https://arxiv.org/abs/" + x["id"], "arXiv " + x["id"]), a(hf, "Hugging Face")]
        if x.get("gh"):
            links.append(a(x["gh"], WORDS["code"][li(lang)]))
        body.append("<p>" + " · ".join(links) + f" · ▲ {x.get('up') or 0}</p>")
        items.append({"title": t, "link": hf, "guid": "paper-" + x["id"], "date": rfc822(x.get("day") or x.get("pub") or "2026-01-01"), "html": "".join(body)})
    return items


# ---------------------------------------------------------------- models
def usd(v):
    if v is None:
        return "—"
    return "$" + (f"{v:.4f}".rstrip("0").rstrip(".") if v < 1 else f"{v:,.2f}".rstrip("0").rstrip("."))


def model_items(lang, models):
    rows = models.get("rows") or []
    cutoff = (dt.datetime.now(JST).date() - dt.timedelta(days=MODEL_FEED_DAYS)).isoformat()
    W = {k: v[li(lang)] for k, v in WORDS.items()}
    items = []
    for m in rows:
        link = f"https://openrouter.ai/{m['or']}" if m.get("or") else SITE + "models.html?tab=time"
        info = [esc(m.get("org"))]
        if m.get("ii") is not None:
            info.append(f"{W['ii']} {m['ii']:g}")
        if m.get("date") and m["date"] >= cutoff:
            items.append({"title": W["new"] + (m.get("name") or ""), "link": link, "guid": f"model-{m.get('or') or m.get('name')}",
                          "date": rfc822(m["date"]), "html": f"<p>{' · '.join(info)}</p><p>{usd(m.get('pin'))} / {usd(m.get('pout'))} {esc(W['price'])}</p>"})
        ph = m.get("ph") or []
        for prev, cur in zip(ph, ph[1:]):
            if cur[0] < cutoff:
                continue
            down = cur[1] <= prev[1] and cur[2] <= prev[2]
            items.append({"title": (W["down"] if down else W["up"]) + (m.get("name") or ""), "link": link,
                          "guid": f"price-{m.get('or') or m.get('name')}-{cur[0]}", "date": rfc822(cur[0], 7),
                          "html": f"<p>{' · '.join(info)}</p><p>{usd(cur[1])} / {usd(cur[2])} {esc(W['price'])} ({esc(W['was'])} {usd(prev[1])} / {usd(prev[2])})</p>"})
    items.sort(key=lambda x: email.utils.parsedate_to_datetime(x["date"]), reverse=True)
    return items[:100]


# ---------------------------------------------------------------- search index
def clip(s, n):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def search_index(models):
    out = []

    def add(kind, name, url, page, sub="", d="", z="", j=""):
        e = {"k": kind, "n": clip(name, 160), "u": url, "p": page}
        for key, val in (("s", sub), ("d", d), ("z", z), ("j", j)):
            v = clip(val, 140)
            if v and (key == "s" or key == "d" or v != e.get("d")):
                e[key] = v
        out.append(e)

    tech = load(os.path.join(DATA, "tech.json"), {}) or {}
    for k in ("github", "hf_spaces", "hf_models", "show_hn"):
        for x in tech.get(k) or []:
            add("tech", x.get("name"), x.get("url"), f"?tab={k}", SEC[k][2] + (f" · {tech.get('date')}" if tech.get("date") else ""), x.get("desc"))
    for p in (load(os.path.join(DATA, "oss.json"), {}) or {}).get("projects", []):
        tr = p.get("tr") or {}
        add("oss", p["n"], "https://github.com/" + p["n"], "oss.html", f"★ {p.get('s', 0):,}" + (f" · {p['l']}" if p.get("l") else ""),
            tr.get("en") or p.get("d"), tr.get("zh"), tr.get("ja"))
    for m in models.get("rows") or []:
        sub = [m.get("org") or ""]
        if m.get("ii") is not None:
            sub.append(f"AA {m['ii']:g}")
        if m.get("pin") is not None:
            sub.append(f"{usd(m['pin'])} / {usd(m['pout'])} /M")
        if m.get("date"):
            sub.append(m["date"])
        add("model", m.get("name"), f"https://openrouter.ai/{m['or']}" if m.get("or") else "", "models.html", " · ".join(sub))
    i18n = load(os.path.join(DATA, "i18n.json"), {}) or {}
    for c in (load(os.path.join(DATA, "contests.json"), {}) or {}).get("contests", []):
        tr = i18n.get(c.get("id"), {})
        add("contest", c.get("name"), c.get("url") or c.get("src_url"), "contests.html",
            " · ".join(x for x in (c.get("organizer"), c.get("deadline")) if x),
            (tr.get("en") or {}).get("summary") or c.get("summary"), (tr.get("zh") or {}).get("summary"), (tr.get("ja") or {}).get("summary"))
    for x in paper_days(SEARCH_PAPER_DAYS):
        tr = x.get("tr") or {}
        add("paper", x["title"], "https://huggingface.co/papers/" + x["id"], f"papers.html?day={x.get('day')}",
            f"{x.get('day')} · ▲ {x.get('up') or 0}", x.get("sum"),
            " ".join(v for v in ((tr.get("zh") or {}).get("t"), (tr.get("zh") or {}).get("s")) if v),
            " ".join(v for v in ((tr.get("ja") or {}).get("t"), (tr.get("ja") or {}).get("s")) if v))
    for e in (load(os.path.join(DATA, "deals.json"), {}) or {}).get("deals", []):
        t = e.get("t") or {}
        if e.get("ends") and e["ends"] < dt.datetime.now(JST).date().isoformat():
            continue
        tz, tj, te = (t.get(l) or {} for l in LANGS)
        add("deal", f"{e.get('p')} · {te.get('o') or ''}", e.get("url"), "deals.html", f"{e.get('checked') or ''}",
            " ".join(v for v in (te.get("what"), te.get("who")) if v),
            " ".join(v for v in (tz.get("o"), tz.get("what"), tz.get("who")) if v),
            " ".join(v for v in (tj.get("o"), tj.get("what"), tj.get("who")) if v))
    for e in out:
        if not re.match(r"^https?://", e.get("u") or ""):
            e.pop("u", None)
    return out


def main():
    os.makedirs(FEEDS, exist_ok=True)
    models = load(os.path.join(DATA, "models.json"), {}) or {}
    counts = {}
    for lang in LANGS:
        for name, fn in (("tech", tech_items), ("papers", paper_items), ("models", lambda l: model_items(l, models))):
            try:
                items = fn(lang)
            except Exception as e:  # one broken feed must not stop the others
                print(f"feed {name}-{lang} failed: {e!r}", file=sys.stderr)
                continue
            feed(name, lang, items)
            counts[f"{name}-{lang}"] = len(items)
    idx = search_index(models)
    doc = {"updated": dt.datetime.now(JST).isoformat(timespec="minutes"), "n": len(idx), "items": idx}
    with open(os.path.join(DATA, "search.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"feeds: {counts}; search index: {len(idx)} entries", file=sys.stderr)


if __name__ == "__main__":
    main()
