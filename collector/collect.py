#!/usr/bin/env python3
"""AI Prize Board collector.

Gathers open AI contests from public sources and writes data/contests.json.
Sources (each respects its robots.txt; pages are cached and fetched ~1/sec):
  - aifilmcontests.com  (worldwide AI film contests; schema.org Event JSON-LD)
  - www.aibetas.com     (Chinese AIGC contests; WordPress REST API with ACF fields)
  - koubo.jp            (Japanese contests; category pages -> detail pages, AI-related only)
  - koubodatabase.com   (Japanese contests; WordPress search feed -> detail pages)
  - compe.sterfield.jp  (コンペナビ; WordPress REST search -> detail pages)
  - dle.or.jp           (student contests; WordPress REST "contests" type)
  - prtimes.jp          (press releases judged by Claude in enrich.py; read from data/pr_cache.json)

Usage: python3 collect.py [--out ../data/contests.json] [--cache .cache] [--today YYYY-MM-DD]
"""
import argparse, datetime as dt, hashlib, html, json, os, re, sys, time, unicodedata, urllib.request, urllib.error

UA = "Mozilla/5.0 (compatible; AIPrizeBoardBot/0.1; contest index, links to organizers)"
JST = dt.timezone(dt.timedelta(hours=9))


class Fetcher:
    def __init__(self, cache, delay=1.0, max_age_h=20):
        self.cache, self.delay, self.max_age = cache, delay, max_age_h * 3600
        self.last = 0.0
        os.makedirs(cache, exist_ok=True)

    def get(self, url, fresh=False):
        p = os.path.join(self.cache, hashlib.sha1(url.encode()).hexdigest())
        if not fresh and os.path.exists(p) and time.time() - os.path.getmtime(p) < self.max_age:
            return open(p, encoding="utf-8", errors="replace").read()
        wait = self.delay - (time.time() - self.last)
        if wait > 0:
            time.sleep(wait)
        self.last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja,zh;q=0.8,en;q=0.6"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            print(f"  ! {e.code} {url}", file=sys.stderr)
            return ""
        except Exception as e:  # network errors: skip this page
            print(f"  ! {type(e).__name__} {url}", file=sys.stderr)
            return ""
        open(p, "w", encoding="utf-8").write(body)
        return body


def text_of(h):
    h = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S)
    h = re.sub(r"<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", h)
    h = re.sub(r"<[^>]+>", " ", h)
    h = html.unescape(h)
    h = re.sub(r"[ \t　]+", " ", h)
    return re.sub(r"\s*\n\s*", "\n", h).strip()


def clip(s, n=220):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


def ld_blocks(h):
    out = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', h, re.S):
        try:
            d = json.loads(m.group(1))
        except Exception:
            continue
        out.extend(d if isinstance(d, list) else [d])
    return out


# ---------- prize parsing: headline amount, normalised ----------
def parse_prize(s):
    """Return (amount, currency) for the largest money figure in s, or (None, None)."""
    if not s:
        return None, None
    s2 = s.replace(",", "").replace("，", "")
    cands = []
    for m in re.finditer(r"(US\$|(?<![A-Za-z])\$|USD\s?)(\d+(?:\.\d+)?)(?:\s?(k|K|M)\b|\s(million)\b)?", s2):
        v = float(m.group(2)) * {"k": 1e3, "K": 1e3, "M": 1e6, "million": 1e6}.get(m.group(3) or m.group(4) or "", 1)
        cands.append((v, "USD"))
    for m in re.finditer(r"(?:HK\$|HKD)\s?(\d+(?:\.\d+)?)\s*(万)?", s2):
        cands.append((float(m.group(1)) * (1e4 if m.group(2) else 1), "HKD"))
    for m in re.finditer(r"(?:€|EUR\s?)(\d+(?:\.\d+)?)(?:\s?(k|K)\b)?", s2):
        cands.append((float(m.group(1)) * (1e3 if m.group(2) else 1), "EUR"))
    for m in re.finditer(r"(?:₩\s?(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s?KRW)", s2):
        cands.append((float(m.group(1) or m.group(2)), "KRW"))
    for m in re.finditer(r"(?:£|GBP\s?)(\d+(?:\.\d+)?)(?:\s?(k|K)\b)?", s2):
        cands.append((float(m.group(1)) * (1e3 if m.group(2) else 1), "GBP"))
    for m in re.finditer(r"(?:₹|INR\s?|Rs\.?\s?)(\d+(?:\.\d+)?)", s2):
        cands.append((float(m.group(1)), "INR"))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(億|万)?\s*円", s2):
        v = float(m.group(1)) * {"億": 1e8, "万": 1e4}.get(m.group(2) or "", 1)
        cands.append((v, "JPY"))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(亿|万|千)?\s*元", s2):
        v = float(m.group(1)) * {"亿": 1e8, "万": 1e4, "千": 1e3}.get(m.group(2) or "", 1)
        cands.append((v, "CNY"))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*万\s*(港元|港币)", s2):
        cands.append((float(m.group(1)) * 1e4, "HKD"))
    cands = [c for c in cands if c[0] >= 1]
    if not cands:
        return None, None
    rate = {"USD": 150, "EUR": 160, "GBP": 190, "KRW": 0.11, "HKD": 19, "INR": 1.8, "JPY": 1, "CNY": 21}
    v, c = max(cands, key=lambda x: x[0] * rate[x[1]])
    return int(v), c


