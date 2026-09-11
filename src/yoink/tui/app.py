"""
The terminal.

Four panes, keyboard only, and the header always carries the one number that
makes this tool different from every other note app:

    1 847 notes · 312 alive · 1 535 never opened again · said 78% · right 41%

    ┌ YOINK ────────────────────────────────────────────────────────────────┐
    │  the pulse, always                                                    │
    ├───────────────────────┬───────────────────────────────────────────────┤
    │ VAULT             [1] │ NOTE                                      [2] │
    │  the list, filtered   │  the note itself                              │
    ├───────────────────────┼───────────────────────────────────────────────┤
    │ LINKS             [3] │ PULSE                                     [4] │
    │  ← in   → out         │  alive, dead, open claims, what is due         │
    └───────────────────────┴───────────────────────────────────────────────┘

Nothing here is a mock-up. Every pane reads the vault on disk, and `r` rescans
it, so editing a note in Obsidian in another window and pressing `r` shows the
change.

Written against the standard library's `curses`. No dependency, and none needed.
"""

from __future__ import annotations

import curses
from dataclasses import dataclass, field
from datetime import date

from ..capture import record_open
from ..claim import as_claim, settle
from ..links import Graph
from ..note import Note
from ..pulse import Pulse, take
from ..search import search
from ..vault import Vault
from . import theme
from .theme import BOX, bold, c

HELP = "j/k move · enter open · / search · a all · d dead · c claims · t tags · g graph · s settle · r rescan · ? keys · q quit"

MODES = {
    "all": "every note",
    "dead": "never opened since the day you saved them",
    "claims": "notes that made a bet",
    "due": "claims whose date has arrived",
    "tags": "by tag",
    "search": "search",
    "orphans": "linked to nothing, linked from nothing",
}


@dataclass
class State:
    vault: Vault
    pulse: Pulse
    graph: Graph
    mode: str = "all"
    query: str = ""
    tag: str = ""
    rows: list[Note] = field(default_factory=list)
    cursor: int = 0
    top: int = 0
    focus: int = 1
    note_scroll: int = 0
    message: str = ""
    show_graph: bool = False

    @property
    def current(self) -> Note | None:
        return self.rows[self.cursor] if 0 <= self.cursor < len(self.rows) else None


# ── what the list shows ──────────────────────────────────────────────────────


def rebuild(st: State) -> None:
    v, p = st.vault, st.pulse
    if st.mode == "dead":
        st.rows = [l.note for l in p.dead]
    elif st.mode == "claims":
        st.rows = [cl.note for cl in sorted(p.claims, key=lambda x: x.settles)]
    elif st.mode == "due":
        st.rows = [cl.note for cl in p.due]
    elif st.mode == "orphans":
        st.rows = st.graph.orphans()
    elif st.mode == "tags" and st.tag:
        st.rows = v.tagged(st.tag)
    elif st.mode == "search" and st.query:
        st.rows = [h.note for h in search(v, st.query, limit=200)]
    else:
        st.rows = sorted(v.notes, key=lambda n: n.created, reverse=True)
    st.cursor = min(st.cursor, max(0, len(st.rows) - 1))
    st.top = min(st.top, st.cursor)
    st.note_scroll = 0


def reload(st: State) -> None:
    st.vault.scan()
    st.pulse = take(st.vault)
    st.graph = Graph.of(st.vault)
    rebuild(st)


# ── drawing ──────────────────────────────────────────────────────────────────


def put(win, y: int, x: int, s: str, attr: int = 0) -> None:
    """Write inside the window, clipped. curses raises on the bottom-right cell."""
    h, w = win.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    try:
        win.addnstr(y, x, s, max(0, w - x - 1), attr)
    except curses.error:
        pass


def frame(win, title: str, key: str, focused: bool) -> None:
    h, w = win.getmaxyx()
    edge = c("green") if focused else c("line")
    put(win, 0, 0, BOX["tl"] + BOX["h"] * (w - 2) + BOX["tr"], edge)
    for y in range(1, h - 1):
        put(win, y, 0, BOX["v"], edge)
        put(win, y, w - 1, BOX["v"], edge)
    put(win, h - 1, 0, BOX["bl"] + BOX["h"] * (w - 2) + BOX["br"], edge)
    # The [n] badge is how you know which pane a key reaches, so the title is
    # cut to fit beside it rather than running underneath it.
    room = max(0, w - 6 - 3)
    label = title if len(title) + 2 <= room else title[: max(0, room - 3)] + "…"
    put(win, 0, 2, f" {label} ", bold("bright") if focused else c("muted"))
    put(win, 0, max(3, w - 6), f"[{key}]", c("green") if focused else c("line"))


