"""
Proof that the regression tests can actually fail.

A regression test that passes against the bug it claims to cover is worse than
no test: it is a green tick that means nothing. Everything else in this suite
runs against the CURRENT tree, where all nine bugs are fixed, so on its own it
cannot tell a real assertion apart from one that would pass against anything.

This module closes that hole. For each fix commit it exports the tree as it
stood at `<fix>^` -- the last commit before the fix landed -- runs
prefix_probe.py against it in a subprocess, and asserts the probe observes the
BUG. It then runs the same probe against HEAD and asserts it observes the fix.
A test here fails if either half stops holding, which covers both directions:

  * the pre-fix assertion failing means the probe no longer detects the bug,
    so whatever it is testing has stopped being a real check;
  * the post-fix assertion failing means the fix has regressed for real.

Why a subprocess and a git export rather than monkeypatching: the pre-fix trees
contain modules with the same import names as the working tree's
(deckforge_shared.storage, deckforge_mcp.server), and a process boundary is the
only honest way to keep two versions of the same module from contaminating each
other inside one interpreter.

The commit for each regression is the one reachable from HEAD. Note that this
repo also contains dangling duplicates of five of these commits, left over from
a rebase, with identical subjects but different SHAs; the SHAs below are the
ancestors of HEAD, which is what `<sha>^` has to resolve against to be
meaningful.

These tests shell out and are the slowest thing in the suite (roughly 20
subprocess runs, a few seconds total). They are marked `prefix_proof`, so:

    pytest tests -m "not prefix_proof"    # skip them
    pytest tests -m prefix_proof          # only them
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).resolve().parent / "prefix_probe.py"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "moxfield_deck_greed.json"

# The commit that fixed each regression. `<sha>^` is therefore the last tree
# that still had the bug.
FIXES = {
    "csv_path": "ff426bc",  # collection_import_csv: csv_path + BOM + rows_parsed
    "export_commander": "9c9e791",  # deck export emitted no Commander section
    "deck_save_commander": "5b0077b",  # deck_save wiped a web-set commander
    "mox_collection": "206accc",  # moxfield_fetch_collection + pageSize cap
    "mox_commander": "f1b0850",  # moxfield_fetch_deck dropped the commanders board
    "purchase_assembled": "2faef17",  # cards sleeved in built decks counted as free
    "reimport_tags": "e686eba",  # re-import wiped theme/assembled/tags
    "plan_shape": "1d328b6",  # purchase_plan friend CSV + clipboard
    "share_url": "5f035b7",  # tcgplayer_share_url + non_ascii_names
    "sideboard_default": "113f413",  # include_sideboard=False default
}


# ==========================================================================
# Availability
# ==========================================================================
def _rev_exists(rev):
    return subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}"],
        cwd=REPO_ROOT, capture_output=True,
    ).returncode == 0


def _unavailable():
    """Why these tests cannot run here, or None if they can.

    A shallow or exported copy of the repo has no history to compare against.
    That is a real limitation rather than a failure, so it skips -- but loudly,
    naming what is missing, so a skip is never mistaken for a pass.
    """
    if not (REPO_ROOT / ".git").exists():
        return f"not a git checkout: {REPO_ROOT}"
    if shutil.which("git") is None:
        return "git is not on PATH"
    missing = sorted(
        f"{name}={sha}" for name, sha in FIXES.items()
        if not (_rev_exists(sha) and _rev_exists(f"{sha}^"))
    )
    if missing:
        return (
            "history is missing fix commits (shallow clone?): "
            + ", ".join(missing)
        )
    return None


_UNAVAILABLE = _unavailable()
pytestmark = [
    pytest.mark.prefix_proof,
    pytest.mark.skipif(_UNAVAILABLE is not None, reason=str(_UNAVAILABLE)),
]

# The probe imports deckforge_mcp.server, which imports mcp.
pytest.importorskip("mcp", reason="prefix proofs need deckforge_mcp/venv")


# ==========================================================================
# Running the probe against an arbitrary revision
# ==========================================================================
class ProbeRunner:
    """Exports revisions and runs prefix_probe.py inside them.

    Everything -- exported trees and the throwaway HOME each probe writes into
    -- lives under one temp root, which is handed to the probe as DF_TMPROOT so
    it can refuse to run if its own HOME ever resolves outside it. Results are
    memoised because several assertions read the same (rev, scenario) pair.
    """

    def __init__(self, tmproot):
        self.tmproot = Path(tmproot).resolve()
        self._trees = {}
        self._results = {}

    def tree(self, rev):
        """`git archive` of one revision, extracted and cached."""
        if rev in self._trees:
            return self._trees[rev]
        dest = self.tmproot / "trees" / rev.replace("^", "_parent").replace("/", "_")
        dest.mkdir(parents=True, exist_ok=True)
        archive = subprocess.run(
            ["git", "archive", rev], cwd=REPO_ROOT, capture_output=True, check=True,
        )
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
        self._trees[rev] = dest
        return dest

    def __call__(self, rev, scenario):
        key = (rev, scenario)
        if key in self._results:
            return self._results[key]

        tree = self.tree(rev)
        home = self.tmproot / "homes" / f"{rev.replace('^', '_parent')}-{scenario}"
        home.mkdir(parents=True, exist_ok=True)

        # Belt and braces: the probe asserts this too, but a driver that could
        # ever hand it the real home is a driver that could destroy the user's
        # deck box on a typo.
        assert str(home).startswith(str(self.tmproot)), home
        assert ".deckforge" not in str(home), home

        env = dict(os.environ)
        env["HOME"] = str(home)
        env["DF_TMPROOT"] = str(self.tmproot)
        env["DF_FIXTURE"] = str(FIXTURE)
        env.pop("USERPROFILE", None)

        proc = subprocess.run(
            [sys.executable, str(PROBE), str(tree), scenario],
            capture_output=True, text=True, env=env, cwd=str(self.tmproot), timeout=180,
        )
        if proc.returncode != 0:
            pytest.fail(
                f"probe crashed: rev={rev} scenario={scenario}\n"
                f"--- stderr ---\n{proc.stderr[-3000:]}"
            )
        result = json.loads(proc.stdout.strip().splitlines()[-1])
        self._results[key] = result
        return result

    def before_and_after(self, scenario, fix_key=None):
        """(pre-fix result, current result) for one scenario."""
        sha = FIXES[fix_key or scenario]
        return self(f"{sha}^", scenario), self("HEAD", scenario)


@pytest.fixture(scope="module")
def probe():
    tmproot = Path(tempfile.mkdtemp(prefix="deckforge-prefix-proof-")).resolve()
    try:
        yield ProbeRunner(tmproot)
    finally:
        shutil.rmtree(tmproot, ignore_errors=True)


# ==========================================================================
# The nine regressions
# ==========================================================================
def test_probe_covers_every_fix_commit():
    """The map above must not drift out of sync with the probe's scenarios.

    Without this, deleting a scenario from prefix_probe.py would quietly
    shrink the proof rather than break anything.
    """
    source = PROBE.read_text()
    for scenario in (
        "csv_path", "export_commander", "deck_save_omits_commander",
        "mox_collection", "mox_commander", "purchase_assembled",
        "assembled_omitted", "reimport_tags", "plan_shape", "share_url",
        "sideboard_default",
    ):
        assert f'SCENARIO == "{scenario}"' in source, f"probe lost scenario {scenario}"


def test_every_fix_commit_has_an_owning_regression_test():
    """Each of the nine regressions must be claimed by a real test file.

    This is the other half of the chain. The probes below prove the BEHAVIOUR
    regressed before each fix -- that the bug was real and the fix is
    load-bearing. This proves each of those fixes is also named by a test file
    that is not this one, so no regression is covered by the proof alone.

    Together they mean: the bug existed, it is gone, and something in the
    suite is watching it. What they deliberately do NOT claim is that the
    owning test's assertions are the same ones the probe makes -- the probe
    re-runs an equivalent scenario, not the literal test body.
    """
    here = Path(__file__).resolve()
    test_files = [
        p for p in sorted(here.parent.glob("test_*.py")) if p != here
    ]
    assert test_files, "no regression test files found"

    sources = {p.name: p.read_text() for p in test_files}
    unclaimed = {}
    for name, sha in FIXES.items():
        owners = sorted(f for f, text in sources.items() if sha in text)
        if not owners:
            unclaimed[name] = sha
    assert not unclaimed, (
        "fix commits with no owning regression test (the prefix proof would be "
        f"the only thing covering them): {unclaimed}"
    )


def test_csv_import_before_ff426bc_had_no_path_and_ate_the_bom(probe):
    """19ebdd5/ff426bc: hand-transcription dropped rows.

    Two separate defects, both visible here. There was no csv_path at all, so
    a large collection had to be pasted through the model as text -- which is
    where rows went missing. And a UTF-8 BOM (every Excel export has one)
    corrupted the first header name, so "Count" was not recognised and every
    row silently counted as a single copy: 7 copies imported as 2.
    """
    before, after = probe.before_and_after("csv_path")

    assert "_absent" in before["csv_path"], "csv_path existed before the fix?"
    assert "csv_path" in before["csv_path"]["_absent"]
    assert before["bom_text"]["total_copies"] == 2, "BOM was handled before the fix?"

    assert after["csv_path"]["total_copies"] == 7
    assert after["csv_path"]["rows_parsed"] == 2
    assert after["bom_text"]["total_copies"] == 7, "BOM still eats the Count column"


def test_export_before_9c9e791_had_no_commander_section(probe):
    """e727b1e/9c9e791: the export emitted no Commander section.

    Pre-fix the commander was just another line in the Deck block, making it a
    100-card Deck section that Moxfield and Arena both reject for a format
    that wants 99 + 1.
    """
    before, after = probe.before_and_after("export_commander")

    assert before["has_commander_section"] is False
    assert before["deck_block_qty"] == 100, "commander was already split out?"

    assert after["has_commander_section"] is True
    assert after["deck_block_qty"] == 99


def test_deck_save_before_5b0077b_wiped_a_web_set_commander(probe):
    """6855e52/5b0077b: deck_save wiped a commander set via the web GUI.

    Tagging cards through the MCP tool rewrote the deck without the commander
    field, so a commander set in the GUI vanished. The theme survived even
    pre-fix, which is what makes this specific rather than "old code was bad".
    """
    before, after = probe.before_and_after("deck_save_omits_commander", "deck_save_commander")

    assert before["commander"] is None, "commander already survived before the fix?"
    assert before["theme"] == "webtheme"

    assert after["commander"] == "Baral, Chief of Compliance"
    assert after["theme"] == "webtheme"


def test_moxfield_collection_fetch_did_not_exist_before_206accc(probe):
    """aef53c8/206accc: pageSize silently caps at 100.

    Pre-fix there was no collection fetch at all. The fix added one that walks
    pages, because Moxfield caps pageSize at 100 however large a number you
    ask for -- a naive single request would have imported 25 of 6,283 cards
    and reported success.
    """
    before, after = probe.before_and_after("mox_collection")

    assert before["tool_present"] is False
    assert before["page_size_constant"] is None

    assert after["tool_present"] is True
    assert after["page_size_constant"] == 100, "page size no longer pinned to the cap"


def test_moxfield_deck_before_f1b0850_dropped_the_commanders_board(probe):
    """8182691/f1b0850: the commanders board was dropped.

    Pre-fix only mainboard and sideboard were read, so a commander deck came
    back as 99 cards with no commander and nothing said so.
    """
    before, after = probe.before_and_after("mox_commander")

    assert before["names_include_commander"] is False
    assert before["commander"] == "<no such key>"

    assert after["commander"] == "Smaug the Magnificent"
    assert after["names_include_commander"] is True
    assert after["main_count"] == 100


def test_purchase_before_2faef17_counted_sleeved_cards_as_available(probe):
    """2faef17: cards sleeved in an assembled deck were counted as available.

    One copy owned, already sleeved in a built deck, and a second deck wants
    it. Pre-fix that came back as nothing to buy; the card was physically in
    another deck.
    """
    before, after = probe.before_and_after("purchase_assembled")

    assert before["missing_count"] == 0, "sleeved cards were already excluded?"
    assert before["committed_elsewhere"] == "<no such key>"

    assert after["missing_count"] == 1
    assert after["committed_elsewhere"][0]["name"] == "Rogue's Passage"
    assert after["committed_elsewhere"][0]["decks"][0]["deck"] == "Built"


def test_deck_save_before_2faef17_dropped_an_omitted_assembled_flag(probe):
    """2faef17, the other half: an omitted `assembled` meant False.

    The deck editor's autosave sends no `assembled` field, so treating a
    missing field as False unbuilt a deck on every keystroke.
    """
    before, after = probe.before_and_after("assembled_omitted", "purchase_assembled")

    assert before["assembled"] is None, "assembled already survived omission?"
    assert after["assembled"] is True
    assert after["theme"] == "aggro"


def test_reimport_before_e686eba_wiped_theme_assembled_and_every_tag(probe):
    """e686eba: re-import wiped theme, assembled and ALL per-card tags.

    The strongest of the nine. Every one of the 102 cards is tagged with its
    own name, and the incoming mainboard is deliberately shuffled, so tags
    carried forward BY POSITION would land on the wrong cards and be caught by
    `cards_wearing_another_cards_tag` rather than passing by luck.

    Pre-fix: theme blanked, assembled gone, 0 of 102 tags survived.
    """
    before, after = probe.before_and_after("reimport_tags")

    assert before["total_cards"] == 102
    assert before["cards_with_own_tag"] == 0, "tags already survived re-import?"
    assert before["theme"] == ""
    assert before["assembled"] is None
    assert before["report_keys_present"] == []

    assert after["total_cards"] == 102
    assert after["cards_with_own_tag"] == 102, "re-import is dropping tags again"
    assert after["cards_wearing_another_cards_tag"] == 0, "tags matched by position, not name"
    assert after["theme"] == "aristocrats treasure"
    assert after["assembled"] is True
    assert after["report_keys_present"] == [
        "new_cards_untagged", "tagged_cards_dropped", "tagged_cards_preserved",
    ]


def test_purchase_plan_before_1d328b6_had_no_friend_csv_or_clipboard(probe):
    """1d328b6: friend CSV + clipboard.

    Pre-fix purchase_plan computed the friend split but handed it back only as
    JSON in the tool result -- no CSV on disk to send anyone, and the
    TCGPlayer list had to be copied out of the transcript by hand.
    """
    before, after = probe.before_and_after("plan_shape")

    assert "friend_csv_path" not in before["keys"]
    assert "clipboard_copied" not in before["keys"]
    assert before["from_friend"] == [{"name": "Sol Ring", "qty": 1}], (
        "the friend split itself should predate the fix"
    )

    assert "friend_csv_path" in after["keys"]
    assert "clipboard_copied" in after["keys"]


def test_share_url_and_non_ascii_warning_arrived_with_5f035b7(probe):
    """5f035b7: product-id Mass Entry link and the non-ASCII warning.

    TCGPlayer rejects pastes containing non-ASCII card names, so the fix added
    a product-id link as a fallback and a list of the names that provoke it.
    """
    before, after = probe.before_and_after("share_url")

    assert before["has_tcgplayer_share_url"] is False
    assert before["has_non_ascii_names"] is False

    assert after["has_tcgplayer_share_url"] is True
    assert after["has_non_ascii_names"] is True

    # And the helpers are actually wired into the result, not merely defined.
    _, plan_after = probe.before_and_after("plan_shape")
    assert "tcgplayer_share_url" in plan_after["keys"]
    assert "non_ascii_names" in plan_after["keys"]


def test_sideboard_was_priced_in_by_default_before_113f413(probe):
    """113f413: include_sideboard now defaults to False.

    Pre-fix there was no such argument and the sideboard was always priced,
    so a plan quoted cards the deck was not going to play.
    """
    before, after = probe.before_and_after("sideboard_default")

    assert before["has_include_sideboard"] is False
    assert before["missing_names"] == ["Black Lotus", "Sol Ring"], (
        "sideboard was already excluded before the fix?"
    )

    assert after["has_include_sideboard"] is True
    assert after["include_sideboard_default"] is False
    assert after["missing_names"] == ["Sol Ring"]
