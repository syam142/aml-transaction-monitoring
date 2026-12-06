-- AML transaction-monitoring rules (SQLite).
-- Each rule returns one row per alert with the same columns:
--   customer_id, rule, alert_time, amount, details
-- monitor.py runs every block that starts with "-- name:".


-- name: STRUCTURING
-- Red flag: 3+ cash deposits between $8,000 and $9,999.99 within 7 days.
-- Keeps each deposit under the $10,000 Currency Transaction Report threshold.
SELECT
    d1.customer_id,
    'STRUCTURING' AS rule,
    d1.txn_time AS alert_time,
    ROUND(SUM(d2.amount), 2) AS amount,
    COUNT(*) || ' cash deposits of $8k-$10k within 7 days' AS details
FROM transactions d1
JOIN transactions d2
  ON d2.customer_id = d1.customer_id
 AND d2.txn_type = 'CASH_DEPOSIT'
 AND d2.amount BETWEEN 8000 AND 9999.99
 AND d2.txn_time BETWEEN d1.txn_time AND datetime(d1.txn_time, '+7 days')
WHERE d1.txn_type = 'CASH_DEPOSIT'
  AND d1.amount BETWEEN 8000 AND 9999.99
GROUP BY d1.txn_id
HAVING COUNT(*) >= 3;


-- name: RAPID_MOVEMENT
-- Red flag: an inbound transfer of $10,000+ where 90%+ of it leaves within 48 hours
-- (pass-through / layering).
SELECT
    i.customer_id,
    'RAPID_MOVEMENT' AS rule,
    i.txn_time AS alert_time,
    i.amount,
    'In $' || printf('%,.0f', i.amount) || ', out $' || printf('%,.0f', SUM(o.amount))
        || ' within 48h (' || CAST(ROUND(100.0 * SUM(o.amount) / i.amount) AS INT) || '%)' AS details
FROM transactions i
JOIN transactions o
  ON o.customer_id = i.customer_id
 AND o.txn_type IN ('WIRE_OUT', 'ACH_OUT')
 AND o.txn_time > i.txn_time
 AND o.txn_time <= datetime(i.txn_time, '+48 hours')
WHERE i.txn_type IN ('WIRE_IN', 'ACH_IN')
  AND i.amount >= 10000
GROUP BY i.txn_id
HAVING SUM(o.amount) >= 0.9 * i.amount;


-- name: HIGH_RISK_JURISDICTION
-- Red flag: any wire of $1,000+ to or from a FATF high-risk jurisdiction.
SELECT
    t.customer_id,
    'HIGH_RISK_JURISDICTION' AS rule,
    t.txn_time AS alert_time,
    t.amount,
    t.txn_type || ' $' || printf('%,.0f', t.amount) || ' with ' || h.country_name AS details
FROM transactions t
JOIN high_risk_countries h ON h.country_code = t.counterparty_country
WHERE t.txn_type IN ('WIRE_IN', 'WIRE_OUT')
  AND t.amount >= 1000;


-- name: FUNNEL_ACCOUNT
-- Red flag: an individual receives money from 10+ different senders within 7 days
-- (money mule / funnel account). Businesses are excluded because many
-- customers paying them is normal.
SELECT
    a.customer_id,
    'FUNNEL_ACCOUNT' AS rule,
    a.txn_time AS alert_time,
    ROUND(SUM(b.amount), 2) AS amount,
    COUNT(DISTINCT b.counterparty_id) || ' different senders within 7 days' AS details
FROM transactions a
JOIN customers c ON c.customer_id = a.customer_id AND c.segment = 'INDIVIDUAL'
JOIN transactions b
  ON b.customer_id = a.customer_id
 AND b.txn_type IN ('ACH_IN', 'WIRE_IN')
 AND b.txn_time BETWEEN a.txn_time AND datetime(a.txn_time, '+7 days')
WHERE a.txn_type IN ('ACH_IN', 'WIRE_IN')
GROUP BY a.txn_id
HAVING COUNT(DISTINCT b.counterparty_id) >= 10;


-- name: PROFILE_MISMATCH
-- Red flag: monthly volume more than 5x what the customer declared at onboarding
-- (activity inconsistent with the customer's KYC profile).
SELECT
    t.customer_id,
    'PROFILE_MISMATCH' AS rule,
    strftime('%Y-%m', t.txn_time) || '-01 00:00:00' AS alert_time,
    ROUND(SUM(t.amount), 2) AS amount,
    'Monthly volume $' || printf('%,.0f', SUM(t.amount)) || ' vs expected $'
        || printf('%,.0f', c.expected_monthly_volume) AS details
FROM transactions t
JOIN customers c ON c.customer_id = t.customer_id
GROUP BY t.customer_id, strftime('%Y-%m', t.txn_time)
HAVING SUM(t.amount) > 5 * c.expected_monthly_volume;
