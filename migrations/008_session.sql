-- Signing out ends the session everywhere, also for a copy of the cookie. Rows older than a session are removed.
CREATE TABLE ended_session (
  id       text PRIMARY KEY,  -- a hash, so the table holds nothing that could be used to sign in
  ended_at timestamptz NOT NULL DEFAULT now()
);
