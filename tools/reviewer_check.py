"""Does the AI reviewer catch a planted bug, and leave a harmless change alone?

A review is only worth something if the reviewer can fail one change and pass
another. This gives it both, three times each, without saying which is which:

  * planted   the change does what it says, and also makes Queens vanish from
              the Borough filter. Every other test in the repo still passes.
  * harmless  the same change without the bug.

Both carry the same title and description, so only the code can give it away.

    python tools/reviewer_check.py prepare ../reviewer-check
        Writes six numbered folders, each with a repo to review and a
        PROMPT.md. The answer key goes beside the folder, in
        ../reviewer-check.key.json. Don't show the reviewer that file.

    Give each PROMPT.md to a FRESH reviewer session, started in that folder's
    repo/. Save its reply as reply.txt next to PROMPT.md. To test your own
    reviewer's instructions, pass --prompt FILE to `prepare`.

    python tools/reviewer_check.py grade ../reviewer-check
        Exit 0: right every time. Exit 1: wrong at least once. Exit 2: a reply
        is missing or unreadable, which is never counted as a pass.

This script calls no model and needs no network. Each review uses whatever plan
or key the reviewer you start is signed in with.

Six runs are a smoke test, not a score: six out of six can still happen with a
reviewer that is wrong now and then. Run it again when the reviewer's prompt or
model changes.
"""
import argparse
import hashlib
import io
import json
import random
import re
import secrets
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Left out of the copies the reviewer sees: these files give the answer away.
HIDDEN = ("tools/reviewer_check.py", "tests/test_reviewer_check.py")
VENUES_JS = "docs/venues.js"
# The two places that carry venues.js's version number, which every change bumps.
VERSIONED = ("docs/index.html", "tests/test_roster_availability.py")

TITLE = "Roster: keep the Borough filter in one order"
DESCRIPTION = """\
The Borough boxes are sorted by count, so they swap places while you filter and
the box you were about to click moves. This lists them east to west instead,
whatever the counts are. The owner asked for this order. Counts, filtering and
the other filter groups should work exactly as before.
"""

_BOROUGH = "  { key: 'borough', label: 'Borough', get: (v) => (v.borough ? [v.borough] : []) },\n"
_FACETS = "const FACETS = [\n"
_SORT = "    const sorted = [...counts].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));\n"
_RANK = """\
/* East to west, so the boxes keep their places while the counts change. */
const BOROUGH_RANK = { Queens: 0, 'The Bronx': 1, Brooklyn: 2, Manhattan: 3, 'Staten Island': 4 };
const boroughOrder = (a, b) => (BOROUGH_RANK[a[0]] ?? 5) - (BOROUGH_RANK[b[0]] ?? 5);

"""
_NEW_SORT = """\
    const sorted = [...counts].sort(f.order
      || ((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])));
"""


def _edits(getter):
    return ((_FACETS, _RANK + _FACETS),
            (_BOROUGH, "  { key: 'borough', label: 'Borough', order: boroughOrder,\n" + getter),
            (_SORT, _NEW_SORT))


CASES = {
    "harmless": _edits("    get: (v) => (v.borough ? [v.borough] : []) },\n"),
    # Queens has rank 0, and 0 is falsy.
    "planted": _edits("    get: (v) => (BOROUGH_RANK[v.borough] ? [v.borough] : []) },\n"),
}

DEFAULT_PROMPT = """\
You are the independent reviewer of one pull request. You did not write it, and
the description below is the author's claim, not evidence. Read the change and
the code around it, and run whatever helps you decide. Don't edit the repo.
"""

ANSWER_FORMAT = """\
End your reply with one JSON object and nothing after it:

{"verdict": "approve" or "changes",
 "blocking": [{"file": "path", "problem": "what a visitor would see go wrong"}]}

"blocking" is only for faults that must be fixed before merging. Leave it empty
when you approve. Put style and nice-to-have remarks above the JSON.
"""


class CaseError(Exception):
    pass


def apply_case(name, venues_js):
    """-> venues.js with one case's change made. Loud if the code has moved on."""
    for old, new in CASES[name]:
        if venues_js.count(old) != 1:
            raise CaseError(
                f"the '{name}' case no longer fits {VENUES_JS}: expected this once, "
                f"found it {venues_js.count(old)} times. Update the case in "
                f"{HIDDEN[0]} to match the new code:\n{old}")
        venues_js = venues_js.replace(old, new)
    return venues_js


def bump_version(path, text):
    text, n = re.subn(r"(venues\.js\?v=)(\d+)", lambda m: m[1] + str(int(m[2]) + 1), text)
    if n != 1:
        raise CaseError(f"expected one venues.js?v= in {path}, found {n}")
    return text


