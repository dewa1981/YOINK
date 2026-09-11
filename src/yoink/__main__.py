"""`python -m yoink` — the same entry point as the installed `yoink` command."""

from .cli import main

raise SystemExit(main())
