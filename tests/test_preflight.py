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
