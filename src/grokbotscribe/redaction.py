"""Narrow and opt-in redaction. No other package is imported."""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

_SENSITIVE_KEY = re.compile(
    r"^(?:api[_-]?key|access[_-]?token|(?:auth(?:entication|orization)?[_-]?)?token|"
    r"secret|password|authorization|private[_-]?key|passphrase|account(?:[_-]?number)?|"
    r"routing(?:[_-]?number)?|bank[_-]?account|swift|bic|otp|one[_-]?time[_-]?code)$",
    re.I,
)
_INLINE_SECRET = re.compile(
    r"(?i)(\b(?:api[ _-]?key|access[ _-]?token|auth(?:entication|orization)?[ _-]?token|"
    r"token|secret|password|passphrase)\s*(?::|=|\bis\b)\s*[\"']?)([^\s,;\"']+)([\"']?)"
)
_OPENAI_KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
_GITHUB_TOKEN = re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")
_AWS_KEY = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
_TELEGRAM_TOKEN = re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{20,}\b")
_PRIVATE_KEY = re.compile(
    r"-----BEGIN(?: [A-Z]+)* PRIVATE KEY-----[\s\S]*?-----END(?: [A-Z]+)* PRIVATE KEY-----"
)
_BEARER = re.compile(r"(?i)(\bauthorization\s*:\s*)?(\bbearer\s+)[\"']?([^\s,;\"']+)[\"']?")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_FINANCIAL_VALUE = re.compile(
    r"(?i)(\b(?:account[_ -]?number|routing(?:[_ -]?number)?|bank[_ -]?account|swift|bic)"
    r"\s*(?:(?::|=|\bis\b)\s*)?[\"']?)([A-Z0-9-]{6,})([\"']?)"
)
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
_OTP = re.compile(
    r"(?i)(\b(?:otp|one[ -]?time(?:[ -]?(?:password|code))?|verification code|2fa code)"
    r"(?:\s*(?::|=|\bis\b))?\s+)(\d{4,8})\b"
)
_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_PHONE = re.compile(
    r"(?<!\w)(?:\+\d[\d .()/-]{5,}\d|(?:\+?1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}|\d{10})(?!\w)"
)
_LONG_DIGITS = re.compile(r"(?<!\d)(?:\d[ -]?){12,}\d(?!\d)")


