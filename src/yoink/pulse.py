"""
The pulse.

Every note tool will tell you how many notes you have. None of them will tell
you how many of them are doing anything, because the answer is embarrassing and
nobody wants it on their own dashboard.

yoink puts it in the header.

## Alive and dead

A note is **alive** if it is connected or you came back to it. Specifically, if
any of these is true:

  - something links to it
  - it links to something that exists
  - you opened it in yoink after the day you saved it
  - it carries a claim that has not settled yet

A note is **dead** if none of them is. It is not deleted, not hidden and not
judged — it sits there exactly as you left it. It is simply counted, and the
count is the one number that tells you whether your second brain is a brain or
a landfill.

`yoink dead` lists them, oldest first. Most vaults have never seen this list.

## Overconfidence

Any note carrying `confidence:` on a claim that has since settled goes on a
scoreboard, graded with the Brier score — the same proper rule used for weather
forecasts since 1950, chosen because it is the only kind of grading where your
best strategy is to say what you actually believe.

    said 78%  ·  right 41%  ·  37 points overconfident

That gap is the point. It is computed from your own notes, it cannot be gamed by
writing more notes, and it is the only line in any note tool that can make you
feel something.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .claim import Claim, claims
from .links import Graph
from .note import Note, parse_stamp
from .vault import Vault

#: Opened within this many days of being saved does not count as coming back.
SAME_DAY = 1


def brier(p: float, outcome: bool) -> float:
    return (p - (1.0 if outcome else 0.0)) ** 2


@dataclass
class Life:
    note: Note
    alive: bool
    reasons: list[str]
    #: Days since it was saved. None when the note has no usable created date.
    age: int | None
    opens: int


@dataclass
class Pulse:
    vault: Vault
    graph: Graph
    lives: list[Life]
    claims: list[Claim]

    # ── the vault ────────────────────────────────────────────────────────────

    @property
    def total(self) -> int:
        return len(self.lives)

    @property
    def alive(self) -> list[Life]:
        return [l for l in self.lives if l.alive]

    @property
    def dead(self) -> list[Life]:
        return sorted(
            (l for l in self.lives if not l.alive),
            key=lambda l: (-(l.age or 0), l.note.slug),
        )

    @property
    def share_alive(self) -> float:
        return len(self.alive) / self.total if self.total else 0.0

    # ── the claims ───────────────────────────────────────────────────────────

    @property
    def open_claims(self) -> list[Claim]:
        return sorted((c for c in self.claims if not c.settled), key=lambda c: c.settles)

    @property
    def due(self) -> list[Claim]:
        return [c for c in self.open_claims if c.due]

    @property
    def settled(self) -> list[Claim]:
        return [c for c in self.claims if c.settled]

    @property
    def graded(self) -> list[Claim]:
        """Settled, and carrying a confidence — the ones that can be scored."""
        return [c for c in self.settled if c.confidence is not None]

    @property
    def hits(self) -> int:
        return sum(1 for c in self.settled if c.outcome)

    @property
    def hit_rate(self) -> float | None:
        return self.hits / len(self.settled) if self.settled else None

    @property
    def said(self) -> float | None:
        """Mean stated confidence, folded to the side taken."""
        g = self.graded
        if not g:
            return None
        return sum(max(c.confidence, 1 - c.confidence) for c in g) / len(g)

    @property
    def right(self) -> float | None:
        """How often the side taken was the right one."""
        g = [c for c in self.graded if c.confidence != 0.5]
        if not g:
            return None
        return sum(1 for c in g if (c.confidence > 0.5) == c.outcome) / len(g)

    @property
    def gap(self) -> float | None:
        """said − right. Positive is overconfidence, and it usually is."""
        s, r = self.said, self.right
        return None if s is None or r is None else s - r

    @property
    def brier(self) -> float | None:
        g = self.graded
        if not g:
            return None
        return sum(brier(c.confidence, bool(c.outcome)) for c in g) / len(g)

    # ── the one line ─────────────────────────────────────────────────────────

    def headline(self) -> str:
        """What sits in the header of the TUI, at all times."""
        bits = [f"{self.total} notes", f"{len(self.alive)} alive"]
        if self.dead:
            bits.append(f"{len(self.dead)} never opened again")
        if self.settled:
            bits.append(f"{len(self.settled)} claims settled")
            if self.gap is not None:
                bits.append(f"{self.gap * 100:+.0f} pts overconfident")
            elif self.hit_rate is not None:
                bits.append(f"hit {self.hit_rate * 100:.0f}%")
        if self.due:
            bits.append(f"{len(self.due)} due now")
        return "  ·  ".join(bits)


# ── building it ──────────────────────────────────────────────────────────────


def opens_of(vault: Vault) -> dict[str, list[datetime]]:
    """
    When each note was opened, from the ledger.

    Reading a note is the only thing yoink records about *you*, it is recorded
    locally in your own vault, and deleting `.yoink/` deletes it. Without it
    there is no way to tell a note you return to weekly from one you have not
    looked at since the day it was saved — which is the distinction the whole
    file is about.
    """
    from .ledger import Ledger

    out: dict[str, list[datetime]] = {}
    for e in Ledger(vault.state_dir / "ledger.jsonl").of("note.opened"):
        slug = str(e.body.get("slug", ""))
        when = parse_stamp(str(e.body.get("at", "")))
        if slug and when:
            out.setdefault(slug, []).append(when)
    return out


def take(vault: Vault, today: date | None = None) -> Pulse:
    today = today or date.today()
    graph = Graph.of(vault)
    opened = opens_of(vault)
    live_claims = {c.note.slug: c for c in claims(vault)}

    lives: list[Life] = []
    for n in vault:
        reasons: list[str] = []

        back = graph.back.get(n.slug, [])
        if back:
            reasons.append(f"{len(back)} link{'s' if len(back) > 1 else ''} in")
        if graph.out.get(n.slug):
            reasons.append(f"{len(graph.out[n.slug])} out")

        created = n.created
        age = (today - created.date()).days if created else None

        revisits = [
            t for t in opened.get(n.slug, [])
            if created is None or (t - created) > timedelta(days=SAME_DAY)
        ]
        if revisits:
            reasons.append(f"opened {len(revisits)}× since")

        c = live_claims.get(n.slug)
        if c is not None and not c.settled:
            reasons.append("claim still open")

        lives.append(Life(note=n, alive=bool(reasons), reasons=reasons, age=age,
                          opens=len(opened.get(n.slug, []))))

    return Pulse(vault=vault, graph=graph, lives=lives, claims=list(live_claims.values()))
