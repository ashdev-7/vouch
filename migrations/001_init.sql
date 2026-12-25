CREATE TABLE app_user (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  username      text NOT NULL UNIQUE,
  password_hash text NOT NULL,
  role          text NOT NULL CHECK (role IN ('engineer','approver')),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE code_unit (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name         text NOT NULL,
  kind         text NOT NULL CHECK (kind IN ('function','procedure')),
  source_path  text NOT NULL,
  commit_sha   text NOT NULL,
  source_text  text NOT NULL,
  content_hash text NOT NULL,
  harness_hash text,
  UNIQUE (name, content_hash)
);
CREATE TABLE unit_call (
  caller_id bigint NOT NULL REFERENCES code_unit(id),
  callee_id bigint NOT NULL REFERENCES code_unit(id),
  PRIMARY KEY (caller_id, callee_id)
);
CREATE TABLE run (
  id            uuid PRIMARY KEY,
  started_by    bigint NOT NULL REFERENCES app_user(id),
  status        text NOT NULL CHECK (status IN ('queued','running','ready','published','failed','cancelled')),
  config        jsonb NOT NULL,
  budget_usd    numeric(8,4) NOT NULL,
  error         text,
  pr_url        text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  finished_at   timestamptz
);
CREATE TABLE job (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id       uuid NOT NULL REFERENCES run(id),
  unit_id      bigint NOT NULL REFERENCES code_unit(id),
  step         text NOT NULL CHECK (step IN ('extract','attack','repair','gaps','done')),
  status       text NOT NULL CHECK (status IN ('queued','running','done','failed')),
  attempts     int NOT NULL DEFAULT 0,
  heartbeat_at timestamptz,
  error        text,
  UNIQUE (run_id, unit_id)
);
CREATE TABLE rule (
  id              uuid PRIMARY KEY,
  run_id          uuid NOT NULL REFERENCES run(id),
  unit_id         bigint NOT NULL REFERENCES code_unit(id),
  parent_id       uuid REFERENCES rule(id),
  version         int NOT NULL DEFAULT 1,
  title           text NOT NULL,
  kind            text NOT NULL CHECK (kind IN ('calculation','condition','status_change','lookup')),
  when_expr       text NOT NULL,
  target          text NOT NULL,
  expect_expr     text NOT NULL,
  sentence        text NOT NULL,
  cites           jsonb NOT NULL,
  origin          text NOT NULL CHECK (origin IN ('ai','ai_repair','seeded','imported')),
  status          text NOT NULL CHECK (status IN ('draft','testable','held','broken','unstable','weak','cannot_test','approved','rejected','stale')),
  confidence      text CHECK (confidence IN ('high','medium','low')),
  confidence_why  jsonb,
  tries           int NOT NULL DEFAULT 0,
  applicable      int NOT NULL DEFAULT 0,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE attempt (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  unit_id     bigint NOT NULL REFERENCES code_unit(id),
  cache_key   text NOT NULL UNIQUE,
  input       jsonb NOT NULL,
  outcome     text NOT NULL CHECK (outcome IN ('ok','app_error','env_error','timeout')),
  result      jsonb,
  changes     jsonb NOT NULL DEFAULT '{}',
  blocks      int[],
  duration_ms int NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE rule_attempt (
  rule_id    uuid NOT NULL REFERENCES rule(id),
  attempt_id bigint NOT NULL REFERENCES attempt(id),
  verdict    text NOT NULL CHECK (verdict IN ('match','mismatch')),
  expected   jsonb,
  minimal    boolean NOT NULL DEFAULT false,
  PRIMARY KEY (rule_id, attempt_id)
);
CREATE TABLE gap (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id      uuid NOT NULL REFERENCES run(id),
  unit_id     bigint NOT NULL REFERENCES code_unit(id),
  attempt_id  bigint NOT NULL REFERENCES attempt(id),
  description text NOT NULL,
  cases       int NOT NULL,
  resolution  text CHECK (resolution IN ('explained','ignored')),
  resolved_by bigint REFERENCES app_user(id)
);
CREATE TABLE decision (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  rule_id    uuid NOT NULL UNIQUE REFERENCES rule(id),
  outcome    text NOT NULL CHECK (outcome IN ('approved','rejected')),
  reason     text NOT NULL CHECK (length(trim(reason)) >= 5),
  decided_by bigint NOT NULL REFERENCES app_user(id),
  decided_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ai_call (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id         uuid REFERENCES run(id),
  rule_id        uuid REFERENCES rule(id),
  purpose        text NOT NULL CHECK (purpose IN ('extract','repair','judge')),
  model          text NOT NULL,
  prompt_version text NOT NULL,
  input_tokens   int NOT NULL DEFAULT 0,
  cached_tokens  int NOT NULL DEFAULT 0,
  output_tokens  int NOT NULL DEFAULT 0,
  cost_usd       numeric(10,6) NOT NULL DEFAULT 0,
  latency_ms     int NOT NULL,
  status         text NOT NULL CHECK (status IN ('ok','invalid_output','refused','error','timeout','over_budget')),
  error          text,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE audit_event (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id     uuid,
  actor      text NOT NULL,
  action     text NOT NULL,
  detail     jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE study_answer (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  participant  text NOT NULL,
  rule_ref     text NOT NULL,
  arm          text NOT NULL CHECK (arm IN ('reading','praman')),
  answer       text NOT NULL CHECK (answer IN ('approve','reject')),
  seconds      int NOT NULL CHECK (seconds >= 0),
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (participant, rule_ref)
);
CREATE INDEX rule_run_status ON rule(run_id, status);
CREATE INDEX job_pickup ON job(status, id);
CREATE INDEX ai_call_run ON ai_call(run_id);
