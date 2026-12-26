// Boots the real docs/index.html (the award roster) and docs/restaurant-week.html (the value
// dashboard), with every script and stylesheet they name, in jsdom, against the invented city in
// world.mjs, then uses them the way a person would.
//
//   node .claude/skills/verify/verify.mjs
//
// Offline: files come from docs/, data from world.mjs, and any other address fails the run.
// jsdom has no layout engine, so this cannot see what CSS does (SKILL.md, step 3). With a real
// browser at hand, tools/verify_ui_counts.mjs clicks every count on the published data.
// Exit 0 all passed, 1 a check failed, 2 jsdom is not installed.
process.exitCode = 1;       // until the last line says otherwise: a run that dies early has not passed
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { AFTER, ALDER, ANSWERS, DURING } from './world.mjs';

const DOCS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..', 'docs');
const CACHE = process.env.NYC_RESTAURANTS_VERIFY_DEPS || join(homedir(), '.cache', 'nyc-restaurants-verify');
if (!existsSync(join(CACHE, 'node_modules', 'jsdom'))) {
  console.error(`jsdom is missing. It stays outside the repo, which has no web dependencies:\n  npm install --prefix "${CACHE}" jsdom@31`);
  process.exit(2);
}
const { JSDOM, VirtualConsole, requestInterceptor } = createRequire(join(CACHE, 'x.js'))('jsdom');
const ORIGIN = 'https://kejjeh.github.io';
const BASE = '/nyc-restaurants/';

/* ---------- checks ---------- */

let passed = 0; let failed = 0;
const problems = [];
const check = (name, ok, got) => {
  if (ok) { passed += 1; console.log(`  ok    ${name}`); } else { failed += 1; console.log(`  FAIL  ${name}${got === undefined ? '' : `\n          got: ${got}`}`); }
};
const same = (name, got, want) => check(name, JSON.stringify(got) === JSON.stringify(want), JSON.stringify(got));
process.on('unhandledRejection', (e) => problems.push(`unhandled rejection: ${e?.message || e}`));
process.on('uncaughtException', (e) => problems.push(`uncaught: ${e?.message || e}`));

/* ---------- the browser ---------- */

const onDisk = (url) => {
  const { origin, pathname } = new URL(url);
  const file = join(DOCS, decodeURIComponent(pathname.slice(BASE.length)));
  return origin === ORIGIN && pathname.startsWith(BASE) && existsSync(file) ? readFileSync(file) : null;
};
const committed = (path) => JSON.parse(readFileSync(join(DOCS, path), 'utf8'));

