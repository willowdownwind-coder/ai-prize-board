#!/usr/bin/env python3
"""AI model board: intelligence ranking, prices, test cost and speed. Writes data/models.json.

Python 3 standard library only. Sources (each figure is kept as the source gives it):

  OpenRouter models API (public, no key)   https://openrouter.ai/api/v1/models
      list prices per token for every model it serves, and each model's
      Artificial Analysis Intelligence Index ("benchmarks.artificial_analysis").
  Artificial Analysis free API (optional)  https://artificialanalysis.ai/api/v2/language/models/free
      needs the repository secret ARTIFICIAL_ANALYSIS_API_KEY (free account on artificialanalysis.ai).
      Adds the cost to run the Intelligence Index, output speed and time to first token.
      Free tier: 100 requests a day; this script uses a few.
  LMArena leaderboard dataset (CC BY 4.0)  https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset
      the latest published Arena leaderboards, read through the Hugging Face datasets-server API.

If a source fails, its part of the previous data/models.json is kept, so the page never goes empty.
"""
import datetime as dt, json, os, re, sys, time, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tech import JST, get_json  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data", "models.json")
RAW = os.path.join(HERE, "..", "data", "models_raw.json")  # raw source rows, reused when a source fails

OR_URL = "https://openrouter.ai/api/v1/models"
AA_URL = "https://artificialanalysis.ai/api/v2/language/models/free"
HF = "https://datasets-server.huggingface.co"
DATASET = "lmarena-ai/leaderboard-dataset"
# board key -> (dataset config, category)
BOARDS = {
    "text": ("text_style_control", "overall"),
    "coding": ("text_style_control", "coding"),
    "math": ("text_style_control", "math"),
    "hard": ("text_style_control", "hard_prompts"),
    "creative": ("text_style_control", "creative_writing"),
    "chinese": ("text_style_control", "chinese"),
    "japanese": ("text_style_control", "japanese"),
    "webdev": ("webdev", "overall"),
    "vision": ("vision_style_control", "overall"),
}

EFFORT = {"high", "max", "low", "medium", "xhigh", "minimal", "thinking", "nonthinking", "reasoning",
          "non", "think", "instruct", "chat", "latest", "preview", "exp", "experimental"}


def num(v, nd=6):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return round(x, nd)


def norm(name):
    """Loose key for matching one model's name across sources: 'Claude Opus 5.5 (High)',
    'claude-opus-5.5-high' and 'anthropic/claude-opus-5.5' all give 'claudeopus55'."""
    s = (name or "").lower()
    s = s.split("/")[-1]
    s = re.sub(r"^[^:]{2,30}:\s*", "", s)          # "OpenAI: GPT-..." (OpenRouter names)
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)
    toks = [t for t in re.split(r"[^a-z0-9.]+", s) if t]
    while toks and (toks[-1] in EFFORT or re.fullmatch(r"\d{6,8}", toks[-1])):
        toks.pop()
    return re.sub(r"[^a-z0-9]", "", "".join(toks))


def per_m(v):
    x = num(v, 12)
    if x is None or x < 0:
        return None
    return round(x * 1e6, 4)


# ---------------------------------------------------------------- OpenRouter
def openrouter():
    d = get_json(OR_URL)
    if not d or not isinstance(d.get("data"), list):
        return None
    rows = []
    for m in d["data"]:
        mid = m.get("id") or ""
        if not mid or mid.startswith("~") or mid.endswith(":free") or mid.startswith("openrouter/"):
            continue
        arch = m.get("architecture") or {}
        if "text" not in (arch.get("output_modalities") or ["text"]):
            continue
        pr = m.get("pricing") or {}
        pin, pout = per_m(pr.get("prompt")), per_m(pr.get("completion"))
        if pin is None or pout is None:
            continue
        aa = ((m.get("benchmarks") or {}).get("artificial_analysis")) or {}
        name = re.sub(r"^[^:]{2,30}:\s*", "", m.get("name") or mid)
        created = m.get("created")
        rows.append({
            "or": mid, "name": name, "org": mid.split("/")[0],
            "date": dt.datetime.fromtimestamp(created, dt.timezone.utc).date().isoformat() if isinstance(created, (int, float)) else None,
            "ctx": m.get("context_length"), "open": bool(m.get("is_open_weight")) or bool(m.get("hugging_face_id")),
            "pin": pin, "pout": pout, "pcache": per_m(pr.get("input_cache_read")),
            "ii": num(aa.get("intelligence_index"), 2), "ci": num(aa.get("coding_index"), 2),
            "agi": num(aa.get("agentic_index"), 2), "cai": num(aa.get("coding_agent_index"), 2),
        })
    # "...:batch" entries are the same model at batch-API prices: keep them as extra prices on the model
    byid = {x["or"]: x for x in rows}
    kept = []
    for x in rows:
        base = byid.get(x["or"][:-6]) if x["or"].endswith(":batch") else None
        if base:
            base["bpin"], base["bpout"] = x["pin"], x["pout"]
        else:
            kept.append(x)
    rows = kept
    print(f"OpenRouter: {len(rows)} models, {sum(r['ii'] is not None for r in rows)} with an AA index")
    return rows