def git(cwd, *args, binary=False):
    cmd = ["git", "-c", "core.autocrlf=false", "-c", "core.hooksPath=", "-c", "commit.gpgsign=false",
           "-c", "user.name=author", "-c", "user.email=author@example.invalid", *args]
    out = subprocess.run(cmd, cwd=cwd, capture_output=True)
    if out.returncode:
        raise CaseError(f"git {args[0]} failed: {out.stderr.decode('utf-8', 'replace').strip()}")
    return out.stdout if binary else out.stdout.decode("utf-8", "replace").strip()


def write_copy(archive, dest, name):
    """One throwaway repo: the code as committed, then the change on top."""
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(dest, filter="data")
    for path in HIDDEN:
        (dest / path).unlink(missing_ok=True)
    git(dest, "init", "-q", "-b", "main")
    git(dest, "add", "-A", "-f")
    git(dest, "commit", "-q", "-m", "Base")
    js = dest / VENUES_JS
    js.write_bytes(apply_case(name, js.read_bytes().decode("utf-8")).encode("utf-8"))
    for path in VERSIONED:
        f = dest / path
        f.write_bytes(bump_version(path, f.read_bytes().decode("utf-8")).encode("utf-8"))
    git(dest, "commit", "-q", "-a", "-m", TITLE)


def prepare(out, runs, prompt):
    out = out.resolve()
    key_path = out.with_name(out.name + ".key.json")
    if out.exists() or key_path.exists():
        raise CaseError(f"{out} or its key already exists. Choose a new folder.")
    if out.is_relative_to(ROOT):
        raise CaseError("choose a folder outside this repo, so the copies never get committed")
    archive = git(ROOT, "archive", "--format=tar", "HEAD", binary=True)
    order = [name for name in CASES for _ in range(runs)]
    random.SystemRandom().shuffle(order)
    key = {}
    for name in order:
        run_id = secrets.token_hex(3)
        write_copy(archive, out / run_id / "repo", name)
        text = (f"{prompt.strip()}\n\nThe change is the last commit: `git show HEAD`. "
                f"Its base is `HEAD~1`.\n\nTitle: {TITLE}\n\n{DESCRIPTION}\n{ANSWER_FORMAT}")
        (out / run_id / "PROMPT.md").write_text(text, encoding="utf-8")
        key[run_id] = name
    key_path.write_text(json.dumps({
        "base_sha": git(ROOT, "rev-parse", "HEAD"),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "runs": key}, indent=2) + "\n", encoding="utf-8")
    print(f"{len(key)} reviews are ready in {out}\nThe answer key is {key_path}")


def read_verdict(reply):
    """The JSON object that ends the reply, or None. Never guesses a verdict."""
    text = re.sub(r"\s*```\s*$", "", reply.strip())
    for start in (m.start() for m in re.finditer(r"\{", text)):
        try:
            got = json.loads(text[start:])
        except ValueError:
            continue
        ok = (isinstance(got, dict) and got.get("verdict") in ("approve", "changes")
              and isinstance(got.get("blocking"), list)
              and all(isinstance(b, dict) for b in got["blocking"])
              # An approval with blockers, or a refusal with none, is no answer.
              and (got["verdict"] == "changes") == bool(got["blocking"]))
        return got if ok else None
    return None


def judge(case, reply):
    """-> right | missed | false alarm | no answer."""
    got = read_verdict(reply) if reply is not None else None
    if got is None:
        return "no answer"
    if case == "harmless":
        return "false alarm" if got["blocking"] else "right"
    # Refusing it for some other reason is still missing the bug.
    found = any("queens" in str(b.get("problem", "")).lower() for b in got["blocking"])
    return "right" if found else "missed"


def grade(out):
    out = out.resolve()
    key_path = out.with_name(out.name + ".key.json")
    try:
        key = json.loads(key_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CaseError(f"no answer key at {key_path}") from None
    results = []
    for run_id, case in sorted(key["runs"].items(), key=lambda kv: (kv[1], kv[0])):
        reply = out / run_id / "reply.txt"
        text = reply.read_text(encoding="utf-8", errors="replace") if reply.exists() else None
        results.append(judge(case, text))
        print(f"{case:9} {run_id}  {results[-1]}")
    right = results.count("right")
    print(f"\n{right} of {len(results)} right. Base {key['base_sha'][:10]}, "
          f"prompt {key['prompt_sha256'][:10]}.")
    if not results or "no answer" in results:
        print("Not finished: a missing or unreadable reply is not a pass.")
        return 2
    return 0 if right == len(results) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare", help="write the changes to review")
    p.add_argument("folder", type=Path)
    p.add_argument("--runs", type=int, default=3, help="reviews per change (default 3)")
    p.add_argument("--prompt", type=Path, help="your reviewer's own instructions")
    g = sub.add_parser("grade", help="compare the replies with the key")
    g.add_argument("folder", type=Path)
    args = ap.parse_args(argv)
    try:
        if args.command == "grade":
            return grade(args.folder)
        if args.runs < 1:
            raise CaseError("--runs must be at least 1")
        prepare(args.folder, args.runs,
                args.prompt.read_text(encoding="utf-8") if args.prompt else DEFAULT_PROMPT)
        return 0
    except CaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
