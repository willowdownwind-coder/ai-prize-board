#!/usr/bin/env python3
"""Free proxy-node sources: public GitHub projects that publish free subscription files.

Writes data/nodes.json. Python 3 standard library only. Run daily by the Update workflow.

The site only links to each project's own subscription files; it never copies the nodes themselves
(they change every few hours, and copying them would make this repository a mirror of servers run by
unknown people). For each file this script records how many nodes it holds, by protocol, and the
last day its content changed, so the page can show which sources are alive.

Sources are chosen by hand (SOURCES below): public repositories that need no sign-up or payment and
whose README carries no paid-provider ads, referral codes or invite links. Before adding one, read its
README. Each run also re-reads every README and flags a source whose README now advertises paid
services ("promo"), so the page can hide it until it is checked again.
"""
import base64, datetime as dt, hashlib, json, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data", "nodes.json")
JST = dt.timezone(dt.timedelta(hours=9))
UA = "ai-prize-board-nodes/1.0 (+https://github.com/willowdownwind-coder/ai-prize-board)"

# repo, branch, files: (kind, path in that repo or a full https URL), short notes in three languages
SOURCES = [
    {"repo": "awesome-vpn/awesome-vpn", "branch": "master",
     "files": [("v2ray", "all"), ("clash", "clash.yaml"), ("singbox", "sing-box.json")],
     "t": {"zh": "从公开渠道汇总 vmess/vless/trojan/ss 节点，每天更新，有 Clash 和 sing-box 两种格式。",
           "ja": "公開されている vmess/vless/trojan/ss ノードを毎日まとめる。Clash と sing-box 形式あり。",
           "en": "Daily roundup of public vmess/vless/trojan/ss nodes, with Clash and sing-box files."}},
    {"repo": "peasoft/NoMoreWalls", "branch": "master",
     "files": [("v2ray", "list.txt"), ("clash", "list.meta.yml")],
     "t": {"zh": "自动抓取并合并网上公开的节点，Clash 配置里自带拦截恶意网站的规则。",
           "ja": "ネット上の公開ノードを自動で集めて統合。Clash 設定には悪質サイトを遮断するルール付き。",
           "en": "Merges public nodes found online; its Clash config also blocks known malicious sites."}},
    {"repo": "LeilaoMi/AutoMergePublicNodes-Optimized", "branch": "main",
     "files": [("v2ray", "output/verified.txt"), ("clash", "output/verified.yaml")],
     "t": {"zh": "聚合公开节点后用 sing-box 实测，只留下测通的节点（verified 订阅）。",
           "ja": "公開ノードを集めて sing-box で実際に接続テストし、通ったものだけを残す。",
           "en": "Aggregates public nodes and keeps only those that pass a real sing-box test."}},
    {"repo": "mahdibland/V2RayAggregator", "branch": "master",
     "files": [("v2ray", "https://raw.githubusercontent.com/mahdibland/ShadowsocksAggregator/master/Eternity.txt"),
               ("clash", "https://raw.githubusercontent.com/mahdibland/ShadowsocksAggregator/master/Eternity.yml")],
     "t": {"zh": "从公开来源收集 SS/SSR/Trojan/Vmess，按测速筛出较好的节点（Eternity 订阅）。",
           "ja": "公開ソースから SS/SSR/Trojan/Vmess を集め、速度テストで良いものを選ぶ（Eternity）。",
           "en": "Collects SS/SSR/Trojan/Vmess from public sources and keeps the faster ones (Eternity)."}},
    {"repo": "mfuu/FreeProxies", "branch": "master",
     "files": [("v2ray", "sub"), ("clash", "sub.yaml")],
     "t": {"zh": "小型的免费节点订阅，Clash 和 V2Ray 两种格式。",
           "ja": "小規模な無料ノード購読。Clash と V2Ray 形式。",
           "en": "A small free subscription in Clash and V2Ray formats."}},
    {"repo": "Barabama/FreeNodes", "branch": "main",
     "files": [("v2ray", "nodes/clashmeta.txt"), ("clash", "nodes/clashmeta.yaml")],
     "t": {"zh": "爬虫定时抓取几个免费节点网站，按来源分别输出订阅文件。",
           "ja": "いくつかの無料ノード配布サイトを定期的に取得し、配布元ごとにファイルを出す。",
           "en": "A crawler that fetches several free-node sites and writes one file per site."}},
    {"repo": "barry-far/V2ray-Config", "branch": "main",
     "files": [("v2ray", "All_Configs_Sub.txt")],
     "t": {"zh": "每 15 分钟更新的大合集，节点多但质量参差，适合自己再筛。",
           "ja": "15 分ごとに更新される大型まとめ。数は多いが品質はまちまち。",
           "en": "A large list refreshed every 15 minutes; many nodes, mixed quality."}},
    {"repo": "MatinGhanbari/v2ray-configs", "branch": "main",
     "files": [("v2ray", "subscriptions/v2ray/all_sub.txt")],
     "t": {"zh": "每 15 分钟更新，另有按协议分好并过滤过的订阅。",
           "ja": "15 分ごとに更新。プロトコル別にフィルタ済みの購読もある。",
           "en": "Refreshed every 15 minutes; also offers filtered per-protocol files."}},
    {"repo": "MahanKenway/Freedom-V2Ray", "branch": "main",
     "files": [("v2ray", "configs/mix_sub.txt")],
     "t": {"zh": "每 2 小时收集一次 VLESS、VMess、Trojan、Reality 节点。",
           "ja": "2 時間ごとに VLESS・VMess・Trojan・Reality ノードを収集。",
           "en": "Collects VLESS, VMess, Trojan and Reality configs every 2 hours."}},
    {"repo": "Alirewa/V2ray-Configs", "branch": "main",
     "files": [("v2ray", "config.txt")],
     "t": {"zh": "每 15 分钟从上百个 Telegram 频道收集节点，数量多，来源最杂。",
           "ja": "15 分ごとに多数の Telegram チャンネルから収集。数は多いが出どころは最も雑多。",
           "en": "Gathers configs from 180+ Telegram channels every 15 minutes; large and very mixed."}},
]

