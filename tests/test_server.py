"""Tests: JSON API, secrecy filtering, roster, sessions."""
import json

import pytest

from mafia.agents import AGENTS, RandomAgent
from mafia.roster import ARCHETYPES, MODES, available, lineup
from mafia.ui.server import create_app
from mafia.ui.session import GameSession, SessionStore


@pytest.fixture()
def client():
    return create_app().test_client()


def new(c, **kw):
    body = {"name": "Ali", "human": True, "seed": 3, **kw}
    r = c.post("/api/new", json=body)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def bot(p):
    """Always takes the first legal option."""
    k = p["kind"]
    if k in ("night_kill", "night_protect", "night_probe"):
        return {"target": p["options"][0]}
    if k == "speak":
        return {"kind": "accuse", "target": p["options"][0], "text": "x", "why": "y"}
    if k == "reply":
        return {"text": "no"}
    if k == "vote":
        return {"target": p["options"][0], "why": "y"}
    return {}                                     # continue


def play(c, first, gid, max_steps=400):
    """Play a whole game; returns every item in order."""
    step, items, n = first["step"], [], 0
    while True:
        items += step["items"]
        if not step["pending"]:
            return items
        n += 1
        assert n < max_steps, "game did not terminate"
        r = c.post("/api/action", json={"game_id": gid, **bot(step["pending"])})
        assert r.status_code == 200, r.get_json()
        step = r.get_json()


