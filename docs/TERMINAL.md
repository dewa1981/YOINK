# The terminal

```bash
yoink                       # opens the vault at $YOINK_VAULT, or ~/yoink-vault
yoink --vault ~/notes
```

```
┌ YOINK ────────────────────────────────────────────────────────────────┐
│  the pulse, always                                                    │
├───────────────────────┬───────────────────────────────────────────────┤
│ VAULT             [1] │ NOTE                                      [2] │
│  the list, filtered   │  the note itself, wrapped                     │
├───────────────────────┼───────────────────────────────────────────────┤
│ LINKS             [3] │ PULSE                                     [4] │
│  ← in    → out        │  alive, dead, open claims, the gap            │
└───────────────────────┴───────────────────────────────────────────────┘
```

Written against the standard library's `curses`. No dependency, and none needed.

## Keys

| | |
|---|---|
| `j` `k` `↓` `↑` | move in the focused pane |
| `enter` | open the note — and record that you did |
| `tab` `1`–`4` | move focus between panes |
| `/` | search the whole vault |
| `a` | every note, newest first |
| `d` | dead: saved and never opened again |
| `c` | every claim you ever made |
| `u` | claims whose date has arrived |
| `o` | orphans: linked to nothing |
| `t` | filter by tag |
| `g` | draw the neighbourhood of this note |
| `s` | settle every claim that is due |
| `r` | rescan the vault from disk |
| `?` | this list, over the panes |
| `q` | quit |

## The panes

**VAULT** is the list, and its title says which filter is on. The mark at the
left of each row is what the note is: `✓` a claim that came true, `✗` one that
did not, `!` one that is due right now, `◷` one still open, `·` a dead note.

**NOTE** is the note, wrapped to the pane rather than cut at it, with its claim
lifted to the top when it has one — what you said, what it settles against, and
what was read. `g` swaps the body for the neighbourhood graph.

**LINKS** is what points here and what this points at. Obsidian shows backlinks;
a terminal should too.

**PULSE** is the vault's health and your record. When the pane is short it drops
its headings and blank lines before it drops a fact, and the gap is never the
line that falls off.

## Colour

Phosphor green on black, with one gold, and a single rule:

> **Gold marks what needs you.** A claim that is due. A link that dangles. The
> share of your vault that is dead.

Everything healthy is green and quiet. If every pane glowed, none of them would
mean anything.

The palette is xterm-256 rather than true colour, so it looks right in a plain
terminal instead of only in one emulator. A terminal with fewer than 256 colours
still gets a usable app; it just gets a duller one.

## It is reading the disk, not a cache

`r` rescans. Edit a note in Obsidian in another window, press `r`, and the
change is there — the list, the links, the tags, the pulse, all recomputed.
There is no index to go stale because there is no index.

`enter` writes one line to `.yoink/ledger.jsonl` recording that you opened the
note. That is the only thing yoink ever records about you, it is what separates
a note you return to from one you abandoned, and deleting `.yoink/` erases it.

## Size

The layout is fluid and has been checked down to 80×24, where the panes narrow,
the titles shorten, and the header drops facts from the right rather than
clipping one in half. Below that it will still run; it will just be cramped.

## The pictures in the README

`scripts/screens.py` opens a pseudo terminal, runs yoink inside it, presses
keys, and replays the bytes that come back through a terminal emulator —
colours and all. The grid of characters is then drawn as a PNG.

That still is not a mock-up: if a pane is misaligned there, it is misaligned
here.

The animated pictures on that page are a different thing — visualisations drawn
to explain how the vault and a settlement work, over the same demo vault and the
same numbers. They are not recordings of this program, and the graph view one of
them shows is a way of looking at a vault rather than a pane in the app. The
banner is artwork as well.