def draw_header(win, st: State) -> None:
    h, w = win.getmaxyx()
    win.erase()
    put(win, 0, 0, BOX["h"] * w, c("line"))

    put(win, 1, 2, "Y O I N K", bold("bright"))
    put(win, 1, 13, theme.CAT[1], c("cat"))
    put(win, 1, 21, "·", c("line"))

    # This bar exists for the headline, so everything else gives way to it: the
    # path is shortened, then dropped, and only then does the headline lose
    # facts — whole ones, from the right, never half a word.
    bits = st.pulse.headline().split("  ·  ")
    root = str(st.vault.root)
    if len(root) > 40:
        root = "…" + root[-39:]

    left = 23
    while bits and left + len("  ·  ".join(bits)) + 3 + len(root) + 2 > w:
        if root:
            root = ""
        else:
            bits.pop()

    put(win, 1, left, "  ·  ".join(bits), c("green"))
    if root:
        put(win, 1, w - len(root) - 2, root, c("line"))
    put(win, 2, 0, BOX["h"] * w, c("line"))


def draw_list(win, st: State) -> None:
    win.erase()
    label = st.tag if st.mode == "tags" else st.query if st.mode == "search" else MODES[st.mode]
    frame(win, f"VAULT · {label}"[:34], "1", st.focus == 1)
    h, w = win.getmaxyx()
    body = h - 2

    if st.cursor < st.top:
        st.top = st.cursor
    elif st.cursor >= st.top + body:
        st.top = st.cursor - body + 1

    if not st.rows:
        put(win, 2, 3, "nothing here", c("muted"))
        put(win, 4, 3, "press a for every note", c("line"))
        return

    for i in range(body):
        idx = st.top + i
        if idx >= len(st.rows):
            break
        n = st.rows[idx]
        chosen = idx == st.cursor
        cl = as_claim(n)

        mark, attr = " ", c("text")
        if cl is not None:
            if cl.settled:
                mark, attr = ("✓", c("green")) if cl.outcome else ("✗", c("gold"))
            elif cl.due:
                mark, attr = "!", bold("gold")
            else:
                mark, attr = "◷", c("dim")
        elif st.mode == "dead":
            mark, attr = "·", c("muted")

        line = f"{mark} {n.title}"
        put(win, 1 + i, 1, " " * (w - 2), c("sel") if chosen else 0)
        put(win, 1 + i, 2, line[: w - 4], (c("sel") | curses.A_BOLD) if chosen else attr)

    put(win, h - 1, 3, f" {st.cursor + 1}/{len(st.rows)} ", c("line"))


def wrap(line: str, width: int) -> list[str]:
    """
    Fold one line to the pane, keeping its indent.

    `textwrap` would do this, and does it by collapsing the whitespace that
    markdown uses to mean something. A bullet's hanging indent and a code
    block's four spaces both survive here.
    """
    if width < 12:
        return [line[:width]]
    if len(line) <= width:
        return [line]

    indent = line[: len(line) - len(line.lstrip())]
    hang = indent + ("  " if line.lstrip().startswith(("- ", "* ", "1. ")) else "")
    out, current = [], indent
    for word in line.split():
        candidate = f"{current}{word} " if current.strip() else f"{current}{word} "
        if len(candidate.rstrip()) > width and current.strip():
            out.append(current.rstrip())
            current = f"{hang}{word} "
        else:
            current = candidate
    if current.strip():
        out.append(current.rstrip())
    return out or [""]


