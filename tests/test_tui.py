"""
The terminal.

Drawing is not tested by asserting on pixels — it is tested by driving a real
terminal in `scripts/screens.py` and looking. What *is* tested here is
everything underneath the drawing, because those are the parts that can be
wrong in a way you would not notice: which notes a filter shows, where the
cursor lands, and whether pressing `s` settles the right things.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timedelta

from yoink.links import Graph
from yoink.pulse import take
from yoink.tui import theme
from yoink.tui.app import (
    HELP, KEY_HELP, MODES, State, bar, rebuild, reload, settle_due, wrap,
)

from .helpers import VaultCase

SOON = (date.today() + timedelta(days=30)).isoformat()
PAST = (date.today() - timedelta(days=3)).isoformat()


class Bars(unittest.TestCase):
    def test_a_bar_is_always_the_width_it_was_asked_for(self):
        for value in (0.0, 0.25, 0.5, 0.999, 1.0, -3, 42):
            self.assertEqual(len(bar(value, 20)), 20, value)

    def test_empty_and_full_look_empty_and_full(self):
        self.assertEqual(bar(0, 4), "····")
        self.assertEqual(bar(1, 4), "████")
        self.assertEqual(bar(0.5, 4), "██··")


class Wrapping(unittest.TestCase):
    """A note you cannot read is a pane that failed, so lines fold rather than cut."""

    def test_a_long_line_is_folded_at_the_width(self):
        line = "word " * 30
        for piece in wrap(line.strip(), 40):
            self.assertLessEqual(len(piece), 40)

    def test_a_short_line_is_left_exactly_alone(self):
        self.assertEqual(wrap("  indented text", 40), ["  indented text"])

    def test_no_word_is_lost_or_duplicated(self):
        line = "the quick brown fox jumps over the lazy dog " * 4
        self.assertEqual(" ".join(wrap(line.strip(), 25)).split(), line.split())

    def test_an_indent_survives_the_fold(self):
        pieces = wrap("    " + "code " * 20, 30)
        self.assertTrue(all(p.startswith("    ") for p in pieces), pieces)

    def test_a_bullet_gets_a_hanging_indent(self):
        pieces = wrap("- " + "point " * 20, 30)
        self.assertTrue(pieces[0].startswith("- "))
        self.assertTrue(pieces[1].startswith("  "))

    def test_an_absurdly_narrow_pane_does_not_loop_forever(self):
        self.assertEqual(len(wrap("some text here", 5)), 1)


class Filters(VaultCase):
    def setUp(self):
        super().setUp()
        self.note("hub", title="Hub", body="[[leaf]]", tags=["method"],
                  created="2026-01-01T09:00:00")
        self.note("leaf", title="Leaf", body="x", created="2026-02-01T09:00:00")
        self.note("alone", title="Alone", body="x", created="2020-01-01T09:00:00")
        self.note("open-bet", title="Open bet", claim="x is at or above 1", settles=SOON,
                  reads="file:d.json#x", test="gte 1", confidence=0.7,
                  created="2026-03-01T09:00:00")
        self.note("due-bet", title="Due bet", claim="y is at or above 1", settles=PAST,
                  reads="file:d.json#y", test="gte 1", confidence=0.7,
                  created="2026-04-01T09:00:00")
        self.rescan()
        self.st = State(vault=self.vault, pulse=take(self.vault), graph=Graph.of(self.vault))

    def slugs(self, mode: str, **kw) -> list[str]:
        self.st.mode = mode
        for k, v in kw.items():
            setattr(self.st, k, v)
        rebuild(self.st)
        return [n.slug for n in self.st.rows]

    def test_every_mode_in_the_menu_can_be_built(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                self.slugs(mode, tag="method", query="hub")

    def test_all_is_newest_first(self):
        self.assertEqual(self.slugs("all")[0], "due-bet")
        self.assertEqual(self.slugs("all")[-1], "alone")

    def test_dead_is_only_the_untouched_note(self):
        self.assertEqual(self.slugs("dead"), ["alone"])

    def test_claims_shows_both_bets_soonest_first(self):
        self.assertEqual(self.slugs("claims"), ["due-bet", "open-bet"])

    def test_due_shows_only_the_one_whose_date_arrived(self):
        self.assertEqual(self.slugs("due"), ["due-bet"])

    def test_orphans_excludes_the_two_that_link(self):
        self.assertNotIn("hub", self.slugs("orphans"))
        self.assertIn("alone", self.slugs("orphans"))

    def test_a_tag_filter_narrows_to_that_tag(self):
        self.assertEqual(self.slugs("tags", tag="method"), ["hub"])

    def test_search_mode_uses_the_query(self):
        self.assertEqual(self.slugs("search", query="leaf")[0], "leaf")

    def test_the_cursor_can_never_point_past_the_end(self):
        self.st.cursor = 99
        self.slugs("dead")
        self.assertEqual(self.st.cursor, 0)
        self.assertIsNotNone(self.st.current)

    def test_an_empty_filter_has_no_current_note_and_does_not_crash(self):
        self.assertEqual(self.slugs("tags", tag="nonexistent"), [])
        self.assertIsNone(self.st.current)


class SettlingFromTheTerminal(VaultCase):
    def setUp(self):
        super().setUp()
        self.json("data.json", {"block": 9412998})
        self.note("due-bet", title="Due bet", claim="block height is at or above 1",
                  settles=PAST, reads="file:data.json#block", test="gte 1", confidence=0.7)
        self.note("later-bet", title="Later bet", claim="block height is at or above 2",
                  settles=SOON, reads="file:data.json#block", test="gte 2", confidence=0.7)
        self.rescan()
        self.st = State(vault=self.vault, pulse=take(self.vault), graph=Graph.of(self.vault))
        rebuild(self.st)

    def test_pressing_s_settles_what_is_due_and_nothing_else(self):
        message = settle_due(self.st)
        self.assertIn("settled 1", message)
        self.assertIn("outcome: true", (self.tmp / "due-bet.md").read_text())
        self.assertNotIn("outcome", (self.tmp / "later-bet.md").read_text())

    def test_pressing_s_with_nothing_due_says_so(self):
        settle_due(self.st)
        self.assertEqual(settle_due(self.st), "nothing is due")

    def test_a_source_that_cannot_be_read_is_reported_not_swallowed(self):
        self.note("broken", claim="x is at or above 1", settles=PAST,
                  reads="file:gone.json#x", test="gte 1")
        reload(self.st)
        message = settle_due(self.st)
        self.assertIn("could not be read", message)

    def test_the_pulse_is_recomputed_after_settling(self):
        self.assertEqual(len(self.st.pulse.settled), 0)
        settle_due(self.st)
        self.assertEqual(len(self.st.pulse.settled), 1)


class TheLook(unittest.TestCase):
    def test_every_key_in_the_footer_is_explained_in_the_overlay(self):
        explained = {k for k, _ in KEY_HELP}
        for key in ("j", "k", "enter", "/", "a", "d", "c", "t", "g", "s", "r", "q"):
            self.assertTrue(
                any(key in k for k in explained), f"{key} is in the footer but not in ?"
            )

    def test_the_footer_fits_a_normal_terminal(self):
        self.assertLessEqual(len(HELP), 120)

    def test_gold_is_defined_exactly_once_and_means_one_thing(self):
        self.assertIn("gold", theme.PAIRS)
        self.assertIn("Gold marks what needs you", theme.__doc__)


if __name__ == "__main__":
    unittest.main()
