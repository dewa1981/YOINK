# The vault

A folder of markdown files. That is the entire storage layer.

```
~/yoink-vault/
├── 2026-09-11-robinhood-chain-testnet.md
├── claims-need-a-date-and-a-number.md
├── inbox/
│   └── 2026-09-03-a-thought.md
├── data/
│   └── readings.json
└── .yoink/
    └── ledger.jsonl
```

## Why it is Obsidian's format and not a better one

Because a second brain you cannot export is not yours.

yoink writes what Obsidian already writes — frontmatter, `[[wikilinks]]`,
`#tags` — so the same folder opens in Obsidian, in vim, in TextEdit, in any
markdown editor written in the next twenty years, and in `cat`. There is no
migration path out of yoink because there is nothing to migrate from.

This costs something. The frontmatter is YAML-ish rather than YAML, `[[links]]`
are not a standard, and a filename is an identifier. Those are real compromises,
and they are worth it.

## A note

```markdown
---
id: 2026-09-11-143207
title: Robinhood Chain testnet hits 4M transactions
created: 2026-09-11T14:32:07
source: https://example.org/article
tags: [chain, robinhood]
---

Body, with [[wikilinks]] and #tags.
```

| field | means |
|---|---|
| `id` | when it was captured, to the second. Stable even if the file is renamed |
| `title` | what the note is called. Falls back to a `# heading`, then the filename |
| `created` | when you saved it — the clock the "dead note" rule measures against |
| `source` | **where this note came from.** A URL, usually. Never a settlement source |
| `tags` | a flat list. Inline `#tags` in the body are merged in |

Claims add five more fields, and `source:` is deliberately not one of them —
see [CLAIMS.md](CLAIMS.md).

## Filenames

The filename is the identifier a `[[wikilink]]` uses, exactly as in Obsidian.
Captured notes get `YYYY-MM-DD-slug-of-the-title.md`; notes you write by hand
can be called anything.

Nothing is ever overwritten. Capturing the same thought twice writes
`…-2.md`, and `yoink doctor` reports two files that ended up with the same
name, because a wikilink can only reach one of them.

You never have to type the date part: `yoink show robinhood-chain` finds
`2026-09-11-robinhood-chain-testnet.md`, and an **ambiguous key finds nothing
rather than guessing**, because silently acting on the wrong note is the one
thing a note tool must not do.

## The parser

Small on purpose. It reads the frontmatter subset Obsidian actually emits:

- strings, with or without quotes
- numbers, booleans (`true`/`yes`, `false`/`no`), `null`
- dates and timestamps
- flat lists, both `[a, b]` and `- a` on their own lines

Anything else is kept as a string. A full YAML parser would be a dependency,
and this repository has none.

Two properties are tested hard, because everything else is built on them:

- a file yoink writes back is a file Obsidian still understands
- a file it did not need to change comes back **byte-identical**, however many
  times it is opened

## `.yoink/`

The one directory here that is not yours. It holds the append-only ledger of
what was captured, opened and settled. Obsidian ignores it, `yoink` scans past
it, and deleting it loses the history without losing a single note.

`.obsidian`, `.git`, `.trash`, `node_modules`, `__pycache__` and `.venv` are
skipped the same way.

## No index

Everything yoink knows is recomputed from the files on every run: the graph, the
backlinks, the search ranking, the pulse. Ten thousand notes scan in well under
a second.

The property bought with those milliseconds is the reason for the whole design:
**there is no second copy of the truth to drift away from your notes.** An index
can be stale. A folder cannot.
