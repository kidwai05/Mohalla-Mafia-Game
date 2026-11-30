"""The player picks WHICH characters sit down. Which brain and which role each one gets is dealt
at random from the game seed, new every game; the cast never decides either."""
import collections

import pytest

from mafia.core.config import MAFIA
from mafia.core.game import Game
from mafia.core.config import GameConfig
from mafia.roster import (CHARACTER_KEYS, CHARACTER_NAMES, MAX_PLAYERS, MIN_PLAYERS,
                          lineup, make_assign)
from mafia.ui.server import create_app
from mafia.ui.session import GameSession


@pytest.fixture()
def client():
    return create_app().test_client()


def new(c, **kw):
    r = c.post("/api/new", json=kw)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


SEVEN = ["panda", "frog", "cow", "fox", "owl", "sheep", "pig"]


def test_the_cast_is_the_nine_drawn_characters():
    assert CHARACTER_KEYS == ("penguin", "panda", "pig", "sheep", "frog", "owl", "lion", "cow", "fox")
    assert (MIN_PLAYERS, MAX_PLAYERS) == (6, 9)
    assert all(CHARACTER_NAMES[k] == k.capitalize() for k in CHARACTER_KEYS)


def test_spectators_get_exactly_the_chosen_characters(client):
    s = new(client, human=False, chars=SEVEN, seed=5)["setup"]
    assert s["n"] == 7 and s["chars"] == [k for k in CHARACTER_KEYS if k in SEVEN]
    assert s["names"] == [CHARACTER_NAMES[k] for k in s["chars"]]
    assert sum(1 for r in s["roles"] if r == MAFIA) == 2
    assert len(s["brains"]) == 7 and all(b["archetype"] and b["archetype"] != "You" for b in s["brains"])


def test_a_human_picks_who_they_are_and_sits_in_seat_zero(client):
    s = new(client, human=True, chars=SEVEN[:6], me="fox", seed=2)["setup"]
    assert s["chars"][0] == "fox" and s["names"][0] == "Fox" and s["n"] == 6
    assert sorted(s["chars"]) == sorted(SEVEN[:6])
    assert "brains" not in s and s["roles"] is None           # nothing secret leaves the server


def test_the_same_cast_gets_different_brains_and_roles_every_game(client):
    roles, brains = collections.defaultdict(set), collections.defaultdict(set)
    for seed in range(40):
        s = new(client, human=False, chars=SEVEN, seed=seed)["setup"]
        for i, nm in enumerate(s["names"]):
            roles[nm].add(s["roles"][i]); brains[nm].add(s["brains"][i]["archetype"])
    for nm in roles:
        assert len(roles[nm]) >= 3, (nm, roles[nm])          # villager, mafia, doctor, detective all happen
        assert len(brains[nm]) >= 5, (nm, brains[nm])        # and nearly every brain


def test_unseeded_games_are_randomised_too(client):
    deals = {tuple(new(client, human=False, chars=SEVEN)["setup"]["roles"]) for _ in range(12)}
    assert len(deals) > 3


def test_the_deal_does_not_depend_on_who_was_chosen_beyond_the_seat_count():
    """Choosing characters does not change how roles and brains are dealt from a seed."""
    cfg = GameConfig(n=7)
    plain = Game(cfg, 11)
    chosen = Game(cfg, 11, names=[CHARACTER_NAMES[k] for k in SEVEN])
    assert plain.roles == chosen.roles
    assert lineup(11, 7) == make_assign(11, False, "mixed", 7)[1]


def test_bad_casts_are_rejected(client):
    for body in ({"chars": ["panda"]},
                 {"chars": SEVEN[:5]},
                 {"chars": SEVEN[:6] + ["dog"]},
                 {"chars": SEVEN[:6] + ["panda"]},
                 {"chars": SEVEN[:6], "me": "lion"}):
        assert client.post("/api/new", json={"human": True, **body}).status_code == 400, body


def test_the_old_call_without_a_cast_still_works(client):
    s = new(client, name="Ali", human=True, seed=3)["setup"]
    assert s["n"] == 9 and s["names"][0] == "Ali" and s["chars"] is None
    assert GameSession(name="", seed=1).name == "Ali"


@pytest.mark.parametrize("n", [6, 7, 8, 9])
def test_whole_games_finish_at_every_table_size(client, n):
    from tests.test_server import bot, play
    first = new(client, human=True, chars=list(CHARACTER_KEYS[:n]), me=CHARACTER_KEYS[0], seed=4)
    items = play(client, first, first["setup"]["game_id"])
    assert any(i.get("t") == "over" for i in items)
