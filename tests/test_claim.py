"""
Claims — the part that makes this not a note app.

The tests that matter most here are the refusals. A tool that accepts a claim it
cannot grade has not helped you; it has given you a place to store a feeling and
called it a forecast.
"""

from __future__ import annotations

import unittest
from datetime import date, timedelta

from yoink.claim import (
    NotAClaim, apply_test, as_claim, attach, check, claims, read_source, settle,
)

from .helpers import VaultCase

SOON = (date.today() + timedelta(days=30)).isoformat()
PAST = (date.today() - timedelta(days=30)).isoformat()


class Refusals(VaultCase):
    """Each of these is a claim that could never be settled, and is turned away."""

    def refuse(self, text="block height is at or above 10", settles=SOON,
               source="file:d.json#x", test="gte 10"):
        with self.assertRaises(NotAClaim) as caught:
            check(text, settles, source, test)
        return str(caught.exception)

    def test_a_vague_word_is_refused_by_name(self):
        self.assertIn("moon", self.refuse(text="it will moon"))
        self.assertIn("significantly", self.refuse(text="it grows significantly"))
        self.assertIn("probably", self.refuse(text="it probably clears 10"))

    def test_a_date_in_the_past_is_refused(self):
        self.assertIn("yesterday", self.refuse(settles=PAST))

    def test_today_is_refused_too_because_the_day_is_not_over(self):
        self.assertIn("not in the future", self.refuse(settles=date.today().isoformat()))

    def test_something_that_is_not_a_date_is_refused(self):
        self.assertIn("is not a date", self.refuse(settles="soon-ish"))

    def test_a_source_nobody_can_read_is_refused(self):
        self.assertIn("not a source", self.refuse(source="nowhere"))
        self.assertIn("no source", self.refuse(source="  "))

    def test_a_test_that_cannot_be_applied_is_refused(self):
        self.assertIn("not a test", self.refuse(test="goes up"))
        self.assertIn("not a test", self.refuse(test="gte"))
        self.assertIn("not a test", self.refuse(test="≥ 10"))

    def test_a_confidence_of_zero_or_one_is_refused(self):
        n = self.note("a")
        for bad in (0.0, 1.0, 1.5, -0.2):
            with self.assertRaises(NotAClaim):
                attach(n, "block height is at or above 10", SOON, "file:d.json#x", "gte 10", bad)

    def test_a_good_claim_is_accepted_and_returns_its_date(self):
        self.assertEqual(check("block height is at or above 10", SOON, "file:d.json#x", "gte 10"),
                         date.fromisoformat(SOON))

    def test_a_vague_word_inside_a_longer_word_is_not_a_refusal(self):
        # "moonlight" is a place, not a forecast
        check("moonlight readings are at or above 10", SOON, "file:d.json#x", "gte 10")


class Tests(unittest.TestCase):
    def test_every_operator_does_what_it_says(self):
        cases = [
            ("gte 10", 10, True), ("gte 10", 9.9, False),
            ("lte 2", 2, True), ("lte 2", 2.1, False),
            ("gt 0", 0, False), ("gt 0", 0.1, True),
            ("lt 5", 5, False), ("lt 5", 4, True),
            ("eq 1", 1, True), ("eq 1", 1.0001, False),
            ("neq 1", 2, True), ("neq 1", 1, False),
            ("between 2 4", 3, True), ("between 2 4", 4, True), ("between 2 4", 4.5, False),
        ]
        for test, reading, want in cases:
            with self.subTest(test=test, reading=reading):
                self.assertIs(apply_test(test, reading), want)

    def test_an_unknown_operator_raises_rather_than_defaulting(self):
        with self.assertRaises(NotAClaim):
            apply_test("approximately 10", 10)


class Sources(VaultCase):
    def test_a_json_file_is_read_by_key_path(self):
        self.json("data/readings.json", {"chain": {"block": 9412998}, "rows": [1, 2, 7]})
        self.assertEqual(read_source("file:data/readings.json#chain.block", self.tmp)[0], 9412998)
        self.assertEqual(read_source("file:data/readings.json#rows.2", self.tmp)[0], 7)

    def test_a_csv_column_is_read_at_a_date(self):
        (self.tmp / "bars.csv").write_text("date,close\n2026-10-01,141.5\n2026-10-02,139\n",
                                           encoding="utf-8")
        self.assertEqual(read_source("csv:bars.csv#close@2026-10-02", self.tmp)[0], 139.0)

    def test_a_missing_csv_column_says_which_ones_exist(self):
        (self.tmp / "bars.csv").write_text("date,close\n2026-10-01,141.5\n", encoding="utf-8")
        with self.assertRaises(NotAClaim) as caught:
            read_source("csv:bars.csv#volume@2026-10-01", self.tmp)
        self.assertIn("close", str(caught.exception))

    def test_a_manual_source_refuses_to_settle_without_the_number(self):
        with self.assertRaises(NotAClaim) as caught:
            read_source("manual:https://example.org", self.tmp)
        self.assertIn("--value", str(caught.exception))

    def test_a_manual_source_records_that_it_was_read_by_hand(self):
        reading, where = read_source("manual:https://example.org", self.tmp, manual=4)
        self.assertEqual(reading, 4.0)
        self.assertIn("by hand", where)

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(NotAClaim):
            read_source("sqlite:notes.db#x", self.tmp)


