# CLAUDE.md — agent guide for nyc-restaurants

**Purpose.** A personal, noncommercial NYC dining site: a roster of every award-recognised
NYC restaurant (1,420 venues — Michelin, James Beard, NYT Top 100), with NYC Restaurant Week
participation as one nullable column on it. A Python pipeline crawls sources into `data/`,
builds a SQLite DB, and exports JSON payloads that two static pages in `docs/` (GitHub Pages,
deploy-from-branch `/docs` on `main`) render client-side. **Current state: working and stable.**
The last season, Summer 2026 (srw26), ended 2026-09-06; Winter 2027 runs 2027-01-19 to 2027-02-11. See `HANDOFF.md` for what to do next.

## Commands (verified 2026-09-01, Windows, Python 3.13)

```bash
pip install -r requirements.txt          # pdfplumber, playwright, pytest
python -m pytest -q tests/               # 574 tests, ~29s. A PermissionError in an
                                         # atexit callback after the summary is Windows
                                         # temp-dir noise — exit code is what counts.
python src/export_site_data.py --check --quiet   # validate dashboard payload, writes nothing
python src/export_venues.py --check --quiet      # validate roster payload, writes nothing
python -m http.server 8741 --directory docs      # serve the site; file:// does NOT work
python src/refresh.py                    # FULL weekly refresh: crawls live sites, ~30-60 min,
                                         # rewrites data/ and docs/data/. Run deliberately.
```

`node tools/verify_ui_counts.mjs` checks every UI count vs. what clicking delivers.
Needs Playwright with browsers (`npx playwright install chromium`); not in CI; run after
touching `app.js`/`venues.js`. `python src/diff_report.py` is NOT read-only: it writes
`data/raw/menus/manifest_history.json`, so a second run reports zero menu changes.

Runbooks in `.claude/commands/`: `/smoke` (post-change checks), `/weekly-refresh`,
`/places-fetch` (the billed procedure). Prefer them over re-deriving the steps.

## Architecture map (detail: ARCHITECTURE.md; settled choices: DECISIONS.md)

- `src/config.py` — season constants, paths, 1 req/s HTTP throttle, NYC bounds/ZIP gates, `GOOGLE_PRIOR`.
- `src/refresh.py` — the orchestrator. **Its inline comments are the authoritative pipeline order.**
- `src/fetch_listing.py` / `fetch_details.py` / `download_menus.py` / `parse_menus.py` — crawl → parsed menus.
- `src/build_db.py` — drops and rebuilds `data/processed/restaurant_week.sqlite` from cached raw files.
- `src/build_venues.py` — the roster spine: venue merging + the slug Ledger (`data/venue_slugs.json`).
- `src/resolve_venues.py` — matches award-only venues to Google Places (`--fetch` is billed; default applies cache).
- `src/import_from_nyc_eats.py` — newer ratings and open/closed status from a nyc-eats checkout's `data/places.json`, by
  place_id (free, no network) → `data/raw/nyc_eats/google.json`, which `resolve_venues` applies last. After every
  nyc-eats refresh: run it, then `resolve_venues.py`, then `export_venues.py`. The dashboard does not read it.
- `src/export_site_data.py` — dashboard payload → `docs/data/seasons/<code>.json`, indexed by `docs/data/seasons.json`.
- `src/export_venues.py` — roster payload → `docs/data/venues.json`.
- `src/diff_report.py` — week-over-week diff; feeds `src/job_summary.py` → GitHub Actions summary.
- `docs/venues.js` + `index.html` — roster page (no third-party origins in CSP; hand-rolled SVG map).
- `docs/family.js` — badges from the owner's other sites and `#place=<place_id>` links, read from nyc-food's
  `family.json`, else nyc-deals' `links.json` and the other indexes (same origin). Copied identically from nyc-deals; tested by `tests/test_family_js.py`.
  `venues.json` carries `place_id` for this (left null where two venues share one).
- `docs/app.js` + `restaurant-week.html` — season dashboard (Leaflet from unpkg + OpenStreetMap tiles allowed in CSP, lazy-loaded; CARTO now wants a key).
- `.github/workflows/checks.yml` (PR guards) / `refresh.yml` (Mon cron: refresh + commit data).

## Conventions and gotchas

- **Never hand-edit** anything in `docs/data/` or `data/` — all generated. Hand-maintained inputs
  live in `config/` only. `data/venue_slugs.json` is an append-only identity ledger: never edit,
  never delete entries, never reuse a slug.
- **`config/season.json` is the only file allowed to carry a season/year.**
  `tests/test_no_hardcoded_season.py` enforces this. Changeover runbook: README "Season changeover";
  rehearse it first, offline: `python tools/rehearse_changeover.py CODE LABEL START END`.
- **ToS (hard rules):** never commit or host menu PDFs (CI fails the run); published menu text
  ≤5% of a menu or 40 chars (`assert_snippet_budget`); ≤1 request/sec to nyctourism (in `config.py`);
  data is for personal, noncommercial use.
