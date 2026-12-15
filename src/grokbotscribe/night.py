"""Nightly entry point for one local day.

The caller names the day, the vault, and each bot's projection file.
This module does not refuse a bot slug. Host names and the schedule stay
outside the package.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from grokbotscribe.merge import merge_day
from grokbotscribe.paths import day_relative, pull_path
from grokbotscribe.preflight import blocked
from grokbotscribe.render import render_day

EXIT_OK = 0
EXIT_NO_RECORDS = 2
EXIT_BLOCKED = 3
EXIT_REFETCH = 4

# Patterns the nightly upload gate still has to catch after rendering.
_TOKEN = re.compile(
    "|".join(
        (
            r"\bsk-[A-Za-z0-9_-]{8,}",
            r"\bgh[pousr]_[A-Za-z0-9_]{8,}",
            r"\bgithub_pat_[A-Za-z0-9_]{8,}",
            r"\bxox[a-zA-Z]-",
            r"\bAKIA[0-9A-Z]{16}\b",
            r"\bAIza[0-9A-Za-z_-]{20,}",
            r"-----BEGIN(?: [A-Z]+)* PRIVATE KEY-----",
        )
    )
)
_ASSIGNED_VALUE = re.compile(
    r"\b(?:password|secret|api[_-]?key|token)\s*(?:=|:)\s*\S+|\bbearer\s+\S+",
    re.I,
)


def system_zone() -> str:
    """The host zone from /etc/localtime, or UTC when that name is missing."""
    try:
        target = Path("/etc/localtime").resolve()
    except OSError:
        return "UTC"
    parts = target.parts
    if "zoneinfo" not in parts:
        return "UTC"
    name = "/".join(parts[parts.index("zoneinfo") + 1 :])
    if not name:
        return "UTC"
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return "UTC"
    return name


def _parse_bot(value: str) -> tuple[str, Path]:
    slug, separator, raw = value.partition("=")
    if not separator or not slug or not raw:
        raise argparse.ArgumentTypeError("bot must be slug=path.json")
    if not all(char.isalnum() or char == "-" for char in slug):
        raise argparse.ArgumentTypeError("unsafe bot slug")
    return slug, Path(raw)


def _load_projection(path: Path) -> dict | None:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(loaded, dict):
        return None
    return loaded


def _note_texts(staging: Path, vault: str, day: str, target: Path) -> list[str]:
    texts = [target.read_text(encoding="utf-8")]
    vault_dir = staging / vault
    if not vault_dir.is_dir():
        return texts
    relative = day_relative(day)
    for child in sorted(path for path in vault_dir.iterdir() if path.is_dir()):
        note = child / relative
        if note.is_file() and not note.is_symlink():
            texts.append(note.read_text(encoding="utf-8"))
    return texts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="grokbotscribe-night")
    parser.add_argument("--day", required=True, help="Local day, YYYY-MM-DD")
    parser.add_argument(
        "--bot",
        action="append",
        default=[],
        metavar="SLUG=PATH",
        help="Bot slug and its projection JSON. Repeat for each bot.",
    )
    parser.add_argument("--staging", default="./staging")
    parser.add_argument("--tz", default=None, help="IANA zone. Default: system zone, or UTC.")
    parser.add_argument("--vault", default="primary")
    parser.add_argument("--sender", default="You")
    args = parser.parse_args(argv)

    try:
        datetime.strptime(args.day, "%Y-%m-%d")
    except ValueError:
        print("night: --day must be YYYY-MM-DD", file=sys.stderr)
        return EXIT_NO_RECORDS

    tz_name = args.tz or system_zone()
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        print("night: unknown timezone", file=sys.stderr)
        return EXIT_NO_RECORDS

    bots: list[tuple[str, Path]] = []
    for item in args.bot:
        try:
            bots.append(_parse_bot(item))
        except argparse.ArgumentTypeError as error:
            print(f"night: {error}", file=sys.stderr)
            return EXIT_NO_RECORDS
    if not bots:
        print("night: no records", file=sys.stderr)
        return EXIT_NO_RECORDS

    now = datetime.now(ZoneInfo(tz_name))
    staging = Path(args.staging)
    kept_total = 0
    refetch_any = False
    for slug, path in bots:
        projection = _load_projection(path)
        if projection is None:
            print(f"night: cannot read {path}", file=sys.stderr)
            return EXIT_NO_RECORDS
        result = render_day(
            projection,
            staging_root=staging,
            vault_key=args.vault,
            bot_slug=slug,
            day=args.day,
            timezone=tz_name,
            processed_at=now,
            user_sender=args.sender,
        )
        kept_total += result.kept
        refetch_any = refetch_any or bool(result.refetch)
        written = 1 if result.written else 0
        print(
            f"{slug} kept={result.kept} written={written} refetch={len(result.refetch)}",
            file=sys.stderr,
        )

    try:
        merge_day(
            staging_root=staging,
            day=args.day,
            processed_at=now,
            vaults=frozenset({args.vault}),
        )
    except ValueError as error:
        print(f"night: {error}", file=sys.stderr)
        return EXIT_NO_RECORDS

    if kept_total == 0:
        print("night: no records", file=sys.stderr)
        return EXIT_NO_RECORDS

    try:
        target = pull_path(staging, args.vault, args.day)
    except ValueError as error:
        print(f"night: {error}", file=sys.stderr)
        return EXIT_NO_RECORDS
    if not target.is_file():
        print("night: no target", file=sys.stderr)
        return EXIT_NO_RECORDS

    blob = "\n".join(_note_texts(staging, args.vault, args.day, target))
    if _TOKEN.search(blob) or _ASSIGNED_VALUE.search(blob) or blocked(blob):
        print("night: blocked", file=sys.stderr)
        return EXIT_BLOCKED

    print(target)
    return EXIT_REFETCH if refetch_any else EXIT_OK


def cli() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
