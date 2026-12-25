---
name: verify
description: Prove that a change to the award roster or the Restaurant Week dashboard works in the running pages, end to end. Use after any change to docs/ (html, js, css) or to what the exporters write into docs/data/, before opening or merging a PR, when reviewing someone else's PR, and whenever you are about to say that a page works.
---

# Verify the roster and the dashboard

`tests/` reads the page scripts as text and runs small parts of them. It never opens a page, so a renamed element, a wrong script name or a count that lies can pass all of it. This opens both pages and uses them.

## 1. Use both pages offline (about 5 seconds)

```bash
node .claude/skills/verify/verify.mjs
```

It boots the real `docs/index.html` and `docs/restaurant-week.html` on an invented city: five restaurants on the roster, six in a made-up season. It sorts, searches, presses every filter and quick view and checks its count, opens the roster's map, follows links between the pages, saves two places, compares them, plans a date, changes season, and comes back after the season has ended. Then it opens both pages on the committed `docs/data/`.

Pass: the last line is `VERIFY PASSED`. Exit 2 means jsdom is missing; the message has the one command that installs it outside the repo.

When it fails, decide which of the two is wrong before editing either:

- **The page:** fix it.
- **The expectation,** because behaviour was meant to change: work the new answer out by hand from the rows in `world.mjs`. Never copy what the page printed.

If your change adds a control, a field or an address, add it to `world.mjs` and `verify.mjs` in the same PR. An address the world doesn't know fails the run and is named.

`.claude/` is in `.gitignore` apart from `commands/`. These files are tracked, so edits show up as usual, but a new file here needs `git add -f`.

## 2. Run the smoke check

`/smoke`: the tests, both exporters with `--check`, and the guard that no menu PDF is tracked.

## 3. With a real browser, look at it

Step 1 has no layout engine. It cannot see CSS, overlap, the sticky bar, or the dashboard's map, which loads Leaflet and tiles from outside.

- **Every count on the published data:** `node tools/verify_ui_counts.mjs`. It needs Playwright and a Chromium; its first comment says how to point at them. Run it after anything that feeds a count.
- **By eye:** `python -m http.server 8741 --directory docs`, then `/` and `/restaurant-week.html`, at a desktop width and at 375 px, in light and dark. Add `?today=YYYY-MM-DD` to see either page on another day.

## 4. Report

Say which steps ran, on which commit, and paste the last lines of step 1. Name anything you didn't check, such as "no real browser here, so layout is unchecked". A step you skipped is not a pass.