AI_RE = re.compile(r"生成\s?AI|(?<![A-Za-z])AI(?![A-Za-z])|ＡＩ|人工知能|AIGC|画像生成|Midjourney|Stable Diffusion", re.I)
AI_OK_RE = re.compile(r"(生成\s?AI|ＡＩ|AI)[^。\n]{0,25}(使用|利用|活用|作品)?[^。\n]{0,6}(可能|も可|可。|可）|可\)|OK|応募できます|認めます|歓迎)")
AI_BAN_RE = re.compile(r"(生成\s?AI|ＡＩ|AI)[^。\n]{0,60}(不可|禁止|認められ|認めておりません|お断り|できません|対象外|受け付けておりません|無効|ご遠慮)|(無効作品|禁止)[^。\n]{0,40}(生成\s?AI|AI)")
AI_SECTION_RE = re.compile(r"(生成\s?AI|AI)(アート|画像|映像|イラスト|作品|生成)?部門")


# ---------- source: aifilmcontests ----------
def src_afc(f, today):
    sm = f.get("https://aifilmcontests.com/sitemap.xml")
    urls = [u for u in re.findall(r"<loc>([^<]+)</loc>", sm) if re.match(r"https://aifilmcontests\.com/contests/[a-z0-9\-]+$", u)]
    lists = {"closing-soon", "free", "cash-prizes", "new", "student"}
    urls = [u for u in urls if u.rsplit("/", 1)[1] not in lists]
    out = []
    print(f"aifilmcontests: {len(urls)} pages", file=sys.stderr)
    for u in urls:
        h = f.get(u)
        if not h:
            continue
        ev = next((b for b in ld_blocks(h) if b.get("@type") == "Event"), None)
        if not ev:
            continue
        offer = ev.get("offers") or {}
        # offers.validThrough is the submission deadline; startDate/endDate is the festival or results date
        end = (offer.get("validThrough") or ev.get("endDate") or "")[:10]
        if not end or end < today:
            continue
        t = text_of(h)
        prize = re.search(r"\nPrize\n(.*?)\n(?:Winners announced|Who can enter|AI tools allowed|Submission deadline)", t, re.S)
        who = re.search(r"\nWho can enter\n(.*?)\n(?:AI tools allowed|Submission deadline)", t, re.S)
        tools = re.search(r"\nAI tools allowed\n(.*?)\n", t)
        fee = re.search(r"\nEntry fee\n(.*?)\n", t)
        free = None
        if str(offer.get("price", "")) in ("0", "0.0"):
            free = True
        elif fee and re.search(r"\$\s?\d", fee.group(1)):
            free = False
        ptxt = prize.group(1) if prize else ""
        amt, cur = parse_prize(ptxt)
        loc = ev.get("location") or {}
        out.append({
            "src": "aifilmcontests", "src_url": u, "region": "global",
            "name": html.unescape(ev.get("name", "")).strip(),
            "organizer": (ev.get("organizer") or {}).get("name"),
            "url": ev.get("url") or u,
            "deadline": end, "time": None,
            "cat": ["video"], "lang": "en",
            "prize_text": clip(ptxt, 200), "prize_amt": amt, "prize_cur": cur,
            "elig": clip(who.group(1), 200) if who else None,
            "tools": clip(tools.group(1), 80) if tools else None,
            "free": free,
            "summary": clip(html.unescape(ev.get("description", "")), 260),
            "online": loc.get("@type") == "VirtualLocation",
            "event": (ev.get("startDate") or "")[:10] or None,
        })
    return out


