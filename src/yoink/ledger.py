"""
The ledger.

`<vault>/.yoink/ledger.jsonl` — append-only, one JSON object per line, each
hashed over the one before it.

    hash_n = sha256( seq | at | kind | body | hash_{n-1} )

It holds four kinds of record, and **none of them is a note**. Your notes are
markdown files and stay markdown files; this is only the history of what
happened to them:

    note.yoinked   something was captured, and from where
    note.opened    you read a note, and when
    claim.made     a note became a bet with a date on it
    claim.settled  the bet was read from its source and answered

Delete the whole `.yoink/` directory and you lose the history. You do not lose a
single note. That asymmetry is deliberate: the notes are yours and portable, the
bookkeeping is yoink's and disposable.

## Why hash it at all

Because the pulse makes a claim about *you* — that you said 78% and were right
41% of the time — and a scoreboard you can quietly edit is not a scoreboard.
Change one confidence after a bad outcome and `yoink doctor` names the line.

What this is not: proof of when anything happened. Whoever holds the file can
rewrite it end to end. It makes a *single* edit obvious, which is the thing that
actually happens.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from .note import stamp

GENESIS = "0" * 64

KINDS = ("note.yoinked", "note.opened", "claim.made", "claim.settled", "note")


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def digest(seq: int, at: str, kind: str, body: dict[str, Any], prev: str) -> str:
    payload = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return sha256("|".join([str(seq), at, kind, payload, prev]))


@dataclass(frozen=True)
class Entry:
    seq: int
    at: str
    kind: str
    body: dict[str, Any]
    prev: str
    hash: str

    def line(self) -> str:
        return json.dumps(
            {"seq": self.seq, "at": self.at, "kind": self.kind,
             "body": self.body, "prev": self.prev, "hash": self.hash},
            separators=(",", ":"), sort_keys=True,
        )


class Ledger:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.entries: list[Entry] = list(read(self.path))

    @property
    def head(self) -> str:
        return self.entries[-1].hash if self.entries else GENESIS

    def __len__(self) -> int:
        return len(self.entries)

    def of(self, kind: str) -> list[Entry]:
        return [e for e in self.entries if e.kind == kind]

    def append(self, kind: str, **body: Any) -> Entry:
        if kind not in KINDS:
            raise ValueError(f"unknown record kind {kind!r}. Known: {', '.join(KINDS)}")
        at = stamp()
        seq, prev = len(self.entries), self.head
        e = Entry(seq=seq, at=at, kind=kind, body=body, prev=prev,
                  hash=digest(seq, at, kind, body, prev))
        self.entries.append(e)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(e.line() + "\n")
        return e


def read(path: str | Path) -> Iterator[Entry]:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
            yield Entry(seq=d["seq"], at=d["at"], kind=d["kind"],
                        body=d["body"], prev=d["prev"], hash=d["hash"])
        except (json.JSONDecodeError, KeyError):
            # A corrupt line is not skipped silently — `verify` will name it.
            continue


@dataclass(frozen=True)
class Verdict:
    ok: bool
    lines: int
    head: str
    broke_at: int | None = None
    reason: str | None = None


def verify(path: str | Path) -> Verdict:
    p = Path(path)
    if not p.exists():
        return Verdict(True, 0, GENESIS, None, "no ledger yet")

    prev, expected, n = GENESIS, 0, 0
    for raw in p.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        n += 1
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            return Verdict(False, n, prev, expected, "line is not JSON")
        if d.get("seq") != expected:
            return Verdict(False, n, prev, d.get("seq"), f"sequence jumped: expected {expected}")
        if d.get("prev") != prev:
            return Verdict(False, n, prev, d["seq"], "prev hash does not match the line before it")
        if d.get("hash") != digest(d["seq"], d["at"], d["kind"], d["body"], d["prev"]):
            return Verdict(False, n, prev, d["seq"], "this line has been edited since it was written")
        prev, expected = d["hash"], expected + 1
    return Verdict(True, n, prev)
