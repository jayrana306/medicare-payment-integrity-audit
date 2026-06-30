"""
Medicare Payment-Integrity / Provider Outlier Audit
---------------------------------------------------
Uses REAL public CMS data: "Medicare Physician & Other Practitioners -
by Provider and Service" (data.cms.gov).

Audit objective: surface providers whose billing is a statistical outlier
versus peers performing the SAME procedure (HCPCS code) -- the kind of
analytical review a payment-integrity auditor runs to target potential
improper payments / overpayments.

Signals tested per HCPCS code (peer group):
  A. High submitted charge vs peers      (robust z-score on Avg_Sbmtd_Chrg)
  B. High charge-to-allowed markup ratio (Avg_Sbmtd_Chrg / Avg_Mdcr_Alowd_Amt)
  C. High services-per-beneficiary       (Tot_Srvcs / Tot_Benes -> overutilization)

Providers are ranked by total weighted outlier score = audit review queue.
"""

import os
import json
import urllib.request
import pandas as pd
import numpy as np

DATASET = "92396110-2aed-4d63-a6a2-5d6207d46a29"
BASE = f"https://data.cms.gov/data-api/v1/dataset/{DATASET}/data"
CSV = "cms_sample.csv"
TARGET_ROWS = 200_000
PAGE = 5_000

FIELDS = ["Rndrng_NPI", "Rndrng_Prvdr_Last_Org_Name", "Rndrng_Prvdr_First_Name",
          "Rndrng_Prvdr_Type", "Rndrng_Prvdr_State_Abrvtn", "HCPCS_Cd", "HCPCS_Desc",
          "Tot_Benes", "Tot_Srvcs", "Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt",
          "Avg_Mdcr_Pymt_Amt"]


def download():
    rows = []
    for offset in range(0, TARGET_ROWS, PAGE):
        url = f"{BASE}?size={PAGE}&offset={offset}"
        with urllib.request.urlopen(url, timeout=60) as r:
            chunk = json.load(r)
        if not chunk:
            break
        rows.extend({k: d.get(k, "") for k in FIELDS} for d in chunk)
        print(f"  downloaded {len(rows):,} rows", end="\r")
    print()
    df = pd.DataFrame(rows)
    df.to_csv(CSV, index=False)
    return df


def robust_z(s):
    med = s.median()
    mad = (s - med).abs().median()
    if mad == 0:
        return pd.Series(0.0, index=s.index)
    return 0.6745 * (s - med) / mad


print("Loading real CMS data...")
if os.path.exists(CSV):
    df = pd.read_csv(CSV)
    print(f"  using cached {CSV}")
else:
    df = download()

# ---- Clean / type ----
for c in ["Tot_Benes", "Tot_Srvcs", "Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt", "Avg_Mdcr_Pymt_Amt"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
df = df.dropna(subset=["Tot_Srvcs", "Avg_Sbmtd_Chrg", "Avg_Mdcr_Alowd_Amt"])
df = df[df["Tot_Benes"] > 0]

df["svcs_per_bene"] = df["Tot_Srvcs"] / df["Tot_Benes"]
df["markup_ratio"] = df["Avg_Sbmtd_Chrg"] / df["Avg_Mdcr_Alowd_Amt"].replace(0, np.nan)

# ---- Only test HCPCS codes with a meaningful peer group ----
counts = df["HCPCS_Cd"].value_counts()
peer_codes = counts[counts >= 30].index
work = df[df["HCPCS_Cd"].isin(peer_codes)].copy()

# ---- Compute per-code peer outlier signals ----
work["z_charge"] = work.groupby("HCPCS_Cd")["Avg_Sbmtd_Chrg"].transform(robust_z)
work["z_util"] = work.groupby("HCPCS_Cd")["svcs_per_bene"].transform(robust_z)

# markup is also benchmarked against peers (charges are routinely a few x allowed,
# so an absolute cutoff over-flags; use a per-code robust z on the markup instead)
work["z_markup"] = work.groupby("HCPCS_Cd")["markup_ratio"].transform(robust_z)

flag_charge = work["z_charge"] >= 8          # submitted charge far above peers
flag_markup = work["z_markup"] >= 8          # markup far above peers for same code
flag_util = work["z_util"] >= 8              # utilization far above peers

work["score"] = (flag_charge.astype(int) * 3
                 + flag_markup.astype(int) * 2
                 + flag_util.astype(int) * 2)
work["flags"] = flag_charge.astype(int) + flag_markup.astype(int) + flag_util.astype(int)
flagged = work[work["score"] > 0].copy()

# ---- Roll up to a provider-level review queue ----
queue = (flagged.groupby(["Rndrng_NPI", "Rndrng_Prvdr_Last_Org_Name",
                          "Rndrng_Prvdr_Type", "Rndrng_Prvdr_State_Abrvtn"])
         .agg(flagged_lines=("score", "size"),
              total_score=("score", "sum"),
              max_markup=("markup_ratio", "max"),
              medicare_paid=("Avg_Mdcr_Pymt_Amt", "sum"))
         .reset_index()
         .sort_values("total_score", ascending=False))
# Prioritized queue: providers flagged on multiple service lines (sustained pattern,
# not a single one-off line) -- this is what an auditor would actually pull.
queue = queue[queue["flagged_lines"] >= 3]
queue.to_csv("provider_review_queue.csv", index=False)

# ---- Summary ----
print("\n=== Medicare Payment-Integrity Audit ===")
print(f"Real CMS service lines analyzed:  {len(df):,}")
print(f"Unique providers:                 {df['Rndrng_NPI'].nunique():,}")
print(f"HCPCS peer groups tested:         {len(peer_codes):,}")
print(f"Outlier service lines flagged:    {len(flagged):,}")
print(f"Providers in review queue:        {queue['Rndrng_NPI'].nunique():,}")
print("\nTop 8 outlier providers (audit review targets):")
cols = ["Rndrng_Prvdr_Last_Org_Name", "Rndrng_Prvdr_Type",
        "Rndrng_Prvdr_State_Abrvtn", "flagged_lines", "total_score", "max_markup"]
print(queue[cols].head(8).to_string(index=False))
