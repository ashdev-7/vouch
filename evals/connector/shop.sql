-- A made-up web shop, to try the connector without ADempiere. Its comments are wrong in places, on purpose.
CREATE TABLE customer (id int PRIMARY KEY, name text, level text, joined date);
CREATE TABLE orders (id int PRIMARY KEY, customer_id int, total numeric, ordered date);
INSERT INTO customer VALUES (1, 'Asha', 'GOLD', '2020-03-01'), (2, 'Ben', 'BASIC', '2025-11-20'), (3, 'Chen', NULL, '2024-02-29');
INSERT INTO orders VALUES (10, 1, 800, '2026-11-02'), (11, 2, 120, '2026-11-05'), (12, 3, 500, '2026-12-01'), (13, 2, 40, '2026-12-20');

CREATE FUNCTION level_discount(p_level text, p_total numeric) RETURNS numeric LANGUAGE plpgsql AS $$
BEGIN
  IF p_level = 'GOLD' THEN RETURN LEAST(p_total * 0.10, 75); END IF;
  IF p_level = 'SILVER' AND p_total > 100 THEN RETURN p_total * 0.05; END IF;
  RETURN 0;
END $$;

CREATE FUNCTION refund_amount(p_total numeric, p_level text, p_ordered date, p_returned date) RETURNS numeric
LANGUAGE plpgsql AS $$
-- Refund for a returned order.
--   1) Full refund within 30 days, also on day 30.
--   2) After that, half of the price up to day 60. Later returns get nothing.
--   3) Gold customers always get the full price back.
--   4) The discount the customer had is taken off first.
DECLARE
  v_days int;
  v_paid numeric;
BEGIN
  IF p_returned IS NULL OR p_ordered IS NULL THEN RETURN 0; END IF;
  v_paid := p_total - level_discount(p_level, p_total);
  v_days := p_returned - p_ordered;
  IF v_days < 30 THEN RETURN round(v_paid, 2); END IF;
  IF v_days <= 60 THEN
    IF p_level = 'GOLD' THEN RETURN round(v_paid, 2); END IF;
    RETURN round(v_paid / 2, 2);
  END IF;
  RETURN 0;
END $$;

CREATE FUNCTION order_refund(p_order_id int, p_returned date) RETURNS numeric LANGUAGE sql AS $$
  SELECT refund_amount(o.total, c.level, o.ordered, p_returned)
  FROM orders o JOIN customer c ON c.id = o.customer_id WHERE o.id = p_order_id
$$;
