"""
Claims.

This is the part that makes yoink different from every other note tool, and it
is four extra lines of frontmatter:

    ---
    title: Robinhood Chain testnet clears 10M transactions
    claim: tx count is at or above 10000000
    settles: 2026-10-01
    reads: chain:robinhood-testnet/txcount
    test: gte 10000000
    confidence: 0.7
    ---

A note with those fields is no longer a note. It is a **bet with a date on it.**

When the date arrives, `yoink settle` reads the source, applies the test, and
writes the answer back into the note's own frontmatter:

    outcome: false
    reading: 8412998
    settled: 2026-10-01T09:14:22

Your vault now contains not only what you thought, but what happened — attached
to the thought, in the same file, in plain text, forever.

Two rules, and both are refusals rather than warnings, because a claim you can
edit afterwards is not a claim:

  - **a claim cannot be added to a note whose date has already passed.** You
    cannot bet on yesterday's race.
  - **a settled claim cannot be settled again.** No settling, looking, and
    settling differently.

## Sources

`reads:` says where the answer comes from. It is deliberately not called
`source:` — that field already means "where this note came from" in every
Obsidian vault on earth, and a clipping's URL is not the thing that settles a
bet about it.

Four kinds, and every one of them must be readable by somebody who was not
there:

    file:path/to/data.json#key.path      a local file
    csv:bars.csv#close@2026-10-01        a column on a date
    chain:<network>/<metric>             a public chain, read over JSON-RPC
    manual:<url>                         you read it and typed the number in

`manual:` is not a loophole — it records the URL and the number you read, so the
settlement can be argued with later. What it will not let you do is settle
without writing down where you got it.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .note import Note, parse_stamp, stamp

TEST = re.compile(r"^(gte|lte|gt|lt|eq|neq)\s+(-?[\d.]+)$|^between\s+(-?[\d.]+)\s+(-?[\d.]+)$")

#: Words that make a claim unsettleable. Borrowed from every bad prediction ever.
VAGUE = (
    "soon", "significant", "significantly", "meaningful", "meaningfully",
    "major", "substantial", "roughly", "around", "probably", "likely",
    "some", "many", "better", "worse", "moon", "huge",
)


class NotAClaim(Exception):
    """The note cannot carry this claim, and the message says which rule."""


@dataclass(frozen=True)
class Claim:
    note: Note
    text: str
    settles: date
    source: str
    test: str
    confidence: float | None

    @property
    def settled(self) -> bool:
        return self.note.front.get("outcome") is not None

    @property
    def outcome(self) -> bool | None:
        o = self.note.front.get("outcome")
        return None if o is None else bool(o)

    @property
    def reading(self) -> Any:
        return self.note.front.get("reading")

    @property
    def due(self) -> bool:
        return not self.settled and self.settles <= date.today()

    @property
    def days_left(self) -> int:
        return (self.settles - date.today()).days


# ── reading a claim off a note ───────────────────────────────────────────────


def as_claim(note: Note) -> Claim | None:
    """The claim on this note, or None if it is just a note."""
    text = note.front.get("claim")
    if not text:
        return None
    when = _as_date(note.front.get("settles"))
    if when is None:
        return None
    conf = note.front.get("confidence")
    return Claim(
        note=note,
        text=str(text),
        settles=when,
        # `source:` is accepted as an older spelling, but only on a note that is
        # already a claim — a plain clipping's `source:` URL never becomes one.
        source=str(note.front.get("reads") or note.front.get("source") or ""),
        test=str(note.front.get("test") or ""),
        confidence=float(conf) if isinstance(conf, (int, float)) else None,
    )


def claims(vault) -> list[Claim]:
    out = [as_claim(n) for n in vault]
    return [c for c in out if c is not None]


def _as_date(value: Any) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if not value:
        return None
    s = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    dt = parse_stamp(s)
    return dt.date() if dt else None


# ── making one ───────────────────────────────────────────────────────────────


def check(text: str, settles: str, source: str, test: str, today: date | None = None) -> date:
    """Refuse anything that cannot be settled, and say which part is missing."""
    today = today or date.today()

    when = _as_date(settles)
    if when is None:
        raise NotAClaim(f"{settles!r} is not a date. A claim without one can never be settled")
    if when <= today:
        raise NotAClaim(f"{when} is not in the future. You cannot bet on yesterday's race")

    if not source.strip():
        raise NotAClaim("no source. Where would the answer come from?")
    if ":" not in source:
        raise NotAClaim(
            f"{source!r} is not a source. Use file:, csv:, chain: or manual:<url>"
        )

    if not TEST.match(test.strip()):
        raise NotAClaim(
            f"{test!r} is not a test. Use one of: gte 10, lte 3.5, gt 0, eq 1, between 2 4"
        )

    low = f" {text.lower()} "
    for word in VAGUE:
        if f" {word} " in low:
            raise NotAClaim(
                f'"{word}" cannot be settled by reading a number. '
                "Say what number, and which way"
            )
    return when


def attach(note: Note, text: str, settles: str, source: str, test: str,
           confidence: float | None = None, today: date | None = None) -> Note:
    """Turn a note into a claim. Refuses if the note already carries a settled one."""
    if note.front.get("outcome") is not None:
        raise NotAClaim("this note is already settled; a settled claim cannot be rewritten")

    when = check(text, settles, source, test, today)
    if confidence is not None and not 0.0 < confidence < 1.0:
        raise NotAClaim(f"confidence {confidence} is not a probability strictly between 0 and 1")

    note.set(claim=text, settles=when.isoformat(), reads=source, test=test)
    if confidence is not None:
        note.set(confidence=round(confidence, 4))
    return note


# ── applying the test ────────────────────────────────────────────────────────


def apply_test(test: str, reading: float) -> bool:
    m = TEST.match(test.strip())
    if not m:
        raise NotAClaim(f"{test!r} is not a test")
    op, a, lo, hi = m.groups()
    if op:
        x = float(a)
        return {
            "gte": reading >= x, "lte": reading <= x,
            "gt": reading > x, "lt": reading < x,
            "eq": reading == x, "neq": reading != x,
        }[op]
    return float(lo) <= reading <= float(hi)


# ── reading a source ─────────────────────────────────────────────────────────


def read_source(source: str, root: Path, manual: float | None = None) -> tuple[float, str]:
    """
    Turn a source into (reading, where it came from).

    Raises rather than guessing. A settlement built on a value nobody can find
    again is worse than no settlement.
    """
    kind, _, rest = source.partition(":")
    kind = kind.strip().lower()

    if kind == "manual":
        if manual is None:
            raise NotAClaim(f"source {source} needs --value: nobody but you can read it")
        return float(manual), f"{source} (read by hand)"

    if kind == "file":
        path, _, key = rest.partition("#")
        data = json.loads((root / path).read_text(encoding="utf-8"))
        cur: Any = data
        for part in [p for p in key.split(".") if p]:
            cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        return float(cur), f"{path}#{key}"

    if kind == "csv":
        spec, _, at = rest.partition("@")
        path, _, column = spec.partition("#")
        lines = (root / path).read_text(encoding="utf-8").splitlines()
        header = [h.strip() for h in lines[0].split(",")]
        if column not in header:
            raise NotAClaim(f'{path} has no "{column}" column. Found: {", ".join(header)}')
        ci, di = header.index(column), 0
        for line in lines[1:]:
            cells = [c.strip() for c in line.split(",")]
            if not at or cells[di] == at:
                return float(cells[ci]), f"{path}#{column}" + (f"@{at}" if at else "")
        raise NotAClaim(f"{path} has no row for {at}")

    if kind == "chain":
        from .chain import read_metric

        return read_metric(rest)

    raise NotAClaim(f"unknown source kind {kind!r}. Use file:, csv:, chain: or manual:")


# ── settling ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Settlement:
    claim: Claim
    outcome: bool
    reading: float
    where: str
    at: str


def settle(claim: Claim, root: Path, manual: float | None = None,
           today: date | None = None) -> Settlement:
    """Read the source, apply the test, write the answer into the note itself."""
    if claim.settled:
        raise NotAClaim(f"{claim.note.slug} is already settled; settling twice is how a record gets flattering")
    if claim.settles > (today or date.today()):
        raise NotAClaim(f"{claim.note.slug} settles on {claim.settles}, which has not happened yet")

    reading, where = read_source(claim.source, root, manual)
    outcome = apply_test(claim.test, reading)
    at = stamp()
    # A block height written into a note should read 9412998, not 9412998.0 —
    # the note is going to be read by a person in Obsidian, not only by us.
    if float(reading).is_integer() and abs(reading) < 1e15:
        reading = int(reading)

    claim.note.set(outcome=outcome, reading=reading, settled=at, read_from=where)
    claim.note.write()
    return Settlement(claim=claim, outcome=outcome, reading=reading, where=where, at=at)