# ---------- source: AIBetas ----------
CN_CAT = [("视频|影像|影片|短片|短剧|电影|动画|MV", "video"), ("绘画|海报|图像|插画|设计|视觉|摄影", "image"),
          ("音乐|歌曲|声音", "music"), ("文案|写作|文学|剧本|小说", "writing"), ("应用|开发|智能体|Agent|黑客松|编程|算法", "dev"),
          ("创意|点子|方案", "idea")]


def cn_cats(s):
    cats = [c for pat, c in CN_CAT if re.search(pat, s or "", re.I)]
    return cats or ["multi"]


def src_aibetas(f, today):
    out, page = [], 1
    while True:
        u = f"https://www.aibetas.com/wp-json/wp/v2/competition?per_page=100&page={page}&_fields=id,link,title,excerpt,acf,modified"
        raw = f.get(u)
        try:
            items = json.loads(raw) if raw else []
        except Exception:
            items = []
        if not isinstance(items, list) or not items:
            break
        for x in items:
            a = x.get("acf") or {}
            d = str(a.get("deadline") or "")
            if not re.fullmatch(r"\d{8}", d):
                continue
            end = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            if end < today:
                continue
            title = html.unescape(re.sub(r"<[^>]+>", "", x["title"]["rendered"]))
            name = re.split(r"[｜|]", title)[0].strip()
            ex = html.unescape(re.sub(r"<[^>]+>", "", x.get("excerpt", {}).get("rendered", "")))
            ptxt = a.get("prize_info") or ""
            amt, cur = parse_prize(ptxt or title)
            ctype = a.get("competition_type") or ""
            free = True if re.search(r"免费参赛|免报名费|不收取.{0,4}费", ex) else None
            out.append({
                "src": "aibetas", "src_url": x["link"], "region": "cn",
                "name": name, "organizer": a.get("organizer"),
                "url": a.get("registration_url") or x["link"],
                "deadline": end, "time": None,
                "cat": cn_cats(ctype + " " + title), "lang": "zh",
                "prize_text": clip(ptxt, 200), "prize_amt": amt, "prize_cur": cur,
                "elig": None, "tools": None, "free": free,
                "summary": clip(ex, 260), "ctype": ctype,
            })
        if len(items) < 100:
            break
        page += 1
    print(f"aibetas: {len(out)} open", file=sys.stderr)
    return out


# ---------- source: koubo.jp ----------
KOUBO_CATS = {"illustration": ["image"], "art": ["image"], "design": ["image"], "comic": ["image"],
              "picture": ["video", "image"], "planning": ["idea"], "writing": ["writing"], "novel": ["writing"],
              "music": ["music"], "nonsection": ["multi"], "slogan-copy": ["writing"]}


def jp_date(s):
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", s or "")
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None


def field(t, label, stops=None):
    """koubo pages render each fact as one line: '<label> <value>'."""
    m = re.search(r"\n" + label + r"[ \n](.+)", t)
    return m.group(1).strip() if m else None


