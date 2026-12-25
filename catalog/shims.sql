-- Our own replacement for code ADempiere ships as Java. See docs/LIMITATIONS.md.
CREATE OR REPLACE FUNCTION charAt(p_text IN VARCHAR2, p_pos IN NUMBER) RETURN VARCHAR2 AS
BEGIN
  RETURN SUBSTR(p_text, p_pos, 1);
END;
/
