"""
A vault that already has a life.

`yoink demo` writes a small vault that looks like one somebody has actually
used for a few months: notes that link up, notes that link to nothing, claims
that came true, claims that did not, and a pile of things saved once and never
opened again — which is what a real second brain mostly is.

Two reasons it exists.

**So the tool works on first launch.** A note app opened on an empty folder
shows nothing and teaches nothing. Here `yoink demo && yoink` puts you straight
into a populated four-pane terminal.

**So every number in the README is reproducible.** The vault is generated from a
seed, the settled claims settle against files inside it, and no part of it
touches a network. `scripts/figures.py` regenerates every figure on the front
page from this vault, so a change to the scoring shows up as a diff.

Nothing here is real. The notes are written about the tool itself and about
publicly documented facts; the claims settle against small JSON files generated
alongside them. It is a demo, and `yoink demo` says so in the vault's own README.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path

from .capture import slugify
from .ledger import Ledger
from .note import Note, stamp
from .vault import Vault

SEED = 1994


class Rng:
    """mulberry32 again — same seed, same vault, on any machine."""

    def __init__(self, seed: int) -> None:
        self.s = seed & 0xFFFFFFFF

    def u32(self) -> int:
        self.s = (self.s + 0x6D2B79F5) & 0xFFFFFFFF
        z = self.s
        z = ((z ^ (z >> 15)) * (z | 1)) & 0xFFFFFFFF
        z ^= (z + ((z ^ (z >> 7)) * (z | 61)) & 0xFFFFFFFF) & 0xFFFFFFFF
        return (z ^ (z >> 14)) & 0xFFFFFFFF

    def f(self) -> float:
        return self.u32() / 0x100000000

    def pick(self, seq):
        return seq[self.u32() % len(seq)]

    def chance(self, p: float) -> bool:
        return self.f() < p


#: (title, tags, body, links) — the connected core of the vault.
CORE = [
    ("Second brains are write-only", ["method"],
     "Everyone measures how many notes they have. Nobody measures how many they read twice.\n\n"
     "A vault where you never return is a landfill with good typography. The only honest\n"
     "metric is the share of notes that something links to, or that you have opened since\n"
     "the day you saved them.\n\nSee [[the-dead-note-problem]] and [[linking-is-the-work]].",
     ["the-dead-note-problem", "linking-is-the-work"]),

    ("The dead note problem", ["method"],
     "A dead note is one nothing points at, that points nowhere, and that you have not\n"
     "opened since you saved it.\n\nIn most vaults this is a third of everything. It is not\n"
     "a moral failing — capture is supposed to be cheap. It is only a problem when the\n"
     "number is invisible, because then you believe the vault is working.\n\n"
     "Related: [[second-brains-are-write-only]]",
     ["second-brains-are-write-only"]),

    ("Linking is the work", ["method"],
     "Capture takes a second. Linking takes a minute and is the only part that produces\n"
     "anything.\n\nA note with no links is a bookmark. A note with two is the beginning of a\n"
     "thought. [[the-dead-note-problem]] is what happens when you only ever do the first part.\n\n"
     "The strongest link a note can have is to something that settled — see\n"
     "[[claims-need-a-date-and-a-number]].",
     ["the-dead-note-problem", "claims-need-a-date-and-a-number"]),

    ("Claims need a date and a number", ["method", "claims"],
     "\"This will be big\" cannot be graded. \"Block height is at or above 9,000,000 on\n"
     "1 October\" can.\n\nThe difference is not pedantry — it is the entire difference between\n"
     "a note that teaches you something later and one that quietly flatters you forever.\n\n"
     "yoink refuses the first kind. See [[proper-scoring-in-one-paragraph]].",
     ["proper-scoring-in-one-paragraph"]),

    ("Proper scoring in one paragraph", ["method", "claims"],
     "A scoring rule is proper when your best expected score comes from saying what you\n"
     "actually believe. Brier — (p − outcome)² — is the simplest one.\n\n"
     "0 is perfect, 0.25 is a coin, 1 is being certain and wrong. Saying 99% to look\n"
     "decisive costs you badly when it goes the other way, which is the point.\n\n"
     "Used by [[claims-need-a-date-and-a-number]].",
     ["claims-need-a-date-and-a-number"]),

    ("Plain files or it is not yours", ["method", "tools"],
     "If the notes live in a database you cannot read, you are renting your own memory.\n\n"
     "Markdown in a folder survives the tool that wrote it. That is the whole reason\n"
     "yoink writes what Obsidian already writes, rather than something better.\n\n"
     "It is also why [[second-brains-are-write-only]] is measurable at all: the evidence\n"
     "is sitting in files anybody can read.",
     ["second-brains-are-write-only"]),

    ("Robinhood Chain testnet", ["chain"],
     "A permissionless EVM L2 built on Arbitrum. Testnet is chain 46630, mainnet 4663.\n\n"
     "Useful here for one reason only: a block height is a number anyone can fetch, so it\n"
     "can settle a claim without anybody trusting me. See [[claims-need-a-date-and-a-number]].",
     ["claims-need-a-date-and-a-number"]),
]

#: Things saved once and never touched again. Every real vault is mostly this.
DEBRIS = [
    "curl trick for pretty-printing JSON",
    "that ffmpeg flag for stripping audio",
    "read later: a long essay about attention",
    "someone's thread about note-taking",
    "conference talk link, no notes taken",
    "a recipe I will not cook",
    "screenshot of a chart with no context",
    "half a thought about scheduling",
    "bookmark: another markdown editor",
    "quote I liked and cannot place",
    "TODO: look into that database thing",
    "paste of a stack trace from March",
    "list of podcast episodes",
    "link to a font I never bought",
    "idea for a side project, one line",
    "pricing page, saved during a trial",
    "a tweet about compound interest",
    "notes from a call, three bullets",
    "article about sleep, unread",
    "random API key format reference",
]

#: (claim, days from today, test, source key, confidence, the value that settles it)
CLAIMS = [
    ("testnet block height is at or above 9000000", -40, "gte 9000000", "block", 0.80, 9_412_998),
    ("gas price stays at or below 2 gwei", -31, "lte 2", "gas", 0.75, 3.4),
    ("the vault passes 40 notes", -22, "gte 40", "notes", 0.65, 44),
    ("dead notes fall below half the vault", -15, "lte 0.5", "dead_share", 0.70, 0.61),
    ("I open more than 10 notes this week", -9, "gt 10", "opens", 0.85, 7),
    ("testnet block height is at or above 12000000", 21, "gte 12000000", "block", 0.60, None),
    ("the vault reaches 100 notes", 45, "gte 100", "notes", 0.55, None),
]


def build(root: Path, today: date | None = None) -> Vault:
    """Write the demo vault. Refuses to touch a folder that already has notes."""
    today = today or date.today()
    rng = Rng(SEED)
    root = Path(root).expanduser()
    root.mkdir(parents=True, exist_ok=True)

    existing = [p for p in root.rglob("*.md")]
    if existing:
        raise FileExistsError(
            f"{root} already has {len(existing)} notes. "
            "yoink will not write a demo over a vault you are using"
        )

    (root / "README.md").write_text(
        "---\ntitle: This is a demo vault\ncreated: " + stamp() + "\ntags: [demo]\n---\n\n"
        "Generated by `yoink demo`. Every note here was written by the tool, and the\n"
        "claims settle against the JSON files in `data/`. Nothing in it is real, and\n"
        "nothing in it touched a network.\n\n"
        "Delete the folder and nothing is lost. `yoink demo --at <path>` writes another.\n",
        encoding="utf-8",
    )

    # the values the claims settle against, so settlement needs no network
    data = {"block": 9_412_998, "gas": 3.4, "notes": 44, "dead_share": 0.61, "opens": 7}
    (root / "data").mkdir(exist_ok=True)
    (root / "data" / "readings.json").write_text(json.dumps(data, indent=2), encoding="utf-8")

    ledger = Ledger(root / ".yoink" / "ledger.jsonl")
    written: list[Note] = []

    def write(title: str, tags: list[str], body: str, when: datetime, extra: dict | None = None) -> Note:
        stem = slugify(title)
        n = Note(
            path=root / f"{stem}.md",
            front={"id": when.strftime("%Y-%m-%d-%H%M%S"), "title": title,
                   "created": stamp(when), "tags": sorted(tags), **(extra or {})},
            body=body.rstrip() + "\n",
        )
        n.write()
        ledger.append("note.yoinked", slug=n.slug, title=title, source="demo",
                      words=n.words, at=stamp(when))
        written.append(n)
        return n

    # ── the connected core ──
    for i, (title, tags, body, _links) in enumerate(CORE):
        when = datetime.combine(today - timedelta(days=90 - i * 7), datetime.min.time()).replace(hour=9 + i)
        n = write(title, tags, body, when)
        # you came back to these — that is what makes them alive
        for k in range(1 + rng.u32() % 4):
            ledger.append("note.opened", slug=n.slug,
                          at=stamp(when + timedelta(days=3 + k * 6, hours=2)))

    # ── the debris ──
    for i, title in enumerate(DEBRIS):
        when = datetime.combine(today - timedelta(days=80 - i * 3), datetime.min.time()).replace(hour=(9 + i) % 23)
        body = f"{title}.\n\nSaved and never looked at again.\n"
        n = write(title, ["inbox"], body, when)
        # a few of them you did glance at, once, the same day. That does not count.
        if rng.chance(0.25):
            ledger.append("note.opened", slug=n.slug, at=stamp(when + timedelta(minutes=4)))

    # ── the claims ──
    for i, (text, offset, test, key, conf, reading) in enumerate(CLAIMS):
        when = datetime.combine(today - timedelta(days=60 - i * 6), datetime.min.time()).replace(hour=11)
        settles = today + timedelta(days=offset)
        title = text[0].upper() + text[1:]
        extra = {
            "claim": text,
            "settles": settles.isoformat(),
            "reads": f"file:data/readings.json#{key}",
            "test": test,
            "confidence": conf,
        }
        body = (
            f"A bet with a date on it.\n\n"
            f"Settles from `data/readings.json`, which is in this vault — so it can be\n"
            f"checked without trusting anybody. See [[claims-need-a-date-and-a-number]].\n"
        )
        n = write(title, ["claims", "chain" if key in ("block", "gas") else "vault"], body, when, extra)
        ledger.append("claim.made", slug=n.slug, claim=text, settles=settles.isoformat(),
                      confidence=conf, at=stamp(when))

    return Vault.open(root)


def settle_all(vault: Vault, today: date | None = None) -> int:
    """Settle everything already due, so the demo has a record on first launch."""
    from .claim import claims, settle

    ledger = Ledger(vault.state_dir / "ledger.jsonl")
    done = 0
    for cl in claims(vault):
        if cl.due and not cl.settled:
            try:
                s = settle(cl, vault.root, today=today)
            except Exception:
                # A source that cannot be read leaves the claim open. The demo
                # would rather show you an unsettled bet than invent an answer.
                continue
            ledger.append("claim.settled", slug=cl.note.slug, outcome=s.outcome,
                          reading=s.reading, read_from=s.where, confidence=cl.confidence)
            done += 1
    vault.scan()
    return done
