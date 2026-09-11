"""
The note.

One promise is tested harder than anything else here: **a file yoink writes back
is a file Obsidian still understands, and a file it did not need to touch comes
back byte-identical.** Everything else in the repository is built on that.
"""

from __future__ import annotations

import unittest
from datetime import datetime
from pathlib import Path

from yoink.note import Note, dump_front, load_front, parse_stamp, stamp, strip_code

from .helpers import VaultCase

SAMPLE = """---
id: 2026-09-11-143207
title: Robinhood Chain testnet hits 4M transactions
created: 2026-09-11T14:32:07
source: https://example.org/a
tags: [chain, robinhood]
confidence: 0.7
outcome: false
---

Body with a [[wikilink]] and a [[target|shown differently]] and #inline tags.

```python
# this is a comment, not a tag
x = "[[not-a-link]]"
```
"""


class Frontmatter(unittest.TestCase):
    def test_it_parses_the_shape_obsidian_writes(self):
        front, body = load_front(SAMPLE)
        self.assertEqual(front["title"], "Robinhood Chain testnet hits 4M transactions")
        self.assertEqual(front["tags"], ["chain", "robinhood"])
        self.assertEqual(front["confidence"], 0.7)
        self.assertIs(front["outcome"], False)
        self.assertTrue(body.lstrip().startswith("Body with"))

    def test_a_file_with_no_frontmatter_is_not_an_error(self):
        front, body = load_front("just some text\n")
        self.assertEqual(front, {})
        self.assertEqual(body, "just some text\n")

    def test_dump_then_load_is_the_same_data(self):
        front, _ = load_front(SAMPLE)
        again, _ = load_front(dump_front(front) + "\nbody\n")
        self.assertEqual(front, again)

    def test_a_dash_list_is_read_as_a_list(self):
        front, _ = load_front("---\ntags:\n  - one\n  - two\n---\nbody\n")
        self.assertEqual(front["tags"], ["one", "two"])

    def test_quotes_are_stripped_and_colons_inside_values_survive(self):
        front, _ = load_front('---\nsource: "https://x.org/a:b"\n---\n')
        self.assertEqual(front["source"], "https://x.org/a:b")


class Parsing(unittest.TestCase):
    def test_wikilinks_come_out_in_order_without_duplicates(self):
        n = Note(path=Path("x.md"), body="[[a]] [[b]] [[a]] [[c|shown]]")
        self.assertEqual(n.links, ["a", "b", "c"])

    def test_a_heading_is_not_a_tag_and_code_is_not_scanned(self):
        n = Note(path=Path("x.md"), body="# Heading\n\n#real tag\n\n```\n#fake\n```\n")
        self.assertEqual(n.tags, ["real"])

    def test_frontmatter_tags_and_inline_tags_are_one_list(self):
        n = Note(path=Path("x.md"), front={"tags": ["method"]}, body="also #chain here")
        self.assertEqual(n.tags, ["method", "chain"])

    def test_a_link_inside_a_fence_is_not_a_link(self):
        n = Note(path=Path("x.md"), body="```\n[[nope]]\n```\n[[yes]]")
        self.assertEqual(n.links, ["yes"])

    def test_strip_code_removes_only_fences(self):
        self.assertEqual(strip_code("a\n```\nb\n```\nc").split(), ["a", "c"])


class Stamps(unittest.TestCase):
    def test_a_stamp_round_trips(self):
        when = datetime(2026, 9, 11, 14, 32, 7)
        self.assertEqual(parse_stamp(stamp(when)), when)

    def test_a_bare_date_parses_and_junk_does_not(self):
        self.assertEqual(parse_stamp("2026-09-11").date().isoformat(), "2026-09-11")
        self.assertIsNone(parse_stamp("sometime next week"))


class OnDisk(VaultCase):
    def test_a_note_written_and_read_is_the_same_note(self):
        p = self.tmp / "a.md"
        p.write_text(SAMPLE, encoding="utf-8")
        n = Note.read(p)
        self.assertEqual(n.title, "Robinhood Chain testnet hits 4M transactions")
        self.assertEqual(n.slug, "a")
        self.assertIn("chain", n.tags)

    def test_writing_without_changing_anything_does_not_rewrite_the_content(self):
        p = self.tmp / "a.md"
        p.write_text(SAMPLE, encoding="utf-8")
        first = Note.read(p)
        first.write()
        second = Note.read(p)
        self.assertEqual(first.front, second.front)
        self.assertEqual(first.body, second.body)
        # and again — a file must not drift a line every time it is opened
        second.write()
        self.assertEqual(Note.read(p).text(), second.text())

    def test_set_changes_frontmatter_and_leaves_the_body_alone(self):
        n = self.note("a", body="the body stays\n\n[[b]]")
        n.set(outcome=True, reading=9412998).write()
        again = Note.read(n.path)
        self.assertIs(again.front["outcome"], True)
        self.assertEqual(again.front["reading"], 9412998)
        self.assertIn("the body stays", again.body)
        self.assertEqual(again.links, ["b"])

    def test_the_title_falls_back_to_a_heading_then_the_filename(self):
        a = Note(path=self.tmp / "from-heading.md", body="# A Heading\n")
        self.assertEqual(a.title, "A Heading")
        b = Note(path=self.tmp / "from-filename.md", body="no heading\n")
        self.assertEqual(b.title, "from-filename")


if __name__ == "__main__":
    unittest.main()
