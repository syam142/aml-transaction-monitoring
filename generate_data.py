"""
Generate a synthetic banking dataset for AML transaction-monitoring practice.

The data contains 90 days of normal activity for individual and business
customers, plus a small number of customers who follow known money-laundering
typologies. Those customers are recorded in a ground_truth table so the
detection rules can be scored for precision and recall.

All data is fictional. A fixed random seed makes every run identical.
"""

import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

SEED = 42
START = datetime(2025, 7, 1)
DAYS = 90
N_INDIVIDUALS = 450
N_BUSINESSES = 50

# FATF "call for action" (black list) jurisdictions, used here as the
# high-risk country list. Check the current FATF list before reusing this.
HIGH_RISK_COUNTRIES = [("IR", "Iran"), ("KP", "North Korea"), ("MM", "Myanmar")]
NORMAL_COUNTRIES = ["US", "US", "US", "US", "CA", "GB", "IN", "MX", "DE"]

rng = random.Random(SEED)
_txn_counter = 0


def ts(day_offset, hour=None):
    """Timestamp `day_offset` days after START, at a random or given hour."""
    hour = rng.randint(8, 20) if hour is None else hour
    minute = rng.randint(0, 59)
    return START + timedelta(days=day_offset, hours=hour, minutes=minute)


def txn(rows, customer_id, when, txn_type, amount, counterparty, country="US"):
    global _txn_counter
    _txn_counter += 1
    rows.append((
        f"T{_txn_counter:07d}", customer_id, when.strftime("%Y-%m-%d %H:%M:%S"),
        txn_type, round(amount, 2), counterparty, country,
    ))


def normal_individual(rows, cid):
    salary = rng.choice([1800, 2200, 2600, 3100, 3800, 4500])
    employer = f"EMP{rng.randint(1, 120):04d}"
    landlord = f"LL{rng.randint(1, 300):04d}"
    for day in range(0, DAYS, 14):  # biweekly salary
        txn(rows, cid, ts(day, 9), "ACH_IN", salary * rng.uniform(0.98, 1.02), employer)
    for month in range(3):  # rent
        txn(rows, cid, ts(month * 30 + 1), "ACH_OUT", salary * 0.6, landlord)
    for _ in range(rng.randint(25, 60)):  # card spending
        txn(rows, cid, ts(rng.randint(0, DAYS - 1)), "CARD", rng.uniform(5, 250),
            f"MER{rng.randint(1, 2000):05d}")
    for _ in range(rng.randint(0, 3)):  # occasional small cash deposits
        txn(rows, cid, ts(rng.randint(0, DAYS - 1)), "CASH_DEPOSIT", rng.uniform(100, 2500), "BRANCH")
    for _ in range(rng.randint(0, 2)):  # occasional wires abroad (family, travel)
        txn(rows, cid, ts(rng.randint(0, DAYS - 1)), "WIRE_OUT", rng.uniform(200, 3000),
            f"CP{rng.randint(1, 9999):05d}", rng.choice(NORMAL_COUNTRIES))
    return salary * 2.3  # expected monthly volume declared at onboarding