def _luhn(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    reverse = digits[::-1]
    for index, char in enumerate(reverse):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _redact_cards(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", match.group(0))
        if _luhn(digits):
            return REDACTED
        return match.group(0)

    return _CARD_CANDIDATE.sub(replace, value)


def _financial_replace(match: re.Match[str]) -> str:
    """Redact a number or a swift/bic code. Leave a plain word after 'account' alone."""
    label = match.group(1)
    token = match.group(2)
    kind = re.sub(r"[\s:=\"']+$", "", label).lower()
    if kind in {"swift", "bic"} or any(char.isdigit() for char in token):
        return f"{label}{REDACTED}{match.group(3)}"
    return match.group(0)


def narrow_text(value: str) -> str:
    """Always-on pass. Leaves email, phone, and non-card digit runs alone."""
    value = _PRIVATE_KEY.sub(REDACTED, value)
    value = _OPENAI_KEY.sub(REDACTED, value)
    value = _GITHUB_TOKEN.sub(REDACTED, value)
    value = _AWS_KEY.sub(REDACTED, value)
    value = _TELEGRAM_TOKEN.sub(REDACTED, value)
    value = _JWT.sub(REDACTED, value)
    value = _BEARER.sub(lambda match: f"{match.group(1) or ''}{match.group(2)}{REDACTED}", value)
    value = _INLINE_SECRET.sub(r"\1" + REDACTED + r"\3", value)
    value = _FINANCIAL_VALUE.sub(_financial_replace, value)
    value = _IBAN.sub(REDACTED, value)
    value = _OTP.sub(r"\1" + REDACTED, value)
    return _redact_cards(value)


def broad_text(value: str) -> str:
    """Opt-in pass: email, phone, and generic long digit runs."""
    value = _EMAIL.sub(REDACTED, value)
    value = _PHONE.sub(REDACTED, value)
    return _LONG_DIGITS.sub(REDACTED, value)


def redact_text(value: str, *, archive_redaction: bool = False) -> str:
    value = narrow_text(value)
    if archive_redaction:
        value = broad_text(value)
    return value

_MASK_ASSIGNMENT = re.compile(
    r"(?i)(\b(password|passwd|secret|api[_-]?key|token)[ \t]*[:=][ \t]*)(\S{6,})"
)
_XOX = re.compile(r"\bxox[a-zA-Z]-[A-Za-z0-9-]+")
_AIZA = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}")


def _line_no(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _already_marked(value: str) -> bool:
    return value == REDACTED or value.startswith(REDACTED)


def _assignment_value(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def mask_sensitive(text: str) -> tuple[str, list[tuple[str, int]]]:
    """Mask matched values. Skip a value that is already the marker.

    Returns the new text and one (pattern name, 1-based line) per mask.
    The matched value is not included.
    """
    events: list[tuple[str, int]] = []

    def apply(pattern: re.Pattern[str], current: str, replace):
        def wrapper(match: re.Match[str]) -> str:
            new, name = replace(match)
            if new == match.group(0) or name is None:
                return match.group(0)
            events.append((name, _line_no(current, match.start())))
            return new

        return pattern.sub(wrapper, current)

    def assignment(match: re.Match[str]) -> tuple[str, str | None]:
        raw = match.group(3)
        if _already_marked(_assignment_value(raw)):
            return match.group(0), None
        name = re.sub(r"[^a-z0-9]+", "_", match.group(2).lower()).strip("_")
        if raw == _assignment_value(raw):
            return match.group(1) + REDACTED, name
        return match.group(1) + raw[0] + REDACTED + raw[-1], name

    def whole(name: str):
        def replace(match: re.Match[str]) -> tuple[str, str | None]:
            if _already_marked(match.group(0)):
                return match.group(0), None
            return REDACTED, name

        return replace

    def bearer(match: re.Match[str]) -> tuple[str, str | None]:
        token = match.group(3)
        if _already_marked(token):
            return match.group(0), None
        prefix = f"{match.group(1) or ''}{match.group(2)}"
        return prefix + REDACTED, "bearer"

    def inline(match: re.Match[str]) -> tuple[str, str | None]:
        if _already_marked(match.group(2)):
            return match.group(0), None
        return match.group(1) + REDACTED + match.group(3), "inline"

    def financial(match: re.Match[str]) -> tuple[str, str | None]:
        new = _financial_replace(match)
        if new == match.group(0) or _already_marked(match.group(2)):
            return match.group(0), None
        return new, "financial"

    def otp(match: re.Match[str]) -> tuple[str, str | None]:
        if _already_marked(match.group(2)):
            return match.group(0), None
        return match.group(1) + REDACTED, "otp"

    def card(match: re.Match[str]) -> tuple[str, str | None]:
        digits = re.sub(r"\D", "", match.group(0))
        if not _luhn(digits) or _already_marked(match.group(0)):
            return match.group(0), None
        return REDACTED, "card"

    text = apply(_MASK_ASSIGNMENT, text, assignment)
    text = apply(_PRIVATE_KEY, text, whole("private_key"))
    text = apply(_OPENAI_KEY, text, whole("openai_key"))
    text = apply(_GITHUB_TOKEN, text, whole("github_token"))
    text = apply(_AWS_KEY, text, whole("aws_key"))
    text = apply(_TELEGRAM_TOKEN, text, whole("telegram_token"))
    text = apply(_JWT, text, whole("jwt"))
    text = apply(_BEARER, text, bearer)
    text = apply(_XOX, text, whole("xox"))
    text = apply(_AIZA, text, whole("aiza"))
    text = apply(_INLINE_SECRET, text, inline)
    text = apply(_FINANCIAL_VALUE, text, financial)
    text = apply(_IBAN, text, whole("iban"))
    text = apply(_OTP, text, otp)
    text = apply(_CARD_CANDIDATE, text, card)
    return text, events
