"""Fixture proof for the local renderer and the box-side merge. No vault write."""

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from grokbotscribe.merge import merge_day
from grokbotscribe.paths import UnsafeStagingPath, bot_input_path
from grokbotscribe.redaction import redact_text
from grokbotscribe.render import render_day

DAY = "2026-12-12"
ZONE = "America/New_York"
WHEN = datetime(2026, 12, 13, 2, 5, tzinfo=ZoneInfo(ZONE))
STAMP = "<timestamp>Saturday, Dec 12, 2026, 9:04 PM (UTC-5)</timestamp>"


def _user(position: int, query: str, extra: str = "") -> dict:
    return {
        "role": "user",
        "position": position,
        "content": [{"type": "text", "text": f"{STAMP}\n{extra}<user_query>{query}</user_query>"}],
    }


def _reply(position: int, content: str) -> dict:
    return {
        "role": "assistant",
        "position": position,
        "content": [
            {"type": "thinking", "text": "hidden"},
            {"type": "tool_use", "name": "OtherTool", "input": {"id": "nope"}},
            {"type": "tool_use", "name": "SendToUser", "input": {"content": content}},
        ],
    }


def _render(tmp: Path, messages: list[dict], **kwargs):
    return render_day(
        {"projection": "full", "messages": messages},
        staging_root=tmp,
        vault_key=kwargs.pop("vault_key", "primary"),
        bot_slug=kwargs.pop("bot_slug", "assistant"),
        day=kwargs.pop("day", DAY),
        timezone=ZONE,
        processed_at=WHEN,
        user_sender="You",
        **kwargs,
    )


def test_keeps_visible_text_and_drops_hidden(tmp_path: Path) -> None:
    result = _render(
        tmp_path,
        [
            _user(10, "hello there"),
            _reply(12, "hello back"),
            {
                "role": "user",
                "position": 14,
                "content": [{"type": "text", "text": f"{STAMP}\n[agent]\n<user_query>from another bot</user_query>"}],
            },
            _user(16, "[GROK_BOT_HIDDEN_PROMPT] do not keep"),
            _user(18, "Automation ran a job"),
            {
                "role": "user",
                "position": 20,
                "content": [{"type": "text", "text": "<memory_context>old</memory_context>"}],
            },
            _user(22, ""),
        ],
    )
    assert result.written is True
    text = result.path.read_text(encoding="utf-8")
    assert "hello there" in text
    assert "hello back" in text
    assert "^gbs-assistant-10" in text
    assert "^gbs-assistant-12" in text
    assert "from another bot" not in text
    assert "do not keep" not in text
    assert "Automation ran" not in text
    assert "old" not in text
    assert "hidden" not in text
    assert "OtherTool" not in text
    assert str(tmp_path) in str(result.path)
    assert "primary" in str(result.path)
    assert "assistant" in result.path.parts


def test_card_bank_and_code_are_narrow_email_is_not() -> None:
    card = "4111 1111 1111 1111"
    assert redact_text(f"pay {card}") == "pay [REDACTED]"
    assert redact_text("account number 123456789") == "account number [REDACTED]"
    assert redact_text("one-time code 654321") == "one-time code [REDACTED]"
    assert "ada@example.com" in redact_text("mail ada@example.com")
    assert "4111111111111112" in redact_text("ref 4111111111111112")
    broad = redact_text("mail ada@example.com ref 4111111111111112", archive_redaction=True)
    assert "ada@example.com" not in broad
    assert "4111111111111112" not in broad


def test_rerun_does_not_rewrite_and_outside_text_survives(tmp_path: Path) -> None:
    messages = [_user(10, "hello there"), _reply(12, "hello back")]
    first = _render(tmp_path, messages)
    path = first.path
    path.write_text(path.read_text(encoding="utf-8").replace("## Daily Summary", "## Daily Summary\n\nHand note stays."), encoding="utf-8")
    before = path.read_bytes()
    stamp = path.stat().st_mtime_ns
    second = _render(tmp_path, messages)
    assert second.written is False
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == stamp
    added = messages + [_user(30, "later line")]
    third = _render(tmp_path, added)
    assert third.written is True
    text = path.read_text(encoding="utf-8")
    assert "Hand note stays." in text
    assert "later line" in text
    assert "^gbs-assistant-10" in text


