"""
The demo vault, and the numbers on the front page.

`yoink demo` is how the README stays honest. Every figure quoted there comes out
of this vault, generated from a seed, settled against files inside it, with no
network anywhere. If the scoring changes, these tests change, and the README has
to change with them — which is the point.
"""

from __future__ import annotations

import unittest
from datetime import date

from yoink import demo
from yoink.claim import claims
from yoink.ledger import verify
from yoink.links import Graph
from yoink.pulse import take
from yoink.vault import Vault

from .helpers import VaultCase

#: The day the README's figures were generated. Pinned so the numbers on the
#: front page do not quietly change as time passes.
AS_OF = date(2026, 9, 11)


class TheDemoVault(VaultCase):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "demo"
        self.v = demo.build(self.root, today=AS_OF)
        self.settled = demo.settle_all(self.v, today=AS_OF)
        self.v.scan()
        self.p = take(self.v, today=AS_OF)

    # ── the promise ──────────────────────────────────────────────────────────

    def test_it_is_the_same_vault_every_time_on_every_machine(self):
        other = Vault(root=self.tmp / "again")
        demo.build(other.root, today=AS_OF)
        demo.settle_all(other.scan(), today=AS_OF)
        mine = {n.slug: n.text() for n in self.v.scan()}
        theirs = {n.slug: n.text() for n in other.scan()}
        self.assertEqual(sorted(mine), sorted(theirs))
        # ledger timestamps differ by design; the notes must not
        for slug in mine:
            self.assertEqual(mine[slug].splitlines()[1:4], theirs[slug].splitlines()[1:4], slug)

    def test_it_refuses_to_write_over_a_vault_you_are_using(self):
        with self.assertRaises(FileExistsError) as caught:
            demo.build(self.root, today=AS_OF)
        self.assertIn("will not write a demo over", str(caught.exception))

    def test_nothing_in_it_settles_from_a_network(self):
        for cl in claims(self.v):
            self.assertTrue(cl.source.startswith("file:"), cl.source)

    def test_it_says_in_its_own_files_that_it_is_a_demo(self):
        readme = (self.root / "README.md").read_text(encoding="utf-8")
        self.assertIn("demo", readme.lower())
        self.assertIn("Nothing in it is real", readme)

    # ── the figures the README quotes ────────────────────────────────────────

    def test_the_vault_is_the_size_the_readme_says(self):
        self.assertEqual(len(self.v), 35)
        self.assertEqual(self.p.total, 35)

    def test_the_share_alive_is_the_number_the_readme_says(self):
        self.assertEqual(len(self.p.alive), 14)
        self.assertEqual(len(self.p.dead), 21)
        self.assertAlmostEqual(self.p.share_alive, 14 / 35)

    def test_five_claims_settle_on_the_spot_and_two_stay_open(self):
        self.assertEqual(self.settled, 5)
        self.assertEqual(len(self.p.settled), 5)
        self.assertEqual(len(self.p.open_claims), 2)

    def test_the_scoreboard_is_the_one_the_readme_prints(self):
        self.assertAlmostEqual(self.p.said, 0.75)
        self.assertAlmostEqual(self.p.right, 0.4)
        self.assertAlmostEqual(self.p.gap, 0.35)
        self.assertAlmostEqual(self.p.brier, 0.3875, places=4)

    def test_the_headline_reads_the_way_the_screenshot_shows(self):
        self.assertEqual(
            self.p.headline(),
            "35 notes  ·  14 alive  ·  21 never opened again  ·  "
            "5 claims settled  ·  +35 pts overconfident",
        )

    # ── the shape ────────────────────────────────────────────────────────────

    def test_the_notes_that_were_written_about_each_other_form_one_cluster(self):
        clusters = [g for g in Graph.of(self.v).islands() if len(g) > 1]
        self.assertEqual(len(clusters), 1)
        self.assertGreaterEqual(len(clusters[0]), 14)

    def test_the_debris_is_debris(self):
        self.assertEqual(len(Graph.of(self.v).orphans()), 21)

    def test_there_are_no_broken_links_in_it(self):
        self.assertEqual(self.v.dangling(), [])

    def test_its_ledger_verifies(self):
        v = verify(self.v.state_dir / "ledger.jsonl")
        self.assertTrue(v.ok, v.reason)
        self.assertEqual(len(v.head), 64)

    def test_every_settlement_is_recorded_in_the_ledger_too(self):
        from yoink.ledger import Ledger

        led = Ledger(self.v.state_dir / "ledger.jsonl")
        self.assertEqual(len(led.of("claim.made")), 7)
        self.assertEqual(len(led.of("claim.settled")), 5)

    def test_settling_it_again_changes_nothing(self):
        self.assertEqual(demo.settle_all(self.v, today=AS_OF), 0)


if __name__ == "__main__":
    unittest.main()