def draw_note(win, st: State) -> None:
    win.erase()
    n = st.current
    frame(win, "NOTE" if n is None else f"NOTE · {n.slug}"[:60], "2", st.focus == 2)
    h, w = win.getmaxyx()
    if n is None:
        return

    lines: list[tuple[str, int]] = [(n.title, bold("bright"))]
    meta = []
    if n.tags:
        meta.append(" ".join("#" + t for t in n.tags[:6]))
    meta.append(n.created.strftime("%Y-%m-%d"))
    if n.source:
        meta.append(n.source[:48])
    lines.append(("  ·  ".join(meta), c("muted")))

    cl = as_claim(n)
    if cl is not None:
        lines.append(("", 0))
        state = (
            ("settled " + ("YES" if cl.outcome else "NO")) if cl.settled
            else ("DUE NOW" if cl.due else f"settles in {cl.days_left}d")
        )
        tint = c("gold") if (cl.due or (cl.settled and not cl.outcome)) else c("green")
        lines.append((f"CLAIM  {cl.text}", tint))
        say = f" · said {cl.confidence * 100:.0f}%" if cl.confidence is not None else ""
        lines.append((f"       {cl.settles} · {cl.test} · {state}{say}", c("dim")))
        if cl.settled:
            lines.append((f"       read {cl.reading} from {n.front.get('read_from', cl.source)}", c("dim")))

    lines.append(("", 0))
    if st.show_graph:
        for row in st.graph.tree(n, depth=2, width=5):
            lines.append((row, c("dim")))
    else:
        # Wrapped, not cut. A note whose sentences run off the right edge is a
        # note you cannot read, and reading is the whole job of this pane.
        for raw in n.body.splitlines():
            attr = c("text")
            if raw.startswith("#"):
                attr = bold("green")
            elif raw.startswith(">"):
                attr = c("dim")
            for piece in wrap(raw, w - 4):
                lines.append((piece, attr))

    body = h - 2
    st.note_scroll = max(0, min(st.note_scroll, max(0, len(lines) - body)))
    for i in range(body):
        idx = st.note_scroll + i
        if idx >= len(lines):
            break
        text, attr = lines[idx]
        put(win, 1 + i, 2, text[: w - 4], attr)

    if len(lines) > body:
        put(win, h - 1, w - 14, f" {st.note_scroll + 1}/{len(lines)} ", c("line"))


