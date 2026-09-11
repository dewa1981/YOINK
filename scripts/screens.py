#!/usr/bin/env python3
"""
Take pictures of the terminal — the real one.

    python scripts/screens.py            write assets/*.png and assets/terminal.gif
    python scripts/screens.py --text     print the screens instead, no browser

Every image in the README is a capture of yoink actually running. A pseudo
terminal is opened, the app is launched inside it, keys are pressed, and the
bytes that come back are replayed through a terminal emulator — colours and all
— to get the exact grid of characters a person would see. That grid is then
drawn as a picture.

Nothing is mocked up, retouched, or typed into a design tool. If a pane is
misaligned in the README, it is misaligned in the app. If something is gold on
the front page, the app painted it gold because it wants you.

Needs `pyte` to read the terminal and Playwright's Chromium to draw, plus
`ffmpeg` for the recording. All development-only: `pip install -e ".[dev]"`.
yoink itself needs none of them.
"""

from __future__ import annotations

import argparse
import codecs
import os
import select
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from yoink import demo  # noqa: E402
from yoink.vault import Vault  # noqa: E402

AS_OF = date(2026, 9, 11)
COLS, LINES = 118, 34

#: Each still: (filename, keys pressed before the shot, what it shows).
STILLS = [
    ("terminal", [], "the four panes, on a vault that has a life"),
    ("claims", [b"c"], "every note that made a bet, soonest first"),
    ("dead", [b"d"], "the notes nothing points at"),
]

#: The recording. One frame per step, so the gif shows the thing being used.
FILM = [b"", b"j", b"j", b"j", b"c", b"", b"j", b"j", b"", b"d", b"", b"j", b"j",
        b"a", b"", b"j", b"k", b"g", b"", b"g", b""]

#: pyte hands back "default" for unpainted cells; the terminal picks these.
DEFAULT_FG = "b9c9ae"
DEFAULT_BG = "07100b"

Row = list[tuple[str, str, str, bool]]  # (text, fg, bg, bold)
Frame = list[Row]


# ── the terminal ─────────────────────────────────────────────────────────────


def rows_of(screen) -> Frame:
    """The screen as runs of same-looking characters, so the HTML stays small."""
    out: Frame = []
    for y in range(screen.lines):
        line = screen.buffer[y]
        runs: Row = []
        for x in range(screen.columns):
            ch = line[x]
            fg, bg = ch.fg, ch.bg
            if ch.reverse:
                fg, bg = bg, fg
                fg = DEFAULT_BG if fg == "default" else fg
                bg = DEFAULT_FG if bg == "default" else bg
            key = (fg, bg, ch.bold)
            if runs and (runs[-1][1], runs[-1][2], runs[-1][3]) == key:
                runs[-1] = (runs[-1][0] + ch.data, *key)
            else:
                runs.append((ch.data, *key))
        while runs and not runs[-1][0].strip() and runs[-1][2] == "default":
            runs.pop()
        out.append(runs)
    while out and not any(r[0].strip() for r in out[-1]):
        out.pop()
    return out


def capture(keys: list[bytes], vault: Path, every: bool = False) -> list[Frame]:
    """Launch yoink in a pty, press keys, return the screen after each one."""
    import pty

    import pyte

    env = dict(
        os.environ, TERM="xterm-256color", YOINK_VAULT=str(vault),
        PYTHONPATH=str(ROOT / "src"), LINES=str(LINES), COLUMNS=str(COLS),
    )
    pid, fd = pty.fork()
    if pid == 0:
        os.execvpe(sys.executable, [sys.executable, "-m", "yoink"], env)

    screen = pyte.Screen(COLS, LINES)
    stream = pyte.Stream(screen)
    frames: list[Frame] = []

    # A box-drawing character is three bytes, and a read can land in the middle
    # of one. Decoding each chunk on its own puts a ▯ in the border; an
    # incremental decoder holds the tail until the rest of it arrives.
    decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def drain() -> None:
        while select.select([fd], [], [], 0.15)[0]:
            try:
                chunk = os.read(fd, 65536)
            except OSError:
                return
            if not chunk:
                return
            stream.feed(decoder.decode(chunk))

    time.sleep(0.7)
    drain()
    for key in keys:
        if key:
            os.write(fd, key)
        time.sleep(0.35)
        drain()
        if every:
            frames.append(rows_of(screen))
    if not every:
        frames.append(rows_of(screen))

    os.write(fd, b"q")
    time.sleep(0.25)
    try:
        os.waitpid(pid, 0)
    except ChildProcessError:
        pass
    os.close(fd)
    return frames


