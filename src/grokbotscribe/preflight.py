"""Upload gate for a nightly caller.

Card-shaped runs use the library Luhn check inside the always-on narrow
pass. A digit run that fails that check is left alone. This module has no
second digit-length rule.

Exit 0: the always-on pass would not change the text, and the assignment
scan has no real hit.
Exit 3: the always-on pass would change the text, or the assignment scan
has a real hit. Do not upload.
Exit 2: no file was named, or a file could not be read.

The assignment scan is the nightly caller's labeled-value pattern. Spaces
and tabs stay on one line, so a redaction marker on the next line is not
this hit. A value that is only that marker, or starts with it, is not a
hit. The always-on pass still blocks a real value it would change.

The nightly caller stays outside this package. It should run
``python -m grokbotscribe.preflight`` on the same text it used to scan,
then drop its own digit rule and its own assignment scan. Host paths and
the schedule stay in that caller.

``--mask`` rewrites each named file, keeps the label, replaces the value
with the redaction marker, skips a value that is already that marker, and
prints one stderr line per mask: ``mask <pattern> line <n>``. It does not
print the value. Exit 0 means upload. Do not pass ``--mask`` on a publish
path. ``grokbotscribe-night`` masks by default. ``--strict`` is the stop.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from grokbotscribe.redaction import REDACTED, mask_sensitive, narrow_text

# Spaces stay on one line. A marker on the following line is not this hit.
_ASSIGNMENT = re.compile(
    r"(?i)\b(?:password|passwd|secret|api[_-]?key|token)[ \t]*[:=][ \t]*(\S{6,})"
)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3


def _assignment_value(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def assignment_blocked(text: str) -> bool:
    """True when a same-line labeled value is not the redaction marker."""
    for match in _ASSIGNMENT.finditer(text):
        value = _assignment_value(match.group(1))
        if value == REDACTED or value.startswith(REDACTED):
            continue
        return True
    return False


def blocked(text: str) -> bool:
    """True when the upload should stop."""
    return assignment_blocked(text) or narrow_text(text) != text


def _first_hit(text: str) -> tuple[int, str] | None:
    """First hit as (line, pattern name). The matched value is not returned."""
    _masked, events = mask_sensitive(text)
    if events:
        name, line_no = events[0]
        return line_no, name
    if assignment_blocked(text):
        return 1, "assignment"
    if narrow_text(text) != text:
        return 1, "library"
    return None


def _read_arg(arg: str) -> tuple[str | None, Path | None, int | None]:
    if arg == "-":
        return sys.stdin.read(), None, None
    path = Path(arg)
    try:
        return path.read_text(encoding="utf-8"), path, None
    except (OSError, UnicodeError):
        print(
            f"preflight: cannot read {path}. Next: fix that file and rerun python -m grokbotscribe.preflight on it.",
            file=sys.stderr,
        )
        return None, path, EXIT_USAGE


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    mask = False
    if args and args[0] == "--mask":
        mask = True
        args = args[1:]
    if not args or args[0] in {"-h", "--help"}:
        print(
            "usage: python -m grokbotscribe.preflight [--mask] FILE ... "
            "Next: pass at least one file.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    for arg in args:
        text, path, error = _read_arg(arg)
        if error is not None or text is None:
            return EXIT_USAGE
        if mask:
            masked, events = mask_sensitive(text)
            if path is not None and masked != text:
                path.write_text(masked, encoding="utf-8")
            elif path is None and masked != text:
                sys.stdout.write(masked)
            for name, line_no in events:
                print(f"mask {name} line {line_no}", file=sys.stderr)
            continue
        hit = _first_hit(text)
        if hit:
            line_no, name = hit
            where = path if path is not None else "stdin"
            print(
                f"preflight: blocked: {name} pattern at {where}:{line_no}; value not shown. "
                f"Next: python -m grokbotscribe.preflight --mask {where}",
                file=sys.stderr,
            )
            return EXIT_BLOCKED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