# Websites outside GitHub. "auto" ones are read every day (only to count what they offer: their
# rotating links are not copied); "manual" ones are listed with the day someone last checked the page.
SITES = [
    {"id": "vpngate", "name": "VPN Gate", "url": "https://www.vpngate.net/en/", "how": "vpngate",
     "api": "https://www.vpngate.net/api/iphone/", "proto": "OpenVPN / L2TP / SSTP / SoftEther", "checked": "2026-12-27",
     "t": {"zh": "日本筑波大学的学术实验项目，服务器由世界各地志愿者提供，免费、不用注册。用 OpenVPN 或 SoftEther 客户端连接，适合临时用。",
           "ja": "筑波大学の学術実験プロジェクト。世界中のボランティアがサーバーを提供し、無料・登録不要。OpenVPN か SoftEther クライアントで接続。",
           "en": "An academic experiment run from the University of Tsukuba; volunteers worldwide host the servers. Free, no sign-up; connect with OpenVPN or SoftEther."}},
    {"id": "ipspeed", "name": "IPSpeed.info", "url": "https://ipspeed.info/free-vless-reality.php", "how": "manual",  # refuses GitHub Actions (403)
     "proto": "VLESS + Reality · OpenVPN · L2TP · SSTP", "checked": "2026-12-27",
     "t": {"zh": "网页上直接列出免费 VLESS + Reality 服务器，每个都能单独复制；同站还有 OpenVPN、L2TP/IPsec、SSTP 列表。网站没写明谁在运营这些服务器。",
           "ja": "無料の VLESS + Reality サーバーをページに直接並べ、1 台ずつコピーできる。同じサイトに OpenVPN・L2TP/IPsec・SSTP の一覧もある。サーバーの運営者は書かれていない。",
           "en": "Lists free VLESS + Reality servers on the page, each with its own copy button; the same site has OpenVPN, L2TP/IPsec and SSTP lists. It does not say who runs the servers."}},
    {"id": "cfmem", "name": "CFMem", "url": "https://www.cfmem.com/free-subscription/", "how": "cfmem",
     "proto": "Clash / sing-box / V2Ray", "checked": "2026-12-27",
     "t": {"zh": "每天在这个页面放一组新的订阅链接（来自 NodeBuf 公共节点池），每组最长有效 24 小时，所以请到网页上复制当天的链接。",
           "ja": "毎日このページに新しい購読リンク（NodeBuf の公開ノードプール由来）を載せる。リンクの有効期限は最長 24 時間なので、その日のリンクをページからコピーする。",
           "en": "Posts a fresh set of subscription links (from the NodeBuf public pool) on this page every day; each lasts at most 24 hours, so copy that day's link from the page."}},
    {"id": "v2rayshare", "name": "V2rayShare", "url": "https://v2rayshare.net/", "how": "manual",
     "proto": "V2Ray / Clash", "checked": "2026-12-27",
     "t": {"zh": "每天发一篇节点分享文章，每次约 50 个可用节点，订阅链接在当天的文章里。网站会引导关注它的 Telegram 频道，不关注也能用。",
           "ja": "毎日ノード共有の記事を出し、1 回あたり約 50 ノード。購読リンクはその日の記事の中。Telegram チャンネルへの誘導があるが、フォローしなくても使える。",
           "en": "Posts a node-sharing article every day, about 50 working nodes each time; the subscription link is inside that day's post. It nudges you to its Telegram channel, which is optional."}},
]

