"""The stateless server: every request rebuilds the game from seed + recorded actions."""
import pytest

from mafia.ui.server import create_app
from mafia.ui.session import GameSession
from mafia.ui.store import Conflict, MemoryStore, SqlStore

CHARS = ["penguin", "panda", "pig", "sheep", "frog", "owl", "lion", "cow", "fox"]


def policy(p):
    """A legal move for whatever the human is asked to do."""
    k, opts = p["kind"], p["options"]
    if k == "continue":
        return {}
    if k.startswith("night"):
        return {"target": opts[0]}
    if k == "speak":
        return {"kind": "pass"}
    if k == "reply":
        return {"text": "not me"}
    if k == "vote":
        return {"target": opts[0] if opts else -1}
    raise AssertionError(k)


def play_over_http(client, **new):
    r = client.post("/api/new", json={"chars": CHARS, "me": "penguin", "human": True, **new})
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    gid, step = j["setup"]["game_id"], j["step"]
    for _ in range(200):
        if step["over"]:
            return gid, step
        r = client.post("/api/action", json={"game_id": gid, **policy(step["pending"])})
        assert r.status_code == 200, r.get_json()
        step = r.get_json()
    raise AssertionError("game did not end")


def test_sql_store_plays_a_whole_game_and_keeps_the_result_when_consented():
    store = SqlStore(":memory:")
    c = create_app(store=store).test_client()
    gid, step = play_over_http(c, seed=42, consent=True, player="abc")
    assert step["over"] and step["winner"] in ("town", "mafia")
    rows = store.finished_games()
    assert len(rows) == 1
    g = rows[0]
    assert g["game_id"] == gid and g["seed"] == 42 and g["human_seat"] == 0
    assert g["brains"][0] == "human" and len(g["brains"]) == len(g["roles"]) == 9
    assert g["event_log"] and g["day_marks"] and g["player_hash"] not in (None, "abc")
    assert g["meta"]["n_mafia"] == 2


def test_no_result_is_kept_without_consent():
    store = SqlStore(":memory:")
    c = create_app(store=store).test_client()
    play_over_http(c, seed=7)                       # consent not given
    assert store.finished_games() == []


def test_rebuilt_game_matches_the_original():
    store = SqlStore(":memory:")
    c = create_app(store=store).test_client()
    gid, _ = play_over_http(c, seed=11, consent=True)
    s, version = store.load(gid)
    assert s.over and version == len(s.actions) > 0
    live = GameSession(seed=11, chars=CHARS, me="penguin", human=True)
    live.start()
    for a in s.actions:
        live.act(a)
    assert [tuple(vars(e).values()) for e in live.game.log] == \
           [tuple(vars(e).values()) for e in s.game.log]
    assert list(live.game.roles) == list(s.game.roles)


def test_stale_version_is_a_conflict_and_http_409():
    store = SqlStore(":memory:")
    c = create_app(store=store).test_client()
    j = c.post("/api/new", json={"chars": CHARS, "me": "penguin", "seed": 5}).get_json()
    gid, pending = j["setup"]["game_id"], j["step"]["pending"]
    s, v = store.load(gid)
    s.act(policy(pending))
    store.save(s, v)
    s2, _ = store.load(gid)                         # loaded fresh...
    with pytest.raises(Conflict):
        store.save(s, v)                            # ...but saving with the old version fails


def test_unknown_game_and_bad_action():
    c = create_app(store=SqlStore(":memory:")).test_client()
    assert c.post("/api/action", json={"game_id": "nope"}).status_code == 404
    j = c.post("/api/new", json={"chars": CHARS, "me": "penguin", "seed": 3}).get_json()
    bad = c.post("/api/action", json={"game_id": j["setup"]["game_id"], "kind": "vote", "target": "x"})
    assert bad.status_code == 400
    # a rejected action is not recorded: the game can still continue
    ok = c.post("/api/action", json={"game_id": j["setup"]["game_id"], **policy(j["step"]["pending"])})
    assert ok.status_code == 200


def test_secrets_are_still_filtered_after_a_rebuild():
    c = create_app(store=SqlStore(":memory:")).test_client()
    j = c.post("/api/new", json={"chars": CHARS, "me": "penguin", "seed": 9}).get_json()
    gid = j["setup"]["game_id"]
    assert j["setup"]["roles"] is None
    assert c.get(f"/api/mind?game_id={gid}&viewer=3").status_code == 403


def test_memory_store_default_still_works():
    c = create_app().test_client()
    gid, step = play_over_http(c, seed=21)
    assert step["over"]


def test_spectator_games_store_no_result():
    store = SqlStore(":memory:")
    c = create_app(store=store).test_client()
    j = c.post("/api/new", json={"human": False, "consent": True, "seed": 4}).get_json()
    gid, step = j["setup"]["game_id"], j["step"]
    for _ in range(100):
        if step["over"]:
            break
        step = c.post("/api/action", json={"game_id": gid, **policy(step["pending"])}).get_json()
    assert step["over"] and store.finished_games() == []


@pytest.mark.skipif(not __import__("os").environ.get("TEST_DATABASE_URL"),
                    reason="set TEST_DATABASE_URL to a throwaway Postgres to run this")
def test_postgres_store_round_trip():
    import os
    store = SqlStore(os.environ["TEST_DATABASE_URL"])
    assert store.pg
    c = create_app(store=store).test_client()
    gid, step = play_over_http(c, seed=1234, consent=True, player="pg-test")
    assert step["over"]
    mine = [g for g in store.finished_games() if g["game_id"] == gid]
    assert len(mine) == 1 and isinstance(mine[0]["event_log"], list)
    s, v = store.load(gid)
    assert s.over
    with pytest.raises(Conflict):
        store.save(s, v - 1)


def test_health_endpoint_reports_what_the_deployment_contains():
    j = create_app(store=SqlStore(":memory:")).test_client().get("/api/health").get_json()
    assert j["store"] == "SqlStore" and j["web_index"] is True and "classifier.pkl" in j["models"]
