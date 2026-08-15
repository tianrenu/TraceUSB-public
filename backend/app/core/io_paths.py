"""Windows long-path aware filesystem helpers.

The application keeps canonical, ordinary paths in manifests, Audit records and
Evidence authority.  These helpers are only for the actual filesystem I/O edge:
on Windows they convert a canonical path to the extended-length form, while on
other platforms they are no-ops apart from returning a resolved Path.
"""

from __future__ import annotations

import os
from pathlib import Path


def canonical_path(path: str | Path) -> Path:
    """Return a normal canonical path suitable for containment and metadata."""

    candidate = _without_extended_prefix(path)
    return Path(candidate).resolve(strict=False)


def _without_extended_prefix(path: str | Path) -> str:
    candidate = str(path)
    if os.name == "nt":
        if candidate.startswith("\\\\?\\UNC\\"):
            candidate = "\\\\" + candidate[8:]
        elif candidate.startswith("\\\\?\\"):
            candidate = candidate[4:]
    return candidate


def _lexical_path(path: str | Path) -> Path:
    """Strip an I/O prefix without resolving aliases or reparse points."""

    return Path(_without_extended_prefix(path))


def io_path(path: str | Path) -> Path:
    """Return an I/O-only path; never persist this representation."""

    canonical = canonical_path(path)
    if os.name != "nt":
        return canonical
    resolved = str(canonical)
    if resolved.startswith("\\\\?\\"):
        return Path(resolved)
    if resolved.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + resolved.lstrip("\\"))
    return Path("\\\\?\\" + resolved)


def io_glob(root: str | Path, pattern: str) -> list[Path]:
    """Glob below a possibly long root and return canonical paths."""

    return [_lexical_path(item) for item in io_path(root).glob(pattern)]


def io_rglob(root: str | Path, pattern: str) -> list[Path]:
    """Recursive glob below a possibly long root and return canonical paths."""

    return [_lexical_path(item) for item in io_path(root).rglob(pattern)]


def io_iterdir(root: str | Path) -> list[Path]:
    """Iterate a possibly long directory and return canonical children."""

    return [_lexical_path(item) for item in io_path(root).iterdir()]
