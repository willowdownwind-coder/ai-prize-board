# AI Tech Daily / AI黑科技日榜 / AIテック日報

A trilingual daily list of new and rising open-source tools and AI projects, with a sub-page of open AI contests
(AI Prize Board / AI赏金榜 / AIコンテストナビ). Everything is collected automatically every morning.

## Pages

- `index.html` — the tech daily list: rising new GitHub repositories, trending Hugging Face apps and models, and Show HN launches; past days can be picked from a date menu.
- `contests.html` — open AI contests sorted by deadline.
- `posts.html` — ready-to-copy drafts for Xiaohongshu and X, built from the day's data (not linked from the site).

## Tech daily list

`collector/tech.py` (standard library only) writes `data/tech.json`, a copy per day in `data/tech/`, and the
star counts it needs to rank repositories by stars gained since the previous day (`data/tech_stars.json`).

| Source | What | How |
|---|---|---|
| GitHub | Repositories created in the last 30 days | search API; ranked by stars gained per day (from the second day on) |
| Hugging Face | Trending models and Spaces (apps) | `/api/models` and `/api/spaces` sorted by `trendingScore` |
| Hacker News | Show HN posts from the last two days | Algolia search API, more than 20 points |

Each item gets up to three topics (agents, chat & LLMs, coding, image & vision, video, voice & audio, 3D & games,
knowledge & docs, data, local & infra, security, productivity) from keywords in its name, description, topics or
Hugging Face task. The page filters by topic and by source, and `?tab=github&cat=vision` links straight to a view.

Adult, gambling and similar entries are left out of the list; the post drafts also skip things such as
"uncensored" models and face-swap apps.

## Contests

## Files

- `contests.html` — the contest page. Reads `data/contests.json`. Picks Chinese, Japanese or English from the browser language; `#zh`, `#ja`, `#en` force one.
- `collector/collect.py` — the collector (Python 3, standard library only). Writes `data/contests.json`.
- `collector/enrich.py` — the two AI steps (needs the `anthropic` package and an API key; does nothing without a key):
  - `enrich.py pr` reads Japanese press releases on PR TIMES and asks Claude whether each one is an open AI contest call; the answers are kept in `data/pr_cache.json`, so each release is judged once.
  - `enrich.py translate` translates each contest's name, summary, prize and eligibility into the other two languages; kept in `data/i18n.json` and redone only when the text changes.
- `data/manual.json` — optional hand-curated entries (same fields as collected ones), merged in on every run.
- `.github/workflows/update.yml` — runs the collector every day at 06:17 JST and publishes the site to GitHub Pages.

## Sources

| Source | What | How |
|---|---|---|
| aifilmcontests.com | Worldwide AI film contests | sitemap → contest pages → schema.org Event data |
| www.aibetas.com | Chinese AIGC contests | WordPress REST API (`/wp-json/wp/v2/competition`) |
| koubo.jp | Japanese contests | category pages → contest pages, kept only if AI-related and AI not banned |
| koubodatabase.com | Japanese contests | WordPress search feed → contest pages |
| compe.sterfield.jp (コンペナビ) | Japanese contests | WordPress REST search → contest pages |
| dle.or.jp | Japanese student contests | WordPress REST `contests` type |
| prtimes.jp | Japanese press releases | keyword searches → headline filter → Claude decides "open AI contest call?" and extracts name, deadline, prize, entry link |

The collector identifies itself, caches pages for 20 hours and fetches about one page per second per source. It skips paths that robots.txt disallows (for example koubo.jp's `/contest/list?*` search pages).

## Run locally

```
export ANTHROPIC_API_KEY=...            # optional; without it the AI steps are skipped
pip install anthropic
python3 collector/enrich.py pr          # press releases -> data/pr_cache.json
python3 collector/collect.py            # all sources (+ open calls from pr_cache.json)
python3 collector/enrich.py translate   # -> data/i18n.json
python3 collector/collect.py --only aibetas
python3 -m http.server                  # then open http://localhost:8000
```

## Turn on daily updates (GitHub)

1. Push this folder to a GitHub repository.
2. Settings → Pages → Source: **GitHub Actions**.
3. Actions → "Update contests" → Run workflow. After that it runs every morning.
4. For press releases and translation: Settings → Secrets and variables → Actions → New repository secret `ANTHROPIC_API_KEY` (a key from console.anthropic.com; API use is billed separately from a Claude subscription).
   Optional: a repository variable `APB_MODEL` to choose the model (default `claude-opus-5-5`; `claude-haiku-5-5` costs about 1/40 as much).

## Known gaps

- Without an API key, contest text is shown in its original language (the interface, categories, dates and prize amounts are still translated). Translations are machine translations; each card links back to the original text.
- Press-release judgements come from a model and can be wrong; anything it marks as open is shown with the release as its source. At most 40 new releases are judged per run, so the first few runs work through the backlog.
- Japanese coverage otherwise depends on koubo.jp's category pages (about the newest 50 per category).
