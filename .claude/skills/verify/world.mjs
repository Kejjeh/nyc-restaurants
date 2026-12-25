// An invented city for the two pages: five restaurants on the roster, six in a made-up season.
// Nothing here is real: no restaurant, award, price, date window or place_id.
//
// The season runs Mon Jul 20 to Sun Sep 6, 2026. The run opens the pages with ?today= on
// Wed Aug 12, in the middle of it, and on Sep 10, after it has ended.
export const DURING = '2026-08-12';
export const AFTER = '2026-09-10';
export const PLANTED = '<img class="planted" src="x">';

/* ---------- the roster (index.html) ---------- */

const honours = {
  'michelin:3 stars': { points: 100, rank: 1, label: 'Three Michelin stars' }, 'michelin:1 star': { points: 84, rank: 3, label: 'One Michelin star' },
  'michelin:recommended': { points: 44, rank: 9, label: 'Michelin recommended' }, 'james_beard:winner': { points: 88, rank: 4, label: 'James Beard winner' },
  'nyt:nyt_100_best': { points: 72, rank: 7, label: 'NYT Top 100' },
};
/* As long as a real one: the packed badge file takes no other kind. */
export const ALDER = 'ChIJverify_alder_restaurant';
const award = (source, level, year, more = {}) => ({ source, level, award: null, year, rank: null, person: null, url: `https://awards.example/${source}`, ...more });
const venue = (slug, name, borough, more) => ({ slug, name, borough, neighborhood: null, address: `1 ${slug} St, ${borough}`, lat: null, lng: null, status: 'open', status_source: 'google: OPERATIONAL',
  prestige: 0, top_honor: null, top_honor_label: null, top_honor_year: null, top_honor_is_latest: false, award_count: 0, award_sources: [], first_award_year: null, last_award_year: null,
  recognition: [], rating: null, ratings_total: null, resolution: 'google', place_id: null, dishes: null, dishes_maybe: null, rw: null, ...more });
const top = (key, year, latest) => ({ top_honor: key, top_honor_label: honours[key].label, top_honor_year: year, top_honor_is_latest: latest });

// A weighted rating is (rating x reviews + 4.4 x 150) / (reviews + 150).
export const VENUES = {
  generated_at: '2026-08-01T09:00:00+00:00', season_label: 'Test Season', program_end: '2026-09-06', honors: honours, google_prior: 150, google_mean: 4.4,
  source_labels: { michelin: 'Michelin', james_beard: 'James Beard', nyt: 'New York Times' },
  counts: { venues: 5, with_recognition: 4, in_restaurant_week: 2, both: 1, open: 3, closed: 1, unverified: 1, mappable: 3 },
  venues: [
    // Named by all three juries. Weighted 4.495.
    venue('alder', 'Alder', 'Manhattan', { prestige: 100, ...top('michelin:3 stars', 2026, true), award_count: 3, award_sources: ['james_beard', 'michelin', 'nyt'], first_award_year: 2019, last_award_year: 2026,
      recognition: [award('michelin', '3 stars', 2026), award('nyt', 'nyt_100_best', 2026, { rank: 4 }), award('james_beard', 'winner', 2019, { award: 'Outstanding Chef', person: 'Test Chef' })],
      rating: 4.5, ratings_total: 3000, lat: 40.75, lng: -73.98, place_id: ALDER }),
    // Its best honour is an old Beard win, but it holds a star too. The best raw rating, on 20 reviews: weighted 4.459.
    venue('birch', 'Birch Café', 'Brooklyn', { prestige: 88, ...top('james_beard:winner', 2001, false), award_count: 5, award_sources: ['james_beard', 'michelin'], first_award_year: 2001, last_award_year: 2025,
      recognition: [award('michelin', '1 star', 2025), award('james_beard', 'winner', 2001, { award: 'Best Chef' })], rating: 4.9, ratings_total: 20, lat: 40.68, lng: -73.99,
      dishes: ['octopus'], dishes_maybe: ['truffle'], rw: { slug: 'basil', price_tiers: ['$45'], cuisines: ['Italian'], reserve: 'https://book.example/birch' } }),
    // Shut for now, not for good. No location. Weighted 4.657.
    venue('cedar', 'Cedar', 'Manhattan', { prestige: 60, ...top('nyt:nyt_100_best', 2026, true), award_count: 1, award_sources: ['nyt'], first_award_year: 2026, last_award_year: 2026,
      recognition: [award('nyt', 'nyt_100_best', 2026)], rating: 4.7, ratings_total: 900, status: 'closed', status_source: 'google: CLOSED_TEMPORARILY' }),
    // A slug that looks like a number. Weighted 4.24.
    venue('53', 'Fifty Three', 'Manhattan', { prestige: 44, ...top('michelin:recommended', 2015, false), award_count: 1, award_sources: ['michelin'], first_award_year: 2015, last_award_year: 2015,
      recognition: [award('michelin', 'recommended', 2015, { url: 'www.no-protocol.example' })], rating: 4.0, ratings_total: 100, lat: 40.76, lng: -73.97 }),
    // No award, no rating, nothing confirmed. Its text and its links are hostile.
    venue('dogwood', `Dogwood ${PLANTED}`, 'Queens', { status: 'unknown', status_source: null, rw: { slug: 'ember', price_tiers: ['$45'], cuisines: ['Italian'], reserve: 'javascript:alert(1)' } }),
  ],
};