def draw_links(win, st: State) -> None:
    win.erase()
    frame(win, "LINKS", "3", st.focus == 3)
    h, w = win.getmaxyx()
    n = st.current
    if n is None:
        return

    y = 1
    back = st.graph.backlinks(n)
    put(win, y, 2, f"← in  {len(back)}", bold("green"))
    y += 1
    for b in back[: max(0, (h - 6) // 2)]:
        put(win, y, 4, b.title[: w - 6], c("text"))
        y += 1

    fwd = st.graph.forward(n)
    y += 1
    put(win, y, 2, f"→ out {len(fwd)}", bold("green"))
    y += 1
    for f in fwd[: max(0, (h - 6) // 2)]:
        put(win, y, 4, f.title[: w - 6], c("text"))
        y += 1

    dangling = [t for t in n.links if st.vault.resolve(t) is None]
    if dangling and y < h - 2:
        y += 1
        put(win, y, 2, f"⚠ dangling {len(dangling)}", bold("gold"))
        y += 1
        for d in dangling[:3]:
            put(win, y, 4, d[: w - 6], c("gold"))
            y += 1


def bar(value: float, width: int) -> str:
    filled = int(round(max(0.0, min(1.0, value)) * width))
    return "█" * filled + "·" * (width - filled)


def draw_pulse(win, st: State) -> None:
    win.erase()
    frame(win, "PULSE", "4", st.focus == 4)
    h, w = win.getmaxyx()
    p = st.pulse
    inner = max(6, min(40, w - 24))

    # Nothing may land on the frame, so the pane is built as a list of rows and
    # then trimmed to fit — headings and blank lines first, facts last. The gap
    # is the whole point of this pane and must never be the line that falls off.
    Line = tuple[str, int, str, int, bool]  # left, attr, right, attr, droppable

    rows: list[Line] = [
        (f"alive  {len(p.alive):>5}", c("green"), bar(p.share_alive, inner), c("green"), False),
        (f"dead   {len(p.dead):>5}", c("gold") if p.dead else c("muted"),
         bar(1 - p.share_alive, inner), c("gold") if p.dead else c("line"), False),
        ("", 0, "", 0, True),
        ("claims", bold("bright"), "", 0, True),
        (f"open   {len(p.open_claims):>5}", c("text"),
         f"{len(p.due)} due now — press s" if p.due else "", bold("gold"), False),
        (f"settled{len(p.settled):>5}", c("text"),
         f"hit {p.hit_rate * 100:.0f}%" if p.hit_rate is not None else "", c("green"), False),
    ]

    if p.gap is not None:
        rows += [
            ("", 0, "", 0, True),
            ("your confidence", bold("bright"), "", 0, True),
            (f"said   {p.said * 100:>4.0f}%", c("text"), bar(p.said, inner), c("dim"), False),
            (f"right  {p.right * 100:>4.0f}%", c("text"), bar(p.right, inner), c("green"), False),
            (f"gap   {p.gap * 100:>+5.0f}", bold("gold") if p.gap > 0.05 else c("muted"),
             "points overconfident" if p.gap > 0 else "points underconfident",
             c("muted"), False),
        ]

    room = h - 2
    if len(rows) > room:
        keep, dropped = [], len(rows) - room
        for line in rows:
            if dropped and line[4]:
                dropped -= 1
                continue
            keep.append(line)
        rows = keep

    for i, (left, attr, right, rattr, _) in enumerate(rows[:room]):
        if left:
            put(win, 1 + i, 2, left, attr)
        if right:
            put(win, 1 + i, 16, right, rattr)

    hubs = st.graph.hubs(3)
    if hubs and len(rows) + 5 < room:
        y = 1 + len(rows) + 1
        put(win, y, 2, "hubs", bold("bright"))
        for j, (note, deg) in enumerate(hubs, start=1):
            if y + j >= h - 1:
                break
            put(win, y + j, 2, f"{deg:>3}  {note.title}"[: w - 4], c("dim"))


def draw_footer(win, st: State) -> None:
    h, w = win.getmaxyx()
    win.erase()
    put(win, 0, 0, BOX["h"] * w, c("line"))
    if st.message:
        put(win, 1, 2, st.message[: w - 4], bold("gold"))
    else:
        put(win, 1, 2, HELP[: w - 4], c("muted"))


# ── input ────────────────────────────────────────────────────────────────────


def prompt(scr, label: str) -> str:
    h, w = scr.getmaxyx()
    curses.echo()
    curses.curs_set(1)
    scr.move(h - 1, 0)
    scr.clrtoeol()
    scr.addstr(h - 1, 1, label, bold("bright"))
    try:
        value = scr.getstr(h - 1, len(label) + 2, 120).decode("utf-8", "replace")
    except Exception:
        value = ""
    curses.noecho()
    curses.curs_set(0)
    return value.strip()


KEY_HELP = [
    ("j / k  ↓ ↑", "move in the focused pane"),
    ("enter", "open the note — and record that you did"),
    ("tab / 1-4", "move focus between panes"),
    ("/", "search the whole vault"),
    ("a", "every note, newest first"),
    ("d", "dead: saved and never opened again"),
    ("c", "every claim you ever made"),
    ("u", "claims whose date has arrived"),
    ("o", "orphans: linked to nothing"),
    ("t", "filter by tag"),
    ("g", "draw the neighbourhood of this note"),
    ("s", "settle every claim that is due"),
    ("r", "rescan the vault from disk"),
    ("q", "quit"),
]


def draw_keys(scr) -> None:
    h, w = scr.getmaxyx()
    bh, bw = len(KEY_HELP) + 4, 58
    y0, x0 = max(0, (h - bh) // 2), max(0, (w - bw) // 2)
    win = curses.newwin(bh, bw, y0, x0)
    win.erase()
    frame(win, "KEYS", "?", True)
    for i, (k, what) in enumerate(KEY_HELP):
        put(win, 2 + i, 3, f"{k:<12}", bold("green"))
        put(win, 2 + i, 16, what, c("text"))
    win.refresh()
    win.getch()


# ── the loop ─────────────────────────────────────────────────────────────────


def run(scr, vault: Vault) -> None:
    curses.curs_set(0)
    theme.setup()
    scr.nodelay(False)
    scr.keypad(True)

    st = State(vault=vault, pulse=take(vault), graph=Graph.of(vault))
    rebuild(st)

    while True:
        h, w = scr.getmaxyx()
        if h < 16 or w < 62:
            scr.erase()
            put(scr, 0, 0, "terminal too small — 62×16 minimum", c("gold"))
            scr.refresh()
            if scr.getch() in (ord("q"), 27):
                return
            continue

        head_h, foot_h = 3, 2
        mid = h - head_h - foot_h
        top_h = max(6, int(mid * 0.62))
        bot_h = mid - top_h
        left_w = max(26, int(w * 0.34))

        scr.erase()
        scr.noutrefresh()

        header = curses.newwin(head_h, w, 0, 0)
        draw_header(header, st)
        header.noutrefresh()

        lst = curses.newwin(top_h, left_w, head_h, 0)
        draw_list(lst, st)
        lst.noutrefresh()

        note = curses.newwin(top_h, w - left_w, head_h, left_w)
        draw_note(note, st)
        note.noutrefresh()

        links = curses.newwin(bot_h, left_w, head_h + top_h, 0)
        draw_links(links, st)
        links.noutrefresh()

        pulse = curses.newwin(bot_h, w - left_w, head_h + top_h, left_w)
        draw_pulse(pulse, st)
        pulse.noutrefresh()

        foot = curses.newwin(foot_h, w, h - foot_h, 0)
        draw_footer(foot, st)
        foot.noutrefresh()

        curses.doupdate()

        ch = scr.getch()
        st.message = ""

        if ch in (ord("q"), 27):
            return
        elif ch == ord("?"):
            draw_keys(scr)
        elif ch in (ord("j"), curses.KEY_DOWN):
            if st.focus == 2:
                st.note_scroll += 1
            elif st.rows:
                st.cursor = min(len(st.rows) - 1, st.cursor + 1)
                st.note_scroll = 0
        elif ch in (ord("k"), curses.KEY_UP):
            if st.focus == 2:
                st.note_scroll = max(0, st.note_scroll - 1)
            elif st.rows:
                st.cursor = max(0, st.cursor - 1)
                st.note_scroll = 0
        elif ch in (curses.KEY_NPAGE, ord("f")):
            st.note_scroll += 10 if st.focus == 2 else 0
            if st.focus != 2 and st.rows:
                st.cursor = min(len(st.rows) - 1, st.cursor + 10)
        elif ch in (curses.KEY_PPAGE, ord("b")):
            if st.focus == 2:
                st.note_scroll = max(0, st.note_scroll - 10)
            elif st.rows:
                st.cursor = max(0, st.cursor - 10)
        elif ch == ord("\t"):
            st.focus = st.focus % 4 + 1
        elif ch in (ord("1"), ord("2"), ord("3"), ord("4")):
            st.focus = ch - ord("0")
        elif ch in (curses.KEY_ENTER, 10, 13):
            n = st.current
            if n is not None:
                record_open(st.vault, n)
                st.focus = 2
                st.note_scroll = 0
                st.pulse = take(st.vault)
                st.message = f"opened {n.slug}"
        elif ch == ord("/"):
            q = prompt(scr, "search:")
            st.query, st.mode = q, "search" if q else "all"
            st.cursor = 0
            rebuild(st)
        elif ch == ord("t"):
            tags = st.vault.tags()
            t = prompt(scr, f"tag ({', '.join(list(tags)[:6])}):")
            st.tag, st.mode = t, "tags" if t else "all"
            st.cursor = 0
            rebuild(st)
        elif ch in (ord("a"), ord("d"), ord("c"), ord("u"), ord("o")):
            st.mode = {"a": "all", "d": "dead", "c": "claims", "u": "due", "o": "orphans"}[chr(ch)]
            st.cursor = 0
            rebuild(st)
        elif ch == ord("g"):
            st.show_graph = not st.show_graph
            st.note_scroll = 0
        elif ch == ord("r"):
            reload(st)
            st.message = f"rescanned — {len(st.vault)} notes"
        elif ch == ord("s"):
            st.message = settle_due(st)


def settle_due(st: State) -> str:
    """Settle everything whose date has arrived. Never touches an open claim."""
    done, failed = 0, []
    for cl in list(st.pulse.due):
        try:
            settle(cl, st.vault.root, today=date.today())
            done += 1
        except Exception as e:
            failed.append(f"{cl.note.slug}: {e}")
    reload(st)
    if not done and not failed:
        return "nothing is due"
    msg = f"settled {done}"
    if failed:
        msg += f" · {len(failed)} could not be read — {failed[0][:60]}"
    return msg


def launch(vault: Vault) -> None:
    curses.wrapper(run, vault)