PROTO_RE = re.compile(r"^(vmess|vless|trojan|ssr|ss|hysteria2|hy2|hysteria|tuic|wireguard|wg|socks5?|anytls|juicity|http|https)://", re.I | re.M)
PROTO_NAME = {"hy2": "hysteria2", "wg": "wireguard", "socks5": "socks", "https": "http", "shadowsocks": "ss",
              "shadowsocksr": "ssr", "wg": "wireguard"}
YAML_NODE_RE = re.compile(r"^\s{0,4}-\s*\{?\s*[\"']?name[\"']?\s*:", re.M)
YAML_TYPE_RE = re.compile(r"\btype\s*:\s*[\"']?([a-z0-9-]+)", re.I)
# README text that means the source now advertises paid services or referral links
PROMO_RE = re.compile(r"aff=|[?&](?:code|invite|ref)=|邀请码|优惠码|推荐机场|机场推荐|付费机场|返利|推广链接", re.I)


def fetch(url, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return r.read(8_000_000)
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(2 + 3 * i)
    print(f"  ! {url}: {err}", file=sys.stderr)
    return None


def gh_meta(repo):
    """Stars, last push and description. The repos API with the Actions token, or the search API."""
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    hdr = {"User-Agent": UA, "Accept": "application/vnd.github+json"}
    if tok:
        hdr["Authorization"] = f"Bearer {tok}"
    for url in (f"https://api.github.com/repos/{repo}",
                f"https://api.github.com/search/repositories?q=repo:{repo}"):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30) as r:
                d = json.load(r)
            if "items" in d:
                d = (d["items"] or [None])[0]
            if d:
                return {"stars": d.get("stargazers_count"), "pushed": d.get("pushed_at"),
                        "archived": bool(d.get("archived")), "lic": (d.get("license") or {}).get("spdx_id")}
        except Exception as e:  # noqa: BLE001
            print(f"  ! meta {url}: {e}", file=sys.stderr)
    return None


def count_nodes(raw, kind):
    """Number of nodes and a count per protocol, read from a subscription file's text."""
    text = raw.decode("utf-8", "ignore")
    by = {}
    if kind == "singbox":
        try:
            outs = json.loads(text).get("outbounds") or []
        except Exception:  # noqa: BLE001
            outs = []
        for o in outs:
            t = (o.get("type") or "").lower()
            if t and t not in ("direct", "block", "dns", "selector", "urltest"):
                t = PROTO_NAME.get(t, t)
                by[t] = by.get(t, 0) + 1
        return sum(by.values()), by
    if kind == "clash":
        body = text.split("proxy-groups:")[0]
        starts = [m.start() for m in YAML_NODE_RE.finditer(body)]
        for i, s in enumerate(starts):
            chunk = body[s:starts[i + 1] if i + 1 < len(starts) else len(body)]
            m = YAML_TYPE_RE.search(chunk)
            t = PROTO_NAME.get(m.group(1).lower(), m.group(1).lower()) if m else "?"
            by[t] = by.get(t, 0) + 1
        return len(starts), by
    if not PROTO_RE.search(text):  # a base64 subscription
        try:
            text = base64.b64decode(re.sub(r"\s+", "", text) + "===").decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            pass
    for m in PROTO_RE.finditer(text):
        t = m.group(1).lower()
        t = PROTO_NAME.get(t, t)
        by[t] = by.get(t, 0) + 1
    return sum(by.values()), by


