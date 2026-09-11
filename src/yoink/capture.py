"""
Capture — the yoink itself.

One rule shapes this file: **the capture must be faster than the thought.** If
saving something costs more than a second of attention, you stop doing it, and a
second brain you do not feed is worse than no second brain because you believed
you had one.

So there is one verb and it takes whatever you have:

    yoink "a thought"                      an argument
    pbpaste | yoink                        a pipe
    yoink --file notes.txt                 a file
    yoink --url https://…                  a link, fetched and stripped to text
    yoink --url https://… --no-fetch       a link, recorded without fetching

Everything lands as markdown with frontmatter in the vault, and nothing else
happens. No editor opens, no prompt appears, no folder must be chosen.

## The title

Taken from the first markdown heading, then the first sentence, then the URL's
own title, then the first eight words. The filename is the date plus a slug of
that title, which is what Obsidian users already do by hand and what makes
`[[wikilinks]]` to it readable.

## URLs

`--url` fetches the page and keeps the text. It strips script, style, and tags,
collapses whitespace, and stores the original address in `source:`. It is
deliberately dumb — there is no readability algorithm and no dependency to do
one. If the result is bad, `--no-fetch` records the link alone and you have lost
nothing.
"""

from __future__ import annotations

import html
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .ledger import Ledger
from .note import Note, now, stamp
from .vault import Vault

UA = "yoink/0.1 (+https://github.com/DefiLeoo/YOINK)"
TIMEOUT = 20

SCRIPTS = re.compile(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", re.S | re.I)
TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
TAGS = re.compile(r"<[^>]+>")
BLANKS = re.compile(r"\n{3,}")

STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "it", "for", "on", "this", "that"}


def slugify(text: str, limit: int = 60) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    s = re.sub(r"[\s_]+", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-")
    return (s[:limit].rstrip("-") or "note")


def title_of(text: str, fallback: str = "") -> str:
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
        if line:
            sentence = re.split(r"(?<=[.!?])\s", line)[0]
            words = sentence.split()
            return " ".join(words[:12]) if words else fallback
    return fallback or "untitled"


def note_id(when: datetime | None = None) -> str:
    return (when or now()).strftime("%Y-%m-%d-%H%M%S")


# ── fetching ─────────────────────────────────────────────────────────────────


class FetchFailed(Exception):
    """The URL could not be read. The link is still worth saving."""


def fetch(url: str) -> tuple[str, str]:
    """(title, text). Raises FetchFailed rather than guessing at a page."""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            ctype = r.headers.get("content-type", "")
            raw = r.read(4_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, TimeoutError) as e:
        raise FetchFailed(f"{url}: {e}") from None

    if "html" not in ctype.lower() and "<html" not in raw[:400].lower():
        return "", raw.strip()

    m = TITLE.search(raw)
    page_title = html.unescape(" ".join(m.group(1).split())) if m else ""
    text = TAGS.sub("\n", SCRIPTS.sub(" ", raw))
    text = html.unescape(text)
    text = "\n".join(line.strip() for line in text.splitlines())
    return page_title, BLANKS.sub("\n\n", text).strip()


# ── the capture ──────────────────────────────────────────────────────────────


@dataclass
class Caught:
    note: Note
    created: bool
    fetched: bool


def capture(
    vault: Vault,
    text: str = "",
    url: str = "",
    title: str = "",
    tags: list[str] | None = None,
    folder: str = "",
    do_fetch: bool = True,
    links: list[str] | None = None,
) -> Caught:
    """Turn whatever you have into a note in the vault, and record that it happened."""
    vault.ensure()
    body = text.strip()
    fetched = False

    if url and do_fetch and not body:
        try:
            page_title, page_text = fetch(url)
            body = page_text
            title = title or page_title
            fetched = True
        except FetchFailed as e:
            # The link is the point; the page was a bonus. Never lose the yoink.
            body = f"> could not fetch: {e}"

    if not body and not url:
        raise ValueError("nothing to yoink: pass text, a file, or a URL")

    title = (title or title_of(body, fallback=url or "untitled")).strip()
    when = now()
    stem = f"{when.strftime('%Y-%m-%d')}-{slugify(title)}"
    path = vault.free_path(stem, folder)

    front = {"id": note_id(when), "title": title, "created": stamp(when)}
    if url:
        front["source"] = url
    if tags:
        front["tags"] = sorted({t.lstrip("#") for t in tags})

    pieces = [body] if body else []
    if links:
        pieces.append("\n".join(f"- [[{l}]]" for l in links))
    if url and body and not body.startswith(">"):
        pieces.append(f"[source]({url})")

    note = Note(path=path, front=front, body="\n\n".join(p for p in pieces if p).strip() + "\n")
    note.write()

    Ledger(vault.state_dir / "ledger.jsonl").append(
        "note.yoinked", slug=note.slug, title=title,
        source=url or "stdin", words=note.words, at=stamp(when),
    )
    return Caught(note=note, created=True, fetched=fetched)


def record_open(vault: Vault, note: Note) -> None:
    """
    Note that you read something.

    The only thing yoink ever records about you. It stays in your own vault, it
    is what separates a note you return to from one you saved and abandoned, and
    `rm -rf .yoink/` erases it completely.
    """
    Ledger(vault.state_dir / "ledger.jsonl").append(
        "note.opened", slug=note.slug, at=stamp()
    )
