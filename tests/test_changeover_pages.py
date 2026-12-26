"""An archived season read as current, and switching lists could show the wrong season."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

DOCS = Path(__file__).resolve().parents[1] / "docs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node is not installed")

# Run the real scripts, including boot and the registered event handlers. Only
# the browser surface and the responses are stand-ins. No external resources.
PAGE = r"""
class Node {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.hidden = false;
    this.childNodes = []; this.dataset = {}; this.style = {}; this.events = {};
    this.classList = { add() {}, toggle() {}, remove() {} };
  }
  set textContent(v) { this.childNodes = v === '' ? [] : [String(v)]; }
  get textContent() { return this.childNodes.map(x => x.textContent ?? x).join(''); }
  append(...items) { this.childNodes.push(...items); }
  addEventListener(key, fn) { this.events[key] = fn; }
  setAttribute(key, value) { this[key] = value; }
  querySelector() { return null; }
  getBoundingClientRect() { return {top: 0}; }
  scrollIntoView() {}
}
const nodes = {}, events = {}, location = { search: '?today=' + today, hash, pathname: '/', origin: 'https://example.test' };
const history = {replaceState(_, __, url) { location.hash = url.startsWith('#') ? url : ''; }};
const document = {
  createElement: tag => new Node(tag), createElementNS: (_, tag) => new Node(tag),
  createTextNode: String, createDocumentFragment: () => new Node('fragment'),
  querySelector: s => nodes[s] ??= new Node(s === '#seasonLabel' ? 'select' : 'div'),
  querySelectorAll: () => [], addEventListener() {}, documentElement: new Node('html'),
};
const scrollY = 0, window = {addEventListener() {}};
const CSS = {escape: s => s};
// Timers here are visual resets or fetch deadlines. Responses are synchronous fixtures.
const setTimeout = () => 0;
const addEventListener = (k, fn) => { events[k] = fn; };
const fetch = async url => new Response(JSON.stringify(replies[url]), {status: replies[url] ? 200 : 404});
"""


def page(script, actions, replies, *, today="2026-12-26", hash_=""):
    src = (DOCS / script).read_text(encoding="utf-8").rstrip()
    assert src.endswith("boot();")
    args = json.dumps([today, hash_, replies])
    js = (f"const [today, hash, replies] = {args};\n" + PAGE + src.removesuffix("boot();")
          + "\n(async () => { await boot();\n" + actions + "\n})();")
    result = subprocess.run([NODE, "-"], input=js, capture_output=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def roster(label, end):
    base = dict(status="open", recognition=[], award_sources=[], name="Snow", prestige=0)
    return {"data/venues.json": {
        "season_label": label, "program_end": end, "generated_at": "2026-12-01",
        "honors": {}, "source_labels": {},
        "counts": dict(venues=2, with_recognition=1, in_restaurant_week=1, both=0, mappable=0),
        "venues": [dict(base, slug="a", rw=dict(slug="a", cuisines=[], price_tiers=["$45"])),
                   dict(base, slug="b", rw=None)]}}


def test_roster_names_the_list_without_changing_shared_filter_tokens():
    """The preset, checkbox and active chip advertised an ended list as this season."""
    for label, end in [("Summer 2026", "2026-09-06"), ("Winter 2027", "2027-02-11")]:
        panel, presets, chip, count, token = page("venues.js", """
            const before = $('#activeFilters').textContent;
            $('#presets').childNodes.find(b => b.textContent.includes('Restaurant Week')).events.click();
            console.log(JSON.stringify([$('#facets').textContent, $('#presets').textContent,
              before, $('#total').textContent, new URLSearchParams(location.hash.slice(1)).get('rw')]));
        """, roster(label, end), hash_="#rw=In+this+season")
        assert label in panel and label in presets and label in chip
        assert "In this season" not in panel and "Not participating" not in panel
        assert (count, token) == ("1", "In this season")


def test_coverage_counts_only_the_overlap_as_recognised_participants():
    """All participants were described as a subset of the award restaurants."""
    for label, end in [("Summer 2026", "2026-09-06"), ("Winter 2027", "2027-02-11")]:
        replies = roster(label, end)
        replies["data/venues.json"]["counts"].update(
            venues=120, with_recognition=80, in_restaurant_week=50, both=10)
        text = page("venues.js", "console.log(JSON.stringify($('#coverage').textContent))", replies)
        assert "80 recognised restaurants, 10 of" in text
        assert "50 restaurants" in text and label in text


def dashboard():
    seasons = [
        dict(code="wrw27", label="Winter 2027", start="2027-01-19", end="2027-02-11", status="live"),
        dict(code="srw26", label="Summer 2026", start="2026-07-20", end="2026-09-06", status="archived")]
    replies = {"data/seasons.json": {"seasons": seasons}, "data/places.json": {"places": []}}
    for s in seasons:
        s["file"] = "seasons/" + s["code"] + ".json"
        row = dict(name="Snow", slug="snow", end_date=s["end"], gap_basis="estimate")
        replies["data/" + s["file"]] = dict(
            season_label=s["label"], season_code=s["code"], season_start=s["start"],
            program_end=s["end"], snapshot_date=s["start"], restaurants=[row])
    return replies


def test_preopening_dashboard_does_not_put_today_before_the_date_picker_minimum():
    """Before Jan 19 the dashboard claimed the winter offers were open on Jan 6."""
    before, reset, back, tiles, presets = page("app.js", """
        const date = () => FILTERS.bookableBy;
        const before = date();
        location.hash = '#season=wrw27&by=2027-01-06';
        events.hashchange();
        const reset = date();
        await switchSeason('srw26');
        await switchSeason('wrw27');
        renderStats();
        console.log(JSON.stringify([before, reset, date(), $('#tiles').textContent, $('#presets').textContent]));
    """, dashboard(), today="2027-01-06")
    assert [before, reset, back] == [None, None, None]
    assert "Jan 19" in tiles and "Feb 11" in tiles and "days left" not in tiles
    assert "Closing soon" not in presets
    for day in ("2027-01-19", "2027-02-11"):
        assert page("app.js", "console.log(JSON.stringify(FILTERS.bookableBy))",
                    dashboard(), today=day) == day


def test_ranked_picks_follow_the_loaded_list():
    """The dashboard offered “The 15” with zero picks and called a lone pick #1 of 15."""
    replies = dashboard()
    replies["data/seasons/srw26.json"]["restaurants"][0].update(rank=1, verdict="Ranked pick")
    empty, ranked, detail = page("app.js", """
        const empty = $('#presets').textContent;
        await switchSeason('srw26');
        console.log(JSON.stringify([empty, $('#presets').textContent, renderDetail(ROWS[0]).textContent]));
    """, replies)
    assert "The 15" not in empty and "Ranked picks" not in empty
    assert "Ranked picks1" in ranked
    assert "#1" in detail and "of 15" not in detail


