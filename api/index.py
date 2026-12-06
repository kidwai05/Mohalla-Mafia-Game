"""Vercel entry point: Vercel's Python runtime serves the WSGI `app` found here.

Every /api/* request (and the static pages) is routed to this function (see vercel.json).
Games live in Postgres, not in memory, because two requests of one game may run in two
different function instances (see mafia/ui/store.py).
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)            # model files are loaded by relative path ("models/...")

from mafia.ui.server import create_app          # noqa: E402
from mafia.ui.store import make_store            # noqa: E402

app = create_app(store=make_store(require_db=True))
