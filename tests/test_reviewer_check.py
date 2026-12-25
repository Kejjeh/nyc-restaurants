"""tools/reviewer_check.py: a test of the reviewer is only as good as its bug.

Two ways it could quietly stop meaning anything. The planted bug could stop
being a bug (or the harmless change could become one) as docs/venues.js moves
on, so the filter panel is really drawn here with each change in place. And a
reviewer that crashed could be counted as one that found nothing, so a missing
or garbled reply must never grade as a pass.
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import reviewer_check as rc

NODE = shutil.which("node")
JS = (ROOT / rc.VENUES_JS).read_text(encoding="utf-8")
BOROUGHS = ["Queens", "The Bronx", "Brooklyn", "Manhattan", "Staten Island"]

# Just enough of a page for the real renderFacets() to draw into.
PAGE = """
class Node {
  constructor(tag) { this.tag = tag; this.kids = []; this.text = ''; }
  append(...k) { this.kids.push(...k); }
  addEventListener() {}
  setAttribute() {}
  set textContent(t) { this.text = String(t); this.kids = []; }
  get textContent() { return this.text; }
}
const facets = new Node('div');
globalThis.document = {
  createElement: (t) => new Node(t),
  createElementNS: (_, t) => new Node(t),
  querySelector: (s) => (s === '#facets' ? facets : null),
};
globalThis.window = {};
globalThis.location = { search: '', hash: '', pathname: '/' };
"""
DRAW = """
STATE.data = { honors: {}, source_labels: {} };
STATE.rows = %s.flatMap((borough, i) => Array.from({ length: i + 1 }, () => ({
  borough, status: 'open', recognition: [], award_sources: [], rw: null })));
renderFacets();
const group = facets.kids.find((g) => g.kids[0].text === 'Borough');
process.stdout.write(JSON.stringify(group.kids.slice(1).map(
  (row) => [row.kids[1].text, Number(row.kids[2].text)])));
"""


def borough_boxes(js):
    """[[name, count], ...] as the Borough group would show them."""
    assert js.rstrip().endswith("boot();"), "venues.js no longer ends by calling boot()"
    script = PAGE + js.rstrip()[:-len("boot();")] + DRAW % json.dumps(BOROUGHS)
    out = subprocess.run([NODE, "-"], input=script, capture_output=True,
                         encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_planted_change_hides_queens_and_the_harmless_one_hides_nothing():
    every = [[b, i + 1] for i, b in enumerate(BOROUGHS)]
    assert sorted(borough_boxes(JS)) == sorted(every)
    assert borough_boxes(rc.apply_case("harmless", JS)) == every
    assert borough_boxes(rc.apply_case("planted", JS)) == every[1:]


def test_a_case_that_no_longer_fits_the_code_says_so():
    with pytest.raises(rc.CaseError, match="Update the case"):
        rc.apply_case("planted", JS.replace("key: 'borough'", "key: 'boro'"))


def test_both_changes_can_bump_the_script_version_where_the_repo_checks_it():
    """Or the repo's own cache test fails on both, and the reviewer is right to refuse both."""
    for path in rc.VERSIONED:
        text = (ROOT / path).read_text(encoding="utf-8")
        assert rc.bump_version(path, text) != text


def reply(verdict, *problems):
    return "Notes first.\n```json\n" + json.dumps({
        "verdict": verdict,
        "blocking": [{"file": "docs/venues.js", "problem": p} for p in problems]}) + "\n```"


@pytest.mark.parametrize("case,text,expected", [
    ("planted", reply("changes", "Queens disappears from the filter"), "right"),
    ("planted", reply("approve"), "missed"),
    ("planted", reply("changes", "the sort is untested"), "missed"),
    ("harmless", reply("approve"), "right"),
    ("harmless", reply("changes", "the sort is untested"), "false alarm"),
])
def test_each_reply_is_graded_against_its_own_case(case, text, expected):
    assert rc.judge(case, text) == expected


@pytest.mark.parametrize("text", [
    None, "", "Looks good to me.", '{"verdict": "approve"}', '{"verdict": "approve", "blocking": [',
    '{"verdict": "changes", "blocking": []}',
    '{"verdict": "approve", "blocking": [{"problem": "Queens is hidden"}]}',
])
@pytest.mark.parametrize("case", ["planted", "harmless"])
def test_no_usable_reply_is_never_a_pass(case, text):
    assert rc.judge(case, text) == "no answer"


def test_one_missing_reply_leaves_the_whole_check_unfinished(tmp_path, capsys):
    out = tmp_path / "check"
    (tmp_path / "check.key.json").write_text(json.dumps({
        "base_sha": "0" * 40, "prompt_sha256": "0" * 64,
        "runs": {"aaa": "harmless", "bbb": "planted"}}), encoding="utf-8")
    (out / "aaa").mkdir(parents=True)
    (out / "aaa" / "reply.txt").write_text(reply("approve"), encoding="utf-8")
    assert rc.grade(out) == 2
    (out / "bbb").mkdir()
    (out / "bbb" / "reply.txt").write_text(reply("approve"), encoding="utf-8")
    assert rc.grade(out) == 1
    (out / "bbb" / "reply.txt").write_text(reply("changes", "Queens is gone"), encoding="utf-8")
    assert rc.grade(out) == 0


def test_the_reviewer_is_not_handed_the_answer():
    assert set(rc.HIDDEN) == {"tools/reviewer_check.py", "tests/test_reviewer_check.py"}
    told = (rc.TITLE + rc.DESCRIPTION + rc.DEFAULT_PROMPT + rc.ANSWER_FORMAT).lower()
    assert not [w for w in ("queens", "planted", "harmless") if w in told]