def test_merge_combines_primary_and_copies_other_without_mixing(tmp_path: Path) -> None:
    _render(tmp_path, [_user(10, "later note"), _user(2, "earlier note")], bot_slug="assistant")
    _render(tmp_path, [_user(4, "scout line")], bot_slug="job-scout")
    _render(
        tmp_path,
        [_user(7, "other line")],
        vault_key="other",
        bot_slug="other-bot",
    )
    merged = merge_day(staging_root=tmp_path, day=DAY, processed_at=WHEN)
    primary_note = tmp_path / "pull" / "primary" / "01 Daily Archives" / "Grok Bot" / "2026" / "2026-12" / f"{DAY}.md"
    other_note = tmp_path / "pull" / "other" / "01 Daily Archives" / "Grok Bot" / "2026" / "2026-12" / f"{DAY}.md"
    assert primary_note in merged.written
    primary_text = primary_note.read_text(encoding="utf-8")
    assert "## assistant" in primary_text
    assert "## job-scout" in primary_text
    assert "^gbs-job-scout-4" in primary_text
    assert primary_text.index("^gbs-assistant-2") < primary_text.index("^gbs-assistant-10")
    assert "other line" not in primary_text
    assert "other-bot" not in primary_text
    other_text = other_note.read_text(encoding="utf-8")
    assert "other line" in other_text
    assert "later note" not in other_text
    assert "## assistant" not in other_text
    before = primary_note.read_bytes()
    stamp = primary_note.stat().st_mtime_ns
    again = merge_day(staging_root=tmp_path, day=DAY, processed_at=WHEN)
    assert primary_note in again.unchanged
    assert primary_note.read_bytes() == before
    assert primary_note.stat().st_mtime_ns == stamp


def test_symlink_is_refused(tmp_path: Path) -> None:
    linked = tmp_path / "linked"
    linked.symlink_to(tmp_path)
    with pytest.raises(UnsafeStagingPath):
        bot_input_path(linked, "primary", "assistant", DAY)


