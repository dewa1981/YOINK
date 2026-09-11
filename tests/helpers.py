"""
Shared scaffolding.

Every test in this suite writes into a temporary directory and reads it back.
Nothing here touches the network, your home directory, or a vault you are using
— `yoink doctor` on your own notes is a thing you should be able to run while
the suite is running.
"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from yoink.note import Note
from yoink.vault import Vault


class VaultCase(unittest.TestCase):
    """A test that gets a real vault on a real disk, and destroys it after."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="yoink-test-"))
        self.vault = Vault.open(self.tmp)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ── building ─────────────────────────────────────────────────────────────

    def note(self, slug: str, body: str = "", **front) -> Note:
        front.setdefault("title", slug.replace("-", " ").capitalize())
        n = Note(path=self.tmp / f"{slug}.md", front=front, body=body.strip() + "\n")
        n.write()
        self.vault.scan()
        return self.vault.by_slug[slug]

    def json(self, name: str, data: dict) -> Path:
        import json as _json

        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_json.dumps(data), encoding="utf-8")
        return p

    def rescan(self) -> Vault:
        return self.vault.scan()