def read_site(site, prev):
    """Count what an "auto" site offers today. Returns (ok, n, extra)."""
    how = site["how"]
    if how == "vpngate":
        raw = fetch(site["api"])
        if not raw:
            return False, prev.get("n"), prev.get("extra")
        rows = [l for l in raw.decode("utf-8", "ignore").splitlines() if l and not l.startswith(("*", "#"))]
        cc = {}
        for l in rows:
            f = l.split(",")
            if len(f) > 6 and f[6]:
                cc[f[6]] = cc.get(f[6], 0) + 1
        return bool(rows), len(rows), {"countries": len(cc), "top": sorted(cc.items(), key=lambda x: -x[1])[:5]}
    if how == "count_page":
        raw = fetch(site["url"])
        if not raw:
            return False, prev.get("n"), prev.get("extra")
        n = len(set(re.findall(r"vless://[^\s\"'<>]+", raw.decode("utf-8", "ignore"))))
        return n > 0, n, None
    if how == "cfmem":
        raw = fetch(site["url"])
        if not raw:
            return False, prev.get("n"), prev.get("extra")
        links = re.findall(r"https://nodebuf\.com/node-sub/[0-9a-f]{16,}/(?:v2ray|mihomo|singbox)", raw.decode("utf-8", "ignore"))
        v2 = next((u for u in links if u.endswith("/v2ray")), None)
        sub = fetch(v2) if v2 else None
        n = count_nodes(sub, "v2ray")[0] if sub else None
        return bool(links), n, {"links": len(set(links))}
    return None, None, None   # manual: listed with its check date only


def raw_url(src, path):
    return path if path.startswith("https://") else f"https://raw.githubusercontent.com/{src['repo']}/{src['branch']}/{path}"


def main():
    now = dt.datetime.now(JST)
    today = now.date().isoformat()
    old = {}
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                old = {s["repo"]: s for s in json.load(f).get("sources", [])}
        except Exception:  # noqa: BLE001
            pass
    out = []
    for src in SOURCES:
        repo = src["repo"]
        prev = old.get(repo) or {}
        prevf = {f["url"]: f for f in prev.get("files", [])}
        meta = gh_meta(repo) or {k: prev.get(k) for k in ("stars", "pushed", "archived", "lic")}
        readme = b""
        for name in ("README.md", "readme.md", "README_CN.md"):
            readme = fetch(f"https://raw.githubusercontent.com/{repo}/{src['branch']}/{name}", tries=1) or b""
            if readme:
                break
        promo = bool(PROMO_RE.search(readme.decode("utf-8", "ignore"))) if readme else prev.get("promo", False)
        files = []
        for kind, path in src["files"]:
            url = raw_url(src, path)
            p = prevf.get(url) or {}
            raw = fetch(url)
            if raw is None:
                files.append(dict(p, url=url, kind=kind, ok=False))
                continue
            n, by = count_nodes(raw, kind)
            h = hashlib.sha1(raw).hexdigest()[:12]
            changed = p.get("changed") if p.get("hash") == h else today
            files.append({"url": url, "kind": kind, "ok": True, "n": n, "by": by, "hash": h,
                          "changed": changed, "checked": today})
            print(f"{repo} {kind}: {n} nodes {by}")
        out.append({"repo": repo, "url": f"https://github.com/{repo}", **meta, "promo": promo,
                    "t": src["t"], "files": files})
        time.sleep(1)
    sites_out = []
    oldsites = {}
    try:
        with open(OUT, encoding="utf-8") as f:
            oldsites = {x["id"]: x for x in json.load(f).get("sites", [])}
    except Exception:  # noqa: BLE001
        pass
    for site in SITES:
        prev = oldsites.get(site["id"]) or {}
        ok, n, extra = read_site(site, prev)
        rec = {k: site[k] for k in ("id", "name", "url", "proto", "t")}
        rec.update({"auto": site["how"] != "manual", "checked": site["checked"]})
        if site["how"] != "manual":
            rec.update({"ok": bool(ok), "n": n, "extra": extra,
                        "read": today if ok else prev.get("read")})
        print(f"site {site['id']}: ok={ok} n={n} {extra or ''}")
        sites_out.append(rec)
    data = {"updated": now.isoformat(timespec="minutes"), "sources": out, "sites": sites_out}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {OUT}: {len(out)} sources, {len(sites_out)} sites")


if __name__ == "__main__":
    main()
