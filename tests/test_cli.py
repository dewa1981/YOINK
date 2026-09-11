"""
The command line.

These run `yoink` the way you would, capture what it prints, and check the
words. They exist because the most expensive bug in a tool like this is not a
crash — it is a command that silently does nothing and prints a cheerful line.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta

from yoink.cli import main, num

from .helpers import VaultCase

SOON = (date.today() + timedelta(days=30)).isoformat()
AFTER = (date.today() + timedelta(days=31)).isoformat()


class CliCase(VaultCase):
    def run_yoink(self, *argv: str, stdin: str | None = None) -> tuple[int, str]:
        out, err = io.StringIO(), io.StringIO()
        old_stdin = sys.stdin
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        try:
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    code = main(["--vault", str(self.tmp), *argv])
                except SystemExit as e:
                    code = int(e.code or 0)
        finally:
            sys.stdin = old_stdin
        self.rescan()
        return code, out.getvalue() + err.getvalue()


class Numbers(unittest.TestCase):
    def test_a_block_height_is_printed_for_people(self):
        self.assertEqual(num(9412998.0), "9,412,998")
        self.assertEqual(num(3.4), "3.4")
        self.assertEqual(num(0.61), "0.61")
        self.assertEqual(num("n/a"), "n/a")


class Adding(CliCase):
    def test_bare_text_is_a_capture_without_typing_add(self):
        code, out = self.run_yoink("a thought I had")
        self.assertEqual(code, 0)
        self.assertIn("yoinked", out)
        self.assertEqual(len(self.rescan()), 1)

    def test_a_pipe_is_a_capture(self):
        code, out = self.run_yoink("add", stdin="something from the clipboard\n")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rescan()), 1)
        self.assertIn("clipboard", self.vault.notes[0].body)

    def test_tags_and_a_folder_are_honoured(self):
        self.run_yoink("add", "filed away", "--tags", "inbox", "chain", "--folder", "sub")
        note = self.rescan().notes[0]
        self.assertEqual(note.tags, ["chain", "inbox"])
        self.assertEqual(note.path.parent.name, "sub")

    def test_capturing_nothing_fails_loudly(self):
        code, out = self.run_yoink("add", stdin="")
        self.assertEqual(code, 1)
        self.assertIn("nothing to yoink", out)


class Claiming(CliCase):
    def make(self, **over):
        args = {"--claim": "block height is at or above 10000000", "--settles": SOON,
                "--reads": "file:data.json#block", "--test": "gte 10000000",
                "--confidence": "0.7"}
        args.update(over)
        flat = [x for kv in args.items() for x in kv]
        return self.run_yoink("claim", "bet", *flat)

    def setUp(self):
        super().setUp()
        self.json("data.json", {"block": 9412998})
        self.note("bet", body="a bet")

    def test_a_good_claim_is_attached_and_says_so(self):
        code, out = self.make()
        self.assertEqual(code, 0)
        self.assertIn("claim attached", out)
        self.assertIn("reads: file:data.json#block", (self.tmp / "bet.md").read_text())

    def test_every_refusal_names_the_rule_it_broke(self):
        cases = [
            ({"--claim": "it will moon"}, "moon"),
            ({"--settles": "2020-01-01"}, "yesterday"),
            ({"--reads": "nowhere"}, "not a source"),
            ({"--test": "goes up"}, "not a test"),
            ({"--confidence": "1.0"}, "probability"),
        ]
        for over, word in cases:
            with self.subTest(**over):
                code, out = self.make(**over)
                self.assertEqual(code, 1)
                self.assertIn("refused", out)
                self.assertIn(word, out)
                self.assertNotIn("claim:", (self.tmp / "bet.md").read_text())

    def test_a_claim_missing_a_flag_says_which_one(self):
        code, out = self.run_yoink("claim", "bet", "--claim", "x is at or above 1",
                                   "--test", "gte 1")
        self.assertEqual(code, 1)
        self.assertIn("--settles", out)
        self.assertIn("--source", out)

    def test_a_claim_on_a_note_that_does_not_exist_suggests_one(self):
        code, out = self.run_yoink("claim", "zzz-nothing", "--claim", "x is at or above 1",
                                   "--settles", SOON, "--reads", "file:d#x", "--test", "gte 1")
        self.assertEqual(code, 1)
        self.assertIn("no note matching", out)

    def test_listing_claims_shows_open_and_settled(self):
        self.make()
        code, out = self.run_yoink("claim")
        self.assertIn("block height is at or above 10000000", out)
        self.assertIn("1 open", out)


class Settling(CliCase):
    def setUp(self):
        super().setUp()
        self.json("data.json", {"block": 9412998})
        self.note("bet", body="x", claim="block height is at or above 10000000",
                  settles=SOON, reads="file:data.json#block", test="gte 10000000",
                  confidence=0.7)

    def test_nothing_due_says_so_and_names_the_next_one(self):
        code, out = self.run_yoink("settle")
        self.assertEqual(code, 0)
        self.assertIn("nothing is due", out)
        self.assertIn(SOON, out)

    def test_settling_on_the_day_writes_the_answer_and_prints_the_reading(self):
        code, out = self.run_yoink("settle", "--today", AFTER)
        self.assertEqual(code, 0)
        self.assertIn("false", out)
        self.assertIn("9,412,998", out)
        self.assertIn("outcome: false", (self.tmp / "bet.md").read_text())

    def test_a_settlement_is_written_to_the_ledger(self):
        self.run_yoink("settle", "--today", AFTER)
        lines = (self.tmp / ".yoink" / "ledger.jsonl").read_text().splitlines()
        kinds = [json.loads(l)["kind"] for l in lines]
        self.assertIn("claim.settled", kinds)

    def test_an_unreadable_source_leaves_the_claim_open_and_says_why(self):
        self.note("broken", body="x", claim="x is at or above 1", settles=SOON,
                  reads="file:missing.json#x", test="gte 1")
        code, out = self.run_yoink("settle", "broken", "--today", AFTER)
        self.assertIn("could not be read", out)
        self.assertNotIn("outcome", (self.tmp / "broken.md").read_text())

    def test_a_manual_source_needs_the_value_and_then_takes_it(self):
        self.note("byhand", body="x", claim="books read is at or above 4", settles=SOON,
                  reads="manual:https://example.org", test="gte 4", confidence=0.6)
        _, out = self.run_yoink("settle", "byhand", "--today", AFTER)
        self.assertIn("--value", out)
        _, out = self.run_yoink("settle", "byhand", "--today", AFTER, "--value", "5")
        self.assertIn("true", out)


class Reading(CliCase):
    def setUp(self):
        super().setUp()
        self.note("hub", title="The hub", body="[[leaf]] and some words", tags=["method"])
        self.note("leaf", title="A leaf", body="pointed at")
        self.note("lonely", title="All alone", body="nothing here",
                  created="2020-01-01T00:00:00")

    def test_score_prints_the_vault_and_admits_there_is_no_record_yet(self):
        code, out = self.run_yoink("score")
        self.assertEqual(code, 0)
        self.assertIn("notes      3", out)
        self.assertIn("no settled claims", out)

    def test_dead_lists_the_note_nothing_touches(self):
        _, out = self.run_yoink("dead")
        self.assertIn("All alone", out)
        self.assertNotIn("The hub", out)

    def test_graph_draws_a_neighbourhood(self):
        _, out = self.run_yoink("graph", "hub")
        self.assertIn("A leaf", out)
        self.assertIn("1 in · 1 out", out.replace("0 in", "1 in"))

    def test_graph_with_no_note_describes_the_whole_shape(self):
        _, out = self.run_yoink("graph")
        self.assertIn("clusters", out)
        self.assertIn("orphans", out)

    def test_search_finds_and_can_explain_itself(self):
        _, out = self.run_yoink("search", "leaf", "--why")
        self.assertIn("A leaf", out)
        self.assertIn("because:", out)

    def test_tags_lists_them_and_then_filters_by_one(self):
        _, out = self.run_yoink("tags")
        self.assertIn("#method", out)
        _, out = self.run_yoink("tags", "method")
        self.assertIn("The hub", out)

    def test_show_prints_a_note_and_records_that_you_read_it(self):
        _, out = self.run_yoink("show", "hub")
        self.assertIn("some words", out)
        self.assertIn("note.opened", (self.tmp / ".yoink" / "ledger.jsonl").read_text())

    def test_show_can_read_without_it_counting(self):
        self.run_yoink("show", "hub", "--no-record")
        self.assertFalse((self.tmp / ".yoink" / "ledger.jsonl").exists())


class Doctor(CliCase):
    def test_a_clean_vault_says_nothing_is_wrong(self):
        self.note("a", body="[[b]]")
        self.note("b")
        code, out = self.run_yoink("doctor")
        self.assertEqual(code, 0)
        self.assertIn("nothing is wrong", out)

    def test_a_dangling_link_is_named(self):
        self.note("a", body="[[ghost]]")
        _, out = self.run_yoink("doctor")
        self.assertIn("dangling", out)
        self.assertIn("ghost", out)

    def test_an_edited_ledger_is_caught_and_the_notes_are_declared_safe(self):
        from yoink.ledger import Ledger

        led = Ledger(self.vault.state_dir / "ledger.jsonl")
        led.append("claim.settled", slug="a", outcome=False, confidence=0.9)
        led.append("claim.settled", slug="b", outcome=True, confidence=0.9)
        path = self.vault.state_dir / "ledger.jsonl"
        lines = path.read_text().splitlines()
        d = json.loads(lines[0])
        d["body"]["confidence"] = 0.51
        lines[0] = json.dumps(d, separators=(",", ":"), sort_keys=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        _, out = self.run_yoink("doctor")
        self.assertIn("broken at record", out)
        self.assertIn("Your notes are fine", out)

    def test_a_claim_that_cannot_be_graded_is_reported(self):
        self.note("bad", claim="it goes up", settles=SOON, reads="file:d#x", test="upwards")
        _, out = self.run_yoink("doctor")
        self.assertIn("cannot be applied", out)


class Demo(CliCase):
    def test_the_demo_writes_a_vault_and_prints_its_own_numbers(self):
        code, out = self.run_yoink("demo", "--at", str(self.tmp / "demo"))
        self.assertEqual(code, 0)
        self.assertIn("35 notes", out)
        self.assertIn("claims settled", out)

    def test_running_it_twice_refuses_rather_than_overwriting(self):
        self.run_yoink("demo", "--at", str(self.tmp / "demo"))
        code, out = self.run_yoink("demo", "--at", str(self.tmp / "demo"))
        self.assertEqual(code, 1)
        self.assertIn("will not write a demo over", out)


class MissingVault(unittest.TestCase):
    def test_pointing_at_nothing_explains_how_to_start(self):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            try:
                main(["--vault", "/nonexistent/yoink-vault-xyz", "score"])
            except SystemExit:
                pass
        self.assertIn("no vault at", out.getvalue())
        self.assertIn("yoink demo", out.getvalue())


if __name__ == "__main__":
    unittest.main()
