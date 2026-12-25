-- PRD 7.6 says to store preflight results, and 16.4 says that starting a run needs an idempotency key.
CREATE TABLE preflight (
  unit_id    bigint PRIMARY KEY REFERENCES code_unit(id),
  problem    text,                -- null means the unit is usable
  checked_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE run ADD COLUMN idempotency_key text UNIQUE;
CREATE INDEX rule_attempt_attempt ON rule_attempt(attempt_id);
CREATE INDEX attempt_unit ON attempt(unit_id);
CREATE INDEX audit_action ON audit_event(action, created_at);
CREATE UNIQUE INDEX rule_one_repair ON rule(parent_id);
