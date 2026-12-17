"""Upload-gate proof. The status id must pass. A test card must exit 3."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from grokbotscribe.preflight import EXIT_BLOCKED, EXIT_OK, main

ROOT = Path(__file__).resolve().parents[1]
STATUS_URL = "x.com/simonw/status/2122500307557265651"
TEST_CARD = "4111111111111111"


def _run(*args: str) -> int:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "grokbotscribe.preflight", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode


def test_status_id_passes(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text(f"see {STATUS_URL}\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_OK
    assert _run(str(path)) == EXIT_OK


def test_non_card_digit_run_passes(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("ref 4111111111111112\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_OK
    assert _run(str(path)) == EXIT_OK


def test_test_card_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text(f"pay {TEST_CARD}\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_BLOCKED
    assert _run(str(path)) == 3


def test_spaced_test_card_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("pay 4111 1111 1111 1111\n", encoding="utf-8")
    assert _run(str(path)) == 3


def test_status_id_does_not_hide_a_card(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text(f"see {STATUS_URL}\npay {TEST_CARD}\n", encoding="utf-8")
    assert _run(str(path)) == 3


POLKIT_PROMPT = "Password:\n[REDACTED] AUTHENTICATION COMPLETE ====\n"


def test_redacted_polkit_prompt_passes(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text(POLKIT_PROMPT, encoding="utf-8")
    assert main([str(path)]) == EXIT_OK
    assert _run(str(path)) == EXIT_OK


def test_same_line_redacted_marker_passes(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    label = "Pass" + "word"
    path.write_text(f'{label}: "[REDACTED]"\n', encoding="utf-8")
    assert _run(str(path)) == EXIT_OK


def test_password_assignment_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("password: hunter2xyz\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_BLOCKED
    assert _run(str(path)) == 3


def test_token_assignment_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("token=abcdef123456\n", encoding="utf-8")
    assert main([str(path)]) == EXIT_BLOCKED
    assert _run(str(path)) == 3


def test_passwd_assignment_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("passwd: hunter2xyz\n", encoding="utf-8")
    assert _run(str(path)) == 3


def test_cross_line_real_value_still_exits_3(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("password:\nhunter2xyz\n", encoding="utf-8")
    assert _run(str(path)) == 3


DEC16 = "password:[REDACTED]\ntoken=[REDACTED]\n"


def _run_out(*args: str) -> tuple[int, str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "grokbotscribe.preflight", *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def test_dec16_lines_pass_as_is_on_both_paths(tmp_path: Path) -> None:
    stop = tmp_path / "stop.txt"
    masked = tmp_path / "mask.txt"
    stop.write_text(DEC16, encoding="utf-8")
    masked.write_text(DEC16, encoding="utf-8")
    assert _run(str(stop)) == EXIT_OK
    code, _stdout, stderr = _run_out("--mask", str(masked))
    assert code == EXIT_OK
    assert masked.read_text(encoding="utf-8") == DEC16
    assert stderr == ""
    assert stop.read_text(encoding="utf-8") == DEC16


def test_mask_rewrites_labeled_value_and_logs_line_only(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    raw = "password: hunter2xyz\n"
    path.write_text(raw, encoding="utf-8")
    assert _run(str(path)) == 3
    path.write_text(raw, encoding="utf-8")
    code, _stdout, stderr = _run_out("--mask", str(path))
    assert code == EXIT_OK
    assert path.read_text(encoding="utf-8") == "password: [REDACTED]\n"
    assert stderr.strip() == "mask password line 1"
    assert "hunter2xyz" not in stderr


def test_mask_rewrites_token_and_card_publish_path_still_stops(tmp_path: Path) -> None:
    labeled = tmp_path / "labeled.txt"
    card = tmp_path / "card.txt"
    labeled.write_text("token=abcdef123456\n", encoding="utf-8")
    card.write_text(f"pay {TEST_CARD}\n", encoding="utf-8")
    assert _run(str(labeled)) == 3
    assert _run(str(card)) == 3
    labeled.write_text("token=abcdef123456\n", encoding="utf-8")
    code, _stdout, stderr = _run_out("--mask", str(labeled))
    assert code == EXIT_OK
    assert labeled.read_text(encoding="utf-8") == "token=[REDACTED]\n"
    assert stderr.strip() == "mask token line 1"
    assert "abcdef123456" not in stderr
    code, _stdout, stderr = _run_out("--mask", str(card))
    assert code == EXIT_OK
    assert card.read_text(encoding="utf-8") == "pay [REDACTED]\n"
    assert stderr.strip() == "mask card line 1"
    assert TEST_CARD not in stderr
