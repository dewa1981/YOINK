"""
The command line.

Two ways in, and they are the same vault:

    yoink                   the four-pane terminal
    yoink <verb>            one answer, printed, gone

The second exists because a second brain that can only be reached by opening an
app is a second brain you will not reach. `yoink "a thought"` from the middle of
something else costs a second. `pbpaste | yoink` costs less. Everything else —
the panes, the graph, the scoreboard — is for when you sit down on purpose.

Every command honours `--vault`, then `YOINK_VAULT`, then `~/yoink-vault`, so a
machine with one vault never types a path.

Nothing here prints a number it did not compute from the files in front of it.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from . import chain as chainmod
from .capture import capture, record_open
from .claim import NotAClaim, as_claim, claims, settle
from .ledger import Ledger, verify
from .links import Graph
from .note import Note
from .pulse import take
from .search import grep, search
from .vault import Vault, vault_path

VERSION = "0.1.0"

# ── paint ────────────────────────────────────────────────────────────────────
# Same rule as the TUI: green is healthy and quiet, gold marks what needs you.

COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
_CODES = {
    "green": "\033[38;5;149m", "bright": "\033[38;5;155m", "dim": "\033[38;5;65m",
    "muted": "\033[38;5;244m", "gold": "\033[38;5;221m", "warn": "\033[38;5;215m",
    "line": "\033[38;5;238m", "bold": "\033[1m", "off": "\033[0m",
}


def p(text: str, style: str = "") -> str:
    if not COLOR or not style:
        return text
    return "".join(_CODES[s] for s in style.split()) + text + _CODES["off"]


def rule(width: int = 62) -> str:
    return p("─" * width, "line")


def head(text: str) -> None:
    print()
    print(p(text, "bright bold"))
    print(rule())


def die(message: str, code: int = 1) -> None:
    print(p(f"✗ {message}", "warn"), file=sys.stderr)
    raise SystemExit(code)


CAT = ("  /\\_/\\ ", " ( o.o)", "  > ^ < ")


# ── shared ───────────────────────────────────────────────────────────────────


def open_vault(args: argparse.Namespace) -> Vault:
    root = vault_path(getattr(args, "vault", None))
    if not root.exists():
        die(
            f"no vault at {root}\n"
            f"  yoink demo --at {root}     write one with something in it\n"
            f"  mkdir -p {root}            start empty\n"
            f"  export YOINK_VAULT=…       point yoink somewhere else"
        )
    return Vault.open(root)


def need(vault: Vault, key: str) -> Note:
    n = vault.find(key)
    if n is None:
        hits = search(vault, key, limit=3)
        extra = ""
        if hits:
            extra = "\n  did you mean: " + ", ".join(p(h.note.slug, "green") for h in hits)
        die(f"no note matching {key!r}{extra}")
    return n  # type: ignore[return-value]


def pct(x: float | None, digits: int = 0) -> str:
    return "—" if x is None else f"{x * 100:.{digits}f}%"


def num(x) -> str:
    """A block height is 9,412,998 — never 9.413e+06. Readings are read by people."""
    try:
        f = float(x)
    except (TypeError, ValueError):
        return str(x)
    if f == int(f) and abs(f) < 1e15:
        return f"{int(f):,}"
    return f"{f:,.4f}".rstrip("0").rstrip(".")


def show_claim_line(cl) -> str:
    if cl.settled:
        mark = p("✓", "green") if cl.outcome else p("✗", "warn")
        return f"  {mark} {cl.text}  {p('read ' + num(cl.reading), 'muted')}"
    days = cl.days_left
    when = p("due now", "gold") if days <= 0 else p(f"in {days}d", "dim")
    conf = f"{cl.confidence:.0%}" if cl.confidence is not None else "—"
    return f"  {p('○', 'dim')} {cl.text}  {p(conf, 'muted')}  {when}"


# ── verbs ────────────────────────────────────────────────────────────────────


def cmd_tui(args: argparse.Namespace) -> int:
    from .tui.app import launch

    vault = open_vault(args)
    if not len(vault):
        print(p("the vault is empty.", "muted"))
        print(f"  yoink demo --at {vault.root}   to see what it looks like full")
        return 0
    launch(vault)
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    root = vault_path(args.vault)
    root.mkdir(parents=True, exist_ok=True)
    vault = Vault.open(root)

    text = " ".join(args.text or "").strip()
    if args.file:
        text = Path(args.file).expanduser().read_text(encoding="utf-8")
    elif not text and not args.url and not sys.stdin.isatty():
        text = sys.stdin.read()

    if not text and not args.url:
        die('nothing to yoink.  yoink "a thought"  ·  yoink --url https://…  ·  pbpaste | yoink')

    try:
        caught = capture(
            vault, text=text, url=args.url or "", title=args.title or "",
            tags=args.tags or [], folder=args.folder or "",
            do_fetch=not args.no_fetch, links=args.link or [],
        )
    except ValueError as e:
        die(str(e))

    n = caught.note
    print(p("yoinked", "green bold"), n.title)
    print(p(f"  {n.path.relative_to(vault.root)}  ·  {n.words} words", "muted")
          + (p("  · fetched", "dim") if caught.fetched else ""))
    if args.claim:
        return _attach(vault, n, args)
    return 0


def _attach(vault: Vault, note: Note, args: argparse.Namespace) -> int:
    """Shared by `yoink add --claim` and `yoink claim`."""
    missing = [f"--{k}" for k in ("settles", "source", "test") if not getattr(args, k, None)]
    if missing:
        die(
            "a claim needs all of " + ", ".join(missing) + "\n"
            "  --settles 2026-10-01\n"
            "  --source  chain:robinhood-testnet/blocknumber  (or file:… csv:… manual:…)\n"
            "  --test    gte 12000000"
        )
    from .claim import attach

    try:
        attach(note, args.claim, args.settles, args.source, args.test, args.confidence)
    except NotAClaim as e:
        die(f"refused: {e}")

    note.write()
    Ledger(vault.state_dir / "ledger.jsonl").append(
        "claim.made", slug=note.slug, claim=args.claim,
        settles=args.settles, confidence=args.confidence,
    )
    cl = as_claim(note)
    print(p("claim attached", "gold bold"), note.slug)
    print(f"  {args.claim}")
    print(p(f"  settles {cl.settles} · {args.source} · {args.test}"
            + (f" · you said {args.confidence:.0%}" if args.confidence else ""), "muted"))
    return 0


def cmd_claim(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    if not args.note:
        pulse = take(vault)
        head("claims")
        if not pulse.claims:
            print(p("  none yet. A note becomes a claim with:", "muted"))
            print(p("  yoink claim <note> --claim '…' --settles 2026-10-01 "
                    "--source file:data.json#x --test gte 10", "dim"))
            return 0
        for cl in sorted(pulse.claims, key=lambda c: (c.settled, c.settles)):
            print(show_claim_line(cl))
        print()
        print(p(f"  {len(pulse.settled)} settled · {len(pulse.open_claims)} open · "
                f"{len(pulse.due)} due now", "muted"))
        return 0
    return _attach(vault, need(vault, args.note), args)


def cmd_settle(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    today = date.fromisoformat(args.today) if args.today else date.today()
    ledger = Ledger(vault.state_dir / "ledger.jsonl")

    todo = [c for c in claims(vault) if not c.settled]
    if args.note:
        want = need(vault, args.note)
        todo = [c for c in todo if c.note.slug == want.slug]
        if not todo:
            die(f"{want.slug} has no open claim")
    else:
        todo = [c for c in todo if c.settles <= today]

    if not todo:
        print(p("nothing is due.", "muted"))
        nxt = [c for c in claims(vault) if not c.settled]
        if nxt:
            soonest = min(nxt, key=lambda c: c.settles)
            print(p(f"  next: {soonest.note.slug} on {soonest.settles}", "dim"))
        return 0

    head(f"settling {len(todo)}")
    failed = 0
    for cl in todo:
        try:
            s = settle(cl, vault.root, manual=args.value, today=today)
        except Exception as e:
            failed += 1
            print(f"  {p('!', 'warn')} {cl.note.slug}: {e}")
            continue
        ledger.append("claim.settled", slug=cl.note.slug, outcome=s.outcome,
                      reading=s.reading, read_from=s.where, confidence=cl.confidence)
        mark = p("✓ true ", "green bold") if s.outcome else p("✗ false", "warn")
        print(f"  {mark}  {cl.text}")
        print(p(f"           read {num(s.reading)} from {s.where}", "muted"))
    if failed:
        print()
        print(p(f"  {failed} could not be read. The claim stays open — "
                "yoink never guesses a settlement.", "dim"))
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    pulse = take(vault)

    head("the vault")
    st = vault.stats()
    print(f"  notes      {p(str(st['notes']), 'bright')}")
    print(f"  words      {st['words']:,}")
    print(f"  links      {st['links']}")
    alive = len(pulse.alive)
    share = pulse.share_alive
    colour = "green" if share >= 0.5 else "gold"
    print(f"  alive      {p(f'{alive}  ({share:.0%})', colour)}")
    if pulse.dead:
        print(f"  dead       {p(str(len(pulse.dead)), 'gold')}  "
              + p("nothing links to them and you never went back  ·  yoink dead", "muted"))

    head("the record")
    g = pulse.graded
    if not g:
        print(p("  no settled claims carrying a confidence yet.", "muted"))
        print(p("  Attach one with a number on it and this becomes a scoreboard.", "dim"))
        return 0

    print(f"  settled    {len(pulse.settled)}   graded {len(g)}")
    print(f"  said       {p(pct(pulse.said), 'bright')}      average confidence, folded to the side you took")
    print(f"  right      {p(pct(pulse.right), 'bright')}      how often that side was the right one")
    gap = pulse.gap
    if gap is not None:
        word = "overconfident" if gap > 0 else "underconfident"
        print(f"  gap        {p(f'{gap * 100:+.0f} pts', 'gold' if abs(gap) > 0.05 else 'green')}   {word}")
    b = pulse.brier
    print(f"  brier      {p(f'{b:.3f}', 'bright')}    "
          + p("0 perfect · 0.25 a coin · 1 certain and wrong", "muted"))

    print()
    print(rule())
    for cl in sorted(g, key=lambda c: c.settles):
        print(show_claim_line(cl))
    return 0


def cmd_dead(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    pulse = take(vault)
    dead = pulse.dead[: args.limit]

    head(f"{len(pulse.dead)} dead notes")
    if not pulse.dead:
        print(p("  every note is connected or has been opened again. That is rare.", "green"))
        return 0
    print(p("  nothing links to them, they link to nothing, and you have not\n"
            "  opened one since the day you saved it. Oldest first.", "muted"))
    print()
    for life in dead:
        age = f"{life.age}d" if life.age is not None else "  ?"
        print(f"  {p(age.rjust(5), 'dim')}  {life.note.title[:56]}")
        print(p(f"         {life.note.path.relative_to(vault.root)}", "dim"))
    if len(pulse.dead) > len(dead):
        print(p(f"\n  … and {len(pulse.dead) - len(dead)} more (--limit)", "muted"))
    return 0


def cmd_graph(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    graph = Graph.of(vault)

    if args.note:
        note = need(vault, args.note)
        head(note.title)
        for line in graph.tree(note, depth=args.depth, width=args.width):
            print("  " + line)
        back, fwd = graph.backlinks(note), graph.forward(note)
        print()
        print(p(f"  {len(back)} in · {len(fwd)} out", "muted"))
        if args.to:
            other = need(vault, args.to)
            path = graph.path(note, other)
            print()
            if path is None:
                print(p(f"  no path from {note.slug} to {other.slug}", "gold"))
            else:
                print("  " + p("  →  ", "dim").join(p(n.title, "green") for n in path))
        return 0

    head("the shape of the vault")
    islands = graph.islands()
    orphans = graph.orphans()
    big = [i for i in islands if len(i) > 1]
    print(f"  notes      {len(vault)}")
    print(f"  clusters   {len(big)}  " + p("groups of two or more that link to each other", "muted"))
    print(f"  orphans    {p(str(len(orphans)), 'gold' if orphans else 'green')}  "
          + p("connected to nothing at all", "muted"))
    dang = vault.dangling()
    if dang:
        print(f"  dangling   {p(str(len(dang)), 'gold')}  " + p("links pointing at notes that do not exist", "muted"))

    if big:
        head("clusters")
        for group in big[: args.limit]:
            print(f"  {p(str(len(group)).rjust(3), 'bright')}  " +
                  p(" · ", "dim").join(n.title[:26] for n in group[:4]) +
                  (p(" …", "dim") if len(group) > 4 else ""))

    hubs = graph.hubs(limit=args.limit)
    if hubs:
        head("hubs")
        for note, deg in hubs:
            print(f"  {p(str(deg).rjust(3), 'bright')}  {note.title[:56]}")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    query = " ".join(args.query)

    if args.grep:
        rows = grep(vault, query)
        head(f"{len(rows)} lines matching /{query}/")
        for note, lineno, line in rows[: args.limit]:
            print(f"  {p(note.slug[:30].ljust(30), 'green')} {p(str(lineno).rjust(4), 'dim')}  {line[:70]}")
        return 0

    hits = search(vault, query, limit=args.limit)
    head(f"{len(hits)} hits for “{query}”")
    if not hits:
        print(p("  nothing. Search reads the files every time, so this is the truth\n"
                "  about the vault right now, not a stale index.", "muted"))
        return 0
    for h in hits:
        print(f"  {p(str(h.score).rjust(5), 'dim')}  {p(h.title[:56], 'bright')}")
        if h.line:
            print(f"         {p(h.line[:66], 'muted')}")
        if args.why:
            print(f"         {p('because: ' + ' · '.join(h.why), 'dim')}")
    return 0


def cmd_tags(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    if args.tag:
        notes = vault.tagged(args.tag)
        head(f"#{args.tag.lstrip('#')} — {len(notes)} notes")
        for n in notes:
            print(f"  {p(n.title[:56], 'bright')}")
            print(p(f"    {n.preview(70)}", "muted"))
        return 0
    counts = vault.tags()
    head(f"{len(counts)} tags")
    for tag, n in counts.items():
        print(f"  {p(str(n).rjust(4), 'dim')}  #{tag}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    note = need(vault, args.note)
    graph = Graph.of(vault)

    head(note.title)
    meta = [f"{note.words} words"]
    if note.tags:
        meta.append(" ".join("#" + t for t in note.tags))
    if note.source:
        meta.append(note.source)
    print(p("  " + "  ·  ".join(meta), "muted"))

    cl = as_claim(note)
    if cl is not None:
        print()
        print(show_claim_line(cl))
        print(p(f"      {cl.source}  ·  {cl.test}", "dim"))
        if cl.settled:
            print(p(f"      read {num(cl.reading)} from {note.front.get('read_from', '?')} "
                    f"on {note.front.get('settled', '?')}", "dim"))

    print()
    for line in note.body.splitlines():
        print("  " + line)

    back, fwd = graph.backlinks(note), graph.forward(note)
    if back or fwd:
        print()
        print(rule())
    for n in fwd:
        print(f"  {p('→', 'dim')} {n.title[:56]}")
    for n in back:
        print(f"  {p('←', 'green')} {n.title[:56]}")

    if not args.no_record:
        record_open(vault, note)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    pulse = take(vault)
    problems = 0

    print()
    for line in CAT:
        print(p(line, "green"))
    print(p(f"  yoink {VERSION}", "bright bold"))
    print(p(f"  {vault.root}", "muted"))

    head("vault")
    st = vault.stats()
    print(f"  {p('✓', 'green')} {st['notes']} notes, {st['words']:,} words, {st['links']} links")

    dang = vault.dangling()
    if dang:
        problems += 1
        print(f"  {p('!', 'gold')} {len(dang)} dangling links")
        for note, target in dang[:5]:
            print(p(f"      {note.slug} → [[{target}]] does not exist", "dim"))
    else:
        print(f"  {p('✓', 'green')} no dangling links")

    coll = vault.collisions()
    if coll:
        problems += 1
        print(f"  {p('!', 'gold')} {len(coll)} filename collisions — a wikilink can only reach one")
        for slug, notes in list(coll.items())[:5]:
            print(p(f"      {slug}: " + ", ".join(str(n.path.relative_to(vault.root)) for n in notes), "dim"))
    else:
        print(f"  {p('✓', 'green')} no filename collisions")

    if pulse.dead:
        print(f"  {p('·', 'dim')} {len(pulse.dead)} dead notes "
              + p("(not a fault — capture is meant to be cheap)", "muted"))

    head("ledger")
    v = verify(vault.state_dir / "ledger.jsonl")
    if v.ok:
        print(f"  {p('✓', 'green')} {v.lines} records, unbroken")
        print(p(f"      head {v.head[:16]}…", "dim"))
        if v.reason:
            print(p(f"      {v.reason}", "dim"))
    else:
        problems += 1
        print(f"  {p('✗', 'warn')} broken at record {v.broke_at}: {v.reason}")
        print(p("      Your notes are fine — the ledger is only the history.", "dim"))

    head("claims")
    bad = 0
    for cl in pulse.claims:
        from .claim import TEST

        why = []
        if not TEST.match(cl.test.strip()):
            why.append(f"test {cl.test!r} cannot be applied")
        if ":" not in cl.source:
            why.append(f"source {cl.source!r} is not readable")
        if cl.confidence is not None and not 0 < cl.confidence < 1:
            why.append(f"confidence {cl.confidence} is not a probability")
        if why:
            bad += 1
            print(f"  {p('!', 'gold')} {cl.note.slug}: " + "; ".join(why))
    if not bad:
        print(f"  {p('✓', 'green')} {len(pulse.claims)} claims, all settleable "
              f"({len(pulse.due)} due now)")
    else:
        problems += bad

    if args.chain:
        head("chain")
        for key in chainmod.NETWORKS:
            ok, why = chainmod.reachable(key)
            mark = p("✓", "green") if ok else p("·", "dim")
            print(f"  {mark} {key.ljust(18)} {p(why, 'muted')}")
        print(p("\n  A chain being unreachable is not a fault. Every offline source\n"
                "  — file:, csv:, manual: — still settles.", "dim"))

    print()
    print(rule())
    if problems:
        print(p(f"  {problems} things want you.", "gold"))
    else:
        print(p("  nothing is wrong.", "green bold"))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from . import demo

    root = Path(args.at).expanduser() if args.at else vault_path(args.vault)
    try:
        vault = demo.build(root)
    except FileExistsError as e:
        die(str(e))
    n = demo.settle_all(vault)
    vault.scan()
    pulse = take(vault)

    print()
    for line in CAT:
        print(p(line, "green"))
    print(p(f"  a vault with a life  ·  {root}", "bright bold"))
    print()
    print(f"  {len(vault)} notes · {len(pulse.alive)} alive · {len(pulse.dead)} never opened again")
    print(f"  {n} claims settled on the spot · {len(pulse.open_claims)} still open")
    if pulse.gap is not None:
        print(f"  said {pct(pulse.said)}, right {pct(pulse.right)} — "
              + p(f"{pulse.gap * 100:+.0f} pts", "gold"))
    print()
    print(p("  every number above was computed from those files, not written here.", "muted"))
    print()
    print(f"  {p('YOINK_VAULT=' + str(root) + ' yoink', 'green bold')}   open it")
    return 0


def cmd_ledger(args: argparse.Namespace) -> int:
    vault = open_vault(args)
    ledger = Ledger(vault.state_dir / "ledger.jsonl")
    rows = ledger.entries[-args.limit:] if args.limit else ledger.entries
    head(f"{len(ledger)} records")
    for e in rows:
        slug = str(e.body.get("slug", ""))[:32]
        tint = "gold" if e.kind.startswith("claim") else "green"
        print(f"  {p(str(e.seq).rjust(4), 'dim')} {p(e.at[:19], 'muted')} "
              f"{p(e.kind.ljust(14), tint)} {slug}")
    v = verify(ledger.path)
    print()
    print(("  " + p("✓ chain unbroken", "green")) if v.ok
          else ("  " + p(f"✗ broken at {v.broke_at}: {v.reason}", "warn")))
    print(p(f"  head {v.head[:32]}…", "dim"))
    return 0


# ── wiring ───────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="yoink",
        description="A terminal second brain whose notes can bet on the future — and settle.",
        epilog='yoink "a thought"  ·  yoink demo  ·  yoink  (the panes)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--vault", help="the folder of markdown. Or $YOINK_VAULT, or ~/yoink-vault")
    ap.add_argument("--version", action="version", version=f"yoink {VERSION}")
    sub = ap.add_subparsers(dest="cmd")

    def claim_flags(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--claim", help="what you are betting, in words that name a number")
        sp.add_argument("--settles", help="the date it can be answered — 2026-10-01")
        sp.add_argument("--source", "--reads", dest="source",
                        help="where the answer comes from — file:x.json#k · csv:b.csv#close@DATE · "
                             "chain:<net>/<metric> · manual:<url>. Written to the note as `reads:`")
        sp.add_argument("--test", help="gte 10 · lte 3.5 · gt 0 · eq 1 · between 2 4")
        sp.add_argument("--confidence", type=float, help="0–1, strictly. This is what gets graded")

    a = sub.add_parser("add", aliases=["capture"], help="yoink something into the vault")
    a.add_argument("text", nargs="*", help="the thought. Or pipe it, or use --file / --url")
    a.add_argument("--file", help="read a file instead")
    a.add_argument("--url", help="fetch a page and keep its text")
    a.add_argument("--no-fetch", action="store_true", help="record the link without fetching")
    a.add_argument("--title", help="override the title yoink would pick")
    a.add_argument("--tags", nargs="*", help="tags, without the #")
    a.add_argument("--link", nargs="*", help="slugs to [[link]] to")
    a.add_argument("--folder", help="a subfolder of the vault")
    claim_flags(a)
    a.set_defaults(fn=cmd_add)

    c = sub.add_parser("claim", help="turn a note into a bet with a date on it")
    c.add_argument("note", nargs="?", help="slug, id, title or unique prefix. Omit to list them all")
    claim_flags(c)
    c.set_defaults(fn=cmd_claim)

    s = sub.add_parser("settle", help="read the sources and answer everything due")
    s.add_argument("note", nargs="?", help="settle just this one")
    s.add_argument("--value", type=float, help="the number, for a manual: source")
    s.add_argument("--today", help="pretend it is this date (YYYY-MM-DD)")
    s.set_defaults(fn=cmd_settle)

    sc = sub.add_parser("score", help="what the vault is doing, and how right you have been")
    sc.set_defaults(fn=cmd_score)

    d = sub.add_parser("dead", help="notes nothing points at that you never opened again")
    d.add_argument("--limit", type=int, default=25)
    d.set_defaults(fn=cmd_dead)

    g = sub.add_parser("graph", help="the shape of the vault, or one note's neighbourhood")
    g.add_argument("note", nargs="?")
    g.add_argument("--to", help="shortest path from <note> to this one")
    g.add_argument("--depth", type=int, default=2)
    g.add_argument("--width", type=int, default=6)
    g.add_argument("--limit", type=int, default=10)
    g.set_defaults(fn=cmd_graph)

    f = sub.add_parser("search", aliases=["find"], help="no index, so it is never stale")
    f.add_argument("query", nargs="+")
    f.add_argument("--why", action="store_true", help="print why each hit ranked where it did")
    f.add_argument("--grep", action="store_true", help="regex over bodies instead")
    f.add_argument("--limit", type=int, default=20)
    f.set_defaults(fn=cmd_search)

    t = sub.add_parser("tags", help="every tag, or every note under one")
    t.add_argument("tag", nargs="?")
    t.set_defaults(fn=cmd_tags)

    sh = sub.add_parser("show", aliases=["open"], help="print a note, and record that you read it")
    sh.add_argument("note")
    sh.add_argument("--no-record", action="store_true", help="read it without it counting")
    sh.set_defaults(fn=cmd_show)

    doc = sub.add_parser("doctor", help="vault health, ledger integrity, claim sanity")
    doc.add_argument("--chain", action="store_true", help="also try the RPC endpoints")
    doc.set_defaults(fn=cmd_doctor)

    lg = sub.add_parser("ledger", help="what happened, and whether the record has been edited")
    lg.add_argument("--limit", type=int, default=20)
    lg.set_defaults(fn=cmd_ledger)

    dm = sub.add_parser("demo", help="write a vault that already has a life")
    dm.add_argument("--at", help="where to write it")
    dm.set_defaults(fn=cmd_demo)

    return ap


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = build_parser()

    # `yoink "a thought"` and `pbpaste | yoink` are the whole point of the tool,
    # so bare text — and a bare pipe — mean `add` without anybody typing it.
    #
    # Finding the verb means stepping over the global flags first, including the
    # *value* of `--vault`: `yoink --vault ~/notes score` must reach `score`, not
    # try to file the path away as a thought.
    verbs = {"add", "capture", "claim", "settle", "score", "dead", "graph", "search",
             "find", "tags", "show", "open", "doctor", "ledger", "demo"}
    takes_value = {"--vault"}

    at, i = None, 0
    while i < len(argv):
        token = argv[i]
        if not token.startswith("-"):
            at = i
            break
        i += 2 if token in takes_value else 1

    if at is not None and argv[at] not in verbs:
        argv.insert(at, "add")
    elif at is None and not sys.stdin.isatty() and not any(
        t in ("-h", "--help", "--version") for t in argv
    ):
        argv.append("add")

    args = ap.parse_args(argv)
    if not getattr(args, "cmd", None):
        return cmd_tui(args)
    try:
        return args.fn(args)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        print()
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
