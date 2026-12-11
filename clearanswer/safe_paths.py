"""Keep data-derived paths within the intended directory."""
import re
from pathlib import Path


def scoped_file(directory: Path, filename: str) -> Path:
    """Return one portable filename, refusing traversal and file symlinks."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,199}", filename):
        raise ValueError("Invalid cache, policy, or report filename")
    stem = filename.split(".", 1)[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(r"(?:COM|LPT)[1-9]", stem):
        raise ValueError("Reserved cache, policy, or report filename")
    path = directory / filename
    if path.is_symlink():
        raise ValueError("Refusing to use a symbolic link as a data file")
    return path
