#!/usr/bin/env python3
"""Weekly check of the official pages behind the free-credits page (deals.html).

data/deals.json is edited by hand: every entry was read on the provider's own page, and nothing
here changes it. This script only watches those pages and tells the owner when one changed:

  1. fetch each official page (an entry's "watch" address if it has one, else its "url")
  2. keep the lines of page text around the entry's keywords ("kw"), the part that states the offer
  3. compare with last week's lines in data/deals_watch.json
  4. if any changed, or a page could not be read two runs in a row, open a GitHub issue in this repo
     (GitHub emails the owner) with the changed lines and the official links; if last week's issue
     is still open, add a comment to it instead of opening another
  5. save this week's lines as the new baseline, so each change is reported once

New pages, and pages whose keywords were edited, are saved silently as a new baseline.
Standard library only. Env: GITHUB_TOKEN, GITHUB_REPOSITORY, GITHUB_REPOSITORY_OWNER (set by Actions).
Run with --dry-run to print the report instead of opening an issue (nothing saved), or with
--baseline to print it and save the new baseline without opening an issue (used when the
entries themselves were just edited and pushed).
"""
import datetime as dt, difflib, hashlib, html, json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
DEALS = os.path.join(DATA, "deals.json")
STATE = os.path.join(DATA, "deals_watch.json")
SITE = (os.environ.get("SITE_URL") or "https://willowdownwind-coder.github.io/ai-prize-board/").rstrip("/") + "/"
JST = dt.timezone(dt.timedelta(hours=9))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
MAX_LINES = 150
TITLE = "【优惠页】官网有变化，请核对"


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,text/markdown,text/plain,*/*",
                                               "Accept-Language": "en-US,en;q=0.8,ja;q=0.6,zh-CN;q=0.5"})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read(4_000_000)
        cs = r.headers.get_content_charset() or "utf-8"
    return raw.decode(cs, "replace")


BLOCK = r"(?:p|div|li|tr|td|th|h[1-6]|br|section|article|ul|ol|table|dd|dt|header|footer|blockquote|pre)"


def text_of(page):
    """Visible text, one line per block, whitespace collapsed."""
    if "<" in page and re.search(r"<(html|body|div|p)\b", page, re.I):
        page = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1>", " ", page)
        page = re.sub(r"(?is)<!--.*?-->", " ", page)
        page = re.sub(rf"(?i)</?{BLOCK}\b[^>]*>", "\n", page)
        page = re.sub(r"(?s)<[^>]+>", " ", page)
        page = html.unescape(page)
        page = re.sub(r"<[^<>]{0,300}>", " ", page)  # markup that was escaped inside attributes
    out = []
    for ln in page.splitlines():
        ln = re.sub(r"\s+", " ", ln).strip()
        if ln:
            out.append(ln[:400])
    return out


VOLATILE = re.compile(r"\b(?=[0-9a-fA-F-]*\d)(?=[0-9a-fA-F-]*[a-fA-F])[0-9a-fA-F-]{16,}\b")


def norm(line):
    """Hide ids that change on every request (trace ids, hashes), so they don't count as a change."""
    return VOLATILE.sub("…", line)


def pick(lines, kws):
    """Lines that mention a keyword, with one line of context either side."""
    low = [k.lower() for k in kws if k]
    keep = set()
    for i, ln in enumerate(lines):
        l = ln.lower()
        if any(k in l for k in low):
            keep.update((i - 1, i, i + 1))
    return [norm(lines[i]) for i in sorted(keep) if 0 <= i < len(lines)][:MAX_LINES]


def sig(kws):
    return hashlib.sha1("\n".join(sorted(set(kws))).encode()).hexdigest()[:12]


def targets(deals):
    """{watch url: {"kw": [...], "entries": [entry, ...]}}"""
    t = {}
    for e in deals:
        u = e.get("watch") or e.get("url")
        if not u:
            continue
        x = t.setdefault(u, {"kw": [], "entries": []})
        x["kw"] += [k for k in e.get("kw") or [] if k not in x["kw"]]
        x["entries"].append(e)
    return t


def name(e):
    tz = (e.get("t") or {}).get("zh") or {}
    return f"{e.get('p')} · {tz.get('o') or e.get('id')}"


def fence(lines):
    body = "\n".join(lines).replace("```", "'''")
    return "```\n" + body + "\n```"


def report(changed, broken, unreadable, today):
    parts = [f"@{os.environ.get('GITHUB_REPOSITORY_OWNER') or 'owner'} 本周（{today}）自动检查发现下面的官网内容有变化。"
             "网站上的优惠条目**没有自动修改**，请你核对后再决定要不要更新。", ""]
    if changed:
        parts.append("## 内容有变化的官网")
        for u, entries, removed, added in changed:
            parts.append(f"### {'；'.join(name(e) for e in entries)}")
            parts.append(f"官网：{u}")
            if removed:
                parts.append("删掉或改掉的文字：")
                parts.append(fence(removed[:25]))
            if added:
                parts.append("新出现的文字：")
                parts.append(fence(added[:25]))
            parts.append("")
    if broken:
        parts.append("## 连续两周读不到的官网（可能改版或换了地址）")
        for u, entries, why in broken:
            parts.append(f"- {'；'.join(name(e) for e in entries)}：{u}（{why}）")
        parts.append("")
    parts += ["## 怎么核对",
              "1. 点上面的官网链接，看现在写的额度、条件和截止日期。",
              f"2. 和网站上的条目对一下：{SITE}deals.html",
              "3. 如果优惠确实变了：在 Claude Duet 的「网页」频道告诉 Claude 哪一条变了，或者直接在仓库里改 `data/deals.json` 对应条目的文字和 `checked` 日期。优惠已经没有了就删掉那一条。",
              "4. 只是排版或无关文字变了：直接关闭这个 issue 就行。",
              "", "看完后请关闭这个 issue。下周如果还有变化，会再开一个新的。"]
    if unreadable:
        parts += ["", "<details><summary>这些官网程序一直读不到，需要偶尔手动看一下</summary>", ""]
        parts += [f"- {'；'.join(name(e) for e in entries)}：{u}" for u, entries in unreadable]
        parts.append("</details>")
    return "\n".join(parts)


def gh(method, path, body=None):
    repo = os.environ["GITHUB_REPOSITORY"]
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                                          "Accept": "application/vnd.github+json", "User-Agent": "apb-deals-watch"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"null")


def notify(text, today):
    open_issues = gh("GET", "/issues?state=open&per_page=100") or []
    mine = [i for i in open_issues if not i.get("pull_request") and (i.get("title") or "").startswith(TITLE)]
    if mine:
        gh("POST", f"/issues/{mine[0]['number']}/comments", {"body": text})
        print(f"commented on issue #{mine[0]['number']}", file=sys.stderr)
    else:
        i = gh("POST", "/issues", {"title": f"{TITLE}（{today}）", "body": text})
        print(f"opened issue #{i.get('number')}", file=sys.stderr)


def main():
    dry = "--dry-run" in sys.argv
    quiet = "--baseline" in sys.argv
    deals = (load(DEALS, {}) or {}).get("deals") or []
    state = load(STATE, {}) or {}
    pages = state.get("pages") or {}
    today = dt.datetime.now(JST).date().isoformat()
    changed, broken, unreadable, new_pages = [], [], [], {}
    for u, x in targets(deals).items():
        prev = pages.get(u) or {}
        s = sig(x["kw"])
        cur = {"sig": s, "checked": today}
        try:
            lines = pick(text_of(fetch(u)), x["kw"])
            why = "" if lines else "页面里找不到关键词"
        except Exception as ex:  # one page failing must not stop the others
            lines, why = [], f"读取失败：{type(ex).__name__}"
        if lines:
            cur.update(status="ok", lines=lines, ok=today, fails=0)
            if prev.get("status") == "ok" and prev.get("sig") == s and [norm(l) for l in prev.get("lines") or []] != lines:
                old, new = [norm(l) for l in prev["lines"]], lines
                removed = [l for l in old if l not in new]
                added = [l for l in new if l not in old]
                if removed or added:
                    changed.append((u, x["entries"], removed, added))
        else:
            fails = (prev.get("fails") or 0) + 1
            cur.update(status="error", why=why, fails=fails, ok=prev.get("ok"))
            if prev.get("lines") and prev.get("sig") == s:
                cur["lines"] = prev["lines"]  # keep the last good text to compare with when it comes back
            if fails == 2 and prev.get("ok"):
                broken.append((u, x["entries"], why))
            elif not prev.get("ok"):
                unreadable.append((u, x["entries"]))
        new_pages[u] = cur
        print(f"{cur['status']:6} {len(lines):3} lines  {u}" + (f"  ({why})" if why else ""), file=sys.stderr)
    if changed or broken:
        text = report(changed, broken, unreadable, today)
        if dry or quiet or not os.environ.get("GITHUB_TOKEN"):
            print(text)
        else:
            try:
                notify(text, today)
            except Exception as ex:
                print(f"could not open the issue: {ex!r}", file=sys.stderr)
                print(text)
                sys.exit(1)  # keep the old baseline so the change is reported again next run
    else:
        print("no changes to report", file=sys.stderr)
    if not dry:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump({"checked": today, "pages": new_pages}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