/* ---------- the season (restaurant-week.html) ---------- */

const row = (slug, name, borough, neighborhood, cuisine, tier, end_date, more) => ({ slug, name, borough, neighborhood, cuisines: [cuisine], price_tiers: [tier], rw_price: Number(tier.slice(1)), price_source: 'verified',
  address: `1 ${slug} St, ${borough}, NY`, lat: 40.7, lng: -73.9, subway: {}, subway_nearest: null, outdoor: null, meal_periods: ['dinner'], end_date, end_date_source: end_date ? 'printed' : null, days: null,
  sunday: null, sunday_source: null, sunday_dinner: null, courses: null, rank: null, grade: null, verdict: null, verdict_note: null, notes: null, flags: [], menu_state: 'none', recognition: [], recog_top: null,
  recog_rank: null, recog_eras: [], tags: [], offsite_tags: [], google: null, links: { listing: null, menu: null, reservation: `https://book.example/${slug}`, website: null },
  gap_usd: null, gap_usd_high: null, gap_pct: null, gap_pct_high: null, gap_basis: null, comparable_usd: null, comparable_usd_high: null, rubric: null, rubric_parts: {}, rubric_completeness: 0, rubric_imputed: [], ...more });
const gap = (usd, pct, basis, comparable) => ({ gap_usd: usd, gap_pct: pct, gap_basis: basis, comparable_usd: comparable });

export const SEASON = {
  generated_at: '2026-08-10T04:00:00+00:00', season_label: 'Test Season', season_code: 'test1', season_start: '2026-07-20', snapshot_date: '2026-08-10', verified_asof: '2026-08-01',
  book_by: '2026-08-16', program_end: '2026-09-06', tag_vocabulary: ['octopus'], rubric_weights: {}, rubric_component_means: {}, rubric_mean: 35, google_mean: 4.4, google_prior: 150,
  restaurants: [
    // The one hand-ranked pick. Four days left to book, one of them a Saturday, which the season excludes.
    row('amber', 'Amber Room', 'Manhattan', 'Tribeca', 'French', '$60', '2026-08-16', { ...gap(40, 40, 'verified', 100), rank: 1, verdict: 'Ranked pick', grade: 'A', sunday: true, sunday_source: 'verified', sunday_dinner: true,
      subway: { 4: 5, 6: 7 }, subway_nearest: { name: 'Test St', min: 5, routes: ['4'] }, google: { rating: 4.5, reviews: 800, score: 4.48, status: 'OPERATIONAL', closed: false },
      recognition: [{ source: 'michelin', source_label: 'Michelin', level: '1 star', year: 2026, url: 'https://awards.example/michelin', matched_name: 'Amber Room', tier: 'Michelin star', tier_rank: 1, era: 'current' }], recog_rank: 1, recog_eras: ['current'] }),
    // The biggest gap, but only an estimate.
    row('basil', 'Basil & Bone', 'Brooklyn', 'Dumbo', 'Italian', '$45', '2026-09-06', { ...gap(90, 66, 'estimate', 135), sunday: false, sunday_source: 'verified' }),
    row('cobalt', 'Cobalt Café', 'Queens', 'Astoria', 'Greek', '$30', '2026-08-30', { ...gap(12, 28, 'verified', 42), tags: [{ tag: 'octopus', keyword: 'octopus', confidence: 'high', snippet: 'grilled octopus' }] }),
    // Its window closed two days before Aug 12.
    row('dune', 'Dune', 'Manhattan', 'Tribeca', 'Italian', '$60', '2026-08-10', gap(20, 25, 'verified', 80)),
    // No end date, no comparable price, hostile text and link.
    row('ember', `Ember ${PLANTED}`, 'Manhattan', 'Midtown', 'Italian', '$45', null, { verdict_note: PLANTED, links: { listing: null, menu: null, reservation: 'javascript:alert(1)', website: null } }),
    // The prix fixe costs more than ordering normally. Sunday service unknown.
    row('fig', 'Fig House', 'Brooklyn', 'Dumbo', 'Italian', '$60', '2026-09-06', gap(-5, -9, 'verified', 55)),
  ],
};
const REGISTRY = { seasons: [{ code: 'test1', label: 'Test Season', year: 2026, start: '2026-07-20', book_by: '2026-08-16', end: '2026-09-06', status: 'live', file: 'seasons/test1.json' },
  { code: 'test0', label: 'Older Season', year: 2025, start: '2025-07-20', book_by: '2025-08-16', end: '2025-09-06', status: 'archived', file: 'seasons/test0.json' }] };
