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


def _run_argv(argv: list[str]) -> tuple[int, str, str]:
    from io import StringIO
    import contextlib

    stdout = StringIO()
    stderr = StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = night.main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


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


def test_other_slug_is_not_refused(tmp_path: Path) -> None:
    source = _write(tmp_path, "helper.json", _projection("hello from the other vault"))
    code, stdout, stderr = _run(
        tmp_path,
        "--bot",
        f"helper={source}",
        "--vault",
        "other",
        "--sender",
        "You",
    )
    assert code == 0
    assert "helper kept=1 written=1 refetch=0" in stderr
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
    assert "Next:" in stderr
    assert Path(stdout.strip()).is_file()


def test_strict_token_exits_3_without_printing_target(tmp_path: Path) -> None:
    source = _write(tmp_path, "assistant.json", _projection("see xoxb-n...oken"))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}", "--strict")
    assert code == 3
    assert stdout == ""
    assert "blocked" in stderr
    assert "Next:" in stderr
    assert "xoxb-n" not in stderr
    assert "assistant kept=1" in stderr


def test_token_assignment_is_masked_and_exits_0(tmp_path: Path) -> None:
    raw = "token=abc" + "def123456"
    source = _write(tmp_path, "assistant.json", _projection(raw))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 0
    assert "blocked" not in stderr
    assert raw not in stderr
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert "token=[R" + "EDACTED]" in text
    assert raw not in text


def test_surviving_token_is_masked_and_strict_stops(tmp_path: Path) -> None:
    raw = "xoxb-ab" + "cdefghij" + "klmnopqrstuvwxyz"
    source = _write(tmp_path, "assistant.json", _projection(f"see {raw}"))
    code, stdout, stderr = _run(tmp_path / "default", "--bot", f"assistant={source}")
    assert code == 0
    assert raw not in stderr
    assert "mask xox line" in stderr
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert raw not in text
    assert "[REDACTED]" in text
    code, stdout, stderr = _run(tmp_path / "strict", "--bot", f"assistant={source}", "--strict")
    assert code == 3
    assert stdout == ""
    assert "blocked (--strict)" in stderr
    assert "Next:" in stderr
    assert raw not in stderr


def test_dec16_placeholders_pass(tmp_path: Path) -> None:
    source = _write(
        tmp_path,
        "assistant.json",
        _projection("password:[REDACTED]\ntoken=[REDACTED]"),
    )
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 0
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert "password:" + "[REDACTED]" in text
    assert "token=[R" + "EDACTED]" in text
    assert "mask " not in stderr


def test_card_is_masked_and_exits_0(tmp_path: Path) -> None:
    card = "4111111111111111"
    source = _write(tmp_path, "assistant.json", _projection(f"pay {card}"))
    code, stdout, stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 0
    assert card not in stderr
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert card not in text
    assert "[REDACTED]" in text


def test_error_lines_name_a_next_step_and_hide_the_value(tmp_path: Path) -> None:
    raw = "token=abc" + "def123456"
    source = _write(tmp_path, "assistant.json", _projection(raw))
    missing = tmp_path / "missing.json"
    cases = [
        ["--day", "not-a-day", "--bot", f"assistant={source}", "--staging", str(tmp_path / "a")],
        ["--day", DAY, "--tz", "Not/AZone", "--bot", f"assistant={source}", "--staging", str(tmp_path / "b")],
        ["--day", DAY, "--bot", "bad", "--staging", str(tmp_path / "c")],
        ["--day", DAY, "--staging", str(tmp_path / "d")],
        ["--day", DAY, "--bot", f"assistant={missing}", "--staging", str(tmp_path / "e")],
    ]
    for argv in cases:
        code, stdout, stderr = _run_argv(argv)
        assert code == 2
        assert "Next:" in stderr
        assert raw not in stderr
        assert raw not in stdout
    code, stdout, stderr = _run(
        tmp_path / "strict",
        "--bot",
        f"assistant={source}",
        "--strict",
    )
    assert code == 0
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert raw not in text
    assert raw not in stderr
    surviving = "xoxb-ab" + "cdefghij" + "klmnopqrstuvwxyz"
    strict_source = _write(tmp_path, "strict.json", _projection(f"see {surviving}"))
    code, stdout, stderr = _run(
        tmp_path / "strict-hit",
        "--bot",
        f"assistant={strict_source}",
        "--strict",
    )
    assert code == 3
    assert "Next:" in stderr
    assert surviving not in stderr
    assert surviving not in stdout
    from grokbotscribe.preflight import main as preflight_main
    from io import StringIO
    import contextlib

    note = tmp_path / "publish.txt"
    note.write_text(raw + "\n", encoding="utf-8")
    stdout_buf = StringIO()
    stderr_buf = StringIO()
    with contextlib.redirect_stdout(stdout_buf), contextlib.redirect_stderr(stderr_buf):
        stopped = preflight_main([str(note)])
    assert stopped == 3
    assert note.read_text(encoding="utf-8") == raw + "\n"
    assert "Next:" in stderr_buf.getvalue()
    assert raw not in stderr_buf.getvalue()
    assert raw not in stdout_buf.getvalue()


def test_redacted_key_does_not_block(tmp_path: Path) -> None:
    source = _write(tmp_path, "assistant.json", _projection("key sk-notarealone"))
    code, stdout, _stderr = _run(tmp_path, "--bot", f"assistant={source}")
    assert code == 0
    text = Path(stdout.strip()).read_text(encoding="utf-8")
    assert "sk-notarealone" not in text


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
