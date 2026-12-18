# AI Tech Daily / AI黑科技日榜 / AIテック日報

A trilingual daily list of new and rising open-source tools and AI projects, with a sub-page of open AI contests
(AI Prize Board / AI赏金榜 / AIコンテストナビ). Everything is collected automatically every morning.

## Pages

- `index.html` — the tech daily list: rising new GitHub repositories, trending Hugging Face apps and models, and Show HN launches; past days can be picked from a date menu.
- `oss.html` — the open-source finder: a catalog of useful GitHub projects that keeps growing, by industry and by use.
- `models.html` — the model board: AI models by Artificial Analysis Intelligence Index and LMArena score, with API prices, a sample-task cost calculator, and (with an Artificial Analysis key) output speed, first-token time and the cost of running the index.
- `papers.html` — daily AI papers: the papers picked on Hugging Face Daily Papers, ranked by upvotes, with summaries, paper and code links, and an archive by date.
- `models.html?tab=time` — the model release timeline: models by the date they were listed, with price changes once they happen.
- `search.html` — search across every page, and the RSS feeds.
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

## Open-source finder

`collector/oss.py` (standard library only) keeps `data/oss.json`, a catalog of GitHub projects with at least 300 stars.

- Every day it adds the repositories from that day's tech list once they pass 300 stars (they are marked as having been on the daily list).
- On the Monday run (`--full`) it also searches GitHub topics for each industry and each use (about 70 search requests, the 40 most-starred projects of each) and refreshes stars, activity and descriptions; projects that drop out of the searches keep their last numbers.
- Industries: commerce, education, finance, health, media & marketing, office & teamwork. A project gets an industry from the topic search that found it, from its own GitHub topics, or from a clear phrase in its description (single words such as "learning" or "trading" are not enough). Uses are the same twelve topics as the tech list.
- The adult/gambling filter of the tech list applies, plus the post drafts' skip list (uncensored models, face swap, deepfakes, cracks) and tools for watching people.

The page filters by industry, use, programming language, licence type (permissive, copyleft, none) and recent activity, sorts by stars, last update or date added, and keeps favorites in the browser (`localStorage`, nothing is sent anywhere). `?ind=finance&use=agent` links straight to a view.

## Contests

## Files

- `contests.html` — the contest page. Reads `data/contests.json`. Picks Chinese, Japanese or English from the browser language; `#zh`, `#ja`, `#en` force one.
- `collector/collect.py` — the collector (Python 3, standard library only). Writes `data/contests.json`.
- `collector/enrich.py` — the two AI steps (needs the `anthropic` package and an API key; does nothing without a key):
  - `enrich.py pr` reads Japanese press releases on PR TIMES and asks Claude whether each one is an open AI contest call; the answers are kept in `data/pr_cache.json`, so each release is judged once.
  - `enrich.py translate` translates each contest's name, summary, prize and eligibility into the other two languages; kept in `data/i18n.json` and redone only when the text changes.
  - `enrich.py oss` translates open-source project descriptions that have no translation yet into Chinese, Japanese and English (up to 400 a run); kept in `data/oss_i18n.json` and attached to `data/oss.json`.
- `data/manual.json` — optional hand-curated entries (same fields as collected ones), merged in on every run.
- `.github/workflows/update.yml` — runs the collectors every day at 06:17 JST (the open-source catalog's full refresh on Mondays) and publishes the site to GitHub Pages.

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
python3 collector/enrich.py oss         # -> data/oss_i18n.json
python3 collector/collect.py --only aibetas
GITHUB_TOKEN=... python3 collector/oss.py --full   # open-source catalog -> data/oss.json
python3 -m http.server                  # then open http://localhost:8000
```

## Turn on daily updates (GitHub)

1. Push this folder to a GitHub repository.
2. Settings → Pages → Source: **GitHub Actions**.
3. Actions → "Update contests" → Run workflow. After that it runs every morning.
4. For press releases and translation: Settings → Secrets and variables → Actions → New repository secret `ANTHROPIC_API_KEY` (a key from console.anthropic.com; API use is billed separately from a Claude subscription).
   Optional: a repository variable `APB_MODEL` to choose the model (default `claude-opus-5-5`; `claude-haiku-5-5` costs about 1/40 as much).

## Known gaps

- Open-source finder: descriptions of the current catalog are translated into Chinese, Japanese and English (`data/oss_i18n.json`). Projects added later, or whose description changes, show the original text until `enrich.py oss` runs with an API key. Industry and use labels come from GitHub topics and keyword scores and can still be wrong.

- Without an API key, contest text is shown in its original language (the interface, categories, dates and prize amounts are still translated). Translations are machine translations; each card links back to the original text.
- Press-release judgements come from a model and can be wrong; anything it marks as open is shown with the release as its source. At most 40 new releases are judged per run, so the first few runs work through the backlog.
- Japanese coverage otherwise depends on koubo.jp's category pages (about the newest 50 per category).

## Model board (`collector/models.py` -> `data/models.json`)

Standard library only, runs daily in the workflow. Sources, each figure kept as given, with attribution on the page:
- OpenRouter models API (public, no key): API prices per token, and each model's Artificial Analysis Intelligence Index.
- LMArena leaderboard dataset on Hugging Face (`lmarena-ai/leaderboard-dataset`, CC BY 4.0), read through the datasets-server API: latest text (style control: overall, coding, math, hard prompts, creative writing, Chinese, Japanese), WebDev and vision boards.
- Artificial Analysis free data API (optional): set the repository secret `ARTIFICIAL_ANALYSIS_API_KEY` (free account at artificialanalysis.ai). Adds output speed, time to first token and the cost of running the Intelligence Index. Free tier is 100 requests a day; a run uses a few.

A source that fails keeps its previous figures (`data/models_raw.json`). LMArena scores are matched to models by a loose name key, so some models show none.


## Daily AI papers (`collector/papers.py` -> `data/papers.json`, `data/papers/`)

- Source: the public Hugging Face API `https://huggingface.co/api/daily_papers?date=YYYY-MM-DD` (no key). Every run fetches the last three days again (upvotes change and papers are added late); the first run fetches two weeks. The archive keeps 90 days.
- Each paper links to its Hugging Face page, arXiv and, when the authors gave them, its code repository and project page. The one-line summary is Hugging Face's own AI summary, or else the abstract's first sentence. Titles and abstracts come from arXiv (metadata CC0).
- `enrich.py papers` translates titles and summaries into Chinese and Japanese when `ANTHROPIC_API_KEY` is set (cache: `data/papers_i18n.json`); without it the page shows English.

## Model release timeline

`collector/models.py` also keeps `data/model_history.json`: the day each model was first seen and every change of its OpenRouter list price (from 2026-12-18 on). Models whose price changed carry `ph` (`[[date, input, output], ...]`) in `data/models.json`. The timeline's dates are OpenRouter's listing dates, or the release date Artificial Analysis gives when that data is there; neither is always the provider's launch day.

## Search and RSS (`collector/site_index.py`)

Runs last in the daily job and writes:
- `data/search.json` — a compact index of today's tech list, the open-source catalog, the model board, the contests and the last two weeks of papers, with Chinese and Japanese text where there is a translation. `search.html` loads it when someone starts typing.
- `feeds/{tech,papers,models}-{zh,ja,en}.xml` — RSS 2.0: one item per day for the tech list, one per paper (last three days), one per new model or price change (last 60 days). The site address in the feeds comes from `SITE_URL` (default: the GitHub Pages address).

`site.js` adds the papers and search links to every page's menu and the RSS links to every page's head.