- **Google Places costs money.** `resolve_venues.py --fetch`, `fetch_google_ratings.py`, and
  `places_cli.py add` bill per Text Search (~$32/1000). Always `--dry-run` first; never run
  `--force` casually. Key comes from env `GOOGLE_PLACES_KEY` or gitignored `config/secrets.py`
  — never commit or print it. Without a key, refresh skips ratings (that's normal; CI has no key).
  Every billed request is counted first in the shared ledger `~/.nyceats/quota_ledger.json`
  (`src/google_ledger.py`, copied from omakase; nyc-eats reads the same file), which stops a run at
  950 calls per SKU per month. Never send a Places request around `fetch_google_ratings.get()`.
- **Don't Read/Glob large data files into context.** `data/raw/` has ~8,000 JSON files;
  `docs/data/*.json` run 1.2–1.6 MB. Inspect with a targeted `python -c` one-liner instead.
  `.claudeignore` lists these paths on purpose.
- **Frontend:** bump the `?v=N` query on any changed `.js`/`.css` reference in both HTML files
  (stale-cache crashes are a solved bug — keep it solved). No `innerHTML` for data — `el()` +
  `textContent`. Every href goes through `isHttpURL()`. Facet counts must be computed with
  `matches(row, exceptFacet)` — counting a facet against its own selection is the most-regressed
  bug in this repo (`tools/verify_ui_counts.mjs` exists because of it).
- **Null means unknown** — never coerce missing data to 0/false, never render absence as a zero.
- Keys starting with `_` in `config/*.json` are comments; loaders skip them.
- `build_db.py` recreates the DB, so `tag_dishes.py` and `enrich_recognition.py` must re-run
  after it (refresh.py already does). Exporters refuse to shrink a payload >20% without
  `--allow-shrink` — that guard has caught real upstream failures; don't bypass it to "make it work".
- Ambiguous matches go to `data/processed/*_review.json` for a human ruling, never to a guess.
- Tests open with a docstring naming the bug they prevent — they are the incident log. Read the
  docstring before "fixing" a test.

## Two guards you will meet, and must not silently disable

`fetch_listing` refuses a listing below `min_rows` (`config/season.json`); the exporters
refuse a payload that shrank >20% without `--allow-shrink`. The weekly refresh has failed
since Aug 10 because of them. **As of Sep 14 only the SHRINK guard is firing** (636 → 406,
64%); `min_rows` fired once, on Aug 31, and both September runs cleared it — so do not
lower a floor that is not in the way. Overriding the shrink guard republishes the site with
far fewer rows AND re-grades every surviving one (the rubric's window component is measured
from `scoring_day()`). That is an owner decision — surface it, never take it yourself.
The options, numbers and recommendation are in `DECISION-season-tail.md`.

To correct a stale season `status` in `docs/data/seasons.json` WITHOUT rebuilding a
payload, use `python src/export_site_data.py --registry-only`. A full re-export after a
season ends silently restates every published grade.

## Skills for this repo

Load these with the Skill tool when the situation comes up; the user does not need to ask.

| Situation in this repo | Skill |
|---|---|
| After any change; after a `docs/` frontend change, also see it in the served page | `smoke` (project command) / `run` |
| Running the weekly refresh locally | `weekly-refresh` (project command) |
| Anything that calls Google Places (`--fetch`, ratings, `places_cli.py add`) — it bills | `places-fetch` (project command) |
| A guard fires (shrink, `min_rows`), an ambiguous match needs a ruling, a season changeover, or anything that re-grades published rows | `sop-owner-decision` |
| A facet count, grade, gap or roster row looks wrong; the Monday refresh failed | `diagnosing-bugs` |
| Writing crawler, parser, matcher or exporter code — null must stay unknown, no guessed matches | `sop-fail-loud` |
| A code change that alters the committed `docs/data/` payloads | `sop-regenerate-outputs` |
| Fixing a bug: failing test first, docstring naming the bug | `tdd` |
| Filing, triaging or splitting GitHub issues | `triage` / `to-tickets` |
| Any commit; opening or merging a PR | `safe-commit` / `sop-ship-pr` |

## Agent skills

### Issue tracker

Issues live in GitHub Issues on `Kejjeh/nyc-restaurants`, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage roles, each label string equal to its name. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` + `docs/adr/` at the root (neither exists yet; decisions live in `DECISIONS.md`). See `docs/agents/domain.md`.

## Before you finish any task

Run the `verify` skill first (`node .claude/skills/verify/verify.mjs`, ~5 s, offline): it opens both real pages and uses them. Expect `VERIFY PASSED`. What to build, how it should look and what is worth protecting: `.claude/principles/PRODUCT.md`, `DESIGN.md`, `SECURITY.md`. They are kept out of `docs/` because GitHub Pages publishes that folder.

1. `python -m pytest -q tests/` — must be 574+ passed, 0 failed.
2. `python src/export_site_data.py --check --quiet && python src/export_venues.py --check --quiet`
3. If you touched `docs/`: bump `?v=N`, reload both pages locally, and run
   `node tools/verify_ui_counts.mjs` if anything feeds a count.
4. `git ls-files | grep -ci "\.pdf$"` must print 0. Never stage `config/secrets.py`.

## Lessons from past mistakes

When a review finds a mistake that could happen again, the fix PR adds a test for it. If a test can't catch it, the PR adds one line here instead. Keep this list short, and drop a line once a test covers it.

- A script that can spend money must reject arguments it doesn't know. An ignored `--dry-run` made a real, billed search (#49).
- An award has a date. Only the newest edition of a guide is current; an older one shows its year (#61).
- No silent fallback. A second copy of the data was served without a word when the first failed to load (#62).

## Model routing

**Sonnet-safe:** README/docs edits; adding tests that mirror an existing test file's pattern;
curation entries in `config/` (aliases, suppressions, shortlist, verified values — copy an
existing entry's shape); CSS/copy tweaks; running the weekly refresh and committing its output;
fixing a bug that already has a failing test.

**Escalate to Opus:** anything in `build_venues.py` (merging, Ledger), `resolve_venues.py`
match thresholds, `export_site_data.py` scoring/rubric/ToS budget, `parse_menus.py` heuristics,
gap arithmetic (`price_sweep.gaps_for`), the Bayesian prior, the season changeover, and any
change spanning both `app.js` and `venues.js` or both pipeline and frontend.
