-- What the tests never changed for this rule, in words. Shown to the approver and put in the pull request.
ALTER TABLE rule ADD COLUMN not_tested jsonb NOT NULL DEFAULT '[]';