async function open(file, { today = DURING, hash = '', stored = {}, answers = ANSWERS } = {}) {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', (e) => { if (!/Not implemented/.test(e.message)) problems.push(`page error: ${e.cause?.message || e.message}`); });
  for (const level of ['error', 'warn']) virtualConsole.on(level, (...a) => problems.push(`console.${level}: ${a.join(' ')}`));
  const { window } = new JSDOM(readFileSync(join(DOCS, file), 'utf8'), {
    url: `${ORIGIN}${BASE}${file === 'index.html' ? '' : file}?today=${today}${hash}`, runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole,
    resources: { interceptors: [requestInterceptor((req) => {
      const body = onDisk(req.url);
      if (!body) problems.push(`the page loads ${req.url}, which docs/ does not have`);
      return body ? new Response(body, { headers: { 'content-type': /\.css/.test(req.url) ? 'text/css' : 'text/javascript' } }) : new Response('', { status: 404 });
    })] },
    beforeParse(w) {
      for (const [k, v] of Object.entries(stored)) w.localStorage.setItem(k, v);
      w.matchMedia = () => ({ matches: false, addEventListener() {} });
      w.scrollTo = () => {}; w.Element.prototype.scrollIntoView = () => {};
      w.CSS ??= { escape: (s) => String(s).replace(/[^\w-]/g, '\\$&') };
      w.fetch = async (input) => {
        const url = new URL(String(input), w.location.href);
        if (url.origin === ORIGIN && url.pathname === `${BASE}data/boroughs.json`) return new Response(onDisk(url.href));
        const body = url.origin === ORIGIN ? answers[url.pathname] : undefined;
        if (body === undefined) problems.push(`unknown address: ${url.href}`);
        return body ? new Response(JSON.stringify(body)) : new Response('', { status: 503 });
      };
    },
  });
  await new Promise((go) => { window.addEventListener('load', go); });
  const { document } = window;
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];
  const text = (n) => (typeof n === 'string' ? $(n) : n)?.textContent.replace(/\s+/g, ' ').trim() ?? '(missing)';
  const must = (el, what) => { if (!el) throw new Error(`nothing on the page for: ${what}`); return el; };
  const NAME = file === 'index.html' ? '.venueName' : '.rname';
  const p = {
    window, $, $$, text,
    click: (s) => must(typeof s === 'string' ? $(s) : s, s).dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true })),
    press: (label, scope) => p.click(must($$(scope).find((b) => text(b).startsWith(label)), `"${label}" in ${scope}`)),
    set: (s, value, type) => { must($(s), s).value = value; $(s).dispatchEvent(new window.Event(type, { bubbles: true })); },
    // Restaurants listed, in order, by the first word of each name.
    list: () => $$(`#rows ${NAME}`).map((n) => n.textContent.split(' ')[0]).join(' '),
    card: (name) => must($$('#rows article').find((v) => v.querySelector(NAME).textContent.startsWith(name)), `${name}'s row`),
    until: async (what, fn) => {
      for (const end = Date.now() + 5000; Date.now() < end;) { if (fn()) { check(what, true); return; } await new Promise((go) => setTimeout(go, 20)); }
      check(`${what} (waited 5 s)`, false, text('main').slice(0, 220));
    },
    search: async (term) => { p.set('#q', term, 'input'); await new Promise((go) => setTimeout(go, 200)); },     // the dashboard waits for a pause in typing
    quiet: (step) => {
      if ($('.planted')) problems.push('markup from the data was rendered');
      for (const a of $$('a')) if (/^javascript:|^www\./i.test(a.getAttribute('href') || '')) problems.push(`an unsafe link was rendered: ${a.getAttribute('href')}`);
      same(`${step}: no errors, unknown addresses, planted markup or bad links`, problems.splice(0), []);
    },
  };
  return p;
}

/* A count beside a control is a promise about what clicking it shows (tools/verify_ui_counts.mjs).
   Clicks every one of `controls()` and back. */
function promises(p, controls, shown) {
  const wrong = []; const all = controls();
  for (const c of all) {
    const find = () => controls().find((x) => x.key === c.key);
    p.click(find().el);
    if (shown() !== c.n) wrong.push(`${c.key} says ${c.n}, shows ${shown()}`);
    p.click(find().el);
  }
  return { n: all.length, wrong };
}

/* ---------- the roster ---------- */

