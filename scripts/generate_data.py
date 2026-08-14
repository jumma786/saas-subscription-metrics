"""
Generate a synthetic SaaS subscription ledger.

Simulates 24 months of customer-level MRR activity (new business, expansion,
contraction, churn, reactivation) for a B2B SaaS company with three pricing
tiers and three customer segments. Used as the input dataset for the ARR/NRR/GRR
analysis in analyze_metrics.py.

No external account or API is required — this is a self-contained, seeded
random simulation so results are reproducible.
"""
import numpy as np
import pandas as pd
from pathlib import Path

RNG = np.random.default_rng(42)
OUT_DIR = Path(__file__).resolve().parent.parent / "data"
OUT_DIR.mkdir(exist_ok=True)

MONTHS = pd.period_range("2024-01", "2025-12", freq="M")
PLANS = {
    "Starter": (49, 149),
    "Growth": (299, 799),
    "Enterprise": (1500, 6000),
}
SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]
SEGMENT_PLAN_WEIGHTS = {
    "SMB": {"Starter": 0.75, "Growth": 0.23, "Enterprise": 0.02},
    "Mid-Market": {"Starter": 0.15, "Growth": 0.65, "Enterprise": 0.20},
    "Enterprise": {"Starter": 0.02, "Growth": 0.28, "Enterprise": 0.70},
}
REGIONS = ["UK", "EU", "US", "RoW"]

# Monthly base churn/expansion/contraction probabilities by segment
# (SMBs churn faster and expand less than Enterprise — realistic SaaS pattern)
SEGMENT_BEHAVIOUR = {
    "SMB": {"churn": 0.035, "expand": 0.06, "contract": 0.03, "reactivate": 0.08},
    "Mid-Market": {"churn": 0.018, "expand": 0.09, "contract": 0.025, "reactivate": 0.05},
    "Enterprise": {"churn": 0.008, "expand": 0.12, "contract": 0.02, "reactivate": 0.03},
}

customers = []
events = []
customer_id_counter = 1
active_customers = {}  # customer_id -> dict(segment, plan, mrr, region)
churned_customers = {}  # customer_id -> dict(...) available for reactivation


def sample_plan_mrr(segment):
    weights = SEGMENT_PLAN_WEIGHTS[segment]
    plan = RNG.choice(list(weights.keys()), p=list(weights.values()))
    lo, hi = PLANS[plan]
    mrr = round(RNG.uniform(lo, hi), 2)
    return plan, mrr


for month in MONTHS:
    month_str = str(month)

    # 1. New business — signups this month, more in H2 as the business grows
    month_index = list(MONTHS).index(month)
    base_new = 8 + month_index * 0.9
    n_new = RNG.poisson(base_new)
    for _ in range(n_new):
        cid = f"CUST-{customer_id_counter:05d}"
        customer_id_counter += 1
        segment = RNG.choice(SEGMENTS, p=[0.55, 0.32, 0.13])
        plan, mrr = sample_plan_mrr(segment)
        region = RNG.choice(REGIONS, p=[0.4, 0.3, 0.2, 0.1])
        active_customers[cid] = {"segment": segment, "plan": plan, "mrr": mrr, "region": region}
        customers.append({
            "customer_id": cid, "segment": segment, "region": region,
            "signup_month": month_str,
        })
        events.append({
            "customer_id": cid, "month": month_str, "event_type": "new",
            "mrr_before": 0.0, "mrr_after": mrr, "plan": plan, "segment": segment,
        })

    # 2. Reactivations — some churned customers come back
    for cid in list(churned_customers.keys()):
        beh = SEGMENT_BEHAVIOUR[churned_customers[cid]["segment"]]
        if RNG.random() < beh["reactivate"]:
            info = churned_customers.pop(cid)
            plan, mrr = sample_plan_mrr(info["segment"])
            active_customers[cid] = {**info, "plan": plan, "mrr": mrr}
            events.append({
                "customer_id": cid, "month": month_str, "event_type": "reactivation",
                "mrr_before": 0.0, "mrr_after": mrr, "plan": plan, "segment": info["segment"],
            })

    # 3. Existing customers: churn / expand / contract / no change
    for cid in list(active_customers.keys()):
        info = active_customers[cid]
        beh = SEGMENT_BEHAVIOUR[info["segment"]]
        roll = RNG.random()
        mrr_before = info["mrr"]

        if roll < beh["churn"]:
            active_customers.pop(cid)
            churned_customers[cid] = info
            events.append({
                "customer_id": cid, "month": month_str, "event_type": "churn",
                "mrr_before": mrr_before, "mrr_after": 0.0, "plan": info["plan"], "segment": info["segment"],
            })
        elif roll < beh["churn"] + beh["expand"]:
            uplift = RNG.uniform(1.1, 1.6)
            new_mrr = round(mrr_before * uplift, 2)
            info["mrr"] = new_mrr
            events.append({
                "customer_id": cid, "month": month_str, "event_type": "expansion",
                "mrr_before": mrr_before, "mrr_after": new_mrr, "plan": info["plan"], "segment": info["segment"],
            })
        elif roll < beh["churn"] + beh["expand"] + beh["contract"]:
            reduction = RNG.uniform(0.5, 0.85)
            new_mrr = round(mrr_before * reduction, 2)
            info["mrr"] = new_mrr
            events.append({
                "customer_id": cid, "month": month_str, "event_type": "contraction",
                "mrr_before": mrr_before, "mrr_after": new_mrr, "plan": info["plan"], "segment": info["segment"],
            })
        else:
            events.append({
                "customer_id": cid, "month": month_str, "event_type": "no_change",
                "mrr_before": mrr_before, "mrr_after": mrr_before, "plan": info["plan"], "segment": info["segment"],
            })

customers_df = pd.DataFrame(customers).drop_duplicates("customer_id")
events_df = pd.DataFrame(events)

customers_df.to_csv(OUT_DIR / "customers.csv", index=False)
events_df.to_csv(OUT_DIR / "subscription_events.csv", index=False)

print(f"Generated {len(customers_df)} unique customers and {len(events_df)} monthly events")
print(f"Saved to {OUT_DIR}")
