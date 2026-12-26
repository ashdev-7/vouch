-- An approved rule can be tested again, for example after the code changed. The copy points to the approved one.
ALTER TABLE rule ADD COLUMN retest_of uuid REFERENCES rule(id);
CREATE INDEX rule_retest ON rule(retest_of);