def test_winter_without_verified_gaps_does_not_offer_a_verified_only_list():
    """The estimate warning promised a mix and sent readers to zero verified results."""
    replies = dashboard()
    replies["data/seasons/srw26.json"]["restaurants"].append(
        dict(name="Sun", slug="sun", gap_basis="verified"))
    winter, summer = page("app.js", """
        const controls = () => [$('#estBanner').hidden, $('#verifiedOnly').hidden,
                                 $('#presets').textContent.includes('Verified gaps')];
        const first = controls();
        await switchSeason('srw26');
        console.log(JSON.stringify([first, controls()]));
    """, replies, hash_="#sort=gap_usd_desc")
    assert winter == [False, True, False]
    assert summer == [False, False, True]
    assert "mixes verified gaps" not in (DOCS / "restaurant-week.html").read_text(encoding="utf-8")


def test_reselecting_the_current_season_cancels_an_in_flight_switch():
    """A late summer response won even after the reader picked winter again."""
    code, url = page("app.js", """
        const pending = switchSeason('srw26');
        await switchSeason('wrw27');
        await pending;
        console.log(JSON.stringify([SEASON.code, location.hash]));
    """, dashboard())
    assert code == "wrw27" and "season=wrw27" in url


def test_same_season_restaurant_link_keeps_the_quick_view_and_sort():
    """Opening a visible Michelin row restored today's date and lost the chosen sort."""
    replies = dashboard()
    rows = replies["data/seasons/wrw27.json"]["restaurants"]
    rows[0]["recognition"] = [dict(source="michelin", tier="Michelin star")]
    rows.append(dict(name="Rain", slug="rain"))
    before, after, opened, shown = page("app.js", """
        $('#presets').childNodes.find(b => b.textContent.startsWith('Michelin')).events.click();
        $('#sort').events.change({target: {value: 'walk_asc'}});
        const before = location.hash;
        SAVED.add('snow'); SAVED.add('rain');
        setView('compare');
        location.hash = '#r=snow&season=wrw27';
        await events.hashchange();
        console.log(JSON.stringify([before, location.hash,
          EXPANDED.has('snow') && !$('#rows').hidden, $('#shown').textContent]));
    """, replies, today="2027-01-25")
    assert "recognition=Michelin" in before and "by=any" in before and "sort=walk_asc" in before
    assert after == before
    assert opened and shown == "1"