# ---------------------------------------------------------- Artificial Analysis
def artificial_analysis(key):
    rows, page, version = [], 1, None
    while page <= 20:
        d = get_json(f"{AA_URL}?page={page}", {"x-api-key": key})
        if not d or not isinstance(d.get("data"), list):
            if page == 1:
                return None, None
            break
        version = d.get("intelligence_index_version") or version
        for m in d["data"]:
            ev = m.get("evaluations") or {}
            pr = m.get("pricing") or {}
            p3 = m.get("performance_v3") or {}
            p1 = m.get("performance") or {}
            cost = m.get("artificial_analysis_intelligence_index_cost") or {}
            per_task = cost.get("cost_per_task") or {}
            rows.append({
                "aa": m.get("slug") or m.get("id"), "name": m.get("name"),
                "org": (m.get("model_creator") or {}).get("name"), "date": m.get("release_date"),
                "ii": num(ev.get("artificial_analysis_intelligence_index"), 2),
                "pin": num(pr.get("price_1m_input_tokens"), 4), "pout": num(pr.get("price_1m_output_tokens"), 4),
                "pcache": num(pr.get("price_1m_cache_hit_tokens"), 4),
                "cost": num(cost.get("total_cost"), 2), "costTask": num(per_task.get("total_cost"), 4),
                "tps": num(p3.get("mean_output_tokens_per_second"), 1) if p3 else num(p1.get("median_output_tokens_per_second"), 1),
                "ttft": num(p3.get("mean_time_to_first_token_seconds"), 2) if p3 else num(p1.get("median_time_to_first_token_seconds"), 2),
                "ttfa": num(p3.get("mean_time_to_first_answer_token_seconds"), 2) if p3 else num(p1.get("median_time_to_first_answer_token_seconds"), 2),
                "e2e": num(p1.get("median_end_to_end_response_time_seconds"), 2),
            })
        pg = d.get("pagination") or {}
        if not pg.get("has_more"):
            break
        page += 1
        time.sleep(1)
    print(f"Artificial Analysis: {len(rows)} models (index {version})")
    return rows, version


# ---------------------------------------------------------------- LMArena
def arena_board(config, category):
    out, date, off = [], None, 0
    while off < 2000:
        q = urllib.parse.urlencode({"dataset": DATASET, "config": config, "split": "latest",
                                    "where": f"\"category\"='{category}'", "orderby": "\"rank\"",
                                    "offset": off, "length": 100})
        d = get_json(f"{HF}/filter?{q}")
        if not d or "rows" not in d:
            return None, None
        for r in d["rows"]:
            x = r.get("row") or {}
            date = x.get("leaderboard_publish_date") or date
            score = x.get("rating", x.get("score"))
            out.append([x.get("rank"), x.get("model_name"), x.get("organization"), x.get("license"),
                        num(score, 1), num(x.get("rating_lower", x.get("score_ci_lower")), 1),
                        num(x.get("rating_upper", x.get("score_ci_upper")), 1),
                        int(x.get("vote_count") or x.get("observation_count") or 0)])
        off += len(d["rows"])
        if not d["rows"] or off >= (d.get("num_rows_total") or 0):
            break
        time.sleep(0.5)
    out.sort(key=lambda r: (r[0] is None, r[0] or 0, -(r[4] or 0)))
    return out, (str(date)[:10] if date else None)


# ---------------------------------------------------------------- merge
def merge(or_rows, aa_rows, boards):
    rows = []
    by_norm = {}
    for r in or_rows or []:
        rows.append(dict(r, src="or"))
        by_norm.setdefault(norm(r["or"]), rows[-1])
        by_norm.setdefault(norm(r["name"]), rows[-1])
    for a in aa_rows or []:
        hit = by_norm.get(norm(a["name"])) or by_norm.get(norm(a["aa"]))
        if hit and hit.get("src") == "or" and "aa" not in hit:
            # the same model on both: Artificial Analysis figures win, OpenRouter's id and prices stay as extra
            hit["orPin"], hit["orPout"] = hit.get("pin"), hit.get("pout")
            hit.update({k: v for k, v in a.items() if v is not None and k not in ("org", "name")})
            hit["src"] = "aa+or"
        else:
            rows.append(dict(a, src="aa"))
    # Arena text score: the best-rated variant (effort level) of the same model
    best = {}
    for key in ("text", "coding", "webdev"):
        for rk, name, *_rest in boards.get(key, {}).get("rows", []):
            sc = _rest[2]
            k = norm(name)
            if k and sc is not None and (k, key) not in best:
                best[(k, key)] = (sc, rk)
    for r in rows:
        k = norm(r.get("name")) or norm(r.get("or"))
        for key, f in (("text", "ar"), ("coding", "arC"), ("webdev", "arW")):
            v = best.get((k, key)) or best.get((norm(r.get("or")), key))
            if v:
                r[f], r[f + "Rk"] = v
    return rows


