"""Flask server: a JSON API over the Director, plus the static web UI.

Owner: Fatema   Milestone: M5

    POST /api/new      {chars?, me?, human, reveal, mode, seed?, consent?, player?}  -> setup + first step
    POST /api/action   {game_id, ...action}                       -> next step
    GET  /api/mind     ?game_id=&viewer=                          -> beliefs for the advisor / spectator
    GET  /api/reasons  ?game_id=&to=&kind=accuse|defend           -> reasons the human can attach
    GET  /api/brains                                              -> registered brains
    GET  /                                                        -> the game

Everything sent to the browser goes through GameSession, which filters secrets.
"""
from __future__ import annotations

import os
from typing import Optional

from flask import Flask, jsonify, request, send_from_directory

from ..roster import ARCHETYPES, registered
from .session import Forbidden, GameSession
from .store import Conflict, MemoryStore

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def create_app(web_dir: str = WEB_DIR, max_sessions: int = 200, store=None) -> Flask:
    """`store` keeps games between requests (see mafia/ui/store.py). The default keeps
    them in memory, which is fine for one local process but not for a serverless host."""
    app = Flask(__name__, static_folder=web_dir, static_url_path="")
    store = store if store is not None else MemoryStore(max_sessions)

    def err(msg: str, code: int):
        return jsonify({"error": msg}), code

    def session_of(src):
        """-> (session, version). The session is rebuilt from the store on every call."""
        gid = src.get("game_id")
        if not gid:
            raise ValueError("game_id is required")
        return store.load(str(gid))

    @app.errorhandler(KeyError)
    def _no_game(e):
        return err("unknown game", 404)

    @app.errorhandler(Conflict)
    def _conflict(e):
        return err(str(e), 409)

    @app.errorhandler(Forbidden)
    def _forbidden(e):
        return err(str(e), 403)

    @app.errorhandler(ValueError)
    def _bad(e):
        return err(str(e), 400)

    @app.get("/api/health")
    def _health():
        """What this deployment can see (no secrets): used to debug a hosted deploy."""
        here = os.path.dirname(os.path.dirname(WEB_DIR))
        root = os.path.dirname(here)
        return jsonify({
            "store": type(store).__name__,
            "web_index": os.path.exists(os.path.join(web_dir, "index.html")),
            "models": sorted(os.listdir(os.path.join(root, "models")))
                      if os.path.isdir(os.path.join(root, "models")) else None,
        })

    @app.get("/")
    def index():
        return send_from_directory(web_dir, "index.html")

    @app.post("/api/new")
    def new_game():
        d = request.get_json(silent=True) or {}
        seed = d.get("seed")
        s = GameSession(
            name=str(d.get("name") or "Ali"), human=bool(d.get("human", True)),
            reveal=bool(d.get("reveal", False)), mode=str(d.get("mode", "mixed")),
            seed=None if seed is None else int(seed), role=d.get("role"),
            chars=d.get("chars"), me=d.get("me"),
            consent=d.get("consent") is True,
            player=str(d["player"])[:64] if d.get("player") else None)
        with s.lock:
            setup, step = s.setup(), s.start()
        store.create(s)
        return jsonify({"setup": setup, "step": step})

    @app.post("/api/action")
    def action():
        d = request.get_json(silent=True) or {}
        s, version = session_of(d)
        with s.lock:
            out = s.act(d)
        store.save(s, version)
        if s.over:
            store.finish(s)
        return jsonify(out)

    @app.get("/api/mind")
    def mind():
        s, _ = session_of(request.args)
        with s.lock:
            return jsonify(s.mind(int(request.args.get("viewer", 0))))

    @app.get("/api/reasons")
    def reasons():
        s, _ = session_of(request.args)
        with s.lock:
            return jsonify({"reasons": s.reasons(int(request.args.get("to", -1)),
                                                 request.args.get("kind", "accuse"))})

    @app.get("/api/brains")
    def brains():
        return jsonify([{"key": k, "archetype": ARCHETYPES.get(k, k)}
                        for k in registered()])

    return app


def serve(host: str = "127.0.0.1", port: int = 5000, debug: bool = False,
          db: Optional[str] = None) -> None:
    from .store import make_store
    app = create_app(store=make_store(url=db))
    print(f"Mohalla Mafia running at http://{host}:{port}  (Ctrl+C to stop)")
    app.run(host=host, port=port, debug=debug, threaded=True)
