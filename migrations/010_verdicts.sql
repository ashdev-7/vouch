-- A grade like "high" sounds like an endorsement. The verdict says only what the evidence allows.
ALTER TABLE rule ADD COLUMN verdict text CHECK (verdict IN ('DISPROVED', 'SUPPORTED_WITHIN_TESTED_DOMAIN',
  'INSUFFICIENT_EVIDENCE', 'BLOCKED_BY_ENVIRONMENT', 'REQUIRES_BUSINESS_APPROVAL'));
-- Older results were graded by weaker checks, so none of them counts as supported until it is tested again.
UPDATE rule SET verdict = CASE WHEN status = 'broken' THEN 'DISPROVED' ELSE 'INSUFFICIENT_EVIDENCE' END
  WHERE status NOT IN ('draft', 'testable');
ALTER TABLE rule DROP COLUMN confidence;
ALTER TABLE rule RENAME COLUMN confidence_why TO verdict_why;
-- Which database gave the result. Empty for older results, which therefore never count as checked on Oracle.
ALTER TABLE rule ADD COLUMN database text CHECK (database IN ('oracle', 'postgres'));
ALTER TABLE attempt ADD COLUMN database text CHECK (database IN ('oracle', 'postgres'));
-- Which cases the rule is about at all. Like not_tested, the approver confirms it and the file repeats it.
ALTER TABLE rule ADD COLUMN scope jsonb NOT NULL DEFAULT '[]';
-- What the matching inputs contained, by variable. Support means support inside this domain, and nothing more.
ALTER TABLE rule ADD COLUMN domain jsonb NOT NULL DEFAULT '{}';
-- A fingerprint of the program, our tests, the engine and the database (core/evidence_key.py). An approval ends when it
-- changes. Rules approved before today have none, so they have to be tested again.
ALTER TABLE rule ADD COLUMN evidence_key text;
