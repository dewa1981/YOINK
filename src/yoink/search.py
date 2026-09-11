"""
Search.

No index, no daemon, no `.db`. Every query reads the vault and scores it, which
is fast enough to feel instant at ten thousand notes and has the one property
that matters: **it can never be stale.** An index is a second copy of the truth,
and a second copy of the truth is the thing this repository keeps refusing to
build.

Scoring is deliberately simple and entirely explainable — every hit can say why
it ranked where it did:

    title exact          1000
    title word           300 each
    slug word            200 each
    tag word             150 each
    body word            10 each, capped
    all terms present    ×2

The cap on body hits stops one enormous note from dominating a search because
it happens to say a word forty times.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .note import Note, strip_code
from .vault import Vault

WORD = re.compile(r"[\w/-]+")

BODY_CAP = 8


def words(s: str) -> list[str]:
    return [w.lower() for w in WORD.findall(s)]


@dataclass
class Hit:
    note: Note
    score: int
    #: The reasons it scored, best first. Printed by `yoink search --why`.
    why: list[str]
    #: The line the first body match sits on, for the result list.
    line: str

    @property
    def title(self) -> str:
        return self.note.title


def search(vault: Vault, query: str, limit: int = 40) -> list[Hit]:
    terms = words(query)
    if not terms:
        return []

    hits: list[Hit] = []
    for n in vault:
        score, why = 0, []

        title_l = n.title.lower()
        if title_l == query.strip().lower():
            score += 1000
            why.append("exact title")

        tw = set(words(n.title))
        got_title = [t for t in terms if t in tw]
        if got_title:
            score += 300 * len(got_title)
            why.append(f"title: {', '.join(got_title)}")

        sw = set(words(n.slug))
        got_slug = [t for t in terms if t in sw and t not in tw]
        if got_slug:
            score += 200 * len(got_slug)
            why.append(f"filename: {', '.join(got_slug)}")

        tags = {t.lower() for t in n.tags}
        got_tags = [t for t in terms if any(t in tag for tag in tags)]
        if got_tags:
            score += 150 * len(got_tags)
            why.append(f"tag: {', '.join(got_tags)}")

        body = strip_code(n.body)
        bw = words(body)
        counts = {t: min(BODY_CAP, bw.count(t)) for t in terms}
        body_hits = sum(counts.values())
        if body_hits:
            score += 10 * body_hits
            why.append(f"body ×{body_hits}")

        if score == 0:
            continue

        present = sum(1 for t in terms if t in tw or t in sw or counts.get(t) or any(t in x for x in tags))
        if len(terms) > 1 and present == len(terms):
            score *= 2
            why.append("all terms")

        hits.append(Hit(note=n, score=score, why=why, line=_context(body, terms)))

    hits.sort(key=lambda h: (-h.score, h.note.slug))
    return hits[:limit]


def _context(body: str, terms: list[str]) -> str:
    """The first line containing any term, trimmed. Empty if the match was metadata."""
    for raw in body.splitlines():
        low = raw.lower()
        if any(t in low for t in terms):
            line = " ".join(raw.split())
            return line[:120] + ("…" if len(line) > 120 else "")
    return ""


def grep(vault: Vault, pattern: str, flags: int = re.I) -> list[tuple[Note, int, str]]:
    """Literal regex over bodies: (note, line number, line). For when you know."""
    rx = re.compile(pattern, flags)
    out = []
    for n in vault:
        for i, line in enumerate(n.body.splitlines(), 1):
            if rx.search(line):
                out.append((n, i, " ".join(line.split())))
    return out
