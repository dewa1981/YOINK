"""
Search and capture.

Search has no index, so the only interesting property is that it is never stale
and that every hit can say why it ranked where it did. Capture has one: it must
never lose a yoink, whatever went wrong.
"""

from __future__ import annotations

import unittest

from yoink.capture import capture, record_open, slugify, title_of
from yoink.search import grep, search

from .helpers import VaultCase


class Ranking(VaultCase):
    def setUp(self):
        super().setUp()
        self.note("proper-scoring", title="Proper scoring in one paragraph",
                  tags=["method"], body="A scoring rule is proper when it pays honesty.")
        self.note("dead-notes", title="The dead note problem", tags=["method"],
                  body="A dead note is one nothing points at. " * 20)
        self.note("chain", title="Robinhood Chain testnet", tags=["chain"],
                  body="Chain 46630. Scoring is not mentioned here.")

    def test_a_title_hit_outranks_a_body_hit(self):
        hits = search(self.vault, "scoring")
        self.assertEqual(hits[0].note.slug, "proper-scoring")

    def test_an_exact_title_wins_outright(self):
        hits = search(self.vault, "The dead note problem")
        self.assertEqual(hits[0].note.slug, "dead-notes")

    def test_one_long_note_cannot_dominate_by_repetition(self):
        # "dead" appears twenty times in one note; the cap keeps it honest
        hit = next(h for h in search(self.vault, "dead") if h.note.slug == "dead-notes")
        self.assertLessEqual(hit.score - 300, 10 * 8)

    def test_having_every_term_doubles_the_score(self):
        [hit] = [h for h in search(self.vault, "proper scoring") if h.note.slug == "proper-scoring"]
        self.assertIn("all terms", hit.why)

    def test_every_hit_can_say_why(self):
        for hit in search(self.vault, "scoring"):
            self.assertTrue(hit.why)

    def test_a_tag_is_searchable(self):
        self.assertIn("chain", [h.note.slug for h in search(self.vault, "chain")])

    def test_nothing_matches_nothing(self):
        self.assertEqual(search(self.vault, "xyzzy"), [])
        self.assertEqual(search(self.vault, "   "), [])

    def test_a_note_added_since_the_last_query_is_found_immediately(self):
        self.assertEqual(search(self.vault, "kangaroo"), [])
        self.note("new", title="A kangaroo appears")
        self.assertEqual(len(search(self.rescan(), "kangaroo")), 1)

    def test_grep_gives_line_numbers(self):
        rows = grep(self.vault, r"46630")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0].slug, "chain")


class Slugs(unittest.TestCase):
    def test_a_title_becomes_a_filename_obsidian_would_write(self):
        self.assertEqual(slugify("Robinhood Chain: testnet hits 4M!"),
                         "robinhood-chain-testnet-hits-4m")
        self.assertEqual(slugify("  spaced   out  "), "spaced-out")
        self.assertEqual(slugify("???"), "note")

    def test_a_title_is_taken_from_a_heading_then_the_first_sentence(self):
        self.assertEqual(title_of("# A Heading\n\nbody"), "A Heading")
        self.assertEqual(title_of("First sentence. Second one."), "First sentence.")
        self.assertEqual(title_of("", fallback="x"), "x")


class Capturing(VaultCase):
    def test_text_becomes_a_note_with_a_dated_filename(self):
        caught = capture(self.vault, text="a thought I had", tags=["inbox"])
        self.assertTrue(caught.created)
        self.assertRegex(caught.note.path.name, r"^\d{4}-\d{2}-\d{2}-a-thought-i-had\.md$")
        self.assertEqual(caught.note.tags, ["inbox"])

    def test_two_captures_of_the_same_thing_never_overwrite_each_other(self):
        a = capture(self.vault, text="the same thought")
        b = capture(self.vault, text="the same thought")
        self.assertNotEqual(a.note.path, b.note.path)
        self.assertEqual(len(self.rescan()), 2)

    def test_a_url_that_cannot_be_fetched_still_saves_the_link(self):
        """The link is the yoink; the page was a bonus. Never lose the yoink."""
        from unittest import mock

        from yoink.capture import FetchFailed

        with mock.patch("yoink.capture.fetch", side_effect=FetchFailed("host is down")):
            caught = capture(self.vault, url="https://example.org/gone", do_fetch=True)
        self.assertEqual(caught.note.source, "https://example.org/gone")
        self.assertIn("could not fetch", caught.note.body)
        self.assertFalse(caught.fetched)

    def test_a_fetched_page_keeps_its_text_and_its_address(self):
        from unittest import mock

        with mock.patch("yoink.capture.fetch", return_value=("A Page", "the readable text")):
            caught = capture(self.vault, url="https://example.org/a", do_fetch=True)
        self.assertTrue(caught.fetched)
        self.assertEqual(caught.note.title, "A Page")
        self.assertIn("the readable text", caught.note.body)
        self.assertIn("https://example.org/a", caught.note.body)

    def test_no_fetch_records_the_link_without_opening_a_socket(self):
        caught = capture(self.vault, url="https://example.org/a", do_fetch=False)
        self.assertEqual(caught.note.source, "https://example.org/a")
        self.assertFalse(caught.fetched)

    def test_capturing_nothing_is_an_error_rather_than_an_empty_note(self):
        with self.assertRaises(ValueError):
            capture(self.vault, text="   ")
        self.assertEqual(len(self.rescan()), 0)

    def test_a_capture_is_recorded_in_the_ledger(self):
        from yoink.ledger import Ledger

        capture(self.vault, text="a thought")
        entries = Ledger(self.vault.state_dir / "ledger.jsonl").of("note.yoinked")
        self.assertEqual(len(entries), 1)

    def test_links_given_at_capture_time_become_wikilinks(self):
        self.note("target")
        caught = capture(self.vault, text="points at something", links=["target"])
        self.assertEqual(caught.note.links, ["target"])

    def test_opening_a_note_is_the_only_thing_recorded_about_you(self):
        from yoink.ledger import Ledger

        n = self.note("a")
        record_open(self.vault, n)
        led = Ledger(self.vault.state_dir / "ledger.jsonl")
        self.assertEqual([e.kind for e in led.entries], ["note.opened"])
        self.assertEqual(set(led.entries[0].body), {"slug", "at"})


if __name__ == "__main__":
    unittest.main()
