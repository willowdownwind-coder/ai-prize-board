# AI Prize Board / AI赏金榜 / AIコンテストナビ

A trilingual list of open AI contests (video, image, music, writing, apps), collected automatically and sorted by deadline.

## Files

- `index.html` — the site. Reads `data/contests.json`. Picks Chinese, Japanese or English from the browser language; `#zh`, `#ja`, `#en` force one.
- `collector/collect.py` — the collector (Python 3, standard library only). Writes `data/contests.json`.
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

The collector identifies itself, caches pages for 20 hours and fetches about one page per second per source. It skips paths that robots.txt disallows (for example koubo.jp's `/contest/list?*` search pages).

## Run locally

```
python3 collector/collect.py            # all sources
python3 collector/collect.py --only aibetas
python3 -m http.server                  # then open http://localhost:8000
```

## Turn on daily updates (GitHub)

1. Push this folder to a GitHub repository.
2. Settings → Pages → Source: **GitHub Actions**.
3. Actions → "Update contests" → Run workflow. After that it runs every morning.

## Known gaps

- Contest text is shown in its original language; the interface, categories, dates and prize amounts are translated.
- Japanese coverage depends on koubo.jp's category pages (about the newest 50 per category). Press releases (PR TIMES) need a human or an AI to judge whether they are open calls, so they go into `data/manual.json` after review.