def normal_business(rows, cid):
    weekly_customers = rng.randint(10, 40)
    for week in range(DAYS // 7):
        for _ in range(weekly_customers):
            txn(rows, cid, ts(week * 7 + rng.randint(0, 6)), "ACH_IN", rng.uniform(50, 1500),
                f"CUST{rng.randint(1, 50000):06d}")
        for _ in range(rng.randint(2, 6)):
            txn(rows, cid, ts(week * 7 + rng.randint(0, 6)), "ACH_OUT", rng.uniform(500, 8000),
                f"SUP{rng.randint(1, 500):04d}")
        if rng.random() < 0.5:  # cash-heavy businesses make large deposits (CTRs filed, not structuring)
            txn(rows, cid, ts(week * 7 + rng.randint(0, 6)), "CASH_DEPOSIT", rng.uniform(3000, 15000), "BRANCH")
    return weekly_customers * 800 * 4.3 + 40000


# --- Laundering typologies ---------------------------------------------------

def inject_structuring(rows, cid):
    """Several cash deposits just under the $10,000 CTR threshold within a week."""
    start = rng.randint(5, DAYS - 10)
    for i in range(rng.randint(3, 6)):
        txn(rows, cid, ts(start + rng.randint(0, 6)), "CASH_DEPOSIT", rng.uniform(8200, 9900), "BRANCH")


def inject_slow_structuring(rows, cid):
    """Harder case: one sub-$10k deposit every 4 days for several weeks.
    No 7-day window ever holds three deposits, so the basic rule misses it."""
    start = rng.randint(5, DAYS - 30)
    for i in range(rng.randint(5, 7)):
        txn(rows, cid, ts(start + i * 4), "CASH_DEPOSIT", rng.uniform(8200, 9900), "BRANCH")


def inject_rapid_movement(rows, cid):
    """Large inbound wire that leaves the account almost entirely within 48 hours."""
    for _ in range(rng.randint(2, 3)):
        day = rng.randint(5, DAYS - 5)
        amount = rng.uniform(20000, 80000)
        t_in = ts(day, 10)
        txn(rows, cid, t_in, "WIRE_IN", amount, f"CP{rng.randint(1, 9999):05d}", rng.choice(["US", "GB", "AE"]))
        txn(rows, cid, t_in + timedelta(hours=rng.randint(2, 40)), "WIRE_OUT",
            amount * rng.uniform(0.92, 0.99), f"CP{rng.randint(1, 9999):05d}", rng.choice(["US", "HK", "CY"]))


def inject_slow_layering(rows, cid):
    """Harder case: funds pass through, but sit for 3-5 days first, outside the 48-hour window."""
    for _ in range(2):
        day = rng.randint(5, DAYS - 8)
        amount = rng.uniform(20000, 60000)
        t_in = ts(day, 10)
        txn(rows, cid, t_in, "WIRE_IN", amount, f"CP{rng.randint(1, 9999):05d}", "AE")
        txn(rows, cid, t_in + timedelta(days=rng.randint(3, 5)), "WIRE_OUT",
            amount * rng.uniform(0.92, 0.99), f"CP{rng.randint(1, 9999):05d}", "HK")


def inject_high_risk_wires(rows, cid):
    """Wires to FATF high-risk jurisdictions."""
    for _ in range(rng.randint(1, 3)):
        code, _ = rng.choice(HIGH_RISK_COUNTRIES)
        txn(rows, cid, ts(rng.randint(0, DAYS - 1)), "WIRE_OUT", rng.uniform(5000, 40000),
            f"CP{rng.randint(1, 9999):05d}", code)


def inject_funnel_account(rows, cid):
    """Money-mule / funnel account: many unrelated senders, then one outbound wire."""
    start = rng.randint(5, DAYS - 10)
    total = 0
    for _ in range(rng.randint(12, 25)):
        amount = rng.uniform(300, 2000)
        total += amount
        txn(rows, cid, ts(start + rng.randint(0, 4)), "ACH_IN", amount, f"P2P{rng.randint(1, 99999):06d}")
    txn(rows, cid, ts(start + 6), "WIRE_OUT", total * 0.95, f"CP{rng.randint(1, 9999):05d}", "US")


def inject_decoy(rows, cid):
    """Legitimate one-off: a single cash deposit just under $10,000 (e.g. selling a car).
    A good rule set should NOT flag this as structuring."""
    txn(rows, cid, ts(rng.randint(0, DAYS - 1)), "CASH_DEPOSIT", rng.uniform(8500, 9800), "BRANCH")


def inject_home_purchase(rows, cid):
    """Legitimate: proceeds of a home sale arrive and go to a title company the next day.
    Looks like rapid movement of funds, but has an innocent explanation."""
    day = rng.randint(5, DAYS - 5)
    amount = rng.uniform(150000, 400000)
    t_in = ts(day, 10)
    txn(rows, cid, t_in, "WIRE_IN", amount, f"TITLE{rng.randint(1, 99):03d}")
    txn(rows, cid, t_in + timedelta(hours=rng.randint(20, 30)), "WIRE_OUT", amount * 0.97,
        f"TITLE{rng.randint(1, 99):03d}")


def inject_group_expense(rows, cid):
    """Legitimate: friends pay one person back for a group trip via P2P.
    Many different senders in a few days, but small amounts and no onward wire."""
    start = rng.randint(5, DAYS - 10)
    for _ in range(rng.randint(10, 14)):
        txn(rows, cid, ts(start + rng.randint(0, 3)), "ACH_IN", rng.uniform(40, 250),
            f"P2P{rng.randint(1, 99999):06d}")


TYPOLOGIES = {
    "STRUCTURING": (inject_structuring, 9),
    "SLOW_STRUCTURING": (inject_slow_structuring, 3),
    "RAPID_MOVEMENT": (inject_rapid_movement, 10),
    "SLOW_LAYERING": (inject_slow_layering, 2),
    "HIGH_RISK_JURISDICTION": (inject_high_risk_wires, 8),
    "FUNNEL_ACCOUNT": (inject_funnel_account, 10),
}


def build(db_path):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    customers, transactions, truth = [], [], []
    individual_ids = [f"C{i:05d}" for i in range(1, N_INDIVIDUALS + 1)]
    business_ids = [f"B{i:05d}" for i in range(1, N_BUSINESSES + 1)]

    for cid in individual_ids:
        expected = normal_individual(transactions, cid)
        customers.append((cid, "INDIVIDUAL", "US", round(expected, 2)))
    for cid in business_ids:
        expected = normal_business(transactions, cid)
        customers.append((cid, "BUSINESS", "US", round(expected, 2)))

    # Pick distinct individuals for each typology, plus some decoys.
    pool = individual_ids[:]
    rng.shuffle(pool)
    for typology, (inject, count) in TYPOLOGIES.items():
        for _ in range(count):
            cid = pool.pop()
            inject(transactions, cid)
            truth.append((cid, typology))
    # Innocent customers whose activity looks suspicious (false-positive traps).
    for inject, count in ((inject_decoy, 15), (inject_home_purchase, 5), (inject_group_expense, 4)):
        for _ in range(count):
            inject(transactions, pool.pop())

    con = sqlite3.connect(db_path)
    con.executescript("""
        CREATE TABLE customers (
            customer_id TEXT PRIMARY KEY,
            segment TEXT,
            country TEXT,
            expected_monthly_volume REAL
        );
        CREATE TABLE transactions (
            txn_id TEXT PRIMARY KEY,
            customer_id TEXT REFERENCES customers(customer_id),
            txn_time TEXT,
            txn_type TEXT,
            amount REAL,
            counterparty_id TEXT,
            counterparty_country TEXT
        );
        CREATE TABLE high_risk_countries (country_code TEXT PRIMARY KEY, country_name TEXT);
        CREATE TABLE ground_truth (customer_id TEXT, typology TEXT);
        CREATE INDEX idx_txn_customer_time ON transactions(customer_id, txn_time);
    """)
    con.executemany("INSERT INTO customers VALUES (?,?,?,?)", customers)
    con.executemany("INSERT INTO transactions VALUES (?,?,?,?,?,?,?)", transactions)
    con.executemany("INSERT INTO high_risk_countries VALUES (?,?)", HIGH_RISK_COUNTRIES)
    con.executemany("INSERT INTO ground_truth VALUES (?,?)", truth)
    con.commit()
    con.close()
    return len(customers), len(transactions), len(truth)


if __name__ == "__main__":
    c, t, s = build("data/bank.db")
    print(f"Created data/bank.db: {c} customers, {t:,} transactions, {s} planted suspicious customers")