def test_unqualified_restaurant_link_only_lifts_search_for_a_hidden_row():
    """A plain #r link cleared the search even when the restaurant already matched."""
    replies = dashboard()
    replies["data/seasons/wrw27.json"]["restaurants"].append(dict(name="Rain", slug="rain"))
    matched, revealed = page("app.js", """
        location.hash = '#r=snow';
        await events.hashchange();
        const matched = [$('#q').value, EXPANDED.has('snow')];
        location.hash = '#r=rain';
        await events.hashchange();
        console.log(JSON.stringify([matched, [$('#q').value, EXPANDED.has('rain'),
          $('#rows').textContent.includes('Rain')]]));
    """, replies, today="2027-01-25", hash_="#q=snow")
    assert matched == ["snow", True]
    assert revealed == ["", True, True]


def test_shared_links_restore_the_requested_season_before_opening_the_row_or_filters():
    """A summer link lost its season, or opened a returning restaurant's winter offer."""
    copied, opened, filtered = page("app.js", """
        await switchSeason('srw26');
        const share = renderDetail(ROWS[0]).childNodes.at(-1).childNodes.at(-1);
        await share.events.click();  // clipboard unavailable, so the button shows the link
        const copied = new URL(share.textContent).hash;
        await switchSeason('wrw27');
        location.hash = '#season=srw26&r=snow';
        await events.hashchange();
        const opened = [SEASON.code, EXPANDED.has('snow'), $('#rows').textContent.includes('Sep 6')];
        location.hash = '#season=wrw27&q=snow&view=plan&by=2027-02-02';
        await events.hashchange();
        console.log(JSON.stringify([copied, opened, [SEASON.code, QUERY, VIEW, FILTERS.bookableBy]]));
    """, dashboard())
    assert "season=srw26" in copied and "r=snow" in copied
    assert opened == ["srw26", True, True]
    assert filtered == ["wrw27", "snow", "plan", "2027-02-02"]


def test_a_slow_link_keeps_its_own_address_while_the_other_season_loads():
    """Changing the sort while a summer link loaded put winter's date on summer: "0 of 1"."""
    code, shown, by, query, view, sort = page("app.js", """
        location.hash = '#season=srw26&q=snow&view=plan&sort=name_asc';
        const pending = events.hashchange();
        $('#sort').events.change({target: {value: 'walk_asc'}});  // rewrites the address for winter
        await pending;
        const p = new URLSearchParams(location.hash.slice(1));
        console.log(JSON.stringify([SEASON.code, $('#shown').textContent, p.get('by'),
          p.get('q'), p.get('view'), p.get('sort')]));
    """, dashboard(), today="2027-01-25")
    assert code == "srw26"
    assert shown == "1" and by == "any"
    assert [query, view, sort] == ["snow", "plan", "name_asc"]


def test_a_link_naming_an_unknown_season_still_works_in_an_open_page():
    """A restaurant link with a mistyped season did nothing and left #r freezing the address."""
    opened, url, later, filtered = page("app.js", """
        location.hash = '#r=snow&season=nope';
        await events.hashchange();
        const opened = [SEASON.code, EXPANDED.has('snow')], url = location.hash;
        $('#sort').events.change({target: {value: 'walk_asc'}});
        const later = location.hash;
        location.hash = '#season=nope&q=snow';
        await events.hashchange();
        console.log(JSON.stringify([opened, url, later, [QUERY, location.hash]]));
    """, dashboard())
    assert opened == ["wrw27", True]
    assert "r=snow" not in url and "season=wrw27" in url
    assert "sort=walk_asc" in later
    assert filtered[0] == "snow" and "season=wrw27" in filtered[1]


def test_an_unknown_season_link_cancels_a_slower_one():
    """The older link still landed after the reader had moved on to a newer one."""
    code, opened = page("app.js", """
        location.hash = '#season=srw26';
        const pending = events.hashchange();
        location.hash = '#r=snow&season=nope';
        await events.hashchange();
        await pending;
        console.log(JSON.stringify([SEASON.code, EXPANDED.has('snow')]));
    """, dashboard())
    assert code == "wrw27" and opened


def test_picking_a_season_during_a_slow_restaurant_link_frees_the_address():
    """The abandoned link's #r stayed behind and blocked every later address update."""
    url = page("app.js", """
        const pick = seasonSelect();
        location.hash = '#r=snow&season=srw26';
        const pending = events.hashchange();
        pick.value = 'srw26';
        await pick.events.change();
        await pending;
        console.log(JSON.stringify(location.hash));
    """, dashboard())
    assert "season=srw26" in url and "r=snow" not in url


