"""Load the generated CSVs into a local SQLite database so the metrics can
also be reproduced in pure SQL (see sql/metrics_queries.sql)."""
import sqlite3
import pandas as pd
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
DB = BASE / "data" / "subscription_metrics.db"

events = pd.read_csv(DATA / "subscription_events.csv")
customers = pd.read_csv(DATA / "customers.csv")

conn = sqlite3.connect(DB)
customers.to_sql("customers", conn, if_exists="replace", index=False)
events.to_sql("subscription_events", conn, if_exists="replace", index=False)
conn.close()
print(f"Loaded {len(customers)} customers and {len(events)} events into {DB}")
