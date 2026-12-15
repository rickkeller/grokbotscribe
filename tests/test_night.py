"""Console-script proof for one nightly day. No vault write."""

from __future__ import annotations

import json
from pathlib import Path

from grokbotscribe import night

DAY = "2026-12-12"
STAMP = "<timestamp>Saturday, Dec 12, 2026, 9:04 PM (UTC-5)</timestamp>"


def _projection(query: str, *, truncated: bool = False) -> dict:
    text = f"{STAMP}\n<user_query>{query}</user_query>"
    messages = [
        {
            "role": "user",
            "position": 10,
            "content": [{"type": "text", "text": text}],
        }
    ]
    if truncated:
        messages.append(
            {
                "role": "user",
                "position": 12,
                "content": [
                    {
                        "type": "text",
                        "text": f"{STAMP}\n<user_query>cut [... 8 chars omitted ...] today</user_query>",
                    }
                ],
            }
        )
    return {"projection": "full", "messages": messages}


def _write(tmp: Path, name: str, payload: dict) -> Path:
    path = tmp / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _run(tmp: Path, *extra: str) -> tuple[int, str, str]:
    from io import StringIO
    import contextlib

    stdout = StringIO()
    stderr = StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = night.main(
            [
                "--day",
                DAY,
                "--staging",
                str(tmp / "staging"),
                "--tz",
                "America/New_York",
                *extra,
            ]
        )
    return code, stdout.getvalue(), stderr.getvalue()


def test_writes_target_and_counts(tmp_path: Path) -> None:
    source = _write(tmp_path, "assistant.json", _projection("hello from the night"))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}", "--sender", "You")
    assert code == 0
    assert "assistant kept=1 written=1 refetch=0" in stderr
    target = Path(stdout.strip())
    assert target.is_file()
    assert target == Path(stdout.splitlines()[-1])
    text = target.read_text(encoding="utf-8")
    assert "hello from the night" in text
    assert "You" in text
    assert "pull" in target.parts


def test_hyphenated_slug_is_not_refused(tmp_path: Path) -> None:
    source = _write(tmp_path, "scout.json", _projection("hello from the other vault"))
    code, stdout, stderr = _run(
        tmp_path,
        "--bot",
        f"job-scout={source}",
        "--vault",
        "other",
        "--sender",
        "You",
    )
    assert code == 0
    assert "job-scout kept=1 written=1 refetch=0" in stderr
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert "hello from the other vault" in text
    assert "You" in text


def test_no_records_exits_2(tmp_path: Path) -> None:
    source = _write(tmp_path, "empty.json", {"messages": []})
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 2
    assert stdout == ""
    assert "no records" in stderr
    assert "assistant kept=0 written=0 refetch=0" in stderr


def test_refetch_exits_4_and_still_prints_target(tmp_path: Path) -> None:
    source = _write(tmp_path, "assistant.json", _projection("kept line", truncated=True))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 4
    assert "refetch=1" in stderr
    assert Path(stdout.strip()).is_file()


def test_unredacted_token_exits_3_without_printing_target(tmp_path: Path) -> None:
    marker = "xox" + "b" + "-" + "1234" + "5678"
    source = _write(tmp_path, "assistant.json", _projection("see " + marker))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 3
    assert stdout == ""
    assert "blocked" in stderr
    assert "assistant kept=1" in stderr


def test_redacted_key_does_not_block(tmp_path: Path) -> None:
    marker = "sk-" + "abc" + "12" + "def" + "34"
    source = _write(tmp_path, "assistant.json", _projection("key " + marker))
    code, stdout, _stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 0
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert marker not in text


def test_library_gate_flags_a_note_the_pattern_misses(tmp_path: Path, monkeypatch) -> None:
    source = _write(tmp_path, "assistant.json", _projection("plain hello"))

    def _flag(_text: str) -> bool:
        return True

    monkeypatch.setattr(night, "blocked", _flag)
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 3
    assert stdout == ""
    assert "blocked" in stderr


def test_system_zone_is_a_real_zone() -> None:
    from zoneinfo import ZoneInfo

    ZoneInfo(night.system_zone())
