"""
A note.

One markdown file with YAML-ish frontmatter, exactly the shape Obsidian already
writes. That is deliberate and it is the most important decision in this
repository: **yoink does not own your notes.**

    ---
    id: 2026-09-11-1432-a3f9
    title: Robinhood Chain testnet hits 4M transactions
    created: 2026-09-11T14:32:07
    source: https://…
    tags: [chain, robinhood]
    ---

    Body, with [[wikilinks]] and #tags.

Open the same folder in Obsidian and everything works: the links resolve, the
tags show up, the graph draws. Delete yoink tomorrow and you still have every
file. A second brain you cannot export is not yours.

The parser is deliberately small. It handles the frontmatter subset that
Obsidian actually emits — strings, numbers, booleans, dates, flat lists — and
nothing else. A full YAML parser would be a dependency, and this repository has
none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?", re.S)

#: `[[target]]` or `[[target|shown]]`. Obsidian's own syntax, unchanged.
WIKILINK = re.compile(r"\[\[([^\]\[|#]+)(?:#[^\]\[|]+)?(?:\|([^\]\[]+))?\]\]")

#: `#tag`, but not a markdown heading and not inside a code fence.
TAG = re.compile(r"(?:(?<=\s)|\A)#([A-Za-z][\w/-]*)")

FENCE = re.compile(r"```.*?```", re.S)

ISO = "%Y-%m-%dT%H:%M:%S"


def now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)


def stamp(dt: datetime | None = None) -> str:
    return (dt or now()).strftime(ISO)


def parse_stamp(s: str) -> datetime | None:
    for fmt in (ISO, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s).strip(), fmt)
        except ValueError:
            continue
    return None


# ── frontmatter ──────────────────────────────────────────────────────────────


def _scalar(raw: str) -> Any:
    v = raw.strip()
    if not v:
        return ""
    if v[0] in "\"'" and v[-1] == v[0] and len(v) > 1:
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_scalar(x) for x in inner.split(",")] if inner else []
    low = v.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", "none"):
        return None
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        pass
    return v


def load_front(text: str) -> tuple[dict[str, Any], str]:
    """Split a file into (frontmatter, body). No frontmatter is not an error."""
    m = FRONT.match(text)
    if not m:
        return {}, text

    data: dict[str, Any] = {}
    key: str | None = None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # a list item continuing the previous key
        if line.lstrip().startswith("- ") and key:
            data.setdefault(key, [])
            if isinstance(data[key], list):
                data[key].append(_scalar(line.lstrip()[2:]))
            continue
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        key = k.strip()
        data[key] = _scalar(v) if v.strip() else []
    return data, text[m.end():]


def dump_front(data: dict[str, Any]) -> str:
    """Write frontmatter back in the same shape Obsidian writes it."""
    out = ["---"]
    for k, v in data.items():
        if isinstance(v, list):
            out.append(f"{k}: [{', '.join(str(x) for x in v)}]")
        elif isinstance(v, bool):
            out.append(f"{k}: {'true' if v else 'false'}")
        elif v is None:
            out.append(f"{k}:")
        else:
            out.append(f"{k}: {v}")
    out.append("---")
    return "\n".join(out) + "\n"


def strip_code(body: str) -> str:
    """Body with fenced blocks removed, so a `#comment` in code is not a tag."""
    return FENCE.sub("", body)


# ── the note ─────────────────────────────────────────────────────────────────


@dataclass
class Note:
    path: Path
    front: dict[str, Any] = field(default_factory=dict)
    body: str = ""

    # ── identity ─────────────────────────────────────────────────────────────

    @property
    def id(self) -> str:
        return str(self.front.get("id") or self.path.stem)

    @property
    def title(self) -> str:
        t = self.front.get("title")
        if t:
            return str(t)
        for line in self.body.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return self.path.stem

    @property
    def slug(self) -> str:
        """What a `[[wikilink]]` to this note would say. Obsidian uses the stem."""
        return self.path.stem

    # ── metadata ─────────────────────────────────────────────────────────────

    @property
    def tags(self) -> list[str]:
        front = self.front.get("tags") or []
        if isinstance(front, str):
            front = [t.strip() for t in front.split(",") if t.strip()]
        inline = TAG.findall(strip_code(self.body))
        seen, out = set(), []
        for t in [str(x).lstrip("#") for x in front] + inline:
            if t and t not in seen:
                seen.add(t)
                out.append(t)
        return out

    @property
    def links(self) -> list[str]:
        """Outgoing wikilink targets, in order, deduplicated."""
        seen, out = set(), []
        for target, _shown in WIKILINK.findall(strip_code(self.body)):
            t = target.strip()
            if t and t not in seen:
                seen.add(t)
                out.append(t)
        return out

    @property
    def created(self) -> datetime:
        return parse_stamp(self.front.get("created", "")) or datetime.fromtimestamp(
            self.path.stat().st_mtime if self.path.exists() else 0
        )

    @property
    def source(self) -> str:
        return str(self.front.get("source") or "")

    @property
    def words(self) -> int:
        return len(strip_code(self.body).split())

    # ── reading and writing ──────────────────────────────────────────────────

    @classmethod
    def read(cls, path: str | Path) -> "Note":
        p = Path(path)
        text = p.read_text(encoding="utf-8", errors="replace")
        front, body = load_front(text)
        return cls(path=p, front=front, body=body)

    def text(self) -> str:
        return (dump_front(self.front) + "\n" + self.body.lstrip("\n")) if self.front else self.body

    def write(self) -> Path:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(self.text(), encoding="utf-8")
        return self.path

    def set(self, **kw: Any) -> "Note":
        """Update frontmatter in place. Returns self so calls can chain."""
        self.front.update(kw)
        return self

    def preview(self, n: int = 160) -> str:
        flat = " ".join(strip_code(self.body).split())
        return flat[:n] + ("…" if len(flat) > n else "")
