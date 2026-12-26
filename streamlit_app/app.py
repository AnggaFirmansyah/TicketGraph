"""Read-only operations dashboard: counts, errors and timings. It never shows ticket text.

Run: streamlit run streamlit_app/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.db import repositories as repo  # noqa: E402

st.set_page_config(page_title="TicketGraph metrics", layout="wide")
st.title("TicketGraph metrics")
if st.button("Refresh"):
    st.rerun()

data = repo.metrics()
tickets = {row["status"]: row["count"] for row in data["ticket_status"]}
runs = {row["status"]: row["count"] for row in data["run_status"]}

for column, (label, value) in zip(
    st.columns(5),
    [
        ("Tickets", sum(tickets.values())),
        ("Waiting for a human", runs.get("waiting_human", 0)),
        ("Auto-replied", tickets.get("auto_resolved", 0)),
        ("Resolved by a human", tickets.get("human_resolved", 0)),
        ("Failed runs", runs.get("failed", 0)),
    ],
    strict=True,
):
    column.metric(label, value)

if not tickets:
    st.info("No tickets yet.")
    st.stop()

left, right = st.columns(2)
with left:
    st.subheader("Tickets per day")
    st.bar_chart(pd.DataFrame(data["per_day"]), x="day", y="tickets")
    st.subheader("Severity")
    st.dataframe(pd.DataFrame(data["severity"]), hide_index=True)
with right:
    st.subheader("Errors")
    if data["errors"]:
        st.dataframe(pd.DataFrame(data["errors"]), hide_index=True)
    else:
        st.write("No errors recorded.")
    st.subheader("Engine")
    st.dataframe(pd.DataFrame(data["engine"]), hide_index=True)

st.subheader("Step timings")
st.dataframe(pd.DataFrame(data["steps"]).sort_values("avg_ms", ascending=False), hide_index=True)
