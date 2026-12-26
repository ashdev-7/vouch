-- What the investigating AI did, one row for each step, so that a reviewer can follow it.
CREATE TABLE agent_step (
  id         bigserial PRIMARY KEY,
  rule_id    uuid NOT NULL REFERENCES rule(id),  -- the broken rule, or the new rule that explains a behaviour
  about      text NOT NULL CHECK (about IN ('repair','gap')),
  turn       int NOT NULL,
  action     text NOT NULL CHECK (action IN ('run','answer','give_up','stopped')),
  why        text NOT NULL,  -- the AI's own words, not checked
  seen       text NOT NULL,  -- what our program told it
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX agent_step_rule ON agent_step(rule_id);
ALTER TABLE rule DROP CONSTRAINT rule_origin_check;
ALTER TABLE rule ADD CONSTRAINT rule_origin_check
  CHECK (origin IN ('ai','ai_repair','ai_gap','seeded','imported'));
ALTER TABLE ai_call DROP CONSTRAINT ai_call_purpose_check;
ALTER TABLE ai_call ADD CONSTRAINT ai_call_purpose_check
  CHECK (purpose IN ('extract','repair','judge','translate','investigate'));
-- Behaviours are explained once for each unit of a run, also if the app restarts.
ALTER TABLE job ADD COLUMN explained boolean NOT NULL DEFAULT false;
