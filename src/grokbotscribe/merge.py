"""Box-side merge. The primary vault is one combined note. The other vault is copied, not mixed."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .notes import atomic_write, preserve_outside, records_slice, render_note
from .paths import day_relative, pull_path, safe_root

COPY_VAULT = "other"
PRIMARY_VAULT = "primary"
# Only these names are vaults. A stray folder under the staging root is skipped.
VAULT_ALLOWLIST = frozenset({PRIMARY_VAULT, COPY_VAULT})


@dataclass
class MergeResult:
    written: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


def merge_day(
    *,
    staging_root: Path,
    day: str,
    processed_at: datetime,
    copy_vault: str = COPY_VAULT,
    vaults: frozenset[str] | None = None,
) -> MergeResult:
    """Merge allowlisted vaults. Skip any other directory. Do not read a vault."""
    root = safe_root(staging_root)
    result = MergeResult()
    allowed = VAULT_ALLOWLIST if vaults is None else frozenset(vaults)
    if copy_vault not in allowed:
        allowed = allowed | {copy_vault}
    if not root.exists():
        return result
    for vault_dir in sorted(path for path in root.iterdir() if path.is_dir() and path.name != "pull"):
        if vault_dir.name not in allowed:
            result.log.append(f"skipped non-vault {vault_dir.name}")
            continue
        if vault_dir.is_symlink():
            raise ValueError("unsafe staging symlink")
        bots = sorted(
            path for path in vault_dir.iterdir() if path.is_dir() and not path.is_symlink()
        )
        if vault_dir.name == copy_vault:
            _copy_other(root, vault_dir.name, bots, day, result)
            continue
        _merge_vault(root, vault_dir.name, bots, day, processed_at, result)
    return result


def _copy_other(root: Path, vault: str, bots: list[Path], day: str, result: MergeResult) -> None:
    present = [bot for bot in bots if (bot / day_relative(day)).is_file()]
    if not present:
        return
    if len(present) != 1:
        raise ValueError("other vault has more than one input for this day")
    source = present[0] / day_relative(day)
    target = pull_path(root, vault, day)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and not target.is_symlink() and target.read_bytes() == source.read_bytes():
        result.unchanged.append(target)
        return
    temporary = target.with_name(f".{target.name}.copy")
    shutil.copyfile(source, temporary)
    os.replace(temporary, target)
    result.written.append(target)
    result.log.append(f"copied {present[0].name} into {vault}")


def _merge_vault(
    root: Path,
    vault: str,
    bots: list[Path],
    day: str,
    processed_at: datetime,
    result: MergeResult,
) -> None:
    incoming: dict[str, str] = {}
    for bot in bots:
        source = bot / day_relative(day)
        if not source.is_file() or source.is_symlink():
            continue
        region = records_slice(source.read_text(encoding="utf-8"))
        if region and region.strip():
            incoming[bot.name] = region.strip()
    target = pull_path(root, vault, day)
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    body = _combined_body(incoming, records_slice(existing) or "")
    if not body and not existing:
        return
    if existing and (records_slice(existing) or "").strip() == body.strip():
        result.unchanged.append(target)
        return
    generated = render_note(
        day=day,
        source_chats=sorted(name for name in incoming),
        records=body,
        processed_at=processed_at.isoformat(),
        total_messages=body.count("### "),
        new_messages=body.count("### "),
    )
    content = preserve_outside(existing, generated) if existing else generated
    if atomic_write(root, target, content):
        result.written.append(target)
    else:
        result.unchanged.append(target)


def _combined_body(incoming: dict[str, str], previous: str) -> str:
    """One section per bot. Markers already in the pull file stay even if an input dropped them."""
    prior_sections = _sections(previous)
    names = sorted(set(incoming) | set(prior_sections))
    sections: list[str] = []
    for name in names:
        blocks = _blocks(incoming.get(name, ""))
        for marker, body in _blocks(prior_sections.get(name, "")).items():
            blocks.setdefault(marker, body)
        if not blocks:
            continue
        ordered = "\n\n".join(
            blocks[marker].strip()
            for marker in sorted(blocks, key=lambda marker: _block_sort(name, marker, blocks[marker]))
        )
        sections.append(f"## {name}\n{ordered}")
    return "\n\n".join(sections)


def _block_sort(section: str, marker: str, body: str) -> tuple:
    hhmm = body[4:9] if body.startswith("### ") else "99:99"
    prefix = f"gbs-{section}-"
    rest = marker[len(prefix):] if marker.startswith(prefix) else marker
    bits = rest.split("-")
    position = int(bits[0]) if bits and bits[0].isdigit() else 0
    part = int(bits[1]) if len(bits) > 1 and bits[1].isdigit() else 0
    return (hhmm, position, part)


def _sections(region: str) -> dict[str, str]:
    found: dict[str, list[str]] = {}
    current: str | None = None
    for line in region.splitlines():
        if line.startswith("## ") and not line.startswith("### "):
            current = line[3:].strip()
            found.setdefault(current, [])
            continue
        if current is not None:
            found[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items()}


def _blocks(region: str) -> dict[str, str]:
    import re

    blocks: dict[str, list[str]] = {}
    current: str | None = None
    for line in region.splitlines():
        if line.startswith("### "):
            matched = re.search(r"\^(gbs-[A-Za-z0-9-]+)", line)
            current = matched.group(1) if matched else None
            if current:
                blocks[current] = [line]
            continue
        if current:
            blocks[current].append(line)
    return {marker: "\n".join(lines).strip() for marker, lines in blocks.items()}