def keys_in(obj, found=None):
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            keys_in(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_in(v, found)
    return found


# ------------------------------------------------------------------ secrecy
@pytest.mark.parametrize("role", ["villager", "mafia", "doctor", "detective"])
def test_a_living_player_never_receives_secrets(client, role):
    for seed in range(6):
        r = new(client, seed=seed, role=role)
        gid = r["setup"]["game_id"]
        assert r["setup"]["roles"] is None
        assert r["setup"]["you"]["role"] == ["villager", "mafia", "doctor", "detective"].index(role)
        step, seen_god, leaked = r["step"], False, []
        while True:
            for it in step["items"]:
                if it["t"] == "god":
                    seen_god = True
                if it["t"] == "over":
                    seen_god = True
                if not seen_god:
                    if it["t"] == "night":
                        leaked.append(("night secrets", it))
                    if it["t"] == "ev" and it["role"] is not None:
                        leaked.append(("role on a death (hidden mode)", it))
                    if it["t"] == "probe" and role != "detective":
                        leaked.append(("probe", it))
                    assert "roles" not in it and "reveal" not in it
            if not step["pending"]:
                break
            step = client.post("/api/action", json={"game_id": gid, **bot(step["pending"])}).get_json()
        assert not leaked, leaked


def test_other_characters_beliefs_are_forbidden_until_the_human_is_out(client):
    r = new(client, seed=3, role="villager")
    gid = r["setup"]["game_id"]
    assert client.get(f"/api/mind?game_id={gid}&viewer=0").status_code == 200
    for v in range(1, 9):
        assert client.get(f"/api/mind?game_id={gid}&viewer={v}").status_code == 403


def test_beliefs_open_up_after_the_game_and_for_spectators(client):
    r = new(client, seed=4, human=False)
    gid = r["setup"]["game_id"]
    assert client.get(f"/api/mind?game_id={gid}&viewer=5").status_code == 200   # spectator
    r = new(client, seed=4, role="villager")
    gid = r["setup"]["game_id"]
    play(client, r, gid)
    assert client.get(f"/api/mind?game_id={gid}&viewer=5").status_code == 200   # game over


def test_death_lifts_the_veil_but_only_from_then_on(client):
    found = False
    for seed in range(40):
        r = new(client, seed=seed, role="villager")
        items = play(client, r, r["setup"]["game_id"])
        ts = [i["t"] for i in items]
        if "god" in ts[:-2]:                                   # human died mid-game
            g = ts.index("god")
            dead = [i for i in items[:g] if i["t"] == "ev" and i["kind"] == "death"][-1]
            assert dead["target"] == 0                          # god follows the human's death
            assert not any(i["t"] == "night" for i in items[:g])
            found = True
            if any(i["t"] == "night" for i in items[g:]):
                break
    assert found


def test_hidden_roles_stay_hidden_and_reveal_mode_shows_them(client):
    r = new(client, seed=2, role="villager", reveal=False)
    items = play(client, r, r["setup"]["game_id"])
    assert all(i["role"] is None for i in items if i["t"] == "ev" and i["kind"] == "death")
    r = new(client, seed=2, role="villager", reveal=True)
    items = play(client, r, r["setup"]["game_id"])
    deaths = [i for i in items if i["t"] == "ev" and i["kind"] == "death"]
    assert deaths and all(isinstance(i["role"], int) for i in deaths)


def test_spectators_see_roles_and_secret_night_moves(client):
    r = new(client, seed=3, human=False)
    assert len(r["setup"]["roles"]) == 9 and r["setup"]["you"] is None
    items = play(client, r, r["setup"]["game_id"])
    nights = [i for i in items if i["t"] == "night"]
    assert nights and all(n["kill"] for n in nights)
    assert any(n["kill"]["why"] for n in nights)


def test_spectator_games_pause_at_phase_boundaries(client):
    r = new(client, seed=3, human=False)
    gid, step, pauses = r["setup"]["game_id"], r["step"], 0
    while step["pending"]:
        assert step["pending"]["kind"] == "continue"
        pauses += 1
        step = client.post("/api/action", json={"game_id": gid}).get_json()
    assert pauses >= 3 and step["over"] and step["winner"] in ("town", "mafia")


# ------------------------------------------------------------ full games
@pytest.mark.parametrize("role", ["villager", "mafia", "doctor", "detective"])
@pytest.mark.parametrize("reveal", [False, True])
def test_full_games_complete_over_http(client, role, reveal):
    for seed in range(4):
        r = new(client, seed=seed, role=role, reveal=reveal)
        items = play(client, r, r["setup"]["game_id"])
        assert items[-1]["t"] == "over" and items[-1]["winner"] in ("town", "mafia")


def test_game_over_reveals_every_role_and_technique(client):
    r = new(client, seed=5, role="detective")
    over = play(client, r, r["setup"]["game_id"])[-1]
    rv = over["reveal"]
    assert len(rv) == 9 and rv[0]["you"] and rv[0]["archetype"] == "You"
    for x in rv[1:]:
        assert x["technique"] and x["archetype"] and x["key"] in AGENTS
        assert isinstance(x["role"], int)


def test_human_pending_requests_carry_what_the_ui_needs(client):
    r = new(client, seed=3, role="mafia")
    p = r["step"]["pending"]
    assert p["kind"] == "night_kill" and p["hint"]["why"] and p["hint"]["target"] in p["options"]
    gid = r["setup"]["game_id"]
    seen = {}
    step = r["step"]
    while step["pending"]:
        seen.setdefault(step["pending"]["kind"], step["pending"])
        step = client.post("/api/action", json={"game_id": gid, **bot(step["pending"])}).get_json()
    assert seen["vote"]["can_abstain"] is True
    if "reply" in seen:
        assert seen["reply"]["quote"] and seen["reply"]["challenger"] >= 1


def test_doctor_cannot_repeat_protection_and_is_told_who(client):
    checked = 0
    for seed in range(40):
        r = new(client, seed=seed, role="doctor")
        gid, step, last = r["setup"]["game_id"], r["step"], None
        while step["pending"]:
            p = step["pending"]
            if p["kind"] == "night_protect":
                if last is None:
                    assert p["forbidden"] is None
                else:
                    assert p["forbidden"] == last and last not in p["options"]
                    checked += 1
                last = p["options"][0]
                act = {"target": last}
            else:
                act = bot(p)
            step = client.post("/api/action", json={"game_id": gid, **act}).get_json()
        if checked >= 3:
            break
    assert checked >= 3          # the rule was exercised on real second nights


# ------------------------------------------------------------- validation
def test_illegal_actions_are_rejected_and_the_game_stays_playable(client):
    r = new(client, seed=3, role="mafia")
    gid, p = r["setup"]["game_id"], r["step"]["pending"]
    for bad in ({"target": 0}, {"target": 99}, {"target": "x"}, {"target": None}, {}):
        resp = client.post("/api/action", json={"game_id": gid, **bad})
        assert resp.status_code == 400 and "error" in resp.get_json()
    ok = client.post("/api/action", json={"game_id": gid, "target": p["options"][0]})
    assert ok.status_code == 200


def test_bad_requests(client):
    assert client.post("/api/action", json={"game_id": "nope", "target": 1}).status_code == 404
    assert client.post("/api/action", json={"target": 1}).status_code == 400
    assert client.get("/api/mind?game_id=nope&viewer=0").status_code == 404
    assert client.post("/api/new", json={"role": "wizard"}).status_code == 400
    assert client.post("/api/new", json={"mode": "chaos"}).status_code == 400
    r = new(client, seed=3, role="villager")
    gid = r["setup"]["game_id"]
    assert client.get(f"/api/mind?game_id={gid}&viewer=42").status_code == 400
    assert client.get(f"/api/reasons?game_id={gid}&to=2&kind=yell").status_code == 400


def test_speech_validation_over_http(client):
    r = new(client, seed=3, role="villager")
    gid, step = r["setup"]["game_id"], r["step"]
    while step["pending"]["kind"] != "speak":
        step = client.post("/api/action", json={"game_id": gid, **bot(step["pending"])}).get_json()
    for bad in ({"kind": "accuse", "target": 0}, {"kind": "claim", "target": 2, "verdict": "?"},
                {"kind": "shout", "target": 2}, {"kind": "accuse", "target": 99}):
        assert client.post("/api/action", json={"game_id": gid, **bad}).status_code == 400
    assert client.post("/api/action", json={"game_id": gid, "kind": "pass"}).status_code == 200


def test_reasons_endpoint(client):
    r = new(client, seed=3, role="villager")
    gid = r["setup"]["game_id"]
    out = client.get(f"/api/reasons?game_id={gid}&to=2&kind=accuse").get_json()["reasons"]
    assert out and all(isinstance(x, str) for x in out)
    s = new(client, seed=3, human=False)["setup"]["game_id"]
    assert client.get(f"/api/reasons?game_id={s}&to=2&kind=accuse").status_code == 403


def test_mind_payload(client):
    r = new(client, seed=3, role="villager")
    m = client.get(f"/api/mind?game_id={r['setup']['game_id']}&viewer=0").get_json()
    assert m["available"] and m["worlds"] == 1512 and len(m["players"]) == 8
    assert abs(sum(v["m"] for v in m["players"].values()) - 2.0) < 1e-6
    assert all(0 <= v["m"] <= 1 and v["line"] for v in m["players"].values())


def test_same_seed_gives_the_same_transcript(client):
    def run():
        r = new(client, seed=9, role="villager")
        items = play(client, r, r["setup"]["game_id"])
        return json.dumps(items, sort_keys=True)
    assert run() == run()


# -------------------------------------------------------------------- static
def test_the_web_ui_is_served(client):
    html = client.get("/").get_data(as_text=True)
    assert "Mohalla" in html and "js/app.js" in html and "legacy" not in html
    for path in ("/js/app.js", "/js/api.js", "/js/scene.js", "/css/dhaba.css", "/img/penguin.png"):
        assert client.get(path).status_code == 200


def test_the_lab_is_gone(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/lab"' not in html and ">Lab<" not in html
    for path in ("/lab", "/lab.html", "/js/lab.js", "/css/lab.css", "/charts/ga_fitness.png"):
        assert client.get(path).status_code == 404


def test_brains_endpoint(client):
    keys = [b["key"] for b in client.get("/api/brains").get_json()]
    assert set(keys) == set(AGENTS)


# -------------------------------------------------------------------- roster
def test_mixed_lineup_uses_every_brain_and_is_deterministic():
    for n in (8, 9):
        a = lineup(5, n)
        assert a == lineup(5, n) and len(a) == n
        # 7 strong brains + 2 baselines = 9. With a human at the table there
        # are only 8 AI seats, so the last baseline ("random") sits out.
        expected = set(available()) - ({"random"} if n < len(available()) else set())
        assert set(a) == expected
        assert a.count("heuristic") == 1
        assert a.count("random") == (1 if "random" in expected else 0)
    assert lineup(5, 8) != lineup(6, 8) or lineup(5, 8) != lineup(7, 8)
    assert lineup(1, 8, "bayesian") == ["bayesian"] * 8
    with pytest.raises(ValueError):
        lineup(1, 8, "nonsense")


def test_a_newly_registered_brain_appears_in_lineup_and_reveal(monkeypatch, client):
    """This is how Rida's agents plug in: add to AGENTS and nothing else."""
    class HMMAgent(RandomAgent):
        name = "HMM"
        technique = "Hidden Markov model, forward filtering"
    monkeypatch.setitem(AGENTS, "hmm", HMMAgent)
    assert "hmm" in lineup(3, 8)
    r = new(client, seed=3, role="villager")
    over = play(client, r, r["setup"]["game_id"])[-1]
    hmm = [x for x in over["reveal"] if x["key"] == "hmm"]
    assert hmm and hmm[0]["archetype"] == ARCHETYPES["hmm"] == "The Watcher"
    assert hmm[0]["technique"].startswith("Hidden Markov")


def test_all_known_archetypes_have_names():
    for k in ("bayesian", "csp", "montecarlo", "hmm", "supervised", "evolved",
              "qlearning", "heuristic", "random"):
        assert ARCHETYPES[k].startswith("The ")


# ------------------------------------------------------------------ sessions
def test_session_store_evicts_the_oldest_game():
    st = SessionStore(max_sessions=3)
    ss = [GameSession(seed=i) for i in range(5)]
    for s in ss:
        st.add(s)
    with pytest.raises(KeyError):
        st.get(ss[0].id)
    assert st.get(ss[4].id) is ss[4]


def test_player_text_is_trimmed_and_names_are_sanitised():
    s = GameSession(name="  VeryVeryLongName  ", seed=1)
    assert len(s.name) <= 9
    assert GameSession(name="", seed=1).name == "Ali"