const OLDER = { ...SEASON, season_label: 'Older Season', season_code: 'test0', season_start: '2025-07-20', book_by: '2025-08-16', program_end: '2025-09-06', snapshot_date: '2025-09-06',
  restaurants: [row('gale', 'Gale', 'Queens', 'Astoria', 'Greek', '$30', '2025-09-06', gap(10, 25, 'verified', 40))] };

/* Badges. Every page reads one packed file from the hub (nyc-food ADR 0003): a place is filed under the
   8 characters before the last of its place_id, and `at` counts from 1 into `values`, 0 for no label. */
const SITE = (name, repo) => ({ name, url: `https://kejjeh.github.io/${repo}/#place={place_id}` });
const PACKED = {
  sites: { roster: SITE('Award roster', 'nyc-restaurants'), eats: SITE('NYC Eats', 'nyc-eats'), grade: SITE('Health grades', 'nyc-health-grades'), hood: SITE('NYC Food', 'nyc-food') },
  ids: `someone_${ALDER.slice(-9, -1)}`,
  labels: { roster: { values: ['Three Michelin stars'], at: [0, 1] }, eats: { values: ['Not Alder', 'In NYC Eats'], at: [1, 2] }, grade: { values: ['Health grade A'], at: [0, 1] }, hood: { values: [], at: [0, 0] } },
};

/* What each address answers. Undefined means the world doesn't know it, and the run fails. */
export const ANSWERS = {
  '/nyc-restaurants/data/venues.json': VENUES, '/nyc-restaurants/data/seasons.json': REGISTRY, '/nyc-restaurants/data/seasons/test1.json': SEASON, '/nyc-restaurants/data/seasons/test0.json': OLDER,
  '/nyc-restaurants/data/places.json': { generated_at: '2026-08-01T00:00:00+00:00', google_mean: 4.4, google_prior: 150, places: [] },
  '/nyc-food/family.json': PACKED,
  // The three files behind it, read only when it can't be had.
  '/nyc-deals/links.json': { sites: { roster: { name: 'Award roster', url: 'https://kejjeh.github.io/nyc-restaurants/#place={place_id}' }, eats: { name: 'NYC Eats', url: 'https://kejjeh.github.io/nyc-eats/#place={place_id}' } },
    places: { [ALDER]: { roster: 'Three Michelin stars', eats: 'In NYC Eats, old file' } } },
  '/nyc-health-grades/grades.json': { site: { name: 'Health grades', url: 'https://kejjeh.github.io/nyc-health-grades/#place={place_id}' }, places: { [ALDER]: { label: 'Health grade A', grade: 'A' } } },
  '/nyc-food/places.json': { site: { name: 'NYC Food', url: 'https://kejjeh.github.io/nyc-food/#place={place_id}' }, places: {} },
};