class Settling(VaultCase):
    def setUp(self):
        super().setUp()
        self.json("data.json", {"block": 9412998})
        self.n = self.note("bet", body="a bet")
        attach(self.n, "block height is at or above 10000000", SOON,
               "file:data.json#block", "gte 10000000", 0.7)
        self.n.write()
        self.rescan()

    def claim(self):
        return as_claim(self.rescan().by_slug["bet"])

    def test_the_answer_is_written_into_the_note_itself(self):
        after = date.fromisoformat(SOON) + timedelta(days=1)
        settle(self.claim(), self.tmp, today=after)
        front = self.rescan().by_slug["bet"].front
        self.assertIs(front["outcome"], False)
        self.assertEqual(front["reading"], 9412998)
        self.assertEqual(front["read_from"], "data.json#block")
        self.assertIn("settled", front)

    def test_an_integral_reading_is_written_as_an_integer(self):
        after = date.fromisoformat(SOON) + timedelta(days=1)
        settle(self.claim(), self.tmp, today=after)
        self.assertIn("reading: 9412998\n", (self.tmp / "bet.md").read_text())

    def test_settling_before_the_date_is_refused(self):
        with self.assertRaises(NotAClaim) as caught:
            settle(self.claim(), self.tmp, today=date.today())
        self.assertIn("has not happened yet", str(caught.exception))

    def test_settling_twice_is_refused(self):
        after = date.fromisoformat(SOON) + timedelta(days=1)
        settle(self.claim(), self.tmp, today=after)
        with self.assertRaises(NotAClaim) as caught:
            settle(self.claim(), self.tmp, today=after)
        self.assertIn("already settled", str(caught.exception))

    def test_a_settled_note_cannot_have_its_claim_rewritten(self):
        after = date.fromisoformat(SOON) + timedelta(days=1)
        settle(self.claim(), self.tmp, today=after)
        with self.assertRaises(NotAClaim):
            attach(self.rescan().by_slug["bet"], "block height is at or above 1",
                   SOON, "file:data.json#block", "gte 1", 0.9)

    def test_a_failed_reading_leaves_the_claim_open(self):
        n = self.note("broken")
        attach(n, "value is at or above 1", SOON, "file:missing.json#x", "gte 1")
        n.write()
        after = date.fromisoformat(SOON) + timedelta(days=1)
        with self.assertRaises(Exception):
            settle(as_claim(self.rescan().by_slug["broken"]), self.tmp, today=after)
        self.assertFalse(as_claim(self.rescan().by_slug["broken"]).settled)


class ReadingClaimsOffNotes(VaultCase):
    def test_a_plain_note_is_not_a_claim(self):
        self.assertIsNone(as_claim(self.note("plain", body="just a thought")))

    def test_a_clippings_source_url_is_never_mistaken_for_a_settlement_source(self):
        n = self.note("clip", source="https://example.org/article", body="a clipping")
        self.assertIsNone(as_claim(n))

    def test_the_older_source_spelling_still_reads_on_a_real_claim(self):
        n = self.note("old", claim="x is at or above 1", settles=SOON,
                      source="file:d.json#x", test="gte 1")
        self.assertEqual(as_claim(n).source, "file:d.json#x")

    def test_claims_finds_every_claim_and_nothing_else(self):
        self.note("plain", body="x")
        self.note("bet", claim="x is at or above 1", settles=SOON,
                  reads="file:d.json#x", test="gte 1")
        self.assertEqual([c.note.slug for c in claims(self.rescan())], ["bet"])

    def test_days_left_counts_down_and_due_is_false_until_the_day(self):
        n = self.note("bet", claim="x is at or above 1", settles=SOON,
                      reads="file:d.json#x", test="gte 1")
        cl = as_claim(n)
        self.assertEqual(cl.days_left, 30)
        self.assertFalse(cl.due)


if __name__ == "__main__":
    unittest.main()