async function roster() {
  console.log('\nThe award roster');
  let p = await open('index.html');
  await p.until('it boots with the strongest recognition first', () => p.list() === 'Alder Birch Cedar Fifty Dogwood');
  await p.until('badges from the other sites arrive', () => /Elsewhere: In NYC Eats · Health grade A/.test(p.text(p.card('Alder'))));
  const alder = p.text(p.card('Alder'));
  check('a row shows its honour, status, rating and juries', ['Three Michelin stars', 'Open', '4.5★ (3,000)', 'recognised 2019–2026', '3 juries', '3 award records'].every((s) => alder.includes(s)), alder);
  check('an old honour carries its year', p.text(p.card('Birch')).includes('James Beard winner · 2001') && !/Three Michelin stars · /.test(alder), p.text(p.card('Birch')));
  same('shut for now is not shut for good, and unknown is not closed', ['Cedar', 'Dogwood'].map((n) => p.text(p.card(n).querySelector('[class*=status-]'))), ['Temporarily closed', 'Unverified']);
  same('during the season the price stands alone', p.text(p.card('Birch').querySelector('.pill.rw')), 'Restaurant Week $45');
  p.quiet('opening the roster');

  const by = (v) => { p.set('#sort', v, 'change'); return p.list(); };
  same('sorts: weighted rating, awards, oldest, recent', ['rating', 'awards', 'oldest', 'recent'].map(by),
    ['Cedar Alder Birch Fifty Dogwood', 'Birch Alder Cedar Fifty Dogwood', 'Birch Fifty Alder Cedar Dogwood', 'Alder Cedar Birch Fifty Dogwood']);
  p.set('#sort', 'prestige', 'change');
  const preset = (label) => { p.press(label, '#presets button'); return p.list(); };
  same('quick views count every honour held, not only the best', ['Michelin starred', 'NYT Top 100', 'All three juries agree', 'Open'].map(preset), ['Alder Birch', 'Alder Cedar', 'Alder', 'Alder Birch Fifty']);
  p.click('#clearBtn');
  await p.search('cafe');
  same('search ignores accents', p.list(), 'Birch');
  await p.search('zzz');
  check('and says when a word matches nothing', /Nothing matches “zzz”/.test(p.text('#emptyMsg')) && !p.$('#empty').hidden, p.text('#emptyMsg'));
  await p.search('');
  p.quiet('sorts, quick views and search');

  p.click('#filterBtn');
  const boxes = (group) => () => p.$$('.facet').filter((f) => !group || p.text(f.querySelector('h3')) !== group)
    .flatMap((f) => [...f.querySelectorAll('.facetOpt')].map((o) => ({ el: o.querySelector('input'), key: o.querySelector('input').id, name: p.text(o.querySelector('.facetName')), n: p.text(o.querySelector('.facetN')) })));
  const total = () => p.text('#total');
  const plain = promises(p, boxes(), total);
  p.click(boxes()().find((b) => b.name === 'Manhattan').el);
  same('with Manhattan ticked the other boroughs keep their counts', boxes()().filter((b) => /^(Manhattan|Brooklyn|Queens)$/.test(b.name)).map((b) => `${b.name} ${b.n}`), ['Manhattan 3', 'Brooklyn 1', 'Queens 1']);
  const under = promises(p, boxes('Borough'), total);
  same(`all ${plain.n + under.n} filter counts match what ticking them shows`, [...plain.wrong, ...under.wrong], []);
  p.press('Manhattan', '#activeFilters button');
  same('its chip takes Manhattan off again', total(), '5');
  p.quiet('filters');

  p.click('#viewMap');
  await p.until('the map opens', () => p.$$('#mapWrap .dot').length > 0);
  same('with a dot for each known location, and a count of the rest', [p.$$('#mapWrap .dot').length, p.text('#mapGaps').split(';')[0]], [3, '3 of the 5 shown are on the map']);
  p.click('#mapWrap .dot[data-slug="53"]');
  same('a dot opens its restaurant, even one whose slug is a number', p.text('#mapDetail .venueName'), 'Fifty Three');
  p.click('#viewList');
  p.press('Michelin starred', '#presets button');
  p.set('#sort', 'awards', 'change');
  const { hash } = p.window.location;
  const link = p.card('Birch').querySelector('.pill.rw').href;
  p.quiet('the map');
  p.window.close();

  p = await open('index.html', { hash });
  await p.until('Back, or a shared link, restores the same view', () => p.list() === 'Birch Alder' && p.$('#sort').value === 'awards');
  p.window.close();
  p = await open('index.html', { hash: `#place=${ALDER}` });
  await p.until('a link from another site opens that one restaurant', () => p.list() === 'Alder');
  p.press('One restaurant, from a link', '#activeFilters button');
  same('and its chip brings the roster back', total(), '5');
  p.window.close();
  p = await open('index.html', { answers: { ...ANSWERS, '/nyc-food/family.json': null } });
  await p.until('without the packed badge file the three older ones do', () => /Elsewhere: In NYC Eats, old file · Health grade A/.test(p.text(p.card('Alder'))));
  p.window.close();
  // The link holds one restaurant until the visitor asks for something else.
  const linked = async (step) => {
    p = await open('index.html', { hash: `#place=${ALDER}` });
    await p.until(step, () => p.list() === 'Alder');
  };
  await linked('that link again, to search from');
  p.set('#q', 'birch', 'input');
  await p.until('searching after a link searches the whole roster', () => p.list() === 'Birch');
  check('and the link leaves the address', !p.window.location.hash.includes('place='), p.window.location.hash);
  p.window.close();
  await linked('and again, to filter from');
  const box = p.$$('#facets .facet label').find((l) => p.text(l).startsWith('Brooklyn'));
  check('the filters are still offered after a link', Boolean(box), p.text('#facets'));
  if (box) {
    const promised = p.text(box.querySelector('.facetN'));
    p.click(box.querySelector('input'));
    same('and one shows as many as it says', total(), promised);
  }
  p.window.close();
  p = await open('index.html', { today: AFTER });
  await p.until('after the season the price says it ended', () => p.text(p.card('Birch').querySelector('.pill.rw')) === 'Restaurant Week $45 · ended');
  check('and so does the banner', /That programme ended Sep 6, 2026/.test(p.text('#coverage')), p.text('#coverage'));
  p.window.close();
  p = await open('index.html', { answers: { ...ANSWERS, [`${BASE}data/venues.json`]: null } });
  await p.until('a roster that will not load says so', () => /Could not load the roster \(503/.test(p.text('#rows')));
  p.quiet('return visits');
  p.window.close();
  return new URL(link).hash;
}

/* ---------- the value dashboard ---------- */

async function dashboard(fromRoster) {
  console.log('\nThe value dashboard, mid-season');
  const FILE = 'restaurant-week.html';
  let p = await open(FILE);
  await p.until('it boots: the pick, then checked gaps, then estimates, then unknown', () => p.list() === 'Amber Cobalt Fig Basil Ember');
  same('a window that has closed is left out until asked for', [p.text('.statusbar strong#shown'), p.text('#total'), p.text('#activeFilters')], ['5', '6', 'Open onAug 12×']);
  const cell = (n) => p.text(p.card(n).querySelector('.gapCell'));
  same('gaps: checked, estimated, costing more, and unknown', ['Amber', 'Basil', 'Fig', 'Ember'].map(cell), ['$4040% offverified', '$9066% offestimate', '+$59% MOREverified', '—no comparable']);
  same('dates: book soon, later, and not given', ['Amber', 'Cobalt', 'Ember'].map((n) => p.text(p.card(n).querySelector('.pills .pill'))), ['book by Aug 16', 'thru Aug 30', 'no end date']);
  p.quiet('opening the dashboard');

  const by = (v) => { p.set('#sort', v, 'change'); return p.list(); };
  same('sorts: price, end date, name', ['price_asc', 'end_asc', 'name_asc'].map(by), ['Cobalt Basil Ember Amber Fig', 'Amber Cobalt Basil Fig Ember', 'Amber Basil Cobalt Ember Fig']);
  same('the raw gap sort puts an estimate on top', by('gap_usd_desc'), 'Basil Amber Cobalt Fig Ember');
  check('and warns about it', !p.$('#estBanner').hidden);
  p.click('#verifiedOnly');
  same('one press keeps checked gaps only', p.list(), 'Amber Cobalt Fig');
  p.click('#clearBtn');
  same('Clear filters shows all six, the closed one too', p.text('#shown'), '6');
  p.set('#sort', 'best', 'change');
  await p.search('cafe');
  same('search ignores accents', p.list(), 'Cobalt');
  await p.search('');
  p.quiet('sorts and search');

  p.click('#filterBtn');
  const chips = (skip) => () => p.$$('#facets .chip').filter((c) => c.dataset.facet && c.dataset.facet !== skip && c.querySelector('.c'))
    .map((el) => ({ el, key: `${el.dataset.facet}=${el.dataset.value}`, n: p.text(el.querySelector('.c')) }));
  const shown = () => p.text('#shown');
  const plain = promises(p, chips(), shown);
  p.click(chips()().find((c) => c.key === 'cuisine=Italian').el);
  same('with Italian on, the boroughs recount and the other cuisines do not', chips()().filter((c) => /^borough=|^cuisine=/.test(c.key)).map((c) => `${c.key.split('=')[1]} ${c.n}`), ['Brooklyn 2', 'Manhattan 2', 'Italian 4', 'French 1', 'Greek 1']);
  const under = promises(p, chips('cuisine'), shown);
  same(`all ${plain.n + under.n} filter counts match what clicking them shows`, [...plain.wrong, ...under.wrong], []);
  p.click('#clearBtn');
  const quick = p.$$('#presets .preset').map((b) => [b.firstChild.textContent, p.text(b.querySelector('.c'))]);
  const kept = quick.filter(([label, n]) => { p.press(label, '#presets .preset'); const ok = shown() === n; p.press(label, '#presets .preset'); return !ok; });
  same('quick views deliver their counts', [quick.map((q) => q.join(' ')), kept], [['Ranked picks 1', 'Closing soon 1', 'Verified gaps 4', '4/5/6 1', 'Sunday 1', 'Michelin 1', 'Top awards 1'], []]);
  p.set('#sort', 'best', 'change');
  p.quiet('filters and quick views');

  p.click('.segBtn[data-view="stats"]');
  const bars = (id) => p.$$(`#${id} .plot [aria-label][role=button]`).map((b) => b.getAttribute('aria-label'));
  same('the charts count the whole season', [p.text('#tiles .tile .n'), bars('chartBorough'), bars('chartBasis')],
    ['6', ['Manhattan · 3', 'Brooklyn · 2', 'Queens · 1'], ['4 verified · 67%', '1 estimated · 17%', '1 no comparable · 17%']]);
  p.click('#chartBorough [aria-label^="Brooklyn"]');
  same('a bar filters the list by itself', [p.list(), p.$('#stats').hidden], ['Fig Basil', true]);
  p.click('#clearBtn');
  p.quiet('charts');

  for (const n of ['Amber', 'Fig']) { p.click(p.card(n).querySelector('.rowHead')); p.click([...p.card(n).querySelectorAll('.detail button')].find((b) => /Save/.test(b.textContent))); }
  same('saving two offers Compare', [p.window.localStorage.getItem('rw-saved:test1'), p.$('.segBtn[data-view="compare"]').hidden], ['["amber","fig"]', false]);
  p.click('.segBtn[data-view="compare"]');
  const line = (k) => { const tr = p.$$('#cmpTable tr').find((r) => p.text(r.querySelector('th')) === k); return [...tr.querySelectorAll('td')].map((d) => p.text(d) + (d.classList.contains('cmpBest') ? ' (best)' : '')); };
  same('and the better value is marked', [line('Gap'), line('Window ends')], [['$40 · 40% (best)', '+$5 · 9%'], ['Aug 16', 'Sep 6 (best)']]);
  p.click('.segBtn[data-view="plan"]');
  const dates = (slug) => [...p.$(`.planSel[data-slug="${slug}"]`).options].slice(1).map((o) => o.textContent);
  same('the planner offers only days it can seat you: no Saturday', dates('amber'), ['Wed Aug 12', 'Thu Aug 13', 'Fri Aug 14', 'Sun Aug 16']);
  same('and no Sunday where that is unknown', [dates('fig').length, dates('fig').filter((d) => /Sat|Sun/.test(d)).length], [18, 0]);
  p.set('.planSel[data-slug="amber"]', '2026-08-14', 'change');
  same('a picked date is kept', [p.text('#planBody .planSec h2'), p.window.localStorage.getItem('rw-plan:test1')], ['Scheduled 1', '{"amber":"2026-08-14"}']);
  p.quiet('saving, comparing and planning');
  const stored = { ...p.window.localStorage };

  p.set('#seasonLabel', 'test0', 'change');
  await p.until('another season swaps the list and drops this one’s saves', () => p.text('#total') === '1' && p.list() === 'Gale' && !/Saved/.test(p.text('#presets')));
  check('and says it is over', /Older Season has ended/.test(p.text('#seasonOver')) && !p.$('#seasonOver').hidden, p.text('#seasonOver'));
  p.quiet('changing season');
  p.window.close();

  console.log('\nThe value dashboard, later');
  p = await open(FILE, { hash: fromRoster, stored });
  await p.until('the roster’s link opens that restaurant', () => p.card('Basil').querySelector('.rowHead').getAttribute('aria-expanded') === 'true');
  p.window.close();
  p = await open(FILE, { today: AFTER, stored });
  await p.until('after the season it says so, and shows the whole record', () => /Test Season has ended\. The programme ran Jul 20 – Sep 6/.test(p.text('#seasonOver')) && p.text('#shown') === '6');
  same('nothing is still “closing soon”', [/Closing soon/.test(p.text('#presets')), p.text(p.card('Amber').querySelector('.pills')).includes('ended Aug 16')], [false, true]);
  p.click('.segBtn[data-view="plan"]');
  check('and the saved date reads as a past dinner', /went here — Aug 14/.test(p.text('#planBody')), p.text('#planBody'));
  p.quiet('after the season');
  p.window.close();
}

/* ---------- the published data ---------- */

async function published() {
  console.log('\nThe committed docs/data');
  const venues = committed('data/venues.json'); const seasons = committed('data/seasons.json');
  const answers = { ...ANSWERS, [`${BASE}data/venues.json`]: venues, [`${BASE}data/seasons.json`]: seasons, [`${BASE}data/places.json`]: committed('data/places.json') };
  for (const s of seasons.seasons) answers[`${BASE}data/${s.file}`] = committed(`data/${s.file}`);
  let p = await open('index.html', { answers });
  await p.until(`the roster opens on ${venues.venues.length.toLocaleString()} restaurants`, () => p.text('#total') === String(venues.venues.length) && p.$$('#rows article').length === 120);
  const slugs = new Set(venues.venues.map((v) => v.slug));
  check('every slug is used once', slugs.size === venues.venues.length);
  p.quiet('the real roster');
  p.window.close();
  const season = seasons.seasons.find((s) => s.status === 'live') || [...seasons.seasons].sort((a, b) => b.end.localeCompare(a.end))[0];
  const rows = answers[`${BASE}data/${season.file}`].restaurants;
  p = await open('restaurant-week.html', { answers, today: season.end });
  await p.until(`the dashboard opens on ${rows.length.toLocaleString()} for ${season.label}`, () => p.text('#total') === String(rows.length) && p.$$('#rows article').length === 50);
  const linked = venues.venues.filter((v) => v.rw).map((v) => v.rw.slug); const have = new Set(rows.map((r) => r.slug));
  same('every Restaurant Week link on the roster has a page to land on', linked.filter((s) => !have.has(s)), []);
  p.quiet('the real season');
  p.window.close();
}

let finished = false;
try {
  await dashboard(await roster());
  await published();
  finished = true;
} catch (e) {
  check('the run gets to the end', false, [e?.message || String(e), ...problems].join(' | '));
}
console.log(`\n${passed} passed, ${failed} failed\n${finished && !failed ? 'VERIFY PASSED' : 'VERIFY FAILED'}`);
process.exit(finished && !failed ? 0 : 1);
