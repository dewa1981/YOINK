"""
The ledger.

Its one job is to make a quiet edit loud. These tests are the proof, and the
last one is the honest limit: a whole rewrite still verifies, because a local
file can always be rewritten by whoever holds it. What it stops is the edit that
actually happens — one line, after a bad outcome.
"""

from __future__ import annotations

import json
import unittest

from yoink.ledger import GENESIS, Ledger, verify

from .helpers import VaultCase


class Appending(VaultCase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / ".yoink" / "ledger.jsonl"
        self.ledger = Ledger(self.path)

    def test_an_empty_ledger_starts_at_genesis_and_verifies(self):
        self.assertEqual(self.ledger.head, GENESIS)
        self.assertTrue(verify(self.path).ok)

    def test_each_record_carries_the_hash_of_the_one_before_it(self):
        a = self.ledger.append("note.yoinked", slug="a")
        b = self.ledger.append("note.opened", slug="a")
        self.assertEqual(a.seq, 0)
        self.assertEqual(b.prev, a.hash)
        self.assertEqual(self.ledger.head, b.hash)

    def test_an_unknown_kind_is_refused_before_it_is_written(self):
        with self.assertRaises(ValueError):
            self.ledger.append("note.deleted", slug="a")
        self.assertEqual(len(self.ledger), 0)

    def test_a_reopened_ledger_continues_the_same_chain(self):
        self.ledger.append("note.yoinked", slug="a")
        again = Ledger(self.path)
        again.append("note.opened", slug="a")
        self.assertTrue(verify(self.path).ok)
        self.assertEqual(verify(self.path).lines, 2)

    def test_of_filters_by_kind(self):
        self.ledger.append("note.yoinked", slug="a")
        self.ledger.append("note.opened", slug="a")
        self.ledger.append("note.opened", slug="a")
        self.assertEqual(len(self.ledger.of("note.opened")), 2)


class Tampering(VaultCase):
    def setUp(self):
        super().setUp()
        self.path = self.tmp / ".yoink" / "ledger.jsonl"
        led = Ledger(self.path)
        for i in range(5):
            led.append("claim.settled", slug=f"bet-{i}", outcome=i % 2 == 0, confidence=0.8)

    def lines(self) -> list[str]:
        return self.path.read_text(encoding="utf-8").splitlines()

    def rewrite(self, lines: list[str]) -> None:
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_an_unedited_ledger_verifies(self):
        v = verify(self.path)
        self.assertTrue(v.ok)
        self.assertEqual(v.lines, 5)

    def test_changing_one_confidence_after_the_fact_is_caught(self):
        lines = self.lines()
        d = json.loads(lines[2])
        d["body"]["confidence"] = 0.55
        lines[2] = json.dumps(d, separators=(",", ":"), sort_keys=True)
        self.rewrite(lines)
        v = verify(self.path)
        self.assertFalse(v.ok)
        self.assertEqual(v.broke_at, 2)
        self.assertIn("edited", v.reason)

    def test_deleting_an_embarrassing_line_is_caught(self):
        lines = self.lines()
        del lines[3]
        self.rewrite(lines)
        self.assertFalse(verify(self.path).ok)

    def test_reordering_is_caught(self):
        lines = self.lines()
        lines[1], lines[2] = lines[2], lines[1]
        self.rewrite(lines)
        self.assertFalse(verify(self.path).ok)

    def test_a_line_that_is_not_json_is_caught(self):
        lines = self.lines()
        lines[1] = "{oops"
        self.rewrite(lines)
        self.assertIn("not JSON", verify(self.path).reason)

    def test_appending_a_line_with_the_right_prev_but_a_wrong_hash_is_caught(self):
        last = json.loads(self.lines()[-1])
        forged = {"seq": 5, "at": last["at"], "kind": "claim.settled",
                  "body": {"slug": "invented", "outcome": True},
                  "prev": last["hash"], "hash": "0" * 64}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(forged, separators=(",", ":"), sort_keys=True) + "\n")
        self.assertFalse(verify(self.path).ok)

    def test_a_full_rewrite_still_verifies_and_the_docs_say_so(self):
        """Tamper-evident, not tamper-proof. The README makes the same claim."""
        self.path.unlink()
        led = Ledger(self.path)
        led.append("claim.settled", slug="bet-0", outcome=True, confidence=0.99)
        self.assertTrue(verify(self.path).ok)


if __name__ == "__main__":
    unittest.main()
