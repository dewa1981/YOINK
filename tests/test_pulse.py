"""
The pulse.

Two numbers in this file are the reason yoink exists: **how much of the vault is
doing anything**, and **how much you overstate your own confidence.** Both are
computed only from the files and the ledger, and both are easy to get subtly
wrong in a flattering direction, so they get the arithmetic pinned down here.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta

from yoink.ledger import Ledger
from yoink.note import stamp
from yoink.pulse import brier, take

from .helpers import VaultCase

SOON = (date.today() + timedelta(days=30)).isoformat()
PAST = (date.today() - timedelta(days=5)).isoformat()


class AliveAndDead(VaultCase):
    def opened(self, slug: str, when: datetime) -> None:
        Ledger(self.vault.state_dir / "ledger.jsonl").append(
            "note.opened", slug=slug, at=stamp(when))

    def test_a_note_nothing_touches_is_dead(self):
        self.note("alone", created=stamp(datetime(2026, 1, 1)))
        p = take(self.rescan())
        self.assertEqual([l.note.slug for l in p.dead], ["alone"])

    def test_a_note_something_links_to_is_alive(self):
        self.note("target")
        self.note("pointer", body="[[target]]")
        alive = {l.note.slug for l in take(self.rescan()).alive}
        self.assertEqual(alive, {"target", "pointer"})

    def test_coming_back_to_a_note_later_makes_it_alive(self):
        self.note("read-again", created=stamp(datetime(2026, 1, 1)))
        self.opened("read-again", datetime(2026, 3, 1))
        self.assertEqual([l.note.slug for l in take(self.rescan()).alive], ["read-again"])

    def test_glancing_at_it_the_same_day_does_not_count(self):
        self.note("glance", created=stamp(datetime(2026, 1, 1, 9, 0)))
        self.opened("glance", datetime(2026, 1, 1, 9, 4))
        self.assertEqual([l.note.slug for l in take(self.rescan()).dead], ["glance"])

    def test_an_open_claim_keeps_a_note_alive(self):
        self.note("bet", claim="x is at or above 1", settles=SOON,
                  reads="file:d.json#x", test="gte 1")
        self.assertEqual([l.note.slug for l in take(self.rescan()).alive], ["bet"])

    def test_the_share_alive_is_the_fraction_it_says_it_is(self):
        self.note("a", body="[[b]]")
        self.note("b")
        for i in range(2):
            self.note(f"dead-{i}")
        p = take(self.rescan())
        self.assertEqual(p.total, 4)
        self.assertEqual(len(p.alive), 2)
        self.assertAlmostEqual(p.share_alive, 0.5)

    def test_dead_notes_come_out_oldest_first(self):
        self.note("older", created=stamp(datetime(2026, 1, 1)))
        self.note("newer", created=stamp(datetime(2026, 6, 1)))
        self.assertEqual([l.note.slug for l in take(self.rescan()).dead], ["older", "newer"])

    def test_an_empty_vault_does_not_divide_by_zero(self):
        p = take(self.vault)
        self.assertEqual(p.total, 0)
        self.assertEqual(p.share_alive, 0.0)
        self.assertIsNone(p.brier)
        self.assertIn("0 notes", p.headline())


class TheScoreboard(VaultCase):
    def graded(self, conf: float, outcome: bool, i: int = 0) -> None:
        self.note(f"bet-{i}-{conf}-{outcome}", claim=f"x is at or above {i}", settles=PAST,
                  reads="file:d.json#x", test=f"gte {i}", confidence=conf,
                  outcome=outcome, reading=i)

    def test_brier_is_the_square_of_the_miss(self):
        self.assertAlmostEqual(brier(1.0, True), 0.0)
        self.assertAlmostEqual(brier(0.5, True), 0.25)
        self.assertAlmostEqual(brier(0.0, True), 1.0)
        self.assertAlmostEqual(brier(0.7, False), 0.49)

    def test_a_perfect_forecaster_scores_zero(self):
        for i in range(4):
            self.graded(0.99 if i % 2 else 0.01, i % 2 == 1, i)
        p = take(self.rescan())
        self.assertLess(p.brier, 0.001)
        self.assertAlmostEqual(p.right, 1.0)

    def test_said_folds_to_the_side_you_took(self):
        # 20% on a claim is an 80% bet against it
        self.graded(0.2, False, 0)
        self.assertAlmostEqual(take(self.rescan()).said, 0.8)

    def test_the_gap_is_said_minus_right(self):
        self.graded(0.8, True, 0)
        self.graded(0.8, False, 1)
        p = take(self.rescan())
        self.assertAlmostEqual(p.said, 0.8)
        self.assertAlmostEqual(p.right, 0.5)
        self.assertAlmostEqual(p.gap, 0.3)
        self.assertIn("+30 pts overconfident", p.headline())

    def test_underconfidence_shows_as_a_negative_gap(self):
        for i in range(4):
            self.graded(0.6, True, i)
        self.assertAlmostEqual(take(self.rescan()).gap, -0.4)

    def test_a_coin_flip_claim_is_not_counted_as_a_side_taken(self):
        self.graded(0.5, True, 0)
        self.assertIsNone(take(self.rescan()).right)

    def test_an_unsettled_claim_is_never_graded(self):
        self.note("open", claim="x is at or above 1", settles=SOON,
                  reads="file:d.json#x", test="gte 1", confidence=0.9)
        p = take(self.rescan())
        self.assertEqual(len(p.open_claims), 1)
        self.assertEqual(p.graded, [])
        self.assertIsNone(p.brier)

    def test_a_settled_claim_without_a_confidence_counts_as_a_hit_but_is_not_graded(self):
        self.note("nc", claim="x is at or above 1", settles=PAST,
                  reads="file:d.json#x", test="gte 1", outcome=True, reading=2)
        p = take(self.rescan())
        self.assertEqual(len(p.settled), 1)
        self.assertEqual(p.graded, [])
        self.assertAlmostEqual(p.hit_rate, 1.0)

    def test_a_claim_whose_date_has_arrived_is_due(self):
        self.note("ready", claim="x is at or above 1", settles=PAST,
                  reads="file:d.json#x", test="gte 1", confidence=0.7)
        p = take(self.rescan())
        self.assertEqual([c.note.slug for c in p.due], ["ready"])
        self.assertIn("1 due now", p.headline())

    def test_writing_more_notes_cannot_improve_the_score(self):
        self.graded(0.9, False, 0)
        before = take(self.rescan()).brier
        for i in range(50):
            self.note(f"filler-{i}", body="noise")
        self.assertAlmostEqual(take(self.rescan()).brier, before)


if __name__ == "__main__":
    unittest.main()
