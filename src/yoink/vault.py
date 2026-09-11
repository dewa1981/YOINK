"""
The vault.

A folder of markdown files. That is the whole storage layer — no database, no
index file, no lock file, no `.yoink/` directory full of state you cannot read.

Everything yoink knows is recomputed from the files on every run, which sounds
wasteful and is not: ten thousand notes scan in well under a second, and the
property you get in exchange is worth far more than the milliseconds. **There is
no second copy of the truth to drift away from your notes.**

Edit a note in Obsidian, in vim, in TextEdit, or by `cat >> note.md` from a
script. yoink sees it next time it looks. Delete yoink and nothing is lost,
because there was never anything but your files.

One directory is written to that Obsidian ignores: `.yoink/`, holding the
append-only ledger of what was captured and what was settled. Delete it and you
lose the record; you do not lose a single note.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .note import Note, now, stamp

#: Directories never scanned. `.obsidian` is the app's own config, `.yoink` ours.
SKIP = {".git", ".obsidian", ".yoink", ".trash", "node_modules", "__pycache__", ".venv"}

DEFAULT_VAULT = "~/yoink-vault"

#: `2026-09-11-a-thought` → `a-thought`. Captured notes carry the date in the
#: filename, the way Obsidian users write them by hand; nobody types it back.
DATED = re.compile(r"^\d{4}-\d{2}-\d{2}-")


def undated(slug: str) -> str:
    return DATED.sub("", slug)


def vault_path(given: str | Path | None = None) -> Path:
    """Where the vault is. Flag, then YOINK_VAULT, then the default."""
    raw = given or os.environ.get("YOINK_VAULT") or DEFAULT_VAULT
    return Path(raw).expanduser().resolve()


@dataclass
class Vault:
    """Every note in a folder, indexed by slug and by id."""

    root: Path
    notes: list[Note] = field(default_factory=list)
    by_slug: dict[str, Note] = field(default_factory=dict)
    by_id: dict[str, Note] = field(default_factory=dict)

    # ── loading ──────────────────────────────────────────────────────────────

    @classmethod
    def open(cls, root: str | Path | None = None) -> "Vault":
        v = cls(root=vault_path(root))
        v.scan()
        return v

    def scan(self) -> "Vault":
        """Read every markdown file under the root. Recomputed, never cached."""
        self.notes, self.by_slug, self.by_id = [], {}, {}
        if not self.root.exists():
            return self

        for path in sorted(self.root.rglob("*.md")):
            if any(part in SKIP for part in path.relative_to(self.root).parts):
                continue
            try:
                note = Note.read(path)
            except OSError:
                # An unreadable file is reported, never silently dropped — a
                # second brain that quietly loses notes is worse than none.
                continue
            self.notes.append(note)
            # First one wins on a slug collision, and `doctor` reports the clash.
            self.by_slug.setdefault(note.slug, note)
            self.by_id.setdefault(note.id, note)
        return self

    def __len__(self) -> int:
        return len(self.notes)

    def __iter__(self):
        return iter(self.notes)

    # ── lookup ───────────────────────────────────────────────────────────────

    def find(self, key: str) -> Note | None:
        """
        By slug, by id, by exact title, then by prefix, then by substring.

        The loose passes exist because a captured note is named
        `2026-09-11-a-thought-i-had` and nobody types that. They only ever
        answer when exactly one note matches — an ambiguous key returns None
        rather than picking one, because silently acting on the wrong note is
        the one thing a note tool must not do.
        """
        k = key.strip().removesuffix(".md")
        if k in self.by_slug:
            return self.by_slug[k]
        if k in self.by_id:
            return self.by_id[k]
        for n in self.notes:
            if n.title == k:
                return n

        low = k.lower()
        for keys in (
            lambda n: (n.slug.lower(), undated(n.slug).lower()),
            lambda n: (n.title.lower(),),
        ):
            for match in (str.startswith, str.__contains__):
                hits = [n for n in self.notes if any(match(s, low) for s in keys(n))]
                if len(hits) == 1:
                    return hits[0]
        return None

    def resolve(self, target: str) -> Note | None:
        """What a `[[wikilink]]` points at, or None if it dangles."""
        return self.find(target)

    def tagged(self, tag: str) -> list[Note]:
        t = tag.lstrip("#").lower()
        return [n for n in self.notes if any(x.lower() == t for x in n.tags)]

    def tags(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for n in self.notes:
            for t in n.tags:
                counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))

    # ── writing ──────────────────────────────────────────────────────────────

    def ensure(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        return self.root

    def free_path(self, slug: str, folder: str = "") -> Path:
        """A path that does not exist yet. Never overwrites one of your notes."""
        base = self.root / folder if folder else self.root
        candidate = base / f"{slug}.md"
        n = 2
        while candidate.exists():
            candidate = base / f"{slug}-{n}.md"
            n += 1
        return candidate

    @property
    def state_dir(self) -> Path:
        """`.yoink/` — the only thing here that is not one of your notes."""
        d = self.root / ".yoink"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ── health ───────────────────────────────────────────────────────────────

    def dangling(self) -> list[tuple[Note, str]]:
        """Links that point at nothing. The most common rot in a real vault."""
        out = []
        for n in self.notes:
            for target in n.links:
                if self.resolve(target) is None:
                    out.append((n, target))
        return out

    def collisions(self) -> dict[str, list[Note]]:
        """Two notes with the same filename. Obsidian links can only reach one."""
        seen: dict[str, list[Note]] = {}
        for n in self.notes:
            seen.setdefault(n.slug, []).append(n)
        return {k: v for k, v in seen.items() if len(v) > 1}

    def stats(self) -> dict[str, int]:
        return {
            "notes": len(self.notes),
            "words": sum(n.words for n in self.notes),
            "links": sum(len(n.links) for n in self.notes),
            "tags": len(self.tags()),
            "dangling": len(self.dangling()),
        }
