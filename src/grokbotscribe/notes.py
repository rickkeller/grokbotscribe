"""Shared note markers, fences, and atomic writes."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from .paths import UnsafeStagingPath, safe_root

RECORDS_BEGIN = "<!-- grokbotscribe:BEGIN daily-records -->"
RECORDS_END = "<!-- grokbotscribe:END daily-records -->"
MARKER = re.compile(r"\^gbs-[A-Za-z0-9-]+")


def fence_for(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"~+", text)), default=0)
    return "~" * max(3, longest + 1)


def render_record(
    *,
    local_hhmm: str,
    block_id: str,
    text: str,
    source_chat: str,
    source_identity: str,
    timestamp_utc: str,
    sender: str,
    attachments: tuple[str, ...] = (),
) -> str:
    import json

    fence = fence_for(text)
    attachment_lines = "".join(f"- attachment: {json.dumps(item, ensure_ascii=False)}\n" for item in attachments)
    body = "\n".join(
        [
            f"### {local_hhmm} — Grok Bot message ^{block_id}",
            f"{fence}text",
            text,
            fence,
            f"- source_chat: {source_chat}",
            f"- source_identity: {source_identity}",
            f"- timestamp_utc: {json.dumps(timestamp_utc, ensure_ascii=False)}",
            f"- sender: {json.dumps(sender, ensure_ascii=False)}",
            "- classification: unclassified",
        ]
    )
    if attachment_lines:
        body = body + "\n" + attachment_lines.rstrip()
    return body + "\n"


def render_note(
    *,
    day: str,
    source_chats: list[str],
    records: str,
    processed_at: str,
    total_messages: int,
    new_messages: int,
) -> str:
    import json

    chats = "\n".join(f"  - {json.dumps(chat, ensure_ascii=False)}" for chat in source_chats)
    return "\n".join(
        [
            "---",
            f"date: {day}",
            "source_chats:",
            chats,
            f"total_messages: {total_messages}",
            f"new_messages: {new_messages}",
            f"processed_at: {processed_at}",
            "---",
            "",
            f"# Grok Bot Archive — {day}",
            "",
            "## Daily Summary",
            "",
            "Deterministic raw-message archive; summarization is not enabled in this MVP.",
            "",
            "## Projects Mentioned",
            "",
            "None (classification is not enabled).",
            "",
            "## Extracted Tasks, Ideas, and Decisions",
            "",
            "None (extraction is not enabled).",
            "",
            "## Complete Conversation Records",
            "",
            RECORDS_BEGIN,
            records.rstrip(),
            RECORDS_END,
            "",
        ]
    )


def records_slice(text: str) -> str | None:
    begin = text.find(RECORDS_BEGIN)
    end = text.find(RECORDS_END)
    if begin < 0 or end < begin:
        return None
    return text[begin + len(RECORDS_BEGIN) : end]


def markers_in(text: str) -> set[str]:
    region = records_slice(text)
    if region is None:
        return set()
    return set(MARKER.findall(region))


def preserve_outside(existing: str, generated: str) -> str:
    begin = existing.find(RECORDS_BEGIN)
    end = existing.find(RECORDS_END)
    new_begin = generated.find(RECORDS_BEGIN)
    new_end = generated.find(RECORDS_END)
    if begin < 0 or end < begin or new_begin < 0 or new_end < new_begin:
        return generated
    return existing[:begin] + generated[new_begin : new_end + len(RECORDS_END)] + existing[end + len(RECORDS_END) :]


def atomic_write(staging_root: Path, target: Path, content: str) -> bool:
    """Write only when bytes change. Returns True when the file was replaced."""
    root = safe_root(staging_root)
    concrete = Path(os.path.abspath(target))
    try:
        concrete.relative_to(root)
    except ValueError as error:
        raise UnsafeStagingPath("unsafe staging target") from error
    if concrete.exists() and concrete.is_symlink():
        raise UnsafeStagingPath("unsafe staging symlink")
    if concrete.exists() and concrete.read_text(encoding="utf-8") == content:
        return False
    concrete.parent.mkdir(parents=True, exist_ok=True)
    if concrete.is_symlink() or any(parent.is_symlink() for parent in concrete.parents if parent != parent.parent):
        raise UnsafeStagingPath("unsafe staging symlink")
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=concrete.parent, delete=False) as temp:
        temp.write(content)
        temporary = Path(temp.name)
    os.replace(temporary, concrete)
    return True
