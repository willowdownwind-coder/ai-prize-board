#!/usr/bin/env python3
"""Daily AI papers: the papers picked on Hugging Face Daily Papers (https://huggingface.co/papers).

Writes data/papers.json (the latest day that has papers) and data/papers/YYYY-MM-DD.json (one file per
day, listed newest first in data/papers/index.json). Python 3 standard library only.

Source: the public Hugging Face API, GET https://huggingface.co/api/daily_papers?date=YYYY-MM-DD
(no key needed). Each paper links to its Hugging Face page, its arXiv page and, when the authors gave
one, its code repository and project page. Titles and abstracts come from arXiv (arXiv metadata is
CC0); the one-line summary is Hugging Face's own AI summary when there is one.

Chinese and Japanese titles and summaries are added by `enrich.py papers` (needs ANTHROPIC_API_KEY)
and kept in data/papers_i18n.json; without them the page shows the English text.

Every run fetches the last few days again (upvotes keep changing and papers are added late) and, on
the first run, the last two weeks so the archive does not start empty.
"""
import argparse, datetime as dt, json, os, re, sys, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tech import JST, categorize, clip, get_json, ok  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
DIR = os.path.join(DATA, "papers")
API = "https://huggingface.co/api/daily_papers"
REFRESH_DAYS = 3      # re-fetch this many recent days every run
BACKFILL_DAYS = 14    # first run: this many days back
KEEP_DAYS = 90        # archive length
PAPER_WORDS = re.compile(r"\b(papers?|research\w*)\b", re.I)


def fetch_day(day):
    out, seen = [], set()
    for p in range(5):
        q = urllib.parse.urlencode({"date": day, "limit": 100, "p": p})
        items = get_json(f"{API}?{q}")
        if not isinstance(items, list):
            return None if p == 0 else out
        for it in items:
            x = norm(it, day)
            if x and x["id"] not in seen:
                seen.add(x["id"])
                out.append(x)
        if len(items) < 100:
            break
    out.sort(key=lambda x: -(x["up"] or 0))
    return out


def first_sentence(text):
    return clip(re.split(r"(?<=[.?!])\s+(?=[A-Z])", text or "", maxsplit=1)[0], 240)


def norm(it, day):
    if not isinstance(it, dict):
        return None
    p = it.get("paper") if isinstance(it.get("paper"), dict) else {}
    pid = str(p.get("id") or "").strip()
    if not re.fullmatch(r"[0-9]{4}\.[0-9]{4,6}(v\d+)?|[a-z\-]+(\.[A-Z]{2})?/\d{7}", pid):
        return None
    title = clip(p.get("title") or it.get("title"), 300)
    abstract = clip(p.get("summary") or it.get("summary"), 700)
    if not title or not ok(title, abstract):
        return None
    authors = [a.get("name") for a in (p.get("authors") or []) if isinstance(a, dict) and a.get("name")]
    gh = p.get("githubRepo") or ""
    if not re.match(r"^https://github\.com/[\w.-]+/[\w.-]+", gh):
        gh = ""
    proj = p.get("projectPage") or ""
    if not re.match(r"^https?://", proj):
        proj = ""
    kw = [k for k in (p.get("ai_keywords") or []) if isinstance(k, str)][:6]
    ai_sum = clip(p.get("ai_summary"), 300)
    return {
        "id": pid,
        "day": day,
        "title": title,
        "sum": ai_sum or first_sentence(abstract),
        "aisum": bool(ai_sum),
        "abs": abstract,
        "au": authors[:4],
        "nau": len(authors),
        "up": p.get("upvotes") if isinstance(p.get("upvotes"), int) else it.get("upvotes") if isinstance(it.get("upvotes"), int) else 0,
        "cm": it.get("numComments") if isinstance(it.get("numComments"), int) else None,
        "pub": str(p.get("publishedAt") or "")[:10] or None,
        "gh": gh,
        "ghs": p.get("githubStars") if gh and isinstance(p.get("githubStars"), int) else None,
        "proj": proj,
        "kw": kw,
        # "paper" and "research" are in every abstract; without this every paper lands in knowledge & docs
        "cats": categorize(*(PAPER_WORDS.sub(" ", t or "") for t in (title, abstract, " ".join(kw)))),
    }


I18N = os.path.join(DATA, "papers_i18n.json")


def text_hash(x):
    import hashlib
    return hashlib.sha1((x["title"] + "\n" + (x["sum"] or "")).encode("utf-8")).hexdigest()[:12]


def load_i18n():
    try:
        return json.load(open(I18N, encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def attach_tr(papers, tr):
    """put the zh/ja title and summary on each paper whose English text has not changed since"""
    for x in papers:
        e = tr.get(x["id"])
        if e and e.get("h") == text_hash(x):
            x["tr"] = {l: e[l] for l in ("zh", "ja") if e.get(l)}
        else:
            x.pop("tr", None)
    return papers


def save_day(day, papers):
    json.dump({"date": day, "papers": papers}, open(os.path.join(DIR, day + ".json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))


def refresh_tr():
    """after new translations: put them into every archived day and into papers.json"""
    tr = load_i18n()
    for d in days_on_disk():
        f = os.path.join(DIR, d + ".json")
        doc = json.load(open(f, encoding="utf-8"))
        save_day(d, attach_tr(doc.get("papers", []), tr))
    f = os.path.join(DATA, "papers.json")
    try:
        doc = json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError):
        return
    attach_tr(doc.get("papers", []), tr)
    json.dump(doc, open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def days_on_disk():
    return sorted((f[:-5] for f in os.listdir(DIR) if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f)), reverse=True)


def main():
    ap = argparse.ArgumentParser()
    # Hugging Face dates papers by UTC day; at 06:17 JST the newest full day is "today" in UTC
    ap.add_argument("--today", default=dt.datetime.now(dt.timezone.utc).date().isoformat())
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    today = dt.date.fromisoformat(a.today)
    have = days_on_disk()
    back = REFRESH_DAYS if have else BACKFILL_DAYS
    got, tr = 0, load_i18n()
    for i in range(back - 1, -1, -1):
        day = (today - dt.timedelta(days=i)).isoformat()
        papers = fetch_day(day)
        if papers is None:
            print(f"{day}: request failed, kept what was there", file=sys.stderr)
            continue
        if papers:
            save_day(day, attach_tr(papers, tr))
            got += 1
        print(f"{day}: {len(papers)} papers", file=sys.stderr)
    days = days_on_disk()
    for d in days[KEEP_DAYS:]:
        os.remove(os.path.join(DIR, d + ".json"))
    days = days[:KEEP_DAYS]
    json.dump(days, open(os.path.join(DIR, "index.json"), "w", encoding="utf-8"))
    if days:
        latest = json.load(open(os.path.join(DIR, days[0] + ".json"), encoding="utf-8"))
        latest["updated"] = dt.datetime.now(JST).isoformat(timespec="minutes")
        json.dump(latest, open(os.path.join(DATA, "papers.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"papers: {got} days fetched; archive has {len(days)} days, latest {days[0] if days else '-'}", file=sys.stderr)
    if not got and not days:
        sys.exit(1)


if __name__ == "__main__":
    main()
