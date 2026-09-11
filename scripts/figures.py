#!/usr/bin/env python3
"""
Regenerate every number the README quotes.

    python scripts/figures.py            print them
    python scripts/figures.py --check    fail if the README disagrees

There is no number typed by hand on the front page. Each one is produced here
from a demo vault built from a seed, settled against files inside itself, with
no network involved — so anybody can run this and get the same figures, and a
change to the scoring shows up as a diff rather than as a quietly nicer README.

`--check` is what makes that a promise instead of a habit: it reads README.md,
finds each figure, and exits non-zero if the file says something the code no
longer produces.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from yoink import demo  # noqa: E402
from yoink.claim import claims  # noqa: E402
from yoink.ledger import verify  # noqa: E402
from yoink.links import Graph  # noqa: E402
from yoink.pulse import take  # noqa: E402

#: Pinned so the figures do not drift with the calendar. The demo vault is built
#: relative to this date, which is the day the README's numbers were taken.
AS_OF = date(2026, 9, 11)


def figures() -> dict[str, str]:
    root = Path(tempfile.mkdtemp(prefix="yoink-figures-"))
    try:
        vault = demo.build(root / "vault", today=AS_OF)
        settled = demo.settle_all(vault, today=AS_OF)
        vault.scan()
        p = take(vault, today=AS_OF)
        g = Graph.of(vault)
        st = vault.stats()

        return {
            "notes": str(p.total),
            "alive": str(len(p.alive)),
            "dead": str(len(p.dead)),
            "share_alive": f"{p.share_alive * 100:.0f}%",
            "words": f"{st['words']:,}",
            "links": str(st["links"]),
            "tags": str(st["tags"]),
            "clusters": str(len([x for x in g.islands() if len(x) > 1])),
            "orphans": str(len(g.orphans())),
            "claims": str(len(p.claims)),
            "settled": str(settled),
            "open": str(len(p.open_claims)),
            "said": f"{p.said * 100:.0f}%",
            "right": f"{p.right * 100:.0f}%",
            "gap": f"{p.gap * 100:+.0f}",
            "brier": f"{p.brier:.3f}",
            "hit": f"{p.hit_rate * 100:.0f}%",
            "headline": p.headline(),
            "ledger_lines": str(verify(vault.state_dir / "ledger.jsonl").lines),
            "chain_claims": str(sum(1 for c in claims(vault) if c.source.startswith("chain:"))),
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)


#: figure → the exact string that must appear in README.md.
def expectations(f: dict[str, str]) -> dict[str, str]:
    return {
        "the headline": f["headline"],
        "notes": f"{f['notes']} notes",
        "alive": f"{f['alive']} alive",
        "dead": f"{f['dead']} never opened again",
        "settled": f"{f['settled']} claims settled",
        "gap": f"gap        {f['gap']} pts",
        "said": f"said {f['said']}",
        "right": f"right {f['right']}",
        "brier": f"brier      {f['brier']}",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="exit non-zero if README.md quotes a number this no longer produces")
    args = ap.parse_args()

    f = figures()
    width = max(len(k) for k in f)
    for k, v in f.items():
        print(f"{k.ljust(width)}  {v}")

    if not args.check:
        return 0

    readme = Path(__file__).resolve().parent.parent / "README.md"
    if not readme.exists():
        print("\nno README.md to check against")
        return 1

    text = readme.read_text(encoding="utf-8")
    wrong = [(name, want) for name, want in expectations(f).items() if want not in text]

    print()
    if wrong:
        for name, want in wrong:
            print(f"✗ README does not say the {name}: {want!r}")
        return 1
    print(f"✓ README agrees with the code on all {len(expectations(f))} figures")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
