"""Tests: step-based flow, pending requests, human play in every role."""
import pytest

from mafia.core.config import DETECTIVE, DOCTOR, MAFIA, VILLAGER
from mafia.core.events import (Event, GameOver, Message, ProbeResult, Speech, Vote)
from mafia.director import Director, Pending, Step


def first_choice(p: Pending):
    """A scripted human that always takes the first legal option."""
    if p.kind in ("night_kill", "night_protect", "night_probe"):
        return p.options[0]
    if p.kind == "speak":
        return Speech("accuse", p.options[0], text="x", why="because")
    if p.kind == "reply":
        return Speech("reply", p.challenger, text="no")
    if p.kind == "vote":
        return Vote(p.options[0], "because")
    raise AssertionError(p.kind)


def play_human(seed, role):
    d = Director.create(seed, human=True, human_role=role)
    step, kinds = d.advance(), []
    while not step.done:
        kinds.append(step.pending.kind)
        step = d.submit(first_choice(step.pending))
    return d, step, kinds


def test_all_ai_game_runs_to_the_end_without_blocking():
    d = Director.create(5)
    r = d.run_to_end()
    assert r.winner in ("town", "mafia") and d.advance().done


def test_all_ai_game_cannot_be_driven_with_a_human_flag():
    with pytest.raises(RuntimeError):
        Director.create(5, human=True).run_to_end()


@pytest.mark.parametrize("role", [VILLAGER, MAFIA, DOCTOR, DETECTIVE])
def test_human_can_finish_a_game_in_every_role(role):
    for seed in range(8):
        d, step, kinds = play_human(seed, role)
        assert step.winner in ("town", "mafia")
        assert d.game.roles[0] == role


def test_first_pending_depends_on_role():
    first = {}
    for role in (VILLAGER, MAFIA, DOCTOR, DETECTIVE):
        step = Director.create(2, human=True, human_role=role).advance()
        first[role] = step.pending.kind
    assert first[MAFIA] == "night_kill"
    assert first[DOCTOR] == "night_protect"
    assert first[DETECTIVE] == "night_probe"
    assert first[VILLAGER] in ("speak", "vote", "reply")   # no night action


def test_night_options_are_legal():
    d = Director.create(2, human=True, human_role=MAFIA)
    p = d.advance().pending
    assert all(d.game.roles[s] != MAFIA for s in p.options) and 0 not in p.options
    d = Director.create(2, human=True, human_role=DETECTIVE)
    p = d.advance().pending
    assert 0 not in p.options


def test_advance_is_idempotent_while_waiting():
    d = Director.create(3, human=True, human_role=MAFIA)
    s1 = d.advance()
    s2 = d.advance()
    assert s2.pending == s1.pending and s2.items == []


def test_submit_without_pending_raises():
    d = Director.create(3)
    d.run_to_end()
    with pytest.raises(RuntimeError):
        d.submit(1)


@pytest.mark.parametrize("bad", [None, "x", 999, 0, True])
def test_illegal_night_choice_is_rejected_and_game_stays_resumable(bad):
    d = Director.create(2, human=True, human_role=MAFIA)
    p = d.advance().pending
    with pytest.raises(ValueError):
        d.submit(bad)
    assert d.advance().pending == p            # still waiting on the same question
    assert d.submit(p.options[0]) is not None  # and a legal answer works


def test_illegal_speech_and_vote_rejected():
    d = Director.create(2, human=True, human_role=VILLAGER)
    step = d.advance()
    while step.pending.kind != "speak":
        step = d.submit(first_choice(step.pending))
    p = step.pending
    with pytest.raises(ValueError):
        d.submit(Speech("accuse", 0))                       # self
    with pytest.raises(ValueError):
        d.submit(Speech("claim", p.options[0], verdict="?"))
    with pytest.raises(ValueError):
        d.submit(Vote(p.options[0]))                        # wrong answer type
    step = d.submit(Speech("pass"))
    assert step is not None


def test_items_stream_in_order_and_include_messages_and_events():
    d = Director.create(4, human=True, human_role=VILLAGER)
    step, items = d.advance(), []
    items += step.items
    while not step.done:
        step = d.submit(first_choice(step.pending))
        items += step.items
    kinds = {type(i) for i in items}
    assert {Message, Event, GameOver} <= kinds
    assert isinstance(items[-1], GameOver)
    # a Message for an accusation is followed by its Event
    for k, it in enumerate(items[:-1]):
        if isinstance(it, Message) and it.speech.kind == "accuse":
            assert isinstance(items[k + 1], Event) and items[k + 1].kind == "accuse"
            break
    else:
        pytest.fail("no accusation message seen")


def test_human_detective_receives_private_probe_results():
    d = Director.create(1, human=True, human_role=DETECTIVE)
    step, items = d.advance(), []
    while not step.done:
        step = d.submit(first_choice(step.pending))
        items += step.items
    probes = [i for i in items if isinstance(i, ProbeResult)]
    assert probes
    for pr in probes:
        assert pr.mafia == (d.game.roles[pr.target] == MAFIA)


def test_non_detective_humans_never_get_probe_results():
    for role in (VILLAGER, MAFIA, DOCTOR):
        d = Director.create(1, human=True, human_role=role)
        step, items = d.advance(), []
        items += step.items
        while not step.done:
            step = d.submit(first_choice(step.pending))
            items += step.items
        assert not any(isinstance(i, ProbeResult) for i in items)


def test_dead_human_becomes_a_spectator_and_game_still_finishes():
    for seed in range(40):
        d, step, _ = play_human(seed, VILLAGER)
        if not d.game.alive[0]:
            assert step.winner is not None
            return
    pytest.fail("human never died in 40 games")


def test_same_seed_same_transcript():
    def transcript():
        d = Director.create(9, human=True, human_role=VILLAGER)
        step, items = d.advance(), []
        items += step.items
        while not step.done:
            step = d.submit(first_choice(step.pending))
            items += step.items
        return items
    assert transcript() == transcript()


def test_advisor_gives_the_human_a_belief():
    d = Director.create(6, human=True, human_role=VILLAGER)
    d.advance()
    B = d.advisor_beliefs()
    assert B is not None and abs(B.mafia.sum() - 2) < 1e-9 and B.mafia[0] == 0


def test_day_hook_called_once_per_completed_day():
    days = []
    d = Director.create(7, day_hook=lambda g, a: days.append(g.day))
    r = d.run_to_end()
    assert days == sorted(days) and len(set(days)) == len(days)
    assert days and days[-1] <= r.days
