"""Nightly entry point for one local day.

The caller names the day, the vault, and each bot's projection file.
This module does not refuse a bot slug. Host names and the schedule stay
outside the package.

A vault run masks matched values in the staged day notes and exits 0.
``--strict`` is the old stop: exit 3, no rewrite. The publish check is
``preflight`` without ``--mask``, and this module does not change that.
"""

from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from grokbotscribe.merge import merge_day
from grokbotscribe.paths import day_relative, pull_path
from grokbotscribe.preflight import blocked
from grokbotscribe.redaction import mask_sensitive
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


def _line_no(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _locate(text: str) -> tuple[int, str] | None:
    """First real hit as (line, pattern name). A marker is not a hit.

    The matched value is not returned.
    """
    _masked, events = mask_sensitive(text)
    if events:
        name, line_no = events[0]
        return line_no, name
    match = _TOKEN.search(text)
    if match:
        return _line_no(text, match.start()), "token"
    if blocked(text):
        return 1, "library"
    return None


def _note_files(staging: Path, vault: str, day: str, target: Path) -> list[tuple[Path, str]]:
    files = [(target, target.read_text(encoding="utf-8"))]
    vault_dir = staging / vault
    if not vault_dir.is_dir():
        return files
    relative = day_relative(day)
    for child in sorted(path for path in vault_dir.iterdir() if path.is_dir()):
        note = child / relative
        if note.is_file() and not note.is_symlink() and note != target:
            files.append((note, note.read_text(encoding="utf-8")))
    return files


def _stop(message: str) -> int:
    frame = inspect.currentframe()
    caller = frame.f_back if frame else None
    line = caller.f_lineno if caller else 0
    head, sep, tail = message.partition(". Next:")
    if sep and " at " not in head:
        message = f"{head} at night.py:{line}. Next:{tail}"
    print(message, file=sys.stderr)
    return EXIT_NO_RECORDS


def _blocked(path: Path, line_no: int, name: str, *, strict: bool) -> str:
    flag = " (--strict)" if strict else ""
    return (
        f"night: blocked{flag}: {name} pattern at {path}:{line_no}; value not shown. "
        "Next: rerun grokbotscribe-night without --strict, "
        f"or run python -m grokbotscribe.preflight --mask {path}"
    )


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
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Stop on a real hit (exit 3) and do not rewrite the note.",
    )
    args = parser.parse_args(argv)

    try:
        datetime.strptime(args.day, "%Y-%m-%d")
    except ValueError:
        return _stop(
            "night: --day must be YYYY-MM-DD. Next: rerun grokbotscribe-night with --day YYYY-MM-DD."
        )

    tz_name = args.tz or system_zone()
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return _stop(
            "night: unknown timezone. Next: rerun grokbotscribe-night with --tz set to an IANA zone name."
        )

    bots: list[tuple[str, Path]] = []
    for item in args.bot:
        try:
            bots.append(_parse_bot(item))
        except argparse.ArgumentTypeError as error:
            return _stop(
                f"night: {error}. Next: pass --bot as slug=path.json and rerun grokbotscribe-night."
            )
    if not bots:
        return _stop(
            "night: no records. Next: pass --bot slug=path.json for a day that has messages, "
            "then rerun grokbotscribe-night."
        )

    now = datetime.now(ZoneInfo(tz_name))
    staging = Path(args.staging)
    kept_total = 0
    refetch_any = False
    refetch_notes: list[str] = []
    for slug, path in bots:
        projection = _load_projection(path)
        if projection is None:
            return _stop(
                f"night: cannot read {path}. Next: fix that file and rerun grokbotscribe-night with the same day."
            )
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
        if result.refetch:
            refetch_any = True
            positions = " ".join(str(item) for item in result.refetch)
            refetch_notes.append(f"{slug} positions {positions}")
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
        return _stop(
            f"night: {error}. Next: fix the staging day notes and rerun grokbotscribe-night."
        )

    if kept_total == 0:
        return _stop(
            "night: no records. Next: pass --bot slug=path.json for a day that has messages, "
            "then rerun grokbotscribe-night."
        )

    try:
        target = pull_path(staging, args.vault, args.day)
    except ValueError as error:
        return _stop(
            f"night: {error}. Next: rerun grokbotscribe-night with a vault name and day that form a safe path."
        )
    if not target.is_file():
        return _stop(
            "night: no target. Next: rerun grokbotscribe-night after the day note exists under the staging vault."
        )

    try:
        files = _note_files(staging, args.vault, args.day, target)
    except OSError as error:
        failed = error.filename or target
        return _stop(
            f"night: cannot read {failed}. Next: fix that file and rerun grokbotscribe-night with the same day."
        )

    if args.strict:
        for path, text in files:
            hit = _locate(text)
            if hit:
                line_no, name = hit
                print(_blocked(path, line_no, name, strict=True), file=sys.stderr)
                return EXIT_BLOCKED
    else:
        updated: list[tuple[Path, str]] = []
        for path, text in files:
            masked, events = mask_sensitive(text)
            if masked != text:
                try:
                    path.write_text(masked, encoding="utf-8")
                except OSError:
                    print(
                        f"night: mask failed: cannot write {path}. "
                        "Next: make that note writable and rerun grokbotscribe-night with the same day.",
                        file=sys.stderr,
                    )
                    return EXIT_BLOCKED
            for name, line_no in events:
                print(f"mask {name} line {line_no}", file=sys.stderr)
            updated.append((path, masked))
        for path, text in updated:
            hit = _locate(text)
            if hit:
                line_no, name = hit
                print(_blocked(path, line_no, name, strict=False), file=sys.stderr)
                return EXIT_BLOCKED

    if refetch_notes:
        print(
            "night: refetch: "
            + "; ".join(refetch_notes)
            + ". Next: re-read each listed position whole and rerun grokbotscribe-night for this day.",
            file=sys.stderr,
        )
    print(target)
    return EXIT_REFETCH if refetch_any else EXIT_OK


def cli() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
