# AML Transaction Monitoring - Results

- Transactions screened: **42,841** across **500** customers (90 days)
- Alerts generated: **122** (after removing duplicates)
- Customers escalated for review (score >= 35): **46** (9.2% of customers)
- Planted suspicious customers caught: **37 of 42** (recall 88%)
- Precision of escalations: **80%** (9 false positives)

## Detection by typology

| Typology | Caught | Planted |
|---|---|---|
| FUNNEL_ACCOUNT | 10 | 10 |
| HIGH_RISK_JURISDICTION | 8 | 8 |
| RAPID_MOVEMENT | 10 | 10 |
| SLOW_LAYERING | 0 | 2 |
| SLOW_STRUCTURING | 0 | 3 |
| STRUCTURING | 9 | 9 |

## Alerts by rule

| Rule | Alerts |
|---|---|
| PROFILE_MISMATCH | 54 |
| RAPID_MOVEMENT | 29 |
| FUNNEL_ACCOUNT | 16 |
| HIGH_RISK_JURISDICTION | 12 |
| STRUCTURING | 11 |

## Top 10 highest-risk customers

| Customer | Score | Priority | Rules triggered |
|---|---|---|---|
| C00140 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00346 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00068 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00135 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00253 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00304 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00365 | 60 | High | PROFILE_MISMATCH, STRUCTURING |
| C00219 | 55 | Medium | PROFILE_MISMATCH, RAPID_MOVEMENT |
| C00102 | 55 | Medium | PROFILE_MISMATCH, RAPID_MOVEMENT |
| C00376 | 55 | Medium | PROFILE_MISMATCH, RAPID_MOVEMENT |
