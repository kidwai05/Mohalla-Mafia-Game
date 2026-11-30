"""Tests: the terminal game is playable end to end (scripted input)."""
import pytest

from mafia.ui.cli import play_cli


def run(seed, role, answers=None):
    lines = []
    it = iter(answers) if answers else None
    inp = (lambda prompt: next(it)) if it else (lambda prompt: "1")
    winner = play_cli(seed, role, "Ali", input_fn=inp, out=lines.append)
    return winner, "\n".join(lines)


@pytest.mark.parametrize("role", ["villager", "mafia", "doctor", "detective"])
def test_cli_game_completes_in_every_role(role):
    for seed in range(4):
        winner, text = run(seed, role)
        assert winner in ("town", "mafia")
        assert "WINS" in text and "Roles:" in text and f"Your role: {role.upper()}" in text


def test_cli_shows_a_because_line_for_ai_speech():
    _, text = run(1, "villager")
    assert "Because:" in text


def test_cli_mafia_sees_partner_and_detective_sees_private_results():
    _, text = run(2, "mafia")
    assert "Your Mafia partner:" in text
    _, text = run(2, "detective")
    assert "[private]" in text


def test_cli_survives_bad_input_and_advisor_requests():
    answers = ["", "abc", "99", "?", "?"] + ["1"] * 400
    winner, text = run(3, "villager", answers)
    assert winner in ("town", "mafia")
    assert "Please type one of the numbers shown." in text
    assert "Advisor:" in text
