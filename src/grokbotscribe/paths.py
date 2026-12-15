"""Lexical staging paths. Existing symlinks are refused. The vault is never a root."""

from __future__ import annotations

import os
from pathlib import Path


class UnsafeStagingPath(ValueError):
    """A staging path is outside the root or an existing component is a symlink."""


def safe_root(value: Path) -> Path:
    if any(part == ".." for part in value.parts):
        raise UnsafeStagingPath("unsafe staging traversal")
    root = value if value.is_absolute() else Path.cwd() / value
    root = Path(os.path.abspath(root))
    current = Path(root.anchor)
    for part in root.parts[1:]:
        current /= part
        if current.is_symlink():
            raise UnsafeStagingPath("unsafe staging symlink")
    return root


def _safe_part(value: str, *, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UnsafeStagingPath(f"unsafe {label}")
    if value != value.strip() or "/" in value or "\\" in value or ".." in value:
        raise UnsafeStagingPath(f"unsafe {label}")
    if label == "bot" and not all(char.isalnum() or char == "-" for char in value):
        raise UnsafeStagingPath("unsafe bot")
    if label == "vault" and not all(char.isalnum() or char in " -" for char in value):
        raise UnsafeStagingPath("unsafe vault")
    return value


def day_relative(day: str) -> Path:
    year, month, _day = day.split("-")
    return Path("01 Daily Archives") / "Grok Bot" / year / f"{year}-{month}" / f"{day}.md"


def bot_input_path(staging_root: Path, vault_key: str, bot_slug: str, day: str) -> Path:
    root = safe_root(staging_root)
    vault = _safe_part(vault_key, label="vault")
    bot = _safe_part(bot_slug, label="bot")
    if vault == "pull":
        raise UnsafeStagingPath("unsafe vault")
    target = root / vault / bot / day_relative(day)
    return _contain(root, target)


def pull_path(staging_root: Path, vault_key: str, day: str) -> Path:
    root = safe_root(staging_root)
    vault = _safe_part(vault_key, label="vault")
    target = root / "pull" / vault / day_relative(day)
    return _contain(root, target)


def _contain(root: Path, target: Path) -> Path:
    concrete = Path(os.path.abspath(target))
    try:
        relative = concrete.relative_to(root)
    except ValueError as error:
        raise UnsafeStagingPath("unsafe staging target") from error
    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise UnsafeStagingPath("unsafe staging symlink")
    return concrete
