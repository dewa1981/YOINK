"""
The graph.

A vault is a graph whether anyone draws it or not: notes are nodes, wikilinks
are edges. The interesting facts about a second brain are all graph facts, and
almost none of them are visible while you are writing.

  - **Backlinks.** What points here. Obsidian shows these; the terminal should too.
  - **Orphans.** Notes nothing points at and which point nowhere. In a real
    vault this is usually a third of everything, and every one of them is
    something you saved and never connected to anything.
  - **Hubs.** The handful of notes that hold the rest together.
  - **Islands.** Groups that link to each other and to nothing else — a topic
    you worked on for a week and abandoned.

None of this is stored. It is recomputed from the files, every time.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .note import Note
from .vault import Vault


@dataclass
class Graph:
    vault: Vault
    #: slug → the slugs it points at, resolved. Dangling links are dropped here
    #: and reported separately by `Vault.dangling`.
    out: dict[str, list[str]]
    #: slug → the slugs that point at it
    back: dict[str, list[str]]

    @classmethod
    def of(cls, vault: Vault) -> "Graph":
        out: dict[str, list[str]] = {n.slug: [] for n in vault}
        back: dict[str, list[str]] = {n.slug: [] for n in vault}
        for n in vault:
            for target in n.links:
                hit = vault.resolve(target)
                if hit is None or hit.slug == n.slug:
                    continue
                if hit.slug not in out[n.slug]:
                    out[n.slug].append(hit.slug)
                if n.slug not in back[hit.slug]:
                    back[hit.slug].append(n.slug)
        return cls(vault=vault, out=out, back=back)

    # ── reads ────────────────────────────────────────────────────────────────

    def backlinks(self, note: Note) -> list[Note]:
        return [self.vault.by_slug[s] for s in self.back.get(note.slug, []) if s in self.vault.by_slug]

    def forward(self, note: Note) -> list[Note]:
        return [self.vault.by_slug[s] for s in self.out.get(note.slug, []) if s in self.vault.by_slug]

    def degree(self, slug: str) -> int:
        return len(self.out.get(slug, [])) + len(self.back.get(slug, []))

    def orphans(self) -> list[Note]:
        """Nothing points here and this points nowhere. Saved and forgotten."""
        return [n for n in self.vault if self.degree(n.slug) == 0]

    def hubs(self, limit: int = 10) -> list[tuple[Note, int]]:
        rows = [(n, self.degree(n.slug)) for n in self.vault if self.degree(n.slug) > 0]
        rows.sort(key=lambda r: (-r[1], r[0].slug))
        return rows[:limit]

    def neighbours(self, note: Note) -> list[Note]:
        seen = {s for s in self.out.get(note.slug, [])} | {s for s in self.back.get(note.slug, [])}
        return [self.vault.by_slug[s] for s in sorted(seen) if s in self.vault.by_slug]

    # ── structure ────────────────────────────────────────────────────────────

    def islands(self) -> list[list[Note]]:
        """
        Connected components, treating links as undirected, largest first.

        More than one island in a vault is normal. A hundred of them means the
        notes were never connected to anything, which is the failure mode this
        whole repository is built to make visible.
        """
        seen: set[str] = set()
        groups: list[list[Note]] = []
        for n in self.vault:
            if n.slug in seen:
                continue
            group, queue = [], deque([n.slug])
            seen.add(n.slug)
            while queue:
                s = queue.popleft()
                if s in self.vault.by_slug:
                    group.append(self.vault.by_slug[s])
                for nxt in self.out.get(s, []) + self.back.get(s, []):
                    if nxt not in seen:
                        seen.add(nxt)
                        queue.append(nxt)
            groups.append(sorted(group, key=lambda x: x.slug))
        groups.sort(key=lambda g: (-len(g), g[0].slug if g else ""))
        return groups

    def path(self, a: Note, b: Note) -> list[Note] | None:
        """The shortest hop from one note to another, or None if unconnected."""
        if a.slug == b.slug:
            return [a]
        prev: dict[str, str] = {}
        queue, seen = deque([a.slug]), {a.slug}
        while queue:
            s = queue.popleft()
            for nxt in self.out.get(s, []) + self.back.get(s, []):
                if nxt in seen:
                    continue
                seen.add(nxt)
                prev[nxt] = s
                if nxt == b.slug:
                    chain, cur = [b.slug], b.slug
                    while cur in prev:
                        cur = prev[cur]
                        chain.append(cur)
                    return [self.vault.by_slug[s] for s in reversed(chain) if s in self.vault.by_slug]
                queue.append(nxt)
        return None

    # ── drawing ──────────────────────────────────────────────────────────────

    def tree(self, note: Note, depth: int = 2, width: int = 6) -> list[str]:
        """
        The neighbourhood of one note, as lines.

        Not a force-directed picture — those are pretty and tell you nothing in
        a terminal. This answers the question you actually have in front of a
        note: what is next to this, and what is next to that.
        """
        lines = [f"{note.title}"]

        def walk(slug: str, level: int, prefix: str, seen: set[str]) -> None:
            if level > depth:
                return
            kids = [s for s in self.out.get(slug, []) if s not in seen][:width]
            backs = [s for s in self.back.get(slug, []) if s not in seen and s not in kids][:width]
            items = [("→", s) for s in kids] + [("←", s) for s in backs]
            for i, (arrow, s) in enumerate(items):
                last = i == len(items) - 1
                node = self.vault.by_slug.get(s)
                if node is None:
                    continue
                seen.add(s)
                lines.append(f"{prefix}{'└─' if last else '├─'}{arrow} {node.title}")
                walk(s, level + 1, prefix + ("   " if last else "│  "), seen)

        walk(note.slug, 1, "", {note.slug})
        return lines