def src_koubo(f, today):
    ids = {}
    for c in KOUBO_CATS:
        h = f.get(f"https://koubo.jp/category/{c}/all")
        for i in re.findall(r'href="/contest/(\d+)"', h):
            ids.setdefault(i, set()).update(KOUBO_CATS[c])
    print(f"koubo: {len(ids)} candidate pages", file=sys.stderr)
    out = []
    for i, cats in ids.items():
        u = f"https://koubo.jp/contest/{i}"
        h = f.get(u)
        if not h:
            continue
        t = text_of(h)
        title = next((b.get("headline") for b in ld_blocks(h) if b.get("@type") == "Article"), None)
        if not title:
            continue
        body = t[t.find(title):]
        # organizer's own text starts at 募集内容; koubo's AI-written recommendation sits above it
        k = body.find("\n募集内容")
        own = body[k:] if k >= 0 else body
        own = re.sub(r"この評価およびコメントは生成AIによるもの[^\n]*", "", own)
        ai_title = bool(AI_RE.search(title))
        ai_section = bool(AI_SECTION_RE.search(own[:8000]))
        ai_ok = bool(AI_OK_RE.search(own[:8000])) and not AI_BAN_RE.search(own[:8000])
        if not (ai_title or ai_section or ai_ok):
            continue
        ai_focus = ai_title or ai_section
        end = jp_date(field(body, "締切日") or "")
        if not end or end < today:
            continue
        org = field(body, "主催者")
        prize = field(body, "賞")
        elig = field(body, "応募資格")
        src = re.search(r"出典：\s*\n?\s*(https?://\S+)", body)
        free = None
        fee = re.search(r"\n(?:応募料|参加費|応募費)[ \n](.+)", body)
        if fee and re.search(r"無料|なし", fee.group(1)):
            free = True
        elif fee and re.search(r"\d+\s*円", fee.group(1)):
            free = False
        amt, cur = parse_prize(prize or "")
        out.append({
            "src": "koubo", "src_url": u, "region": "jp",
            "name": title.strip(), "organizer": clip(org, 80) if org else None,
            "url": src.group(1) if src else u,
            "deadline": end, "time": None, "cat": sorted(cats), "lang": "ja",
            "prize_text": clip(prize, 200), "prize_amt": amt, "prize_cur": cur,
            "elig": clip(elig, 160) if elig else None, "tools": None, "free": free,
            "summary": None, "ai_focus": ai_focus,
        })
    print(f"koubo: {len(out)} AI-related open", file=sys.stderr)
    return out


# ---------- shared helpers for Japanese listing sites ----------
JP_CAT = [("動画|映像|ムービー|ＣＭ|CM|アニメ|ショートドラマ|MV", "video"), ("イラスト|画像|アート|ポスター|デザイン|写真|フォト|漫画|マンガ|絵", "image"),
          ("音楽|作曲|楽曲|歌", "music"), ("小説|文章|作文|川柳|エッセイ|脚本|原作|シナリオ|俳句|短歌", "writing"),
          ("アプリ|開発|プログラミング|エージェント|ハッカソン|データ|プロコン|コンペティション（DS|DS", "dev"), ("アイデア|アイディア|企画|ビジネス|提案", "idea")]


def jp_cats(s):
    return [c for pat, c in JP_CAT if re.search(pat, s or "")] or ["multi"]


def ai_judge(title, own):
    """(include, focus): focus = AI is the point (in the title or an AI category); else AI merely allowed."""
    ai_title = bool(AI_RE.search(title))
    ai_section = bool(AI_SECTION_RE.search(own[:8000]))
    if ai_title or ai_section:
        return True, True
    ok = bool(AI_OK_RE.search(own[:8000])) and not AI_BAN_RE.search(own[:8000])
    return ok, False


def lab(t, *labels):
    """Value on the line after a label line ('<label>\\n<value>'), or after '<label>：'."""
    for l in labels:
        m = re.search(r"\n" + l + r"\s*(?:\n|：|:)\s*([^\n]+)", t)
        if m and m.group(1).strip():
            return m.group(1).strip()
    return None


def jp_date_any(s):
    m = re.search(r"(\d{4})\s*[年/.]\s*(\d{1,2})\s*[月/.]\s*(\d{1,2})", s or "")
    return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None


def jp_row(src, page, name, end, text, region="jp", **kw):
    prize = kw.get("prize")
    amt, cur = parse_prize(prize or "")
    return {
        "src": src, "src_url": page, "region": region, "name": name.strip(),
        "organizer": clip(kw.get("org"), 80) if kw.get("org") else None,
        "url": kw.get("url") or page, "deadline": end, "time": None,
        "cat": kw.get("cat") or jp_cats(name + " " + (kw.get("summary") or text[:300])), "lang": "ja",
        "prize_text": clip(prize, 200) if prize else None, "prize_amt": amt, "prize_cur": cur,
        "elig": clip(kw.get("elig"), 160) if kw.get("elig") else None, "tools": None,
        "free": kw.get("free"), "summary": clip(kw.get("summary"), 240) if kw.get("summary") else None,
        "ai_focus": kw.get("focus"),
    }