def test_single_season_copy_and_compare_links_omit_the_season():
    """Restaurant links grew a season parameter even when there was no season choice."""
    replies = dashboard()
    replies["data/seasons.json"]["seasons"].pop()
    copied, compared = page("app.js", """
        const share = renderDetail(ROWS[0]).childNodes.at(-1).childNodes.at(-1);
        await share.events.click();
        SAVED.add('snow');
        renderCompare();
        const name = $('#cmpTable').childNodes[0].childNodes[1].childNodes[0];
        console.log(JSON.stringify([new URL(share.textContent).hash, name.href]));
    """, replies)
    assert copied == compared == "#r=snow"


def test_failed_switch_keeps_the_list_it_says_is_still_showing():
    """A failed season fetch erased every row while claiming the old list was visible."""
    before, after, notice, url = page("app.js", """
        const before = $('#rows').textContent;
        delete replies['data/seasons/srw26.json'];
        location.hash = '#season=srw26&r=snow';
        await events.hashchange();
        console.log(JSON.stringify([before, $('#rows').textContent, $('#seasonOver').textContent, location.hash]));
    """, dashboard())
    assert "Snow" in before and after == before
    assert "HTTP 404" in notice and "Still showing Winter 2027" in notice
    assert "season=wrw27" in url and "r=snow" not in url


def test_repeated_failed_switches_keep_the_archive_and_one_notice_until_success():
    """Retrying a failed switch must leave the archive warning readable beside one error."""
    archive, failures, recovered = page("app.js", """
        const banner = $('#seasonOver');
        const archive = banner.textContent;
        const winter = replies['data/seasons/wrw27.json'];
        delete replies['data/seasons/wrw27.json'];
        const failures = [];
        for (let i = 0; i < 2; i++) {
          await switchSeason('wrw27');
          failures.push([banner.hidden, banner.textContent]);
        }
        replies['data/seasons/wrw27.json'] = winter;
        await switchSeason('wrw27');
        console.log(JSON.stringify([archive, failures, [SEASON.code, banner.hidden, banner.textContent]]));
    """, dashboard(), today="2027-01-25", hash_="#season=srw26")
    assert "Summer 2026 has ended" in archive and "last listing snapshot" in archive
    for hidden, text in failures:
        assert not hidden and archive in text
        assert text.count("Could not load Winter 2027") == 1
        assert "Still showing Summer 2026" in text
    assert recovered == ["wrw27", True, ""]


def test_a_departed_restaurants_old_link_cannot_freeze_the_season_url():
    """An unknown #r survived a change of season and blocked all subsequent URL updates."""
    first, second = page("app.js", """
        const initial = location.hash;
        await switchSeason('srw26');
        console.log(JSON.stringify([initial, location.hash]));
    """, dashboard(), hash_="#r=gone")
    assert "season=wrw27" in first and "r=gone" not in first
    assert "season=srw26" in second


def test_archived_windows_are_history_in_filters_details_plan_compare_and_stats():
    """The archive still said “Still bookable”, “Open on” and “closes” beside expired dates."""
    replies = dashboard()
    summer = replies["data/seasons/srw26.json"]
    summer["snapshot_date"] = "2026-08-10"
    summer["rubric_weights"] = {"window": 20}
    summer["restaurants"][0].update(rubric=40, rubric_parts={"window": 90}, rubric_completeness=100)
    views = page("app.js", """
        SAVED.add('snow');
        renderPlan(); renderCompare(); renderStats();
        const chart = $('#chartClose .plot').childNodes.at(-1);
        console.log(JSON.stringify([$('#seasonOver').textContent, $('#facets').textContent,
          $('#activeFilters').textContent, renderDetail(ROWS[0]).textContent,
          $('#planBody').textContent, $('#cmpTable').textContent, chart['aria-label'],
          chart.childNodes.find(n => n.role === 'button')['aria-label']]));
    """, replies, hash_="#season=srw26&by=2026-08-10&to=2026-09-06")
    assert "Aug 10" in views[0] and "27 days" in views[0]
    assert "Still bookable" not in views[1] and "on or after" in views[1]
    assert "Open on" not in views[2] and "Closes by" not in views[2]
    assert "Days left to book" not in views[3]
    assert "Window ended" in views[3] and "Window ended" in views[5]
    assert "ended Sep 6" in views[4] and "Season over" in views[4]
    assert all("Sep 6" in label and " close " not in label for label in views[6:])