def test_renderer_does_not_touch_a_vault_tree(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    staging = tmp_path / "staging"
    _render(staging, [_user(10, "local only")])
    assert list(vault.rglob("*")) == []
    written = list(staging.rglob("*.md"))
    assert written
    assert all("vault" not in path.parts for path in written)


def test_merge_skips_a_non_vault_folder(tmp_path: Path) -> None:
    _render(tmp_path, [_user(10, "later note")], bot_slug="assistant")
    stray = tmp_path / "not_a_vault"
    stray.mkdir()
    (stray / "notes").write_text("leave me", encoding="utf-8")
    merged = merge_day(staging_root=tmp_path, day=DAY, processed_at=WHEN)
    assert any("skipped non-vault not_a_vault" in line for line in merged.log)
    assert (stray / "notes").read_text(encoding="utf-8") == "leave me"
    primary_note = tmp_path / "pull" / "primary" / "01 Daily Archives" / "Grok Bot" / "2026" / "2026-12" / f"{DAY}.md"
    assert primary_note in merged.written


def test_plain_account_word_is_not_redacted() -> None:
    assert redact_text("an account manager") == "an account manager"
    assert redact_text("Customer Account Overview") == "Customer Account Overview"
    assert redact_text("account number 123456789") == "account number [REDACTED]"


def test_strips_turn_id_and_sent_from_and_dedupes(tmp_path: Path) -> None:
    first = _user(10, "[t12u]\n[Sent from machine phone]\nhello there")
    second = _user(40, "[t12u]\nhello there again")
    result = _render(tmp_path, [first, second, _reply(12, "hello back")])
    text = result.path.read_text(encoding="utf-8")
    assert "hello there" in text
    assert "[t12u]" not in text
    assert "Sent from machine" not in text
    assert "hello there again" not in text
    assert text.count("^gbs-assistant-10") == 1
    assert any("duplicate turn [t12u] position 40" in line for line in result.log)


def _user_on(position: int, query: str, stamp: str) -> dict:
    return {
        "role": "user",
        "position": position,
        "content": [{"type": "text", "text": f"{stamp}\n<user_query>{query}</user_query>"}],
    }


def test_truncated_input_is_logged_for_refetch(tmp_path: Path) -> None:
    truncated_reply = {
        "role": "assistant",
        "position": 12,
        "content": [
            {
                "type": "tool_use",
                "name": "SendToUser",
                "input": "long reply [... 4200 chars omitted ...]",
            }
        ],
    }
    truncated_user = _user(10, "start [... 90 chars omitted ...] end")
    result = _render(tmp_path, [truncated_user, truncated_reply])
    assert result.path is None
    assert result.refetch == [10, 12]
    assert any("re-fetch with position=" in line for line in result.log)


def test_refetch_list_is_only_the_rendered_day(tmp_path: Path) -> None:
    nov = "<timestamp>Monday, Nov 23, 2026, 9:04 AM (UTC-5)</timestamp>"
    dec1 = "<timestamp>Tuesday, Dec 1, 2026, 9:04 AM (UTC-5)</timestamp>"
    dec10 = "<timestamp>Thursday, Dec 10, 2026, 9:04 AM (UTC-5)</timestamp>"
    messages = [
        _user_on(151, "scout [... 40 chars omitted ...] old", nov),
        {
            "role": "assistant",
            "position": 152,
            "content": [
                {
                    "type": "tool_use",
                    "name": "SendToUser",
                    "input": "reply [... 20 chars omitted ...]",
                }
            ],
        },
        _user_on(226, "scout [... 12 chars omitted ...] later", dec1),
        _user_on(300, "kept on the tenth", dec10),
        _user_on(310, "cut [... 8 chars omitted ...] today", dec10),
    ]
    tenth = _render(tmp_path, messages, day="2026-12-10", bot_slug="job-scout")
    assert tenth.refetch == [310]
    assert not any("position 151" in line or "position 226" in line for line in tenth.log)
    empty = _render(tmp_path, messages, day="2026-12-11", bot_slug="other-bot")
    assert empty.refetch == []
    assert empty.path is None
    assert not any("truncated position" in line for line in empty.log)
    earlier = _render(tmp_path, messages, day="2026-11-23", bot_slug="job-scout")
    assert earlier.refetch == [151, 152]


def test_question_prompt_and_options_are_kept(tmp_path: Path) -> None:
    question = {
        "role": "assistant",
        "position": 12,
        "content": [
            {
                "type": "tool_use",
                "name": "SendQuestion",
                "input": {
                    "prompt": "Which day?",
                    "options": [{"label": "Dec 10"}, {"label": "Dec 11"}],
                },
            },
            {"type": "question_card", "prompt": "Card prompt", "options": ["Yes", "No"]},
        ],
    }
    result = _render(tmp_path, [_user(10, "ask me"), question])
    text = result.path.read_text(encoding="utf-8")
    assert "Which day?" in text
    assert "- Dec 10" in text
    assert "- Dec 11" in text
    assert "Card prompt" in text
    assert "- Yes" in text
    assert "- No" in text


def _send(position: int, content: str, tool_id: str) -> dict:
    return {
        "role": "assistant",
        "position": position,
        "content": [
            {
                "type": "tool_use",
                "id": tool_id,
                "name": "SendToUser",
                "input": {"content": content},
            }
        ],
    }


def test_replays_of_one_send_to_user_are_kept_once(tmp_path: Path) -> None:
    tool_id = "toolu_017rqreplay"
    result = _render(
        tmp_path,
        [
            _user(150, "night check"),
            _send(156, "one reply", tool_id),
            _send(161, "one reply", tool_id),
        ],
        bot_slug="scout",
    )
    text = result.path.read_text(encoding="utf-8")
    assert text.count("one reply") == 1
    assert "^gbs-scout-156" in text
    assert "^gbs-scout-161" not in text
    assert any(f"duplicate tool_use {tool_id} position 161" in line for line in result.log)


def test_unopened_user_query_is_logged_and_parsed_when_safe(tmp_path: Path) -> None:
    safe = {
        "role": "user",
        "position": 18,
        "content": [{"type": "text", "text": f"{STAMP}\nkeep this line\n</user_query>"}],
    }
    unsafe = {
        "role": "user",
        "position": 19,
        "content": [
            {
                "type": "text",
                "text": f"{STAMP}\n<memory_context>nope</memory_context>\n</user_query>",
            }
        ],
    }
    hidden = {
        "role": "user",
        "position": 21,
        "content": [
            {
                "type": "text",
                "text": f"{STAMP}\n[GROK_BOT_HIDDEN_PROMPT] routine only\n</user_query>",
            }
        ],
    }
    result = _render(tmp_path, [safe, unsafe, hidden, _reply(22, "bot only")])
    text = result.path.read_text(encoding="utf-8")
    assert "keep this line" in text
    assert "^gbs-assistant-18" in text
    assert "nope" not in text
    assert "routine only" not in text
    assert "bot only" in text
    assert any("unopened user_query position 18" in line for line in result.log)
    assert any("unopened user_query position 19" in line for line in result.log)
    assert any("dropped unsafe unopened position 19" in line for line in result.log)
    assert any("dropped hidden position 21" in line for line in result.log)
