"""Help Python find Homebrew's libraries on macOS. Import before weasyprint."""

import os
import sys
from pathlib import Path

VAR = "DYLD_FALLBACK_LIBRARY_PATH"
# Setting VAR replaces macOS's own default search folders, so they are listed too.
DEFAULTS = ["/usr/local/lib", "/usr/lib"]
HOMEBREW = ["/opt/homebrew/lib"]


def add_homebrew_libs() -> None:
    if sys.platform != "darwin":
        return
    current = os.environ.get(VAR)
    folders = current.split(":") if current else list(DEFAULTS)
    for folder in reversed(HOMEBREW):
        if Path(folder).is_dir() and folder not in folders:
            folders.insert(0, folder)
    os.environ[VAR] = ":".join(folders)
