"""Upload gate for a nightly caller.

Card-shaped runs use the library Luhn check inside the always-on narrow
pass. A digit run that fails that check is left alone. This module has no
second digit-length rule.

Exit 0: the always-on pass would not change the text.
Exit 3: the always-on pass would change the text. Do not upload.
Exit 2: no file was named, or a file could not be read.

The nightly caller stays outside this package. It should run
``python -m grokbotscribe.preflight`` on the same text it used to scan,
then drop its own digit rule. Host paths and the schedule stay in that caller.
"""

from __future__ import annotations

import sys
from pathlib import Path

from grokbotscribe.redaction import narrow_text

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_BLOCKED = 3


def blocked(text: str) -> bool:
    """True when the always-on pass would change the text."""
    return narrow_text(text) != text


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print(
            "usage: python -m grokbotscribe.preflight FILE ...",
            file=sys.stderr,
        )
        return EXIT_USAGE
    for arg in args:
        if arg == "-":
            text = sys.stdin.read()
        else:
            path = Path(arg)
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                print(f"preflight: cannot read {path}", file=sys.stderr)
                return EXIT_USAGE
        if blocked(text):
            print("preflight: blocked", file=sys.stderr)
            return EXIT_BLOCKED
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
