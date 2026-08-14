"""
ARR / NRR / GRR analysis on the synthetic subscription ledger produced by
generate_data.py.

Computes, for every month:
  - Starting MRR, New MRR, Expansion MRR, Contraction MRR, Churned MRR, Ending MRR
  - ARR (Ending MRR x 12)
  - Net Revenue Retention  = (Starting MRR + Expansion - Contraction - Churn) / Starting MRR
  - Gross Revenue Retention = (Starting MRR - Contraction - Churn) / Starting MRR
  - Logo churn rate = churned customers / active customers at start of month

Also builds a segment-level breakdown and a cohort retention table (MRR retained
by signup cohort, month 0 to month 12).

Outputs CSVs to output/ and PNG charts to output/charts/.
"""
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
OUT = BASE / "output"
CHARTS = OUT / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)

events = pd.read_csv(DATA / "subscription_events.csv")
customers = pd.read_csv(DATA / "customers.csv")
months = sorted(events["month"].unique())

# ---------------------------------------------------------------------------
# 1. Monthly MRR waterfall + ARR/NRR/GRR
# ---------------------------------------------------------------------------
rows = []
active_mrr = {}  # customer_id -> current mrr, carried across months

for month in months:
    m = events[events["month"] == month]
    starting_mrr = sum(active_mrr.values())
    starting_customers = len(active_mrr)

    new_mrr = m.loc[m.event_type == "new", "mrr_after"].sum()
    reactivation_mrr = m.loc[m.event_type == "reactivation", "mrr_after"].sum()
    expansion_mrr = (m.loc[m.event_type == "expansion", "mrr_after"] -
                      m.loc[m.event_type == "expansion", "mrr_before"]).sum()
    contraction_mrr = (m.loc[m.event_type == "contraction", "mrr_before"] -
                        m.loc[m.event_type == "contraction", "mrr_after"]).sum()
    churned_mrr = m.loc[m.event_type == "churn", "mrr_before"].sum()
    churned_customers = (m.event_type == "churn").sum()

    # apply events to running state
    for _, r in m.iterrows():
        if r.event_type == "churn":
            active_mrr.pop(r.customer_id, None)
        else:
            active_mrr[r.customer_id] = r.mrr_after

    ending_mrr = sum(active_mrr.values())

    nrr = (starting_mrr + expansion_mrr + reactivation_mrr - contraction_mrr - churned_mrr) / starting_mrr if starting_mrr else np.nan
    grr = (starting_mrr - contraction_mrr - churned_mrr) / starting_mrr if starting_mrr else np.nan
    logo_churn = churned_customers / starting_customers if starting_customers else np.nan

    rows.append({
        "month": month, "starting_mrr": round(starting_mrr, 2), "new_mrr": round(new_mrr, 2),
        "reactivation_mrr": round(reactivation_mrr, 2), "expansion_mrr": round(expansion_mrr, 2),
        "contraction_mrr": round(-contraction_mrr, 2), "churned_mrr": round(-churned_mrr, 2),
        "ending_mrr": round(ending_mrr, 2), "arr": round(ending_mrr * 12, 2),
        "nrr_pct": round(nrr * 100, 1) if pd.notna(nrr) else np.nan,
        "grr_pct": round(grr * 100, 1) if pd.notna(grr) else np.nan,
        "logo_churn_pct": round(logo_churn * 100, 2) if pd.notna(logo_churn) else np.nan,
        "active_customers": len(active_mrr),
    })

mrr_waterfall = pd.DataFrame(rows)
mrr_waterfall.to_csv(OUT / "mrr_waterfall.csv", index=False)

# ---------------------------------------------------------------------------
# 2. Segment-level ending MRR by month
# ---------------------------------------------------------------------------
events_seg = events.merge(customers[["customer_id", "segment"]], on="customer_id", suffixes=("", "_cust"))
seg_state = {}
seg_rows = []
for month in months:
    m = events[events["month"] == month]
    for _, r in m.iterrows():
        if r.event_type == "churn":
            seg_state.pop(r.customer_id, None)
        else:
            seg_state[r.customer_id] = (r.segment, r.mrr_after)
    totals = {}
    for seg, mrr in seg_state.values():
        totals[seg] = totals.get(seg, 0) + mrr
    seg_rows.append({"month": month, **totals})

segment_mrr = pd.DataFrame(seg_rows).fillna(0)
segment_mrr.to_csv(OUT / "segment_mrr_by_month.csv", index=False)

# ---------------------------------------------------------------------------
# 3. Cohort retention: for each signup month cohort, MRR retained at month N
#    relative to month 0 (their first month's MRR), for N = 0..11
# ---------------------------------------------------------------------------
new_events = events[events.event_type == "new"][["customer_id", "month", "mrr_after"]].rename(
    columns={"month": "cohort_month", "mrr_after": "cohort_start_mrr"})