HIST = os.path.join(HERE, "..", "data", "model_history.json")


def hist_key(r):
    return r.get("or") or ("aa:" + str(r.get("aa") or r.get("name")))


def price_of(r):
    """the OpenRouter list price when there is one, so a new source does not look like a price change"""
    if "orPin" in r:
        return r.get("orPin"), r.get("orPout"), "or"
    return r.get("pin"), r.get("pout"), ("or" if r.get("src") == "or" else "aa")


def update_history(rows, today):
    """Keep every model's price over time (one entry per change) and the day we first saw it.
    Returns {key: [[date, in, out], ...]} for the models whose price changed at least once."""
    try:
        with open(HIST, encoding="utf-8") as f:
            h = json.load(f)
    except Exception:
        h = {}
    h.setdefault("since", today)
    m = h.setdefault("m", {})
    for r in rows:
        k = hist_key(r)
        pin, pout, ps = price_of(r)
        e = m.setdefault(k, {"first": today, "p": []})
        e["name"], e["org"] = r.get("name"), r.get("org")
        if pin is None or pout is None:
            continue
        last = e["p"][-1] if e["p"] else None
        if not last or last[3] != ps or abs(last[1] - pin) > 1e-9 or abs(last[2] - pout) > 1e-9:
            e["p"].append([today, pin, pout, ps])
    with open(HIST, "w", encoding="utf-8") as f:
        json.dump(h, f, ensure_ascii=False, separators=(",", ":"))
    changed = {}
    for k, e in m.items():
        p = e["p"]
        # only changes within the same price source count
        same = [x for x in p if x[3] == (p[-1][3] if p else None)]
        if len(same) > 1:
            changed[k] = [x[:3] for x in same]
    return h["since"], changed, {k: e["first"] for k, e in m.items() if e["first"] != h["since"]}


def main():
    now = dt.datetime.now(JST)
    old = {}
    for path in (OUT, RAW):
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    old.update(json.load(f))
            except Exception:
                pass
    src = old.get("src") or {}

    or_rows = openrouter()
    if or_rows:
        src["or"] = {"date": now.date().isoformat(), "n": len(or_rows)}
    else:
        or_rows = old.get("_or") or []
        print("OpenRouter failed: kept previous data", file=sys.stderr)

    key = os.environ.get("AA_API_KEY", "").strip()
    aa_rows = None
    if key:
        aa_rows, ver = artificial_analysis(key)
        if aa_rows:
            src["aa"] = {"date": now.date().isoformat(), "n": len(aa_rows), "ver": ver}
    if aa_rows is None:
        aa_rows = old.get("_aa") or []
        if key:
            print("Artificial Analysis failed: kept previous data", file=sys.stderr)
    src.setdefault("aa", None)
    src["aaKey"] = bool(key)

    boards = old.get("arena") or {}
    for bk, (config, cat) in BOARDS.items():
        rows, date = arena_board(config, cat)
        if rows:
            boards[bk] = {"date": date, "rows": rows}
            print(f"Arena {bk}: {len(rows)} models, published {date}")
        else:
            print(f"Arena {bk} failed: kept previous data", file=sys.stderr)

    rows = merge(or_rows, aa_rows, boards)
    since, changed, first = update_history(rows, now.date().isoformat())
    for r in rows:
        k = hist_key(r)
        if k in changed:
            r["ph"] = changed[k]        # price history: [[date, in, out], ...], oldest first
        if k in first:
            r["seen"] = first[k]        # first day this board saw the model (after the start of the history)
    data = {
        "updated": now.isoformat(timespec="minutes"),
        "src": src,
        "histSince": since,
        "rows": rows,
        "arena": boards,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    with open(RAW, "w", encoding="utf-8") as f:
        json.dump({"_or": or_rows, "_aa": aa_rows}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"wrote {OUT}: {len(data['rows'])} rows, {len(boards)} arena boards")


if __name__ == "__main__":
    main()
