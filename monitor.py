"""
Run the AML monitoring rules in rules.sql, score each customer's risk,
and measure how well the rules caught the planted suspicious customers.

Outputs (in output/):
  alerts.csv           one row per alert, deduplicated
  customer_risk.csv    one row per alerted customer, with score and priority
  summary.md           headline numbers and detection accuracy
"""

import re
import sqlite3
from pathlib import Path

import pandas as pd

from generate_data import build

DB = Path("data/bank.db")
OUT = Path("output")

# Points added to a customer's risk score for each rule they trigger.
RULE_WEIGHTS = {
    "STRUCTURING": 40,
    "RAPID_MOVEMENT": 35,
    "HIGH_RISK_JURISDICTION": 35,
    "FUNNEL_ACCOUNT": 35,
    "PROFILE_MISMATCH": 20,
}
ESCALATE_AT = 35  # customers at or above this score go to an analyst for review


def load_rules(path="rules.sql"):
    text = Path(path).read_text()
    blocks = re.split(r"^-- name: (\w+)\s*$", text, flags=re.M)[1:]
    return dict(zip(blocks[0::2], (b.strip() for b in blocks[1::2])))


def run_rules(con):
    frames = []
    for name, sql in load_rules().items():
        df = pd.read_sql_query(sql, con)
        frames.append(df)
        print(f"  {name:<24} {len(df):>4} raw hits")
    alerts = pd.concat(frames, ignore_index=True)
    alerts["alert_time"] = pd.to_datetime(alerts["alert_time"])
    # Overlapping windows can fire the same rule several times for one pattern.
    # Keep the first hit per customer, rule and week.
    alerts["week"] = alerts["alert_time"].dt.to_period("W")
    alerts = (alerts.sort_values("alert_time")
                    .drop_duplicates(["customer_id", "rule", "week"])
                    .drop(columns="week")
                    .reset_index(drop=True))
    alerts.insert(0, "alert_id", [f"A{i:05d}" for i in range(1, len(alerts) + 1)])
    return alerts


def score_customers(alerts):
    rules_hit = alerts.groupby("customer_id")["rule"].agg(lambda r: sorted(set(r)))
    risk = pd.DataFrame({
        "customer_id": rules_hit.index,
        "rules_triggered": rules_hit.map(", ".join).values,
        "alert_count": alerts.groupby("customer_id").size().reindex(rules_hit.index).values,
        "risk_score": rules_hit.map(lambda r: min(100, sum(RULE_WEIGHTS[x] for x in r))).values,
    })
    risk["priority"] = pd.cut(risk["risk_score"], bins=[0, 34, 59, 100],
                              labels=["Low", "Medium", "High"])
    risk["escalate"] = risk["risk_score"] >= ESCALATE_AT
    return risk.sort_values(["risk_score", "alert_count"], ascending=False).reset_index(drop=True)


def evaluate(risk, truth, n_customers):
    escalated = set(risk.loc[risk["escalate"], "customer_id"])
    suspicious = set(truth["customer_id"])
    tp, fp, fn = len(escalated & suspicious), len(escalated - suspicious), len(suspicious - escalated)
    per_typology = (truth.assign(caught=truth["customer_id"].isin(escalated))
                         .groupby("typology")["caught"].agg(["sum", "count"]))
    return {
        "customers": n_customers,
        "escalated": len(escalated),
        "true_positives": tp,
        "false_positives": fp,
        "missed": fn,
        "precision": tp / len(escalated) if escalated else 0,
        "recall": tp / len(suspicious) if suspicious else 0,
        "per_typology": per_typology,
    }


def write_summary(alerts, risk, m, n_txns):
    lines = [
        "# AML Transaction Monitoring - Results",
        "",
        f"- Transactions screened: **{n_txns:,}** across **{m['customers']}** customers (90 days)",
        f"- Alerts generated: **{len(alerts)}** (after removing duplicates)",
        f"- Customers escalated for review (score >= {ESCALATE_AT}): **{m['escalated']}** "
        f"({m['escalated'] / m['customers']:.1%} of customers)",
        f"- Planted suspicious customers caught: **{m['true_positives']} of "
        f"{m['true_positives'] + m['missed']}** (recall {m['recall']:.0%})",
        f"- Precision of escalations: **{m['precision']:.0%}** ({m['false_positives']} false positives)",
        "",
        "## Detection by typology",
        "",
        "| Typology | Caught | Planted |",
        "|---|---|---|",
    ]
    for typ, row in m["per_typology"].iterrows():
        lines.append(f"| {typ} | {row['sum']} | {row['count']} |")
    lines += ["", "## Alerts by rule", "", "| Rule | Alerts |", "|---|---|"]
    for rule, n in alerts["rule"].value_counts().items():
        lines.append(f"| {rule} | {n} |")
    lines += ["", "## Top 10 highest-risk customers", "",
              "| Customer | Score | Priority | Rules triggered |", "|---|---|---|---|"]
    for _, r in risk.head(10).iterrows():
        lines.append(f"| {r.customer_id} | {r.risk_score} | {r.priority} | {r.rules_triggered} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    return "\n".join(lines)


def main():
    if not DB.exists():
        print("No database found, generating synthetic data...")
        build(DB)
    OUT.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    n_customers = con.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    n_txns = con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    truth = pd.read_sql_query("SELECT * FROM ground_truth", con)

    print("Running rules:")
    alerts = run_rules(con)
    con.close()
    risk = score_customers(alerts)
    metrics = evaluate(risk, truth, n_customers)

    alerts.to_csv(OUT / "alerts.csv", index=False)
    risk.to_csv(OUT / "customer_risk.csv", index=False)
    print()
    print(write_summary(alerts, risk, metrics, n_txns))
    print(f"\nSaved {OUT}/alerts.csv, {OUT}/customer_risk.csv and {OUT}/summary.md")


if __name__ == "__main__":
    main()
