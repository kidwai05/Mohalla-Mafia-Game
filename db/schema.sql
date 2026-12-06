-- Postgres schema. The app creates these itself on first use (mafia/ui/store.py);
-- this file is for reading, or for running by hand in the Neon SQL editor.

CREATE TABLE IF NOT EXISTS games (
  game_id     TEXT PRIMARY KEY,
  seed        BIGINT NOT NULL,
  config      JSONB NOT NULL,              -- chars, me, mode, reveal, seed (what GameSession was built with)
  actions     JSONB NOT NULL,              -- the human's accepted actions, in order (replay source)
  version     INTEGER NOT NULL DEFAULT 0,  -- bumped on every save; stops two requests overwriting each other
  status      TEXT NOT NULL DEFAULT 'active',   -- active | finished
  consented   BOOLEAN NOT NULL DEFAULT FALSE,
  player_hash TEXT,                        -- sha256 prefix of a random browser id; never a name
  created_at  DOUBLE PRECISION NOT NULL,
  updated_at  DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS game_results (   -- written once at game over, only if consented
  game_id     TEXT PRIMARY KEY REFERENCES games (game_id) ON DELETE CASCADE,
  roles       JSONB NOT NULL,              -- the labels: role code per seat
  brains      JSONB NOT NULL,              -- brain key per seat, 'human' for the human
  human_seat  INTEGER,
  event_log   JSONB NOT NULL,              -- the full public event log (features are derived from it)
  day_marks   JSONB NOT NULL,              -- per day: log length and who was alive at day end
  meta        JSONB NOT NULL,              -- n, n_mafia, reveal_roles, mode
  winner      TEXT NOT NULL,
  days        INTEGER NOT NULL,
  timed_out   BOOLEAN NOT NULL,
  finished_at DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS games_updated ON games (updated_at);

-- Games of players who did not tick "Share my game" are only kept while being played.
-- Run now and then (or: python -c "from mafia.ui.store import SqlStore; print(SqlStore().purge_unconsented())"):
--   DELETE FROM games WHERE consented = FALSE AND updated_at < extract(epoch FROM now()) - 86400;