cust_cohort = new_events.merge(customers[["customer_id"]], on="customer_id")

# build a full customer_id -> month -> mrr lookup (0 if churned/not yet joined)
state = {}
timeline = {}
for month in months:
    m = events[events["month"] == month]
    for _, r in m.iterrows():
        if r.event_type == "churn":
            state.pop(r.customer_id, None)
        else:
            state[r.customer_id] = r.mrr_after
    timeline[month] = dict(state)

cohort_rows = []
for _, row in cust_cohort.iterrows():
    cid, cohort_month, start_mrr = row.customer_id, row.cohort_month, row.cohort_start_mrr
    cohort_idx = months.index(cohort_month)
    for offset in range(0, 12):
        idx = cohort_idx + offset
        if idx >= len(months):
            break
        mrr_at_offset = timeline[months[idx]].get(cid, 0.0)
        cohort_rows.append({"cohort_month": cohort_month, "months_since_signup": offset,
                             "customer_id": cid, "start_mrr": start_mrr, "mrr": mrr_at_offset})

cohort_df = pd.DataFrame(cohort_rows)
cohort_pivot = (cohort_df.groupby(["cohort_month", "months_since_signup"])
                .apply(lambda g: g["mrr"].sum() / g["start_mrr"].sum() * 100 if g["start_mrr"].sum() else np.nan,
                       include_groups=False)
                .reset_index(name="pct_mrr_retained"))
cohort_table = cohort_pivot.pivot(index="cohort_month", columns="months_since_signup", values="pct_mrr_retained").round(1)
cohort_table.to_csv(OUT / "cohort_mrr_retention.csv")

# ---------------------------------------------------------------------------
# 4. Charts
# ---------------------------------------------------------------------------
plt.figure(figsize=(11, 5))
plt.plot(mrr_waterfall["month"], mrr_waterfall["ending_mrr"], marker="o", color="#1a3a5c")
plt.title("Ending MRR by Month")
plt.ylabel("MRR (£)")
plt.xticks(rotation=90, fontsize=7)
plt.tight_layout()
plt.savefig(CHARTS / "mrr_trend.png", dpi=150)
plt.close()

plt.figure(figsize=(11, 5))
plt.plot(mrr_waterfall["month"], mrr_waterfall["nrr_pct"], marker="o", label="NRR %", color="#2e6da4")
plt.plot(mrr_waterfall["month"], mrr_waterfall["grr_pct"], marker="o", label="GRR %", color="#c0392b")
plt.axhline(100, color="grey", linestyle="--", linewidth=1)
plt.title("Net vs Gross Revenue Retention by Month")
plt.ylabel("%")
plt.legend()
plt.xticks(rotation=90, fontsize=7)
plt.tight_layout()
plt.savefig(CHARTS / "nrr_grr_trend.png", dpi=150)
plt.close()

plt.figure(figsize=(11, 5))
bottom = np.zeros(len(mrr_waterfall))
for col, color in [("new_mrr", "#27ae60"), ("expansion_mrr", "#2ecc71"), ("reactivation_mrr", "#7fd8be"),
                    ("contraction_mrr", "#e67e22"), ("churned_mrr", "#c0392b")]:
    vals = mrr_waterfall[col].values
    plt.bar(mrr_waterfall["month"], vals, bottom=bottom, label=col, color=color)
    bottom = bottom + vals
plt.title("Monthly MRR Movement (New / Expansion / Reactivation / Contraction / Churn)")
plt.ylabel("MRR movement (£)")
plt.legend(fontsize=8)
plt.xticks(rotation=90, fontsize=7)
plt.tight_layout()
plt.savefig(CHARTS / "mrr_movement.png", dpi=150)
plt.close()

plt.figure(figsize=(10, 6))
segment_mrr_plot = segment_mrr.set_index("month")
segment_mrr_plot.plot.area(ax=plt.gca(), colormap="viridis")
plt.title("MRR by Customer Segment")
plt.ylabel("MRR (£)")
plt.xticks(rotation=90, fontsize=7)
plt.tight_layout()
plt.savefig(CHARTS / "segment_mrr.png", dpi=150)
plt.close()

# ---------------------------------------------------------------------------
# Summary printout
# ---------------------------------------------------------------------------
latest = mrr_waterfall.iloc[-1]
avg_nrr_last6 = mrr_waterfall["nrr_pct"].tail(6).mean()
avg_grr_last6 = mrr_waterfall["grr_pct"].tail(6).mean()

print("=== SUMMARY (latest month:", latest["month"], ") ===")
print(f"Ending MRR: £{latest['ending_mrr']:,.0f}   ARR: £{latest['arr']:,.0f}")
print(f"Active customers: {int(latest['active_customers'])}")
print(f"Trailing 6-month avg NRR: {avg_nrr_last6:.1f}%   avg GRR: {avg_grr_last6:.1f}%")
print(f"\nOutputs written to {OUT}")
