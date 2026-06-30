# Medicare Payment-Integrity / Provider Outlier Audit

Analytical-review tool that uses **real public CMS data** to surface providers
whose Medicare billing is a statistical outlier versus peers performing the same
procedure, the kind of review a payment-integrity auditor at a health insurer
runs to target potential improper payments.

## Data (real, public)
CMS "Medicare Physician & Other Practitioners - by Provider and Service"
(data.cms.gov). The script pulls ~200,000 real service lines directly from the
CMS data API and caches them to `cms_sample.csv`.

## Method
For every procedure code (HCPCS) with a real peer group (>= 30 providers), it
computes robust (median/MAD) z-scores and flags providers that are extreme on:
- **Submitted charge** vs peers for the same code
- **Charge-to-allowed markup** vs peers
- **Services per beneficiary** (overutilization)

Flagged lines are weighted into a provider-level score; providers flagged on
multiple lines (a sustained pattern, not a one-off) form a prioritized review
queue written to `provider_review_queue.csv`.

## Sample run
```
Real CMS service lines analyzed:  200,000
Unique providers:                 24,653
HCPCS peer groups tested:         730
Outlier service lines flagged:    6,738
Providers in review queue:        565
```
(Top targets are concentrated in high-markup imaging/diagnostic specialties,
consistent with known payment-integrity risk areas.)

## Run it
```
pip install pandas numpy
python3 payment_integrity_audit.py
```

## Note
This is an analytical-review/targeting tool on real billing data. A flag is a
prompt for a human auditor to review, not a determination of fraud or error.