# ---------- source: 公募データベース (koubodatabase.com) ----------
def src_kdb(f, today):
    links = {}
    for q in ("AI", "生成AI"):
        for p in range(1, 6):
            x = f.get(f"https://www.koubodatabase.com/?s={urllib.request.quote(q)}&feed=rss2&paged={p}")
            items = re.findall(r"<item>.*?<title>([^<]*)</title>.*?<link>([^<]*)</link>", x, re.S)
            if not items:
                break
            for t, l in items:
                links[l.strip()] = html.unescape(t)
    out = []
    for l, t in links.items():
        m = re.search(r"【(\d{4})年(\d{1,2})月(\d{1,2})日締切】", t)
        if not m:
            continue
        end = f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        if end < today:
            continue
        h = f.get(l)
        if not h:
            continue
        txt = "\n" + text_of(h)
        name = re.sub(r"【[^】]*締切】", "", t).strip()
        k = txt.find("\n賞名")
        own = txt[k:k + 8000] if k >= 0 else txt
        inc, focus = ai_judge(name, own)
        if not inc:
            continue
        off = re.search(r'href="(https?://(?!www\.koubodatabase\.com)[^"]+)"[^>]*>\s*公式サイトで詳細を見る', h)
        out.append(jp_row("koubodatabase", l, name, end, own,
                          org=lab(own, "主催"), prize=lab(own, "賞・賞金", "賞金", "賞"), elig=lab(own, "応募資格"),
                          summary=lab(own, "募集内容"), url=off.group(1) if off else None, focus=focus))
    print(f"koubodatabase: {len(out)} AI-related open", file=sys.stderr)
    return out


# ---------- source: コンペナビ (compe.sterfield.jp) ----------
def src_ster(f, today):
    posts = {}
    for q in ("AI", "生成AI"):
        for p in range(1, 4):
            raw = f.get(f"https://compe.sterfield.jp/wp-json/wp/v2/posts?search={urllib.request.quote(q)}&per_page=50&page={p}&_fields=link,title,date")
            try:
                items = json.loads(raw) if raw else []
            except Exception:
                items = []
            if not isinstance(items, list) or not items:
                break
            for x in items:
                if x["date"][:10] >= str(int(today[:4]) - 1) + today[4:]:  # posted within the last year
                    posts[x["link"]] = html.unescape(x["title"]["rendered"])
    out = []
    for l, name in posts.items():
        h = f.get(l)
        if not h:
            continue
        txt = "\n" + text_of(h)
        end = jp_date_any(lab(txt, "締切") or "")
        if not end or end < today:
            continue
        k = txt.find("\nコンペの概要")
        own = txt[k:k + 8000] if k >= 0 else txt
        inc, focus = ai_judge(name, own)
        if not inc:
            continue
        top = re.search(r"\n最高賞金\s*\n([^\n]+)", txt)
        prize = lab(own, "賞")
        if prize and prize.startswith("最高賞金"):
            m = re.search(r"\n最高賞金\s*\n[^\n]+\n([^\n]+)", own)
            prize = m.group(1) if m else None
        if top:
            prize = ("最高賞金 " + top.group(1).replace(" ", "") + (" / " + prize if prize else ""))
        out.append(jp_row("compenavi", l, re.sub(r"(募集中|が\d+月\d+日.*|開催)$", "", name), end, own,
                          prize=prize, elig=lab(own, "参加資格", "応募資格"), org=lab(own, "主催"),
                          summary=own[len("\nコンペの概要"):].strip().split("\n")[0] if k >= 0 else None, focus=focus))
    print(f"compenavi: {len(out)} AI-related open", file=sys.stderr)
    return out


# ---------- source: 学生向けデジタルコンテスト (dle.or.jp) ----------
def src_dle(f, today):
    posts = {}
    for q in ("AI", "生成AI", "人工知能"):
        raw = f.get(f"https://dle.or.jp/wp-json/wp/v2/contests?per_page=50&search={urllib.request.quote(q)}&_fields=link,title,date")
        try:
            items = json.loads(raw) if raw else []
        except Exception:
            items = []
        for x in items if isinstance(items, list) else []:
            if x["date"][:10] >= str(int(today[:4]) - 1) + today[4:]:
                posts[x["link"]] = html.unescape(x["title"]["rendered"])
    out = []
    for l, name in posts.items():
        h = f.get(l)
        if not h:
            continue
        txt = "\n" + text_of(h)
        ds = [jp_date_any(m.group(1)) for m in re.finditer(r"締切[^：:\n]{0,4}[：:]\s*([^\n)）]+)", txt)]
        ds = [d for d in ds if d]
        end = jp_date_any(lab(txt, "締切") or "") or (max(ds) if ds else None)
        if not end or end < today:
            continue
        inc, focus = ai_judge(name, txt)
        if not inc:
            continue
        elig = lab(txt, "参加資格", "応募資格", "対象")
        out.append(jp_row("dle", l, name, end, txt, prize=lab(txt, "賞", "賞金"), org=lab(txt, "主催"),
                          elig=elig or "学生", focus=focus))
    print(f"dle: {len(out)} AI-related open", file=sys.stderr)
    return out


