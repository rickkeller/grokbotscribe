"""Source-agnostic renderer. It writes one bot's staging input and nothing else."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .notes import atomic_write, preserve_outside, records_slice, render_note, render_record
from .paths import bot_input_path
from .redaction import redact_text

_TIMESTAMP = re.compile(
    r"<timestamp>\s*"
    r"[A-Za-z]+,\s+(?P<month>[A-Za-z]+)\.?\s+(?P<day>\d{1,2}),\s+(?P<year>\d{4}),\s+"
    r"(?P<hour>\d{1,2}):(?P<minute>\d{2})\s*(?P<ampm>AM|PM)"
    r"\s*\((?P<offset>UTC[^)]*)\)\s*</timestamp>",
    re.I,
)
_USER_QUERY = re.compile(r"<user_query>(.*?)</user_query>", re.S)
_HIDDEN = ("[GROK_BOT_HIDDEN_PROMPT]", "[SAND_HIDDEN_PROMPT]")
_TURN_ID = re.compile(r"\[t\d+u\]")
_SENT_FROM = re.compile(r"\[Sent from machine [^\]]*\]")
_OMITTED = re.compile(r"\[\.\.\.\s*\d+\s*chars omitted\s*\.\.\.\]")
_MONTHS = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}


@dataclass
class RenderResult:
    path: Path | None
    written: bool
    kept: int
    log: list[str] = field(default_factory=list)
    refetch: list[int] = field(default_factory=list)


def render_day(
    projection: dict,
    *,
    staging_root: Path,
    vault_key: str,
    bot_slug: str,
    day: str,
    timezone: str,
    processed_at: datetime,
    user_sender: str = "user",
    archive_redaction: bool = False,
) -> RenderResult:
    """Render one bot's FULL projection for one local day into that bot's input file."""
    zone = ZoneInfo(timezone)
    messages = list(projection.get("messages") or [])
    messages.sort(key=lambda item: int(item.get("position", 0)))
    clock: datetime | None = None
    kept: list[dict] = []
    log: list[str] = []
    refetch: list[int] = []
    seen_turns: set[str] = set()
    seen_tools: set[str] = set()
    for message in messages:
        role = message.get("role")
        position = int(message.get("position"))
        parts = _parts(message.get("content"))
        stamped = _timestamp_in(parts, zone)
        if role == "user" and stamped is not None and not _is_agent(parts):
            clock = stamped
        visible, truncated = _visible_parts(role, parts, log, position, seen_tools)
        if truncated:
            # The projection is the whole chat. Return a re-fetch only for this day.
            placed = clock.astimezone(zone).date().isoformat() if clock is not None else None
            if placed == day:
                refetch.append(position)
                log.append(f"truncated position {position}; re-fetch with position=")
            continue
        if not visible:
            continue
        when = clock
        if when is None:
            log.append(f"unplaced position {position}")
            continue
        local = when.astimezone(zone)
        if local.date().isoformat() != day:
            continue
        for index, (text, turn_id) in enumerate(visible, start=1):
            if turn_id and turn_id in seen_turns:
                log.append(f"duplicate turn {turn_id} position {position}")
                continue
            if turn_id:
                seen_turns.add(turn_id)
            part = f"-{index}" if len(visible) > 1 else ""
            block = f"gbs-{bot_slug}-{position}{part}"
            kept.append(
                {
                    "block": block,
                    "source": bot_slug,
                    "hhmm": local.strftime("%H:%M"),
                    "sort": (local, position, index),
                    "text": redact_text(text, archive_redaction=archive_redaction),
                    "identity": f"{bot_slug}:{position}{part}",
                    "utc": when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                    "sender": user_sender if role == "user" else bot_slug,
                }
            )
    kept.sort(key=lambda item: item["sort"])
    target = bot_input_path(staging_root, vault_key, bot_slug, day)
    if not kept and not target.exists():
        return RenderResult(path=None, written=False, kept=0, log=log, refetch=refetch)
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    merged_records, new_count = _merge_records(existing, kept, log)
    if existing and records_slice(existing) is not None and _same_records(existing, merged_records):
        return RenderResult(path=target, written=False, kept=len(kept), log=log, refetch=refetch)
    generated = render_note(
        day=day,
        source_chats=[bot_slug],
        records=merged_records,
        processed_at=processed_at.isoformat(),
        total_messages=merged_records.count("### "),
        new_messages=new_count,
    )
    content = preserve_outside(existing, generated) if existing else generated
    written = atomic_write(staging_root, target, content)
    return RenderResult(path=target, written=written, kept=len(kept), log=log, refetch=refetch)


def _parts(content: object) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [part for part in content if isinstance(part, dict)]
    return []


def _part_text(part: dict) -> str:
    text = part.get("text")
    if isinstance(text, str):
        return text
    return ""


def _is_agent(parts: list[dict]) -> bool:
    for part in parts:
        text = _part_text(part)
        if re.search(r"(?m)^\[agent\]\b", text) or text.startswith("[agent]"):
            return True
        before = text.split("<user_query>", 1)[0]
        if "[agent]" in before:
            return True
    return False


def _timestamp_in(parts: list[dict], zone: ZoneInfo) -> datetime | None:
    for part in parts:
        found = _TIMESTAMP.search(_part_text(part))
        if found:
            return _parse_stamp(found, zone)
    return None


def _parse_stamp(found: re.Match[str], zone: ZoneInfo) -> datetime:
    month = _MONTHS.get(found.group("month").lower().rstrip("."))
    if month is None:
        raise ValueError("unreadable timestamp month")
    hour = int(found.group("hour"))
    ampm = found.group("ampm").upper()
    if ampm == "PM" and hour != 12:
        hour += 12
    if ampm == "AM" and hour == 12:
        hour = 0
    local = datetime(
        int(found.group("year")),
        month,
        int(found.group("day")),
        hour,
        int(found.group("minute")),
        tzinfo=_offset(found.group("offset"), zone),
    )
    return local


def _offset(raw: str, zone: ZoneInfo):
    text = raw.strip().upper().removeprefix("UTC")
    if not text:
        return zone
    sign = 1
    if text[0] in "+-":
        sign = -1 if text[0] == "-" else 1
        text = text[1:]
    else:
        return zone
    if ":" in text:
        hours, minutes = text.split(":", 1)
    elif len(text) <= 2:
        hours, minutes = text, "0"
    else:
        hours, minutes = text[:-2], text[-2:]
    from datetime import timedelta, timezone

    return timezone(sign * timedelta(hours=int(hours or 0), minutes=int(minutes or 0)))


def _clean_user(text: str) -> tuple[str, str | None]:
    found = _TURN_ID.search(text)
    turn_id = found.group(0) if found else None
    cleaned = _SENT_FROM.sub("", _TURN_ID.sub("", text))
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, turn_id


def _omitted(value: str) -> bool:
    return _OMITTED.search(value) is not None


def _payload(raw: object) -> tuple[dict, bool]:
    """Return the tool input object and whether it was truncated."""
    if isinstance(raw, dict):
        blob = " ".join(item for item in raw.values() if isinstance(item, str))
        return raw, _omitted(blob)
    if isinstance(raw, str):
        if _omitted(raw):
            return {}, True
        try:
            import json

            parsed = json.loads(raw)
        except (ValueError, TypeError):
            return {}, True
        if isinstance(parsed, dict):
            return parsed, False
        return {}, True
    return {}, False


def _option_line(option: object) -> str:
    if isinstance(option, str) and option.strip():
        return f"- {option.strip()}"
    if isinstance(option, dict):
        label = option.get("label") or option.get("text") or option.get("name") or ""
        description = option.get("description") or ""
        if isinstance(label, str) and label.strip():
            if isinstance(description, str) and description.strip():
                return f"- {label.strip()}: {description.strip()}"
            return f"- {label.strip()}"
    return ""


def _question_text(payload: dict) -> str:
    prompt = payload.get("prompt") or payload.get("question") or ""
    if not isinstance(prompt, str):
        prompt = ""
    lines = [prompt.strip()] if prompt.strip() else []
    options = payload.get("options") or payload.get("choices") or []
    if isinstance(options, list):
        for option in options:
            line = _option_line(option)
            if line:
                lines.append(line)
    return "\n".join(lines).strip()


def _query_bodies(text: str, log: list[str], position: int) -> list[str]:
    """Return user_query bodies. A closing tag with no opening tag is logged."""
    if "<user_query>" in text:
        return _USER_QUERY.findall(text)
    if "</user_query>" not in text:
        return []
    log.append(f"unopened user_query position {position}")
    if text.count("</user_query>") != 1:
        log.append(f"dropped unsafe unopened position {position}")
        return []
    head = text.split("</user_query>", 1)[0]
    residue = _TIMESTAMP.sub("", head)
    if "<" in residue or ">" in residue:
        log.append(f"dropped unsafe unopened position {position}")
        return []
    return [head]


def _keep_user_body(
    body: str, log: list[str], position: int
) -> tuple[str, str | None] | None:
    if _omitted(body):
        return None
    if any(marker in body for marker in _HIDDEN):
        log.append(f"dropped hidden position {position}")
        return None
    cleaned, turn_id = _clean_user(_TIMESTAMP.sub("", body).strip())
    if not cleaned:
        log.append(f"dropped timestamp-only position {position}")
        return None
    if cleaned.startswith("Automation"):
        log.append(f"dropped automation position {position}")
        return None
    return cleaned, turn_id


def _visible_parts(
    role: object,
    parts: list[dict],
    log: list[str],
    position: int,
    seen_tools: set[str],
) -> tuple[list[tuple[str, str | None]], bool]:
    if role == "user":
        if _is_agent(parts):
            log.append(f"dropped agent position {position}")
            return [], False
        queries: list[tuple[str, str | None]] = []
        truncated = False
        for part in parts:
            text = _part_text(part)
            if _omitted(text):
                truncated = True
                continue
            if (
                "<memory_context>" in text
                and "<user_query>" not in text
                and "</user_query>" not in text
            ):
                log.append(f"dropped memory position {position}")
                continue
            for body in _query_bodies(text, log, position):
                if _omitted(body):
                    truncated = True
                    continue
                kept = _keep_user_body(body, log, position)
                if kept is not None:
                    queries.append(kept)
        return queries, truncated
    if role != "assistant":
        return [], False
    replies: list[tuple[str, str | None]] = []
    truncated = False
    for part in parts:
        if part.get("type") in {"question_card", "question"}:
            body = _question_text(part)
            if body:
                replies.append((body, None))
            else:
                log.append(f"dropped empty question card position {position}")
            continue
        if part.get("type") != "tool_use":
            continue
        name = part.get("name")
        if name not in {"SendToUser", "SendQuestion"}:
            continue
        tool_id = part.get("id")
        if isinstance(tool_id, str) and tool_id:
            if tool_id in seen_tools:
                log.append(f"duplicate tool_use {tool_id} position {position}")
                continue
            seen_tools.add(tool_id)
        payload, cut = _payload(part.get("input"))
        if cut:
            truncated = True
            continue
        if name == "SendQuestion":
            body = _question_text(payload)
            if body:
                replies.append((body, None))
            else:
                log.append(f"dropped empty question position {position}")
            continue
        content = payload.get("content", part.get("content"))
        if isinstance(content, str) and _omitted(content):
            truncated = True
            continue
        if isinstance(content, str) and content.strip():
            replies.append((content.strip(), None))
    return replies, truncated


def _merge_records(existing: str, kept: list[dict], log: list[str]) -> tuple[str, int]:
    prior = _existing_blocks(existing)
    ordered: list[str] = []
    seen: set[str] = set()
    new_count = 0
    for item in kept:
        block = item["block"]
        seen.add(block)
        if block in prior:
            if item["text"] not in prior[block]:
                log.append(f"kept archived text for {block}")
            ordered.append(prior[block].rstrip() + "\n")
            continue
        new_count += 1
        ordered.append(
            render_record(
                local_hhmm=item["hhmm"],
                block_id=block,
                text=item["text"],
                source_chat=item["source"],
                source_identity=item["identity"],
                timestamp_utc=item["utc"],
                sender=item["sender"],
            )
        )
    for block, body in prior.items():
        if block not in seen:
            ordered.append(body.rstrip() + "\n")
    return "\n".join(part.rstrip() for part in ordered if part.strip()), new_count


def _existing_blocks(existing: str) -> dict[str, str]:
    region = records_slice(existing)
    if not region:
        return {}
    blocks: dict[str, str] = {}
    current_id = None
    current: list[str] = []
    for line in region.splitlines():
        if line.startswith("### "):
            if current_id is not None:
                blocks[current_id] = "\n".join(current).rstrip() + "\n"
            matched = re.search(r"\^(gbs-[A-Za-z0-9-]+)", line)
            current_id = matched.group(1) if matched else None
            current = [line]
        elif current_id is not None:
            current.append(line)
    if current_id is not None:
        blocks[current_id] = "\n".join(current).rstrip() + "\n"
    return blocks


def _same_records(existing: str, merged: str) -> bool:
    old_region = (records_slice(existing) or "").strip()
    return old_region == merged.strip()