def as_text(frame: Frame) -> str:
    return "\n".join("".join(run[0] for run in row).rstrip() for row in frame)


# ── the picture ──────────────────────────────────────────────────────────────

PAGE = """<!doctype html><meta charset="utf-8"><style>
  * {{ margin:0; padding:0; box-sizing:border-box }}
  body {{ background:#030704; display:flex; align-items:center; justify-content:center;
         padding:26px; font-family:"DejaVu Sans Mono","SFMono-Regular",Menlo,Consolas,monospace }}
  .term {{ background:#07100b; border:1px solid #1d3a24; border-radius:9px;
          box-shadow:0 0 0 1px #0b1b10, 0 18px 60px rgba(0,0,0,.55); overflow:hidden }}
  .bar {{ height:27px; background:#0b1a10; border-bottom:1px solid #17301d;
         display:flex; align-items:center; gap:7px; padding:0 11px }}
  .dot {{ width:9px; height:9px; border-radius:50%; background:#31402f }}
  .t {{ margin-left:9px; color:#41724a; font-size:11px; letter-spacing:.6px }}
  pre {{ color:#{fg}; font-size:{size}px; line-height:1.34; padding:14px 16px;
        white-space:pre; font-variant-ligatures:none }}
  b {{ font-weight:700 }}
</style>
<div class="term">
  <div class="bar"><i class="dot"></i><i class="dot"></i><i class="dot"></i>
    <span class="t">{title}</span></div>
  <pre>{body}</pre>
</div>
"""


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_html(frame: Frame) -> str:
    lines = []
    for row in frame:
        parts = []
        for text, fg, bg, bold in row:
            style = []
            if fg != "default":
                style.append(f"color:#{fg}")
            if bg != "default":
                style.append(f"background:#{bg}")
            body = escape(text)
            if bold:
                body = f"<b>{body}</b>"
            parts.append(f'<span style="{";".join(style)}">{body}</span>' if style else body)
        lines.append("".join(parts))
    return "\n".join(lines)


def draw(shots: list[tuple[Frame, Path]], title: str = "yoink", size: int = 13) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 760}, device_scale_factor=2)
        for frame, out in shots:
            page.set_content(PAGE.format(body=to_html(frame), title=title,
                                         size=size, fg=DEFAULT_FG))
            page.wait_for_timeout(110)
            page.locator(".term").screenshot(path=str(out))
        browser.close()
    print("  " + ", ".join(str(o.relative_to(ROOT)) for _, o in shots[:4])
          + (" …" if len(shots) > 4 else ""))


# ── the run ──────────────────────────────────────────────────────────────────


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--text", action="store_true", help="print the screens, draw nothing")
    ap.add_argument("--no-gif", action="store_true")
    args = ap.parse_args()

    tmp = Path(tempfile.mkdtemp(prefix="yoink-screens-"))
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    try:
        vault = tmp / "vault"
        demo.build(vault, today=AS_OF)
        demo.settle_all(Vault.open(vault), today=AS_OF)

        if args.text:
            for name, keys, what in STILLS:
                print(f"\n──── {name}: {what}\n")
                print(as_text(capture(list(keys), vault)[-1]))
            return 0

        print("stills")
        draw([(capture(list(keys), vault)[-1], assets / f"{name}.png")
              for name, keys, _ in STILLS])

        if args.no_gif or not shutil.which("ffmpeg"):
            return 0

        print("recording")
        frames_dir = assets / "frames"
        frames_dir.mkdir(exist_ok=True)
        frames = capture(list(FILM), vault, every=True)
        draw([(f, frames_dir / f"{i:03d}.png") for i, f in enumerate(frames)])

        gif, palette = assets / "terminal.gif", frames_dir / "palette.png"
        common = ["-y", "-framerate", "1.6", "-i", str(frames_dir / "%03d.png")]
        subprocess.run(["ffmpeg", *common, "-vf",
                        "scale=960:-1:flags=lanczos,palettegen=stats_mode=diff",
                        str(palette)], check=True, capture_output=True)
        subprocess.run(["ffmpeg", *common, "-i", str(palette), "-lavfi",
                        "scale=960:-1:flags=lanczos[x];[x][1:v]paletteuse",
                        "-loop", "0", str(gif)], check=True, capture_output=True)
        print(f"  {gif.relative_to(ROOT)}  ({gif.stat().st_size // 1024} KB)")
        shutil.rmtree(frames_dir, ignore_errors=True)
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
