-- A claim is a rule exactly as another tool wrote it. Our checks point to the claim they were made from.
CREATE TABLE claim (
  id               uuid PRIMARY KEY,
  run_id           uuid NOT NULL REFERENCES run(id),
  unit_id          bigint NOT NULL REFERENCES code_unit(id),
  position         int NOT NULL,
  tool             text NOT NULL,
  name             text NOT NULL,
  wording          text NOT NULL,
  line_start       int NOT NULL,
  line_end         int NOT NULL,
  their_confidence text NOT NULL,
  UNIQUE (run_id, position)
);
ALTER TABLE rule ADD COLUMN claim_id uuid REFERENCES claim(id);
CREATE INDEX rule_claim ON rule(claim_id);
ALTER TABLE ai_call DROP CONSTRAINT ai_call_purpose_check;
ALTER TABLE ai_call ADD CONSTRAINT ai_call_purpose_check
  CHECK (purpose IN ('extract','repair','judge','translate'));
