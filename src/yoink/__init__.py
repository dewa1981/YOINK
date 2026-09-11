"""
yoink — a terminal second brain whose notes can bet on the future.

A vault is a folder of markdown files, exactly the ones Obsidian writes. Some of
those notes carry four extra lines of frontmatter, which turns them from a
thought into a claim with a date, a source and a test. When the date arrives,
yoink reads the source and writes the answer back into the note.

The result is a second brain that marks its own homework.

    from yoink import Vault, take

    vault = Vault.open("~/yoink-vault")
    print(take(vault).headline())

Nothing here has a dependency. Nothing here writes a database. Delete yoink and
you still have every note you wrote.
"""

from .note import Note
from .pulse import Pulse, take
from .vault import Vault

__version__ = "0.1.0"

__all__ = ["Note", "Vault", "Pulse", "take", "__version__"]
