"""
The look.

Phosphor green on black, with one gold. It comes from the mark — a pixel cat
snatching a coin — and it holds one rule borrowed from the rest of these
repositories:

**Gold marks what needs you.** A claim that is due. A link that dangles. A note
that has been dead for two years. Everything healthy is green and quiet.

If every pane glowed, none of them would mean anything.
"""

from __future__ import annotations

import curses

#: name → (foreground, background) in xterm-256. Chosen to survive on a plain
#: 256-colour terminal rather than needing true colour, because a TUI that only
#: looks right in one emulator is a demo.
PAIRS = {
    "text": (253, -1),
    "green": (149, -1),
    "bright": (155, -1),
    "dim": (65, -1),
    "muted": (244, -1),
    "line": (238, -1),
    "gold": (221, -1),
    "warn": (215, -1),
    "sel": (232, 149),
    "selgold": (232, 221),
    "head": (232, 155),
    "cat": (119, -1),
}

_index: dict[str, int] = {}


def setup() -> None:
    curses.start_color()
    try:
        curses.use_default_colors()
    except curses.error:
        pass
    for i, (name, (fg, bg)) in enumerate(PAIRS.items(), start=1):
        try:
            curses.init_pair(i, fg, bg)
        except curses.error:
            # A terminal with fewer than 256 colours still gets a usable app,
            # it just gets a duller one.
            curses.init_pair(i, curses.COLOR_GREEN if fg > 8 else fg, -1 if bg == -1 else bg)
        _index[name] = i


def c(name: str) -> int:
    return curses.color_pair(_index.get(name, 1))


def bold(name: str) -> int:
    return c(name) | curses.A_BOLD


#: The mark, small enough to sit in a header.
CAT = ("/\\_/\\", "( o.o)", " > ^ <")

#: Box drawing. Single line, because double reads as a dialog.
BOX = {"h": "─", "v": "│", "tl": "┌", "tr": "┐", "bl": "└", "br": "┘",
       "lt": "├", "rt": "┤", "tt": "┬", "bt": "┴", "x": "┼"}