def pr_rows(path, today):
    if not os.path.exists(path):
        return []
    out = []
    for page, r in json.load(open(path, encoding="utf-8")).items():
        if not (r.get("is_open_call") and r.get("ai") != "none" and r.get("name")):
            continue
        end = jp_date_any(r.get("deadline") or "") or (r.get("deadline") or "")[:10]
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", end) or end < today:
            continue
        row = jp_row("prtimes", page, r["name"], end, r.get("summary") or "",
                     org=r.get("organizer") or r.get("publisher"), url=r.get("entry_url") or page,
                     prize=r.get("prize") or None, elig=r.get("eligibility") or None,
                     summary=r.get("summary") or None, focus=r.get("ai") == "focus",
                     cat=[c for c in r.get("categories") or [] if c != "multi"] or ["multi"],
                     free={"yes": True, "no": False}.get(r.get("free")))
        out.append(row)
    print(f"prtimes: {len(out)} open AI contests from press releases", file=sys.stderr)
    return out


def norm_key(s):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", s or "").lower())


def main():
    ap = argparse.ArgumentParser()
    here = os.path.dirname(os.path.abspath(__file__))
    ap.add_argument("--out", default=os.path.join(here, "..", "data", "contests.json"))
    ap.add_argument("--cache", default=os.path.join(here, ".cache"))
    ap.add_argument("--today", default=dt.datetime.now(JST).date().isoformat())
    ap.add_argument("--only", default="afc,aibetas,koubo,kdb,ster,dle")
    a = ap.parse_args()
    f = Fetcher(a.cache)
    srcs = {"afc": src_afc, "aibetas": src_aibetas, "koubo": src_koubo, "kdb": src_kdb, "ster": src_ster, "dle": src_dle}
    rows = []
    for k in a.only.split(","):
        try:
            rows += srcs[k](f, a.today)
        except Exception as e:  # one broken source must not stop the others
            print(f"source {k} failed: {e!r}", file=sys.stderr)
    # hand-curated entries (e.g. from press releases a reviewer confirmed); same shape as collected rows
    man = os.path.join(os.path.dirname(os.path.abspath(a.out)), "manual.json")
    if os.path.exists(man):
        for r in json.load(open(man, encoding="utf-8")):
            if r.get("deadline") and r["deadline"] >= a.today:
                r.setdefault("src", "manual")
                r.setdefault("src_url", r.get("url"))
                rows.insert(0, r)
    # contest calls found in press releases by enrich.py (Claude-judged); after the listing sites,
    # so a structured listing wins a duplicate and the release only fills its gaps
    rows += pr_rows(os.path.join(os.path.dirname(os.path.abspath(a.out)), "pr_cache.json"), a.today)
    # de-duplicate by normalised name + deadline, keep the first (sources are ordered by detail quality)
    uniq = []
    for r in rows:
        k = norm_key(r["name"])
        dup = next((u for u in uniq if u["deadline"] == r["deadline"] and
                    (k[:10] == norm_key(u["name"])[:10] or k in norm_key(u["name"]) or norm_key(u["name"]) in k)), None)
        if dup:
            dup.setdefault("also", []).append({"src": r["src"], "src_url": r["src_url"]})
            for fld in ("prize_text", "prize_amt", "prize_cur", "organizer", "elig", "summary"):
                if not dup.get(fld) and r.get(fld):
                    dup[fld] = r[fld]
                    if fld == "prize_text":
                        dup["prize_amt"], dup["prize_cur"] = r.get("prize_amt"), r.get("prize_cur")
            continue
        r["id"] = hashlib.sha1((r["src_url"]).encode()).hexdigest()[:10]
        uniq.append(r)
    uniq.sort(key=lambda r: r["deadline"])
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    doc = {"updated": dt.datetime.now(JST).isoformat(timespec="minutes"), "count": len(uniq), "contests": uniq}
    json.dump(doc, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    by = {}
    for r in uniq:
        by[r["src"]] = by.get(r["src"], 0) + 1
    print(f"wrote {len(uniq)} contests {by} -> {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
