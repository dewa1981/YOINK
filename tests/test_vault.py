"""
The vault and the graph.

The vault has no index, which means there is nothing to go stale — and the test
for that is blunt: change a file behind yoink's back and it must already know.
"""

from __future__ import annotations

import os
import unittest

from yoink.links import Graph
from yoink.note import Note
from yoink.vault import Vault, undated, vault_path

from .helpers import VaultCase


class Scanning(VaultCase):
    def test_a_note_edited_by_something_else_is_seen_on_the_next_scan(self):
        self.note("a", body="first")
        (self.tmp / "a.md").write_text("---\ntitle: A\n---\n\nsecond\n", encoding="utf-8")
        self.assertIn("second", self.rescan().by_slug["a"].body)

    def test_a_note_written_by_hand_with_no_frontmatter_still_counts(self):
        (self.tmp / "hand.md").write_text("just a thought\n", encoding="utf-8")
        self.assertIn("hand", self.rescan().by_slug)

    def test_dot_directories_are_never_scanned(self):
        for folder in (".obsidian", ".yoink", ".git"):
            (self.tmp / folder).mkdir()
            (self.tmp / folder / "config.md").write_text("x\n", encoding="utf-8")
        self.note("real")
        self.assertEqual([n.slug for n in self.rescan()], ["real"])

    def test_subfolders_are_scanned(self):
        (self.tmp / "inbox").mkdir()
        (self.tmp / "inbox" / "deep.md").write_text("x\n", encoding="utf-8")
        self.assertIn("deep", self.rescan().by_slug)

    def test_free_path_never_returns_a_path_that_exists(self):
        self.note("taken")
        self.assertEqual(self.vault.free_path("taken").name, "taken-2.md")
        self.note("taken-2")
        self.assertEqual(self.vault.free_path("taken").name, "taken-3.md")


class Finding(VaultCase):
    def setUp(self):
        super().setUp()
        self.note("2026-09-11-a-thought-i-had", title="A thought I had")
        self.note("proper-scoring", title="Proper scoring in one paragraph")
        self.note("plain-files", title="Plain files")

    def test_the_exact_slug_wins(self):
        self.assertEqual(self.vault.find("plain-files").slug, "plain-files")

    def test_a_captured_note_is_found_without_typing_the_date(self):
        self.assertEqual(self.vault.find("a-thought").slug, "2026-09-11-a-thought-i-had")

    def test_an_exact_title_is_found(self):
        self.assertEqual(self.vault.find("Proper scoring in one paragraph").slug, "proper-scoring")

    def test_an_ambiguous_key_finds_nothing_rather_than_guessing(self):
        self.note("plain-files-two", title="Plain files two")
        self.rescan()
        self.assertIsNone(self.vault.find("plain"))

    def test_undated_strips_only_a_leading_date(self):
        self.assertEqual(undated("2026-09-11-x"), "x")
        self.assertEqual(undated("notes-2026-09-11"), "notes-2026-09-11")


class WhereTheVaultIs(unittest.TestCase):
    def test_the_flag_beats_the_environment_beats_the_default(self):
        old = os.environ.get("YOINK_VAULT")
        try:
            os.environ["YOINK_VAULT"] = "/tmp/from-env"
            self.assertEqual(vault_path("/tmp/from-flag").name, "from-flag")
            self.assertEqual(vault_path().name, "from-env")
            del os.environ["YOINK_VAULT"]
            self.assertEqual(vault_path().name, "yoink-vault")
        finally:
            if old is None:
                os.environ.pop("YOINK_VAULT", None)
            else:
                os.environ["YOINK_VAULT"] = old


class Health(VaultCase):
    def test_a_link_to_nothing_is_reported(self):
        self.note("a", body="[[b]] and [[ghost]]")
        self.note("b")
        dangling = self.rescan().dangling()
        self.assertEqual([t for _, t in dangling], ["ghost"])

    def test_two_files_with_the_same_name_are_reported(self):
        self.note("a")
        (self.tmp / "sub").mkdir()
        Note(path=self.tmp / "sub" / "a.md", front={"title": "Other A"}, body="x\n").write()
        self.assertIn("a", self.rescan().collisions())

    def test_tags_are_counted_across_the_vault(self):
        self.note("a", tags=["method"])
        self.note("b", tags=["method", "chain"])
        self.assertEqual(self.rescan().tags(), {"method": 2, "chain": 1})


class TheGraph(VaultCase):
    def setUp(self):
        super().setUp()
        self.note("a", body="[[b]]")
        self.note("b", body="[[c]]")
        self.note("c")
        self.note("lonely")
        self.rescan()
        self.g = Graph.of(self.vault)

    def test_backlinks_are_the_reverse_of_links(self):
        self.assertEqual([n.slug for n in self.g.backlinks(self.vault.by_slug["b"])], ["a"])
        self.assertEqual([n.slug for n in self.g.forward(self.vault.by_slug["b"])], ["c"])

    def test_a_note_connected_to_nothing_is_an_orphan(self):
        self.assertEqual([n.slug for n in self.g.orphans()], ["lonely"])

    def test_a_link_to_a_note_that_does_not_exist_is_not_an_edge(self):
        self.note("d", body="[[nowhere]]")
        g = Graph.of(self.rescan())
        self.assertEqual(g.out["d"], [])
        self.assertEqual(g.degree("d"), 0)

    def test_a_note_linking_to_itself_is_not_connected_to_anything(self):
        self.note("self", body="[[self]]")
        g = Graph.of(self.rescan())
        self.assertEqual(g.degree("self"), 0)

    def test_islands_are_largest_first_and_cover_every_note(self):
        groups = self.g.islands()
        self.assertEqual([len(x) for x in groups], [3, 1])
        self.assertEqual(sum(len(x) for x in groups), len(self.vault))

    def test_the_path_between_two_notes_is_the_short_one(self):
        path = self.g.path(self.vault.by_slug["a"], self.vault.by_slug["c"])
        self.assertEqual([n.slug for n in path], ["a", "b", "c"])

    def test_there_is_no_path_to_an_unconnected_note(self):
        self.assertIsNone(self.g.path(self.vault.by_slug["a"], self.vault.by_slug["lonely"]))

    def test_the_tree_names_the_note_then_its_neighbourhood(self):
        lines = self.g.tree(self.vault.by_slug["a"], depth=2)
        self.assertTrue(lines[0].startswith("A"))
        self.assertTrue(any("B" in l for l in lines[1:]))


if __name__ == "__main__":
    unittest.main()
