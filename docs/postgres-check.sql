-- Khata Vaani: PostgreSQL checks. Paste one block at a time into the Neon SQL Editor (or psql).
-- Blocks 1-8 only read. Block 9 TRIES to change the ledger and must FAIL: that is the append-only proof.
-- 1 all tables (14)
SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name;
-- 2 shops (id 1 = demo shop)
SELECT id, shop_name, owner_name, mobile, lang, upi_id, is_demo, created_at FROM shops ORDER BY id;
-- 3 balance of every customer, worked out from the ledger
SELECT c.shop_id, c.name, ROUND(COALESCE(SUM(e.effect_paise), 0) / 100.0, 2) AS balance_rupees
FROM customers c LEFT JOIN entries e ON e.customer_id = c.id
GROUP BY c.id, c.shop_id, c.name ORDER BY c.shop_id, balance_rupees DESC;
-- 4 latest 10 ledger entries (your voice entries show their transcript)
SELECT id, shop_id, customer_id, type, ROUND(amount_paise / 100.0, 2) AS rupees, source, transcript, reverses_id, created_at
FROM entries ORDER BY id DESC LIMIT 10;
-- 5 promises (vaade)
SELECT p.id, p.shop_id, c.name, ROUND(p.amount_paise / 100.0, 2) AS rupees, p.due_date, p.supersedes_id, p.created_at
FROM promises p JOIN customers c ON c.id = p.customer_id ORDER BY p.id DESC LIMIT 10;
-- 6 latest bills
SELECT id, shop_id, ROUND(total_paise / 100.0, 2) AS total, ROUND(paid_paise / 100.0, 2) AS paid, mode, created_at FROM bills ORDER BY id DESC LIMIT 10;
-- 7 how much data each shop has (shops never share rows)
SELECT s.id, s.shop_name,
  (SELECT COUNT(*) FROM customers c WHERE c.shop_id = s.id) AS customers,
  (SELECT COUNT(*) FROM entries e WHERE e.shop_id = s.id) AS entries,
  (SELECT COUNT(*) FROM promises p WHERE p.shop_id = s.id) AS promises,
  (SELECT COUNT(*) FROM bills b WHERE b.shop_id = s.id) AS bills
FROM shops s ORDER BY s.id;
-- 8 the append-only rules (13 triggers)
SELECT event_object_table AS table_name, trigger_name, event_manipulation AS blocks
FROM information_schema.triggers ORDER BY 1, 2;

-- 9 MUST FAIL, one at a time: "ledger is append-only: entries cannot be deleted / updated", "promises are append-only"
DELETE FROM entries WHERE id = (SELECT MAX(id) FROM entries);
UPDATE entries SET amount_paise = 1 WHERE id = (SELECT MAX(id) FROM entries);
UPDATE promises SET due_date = '2030-01-01';
