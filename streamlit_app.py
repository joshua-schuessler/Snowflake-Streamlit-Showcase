import os

import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Revenue Dashboard", layout="wide")
st.title("Revenue Dashboard")
st.caption("Source: MERGER_DB.ANALYTICS.DAILY_REVENUE")

conn = st.connection("snowflake", ttl=os.getenv("SNOWFLAKE_CONNECTION_TTL"))

QUERY = """
SELECT BUSINESS_DATE, STORE_ID, STORE_NAME, CITY, BRAND, CHANNEL,
       ORDER_COUNT, REVENUE_USD
FROM MERGER_DB.ANALYTICS.DAILY_REVENUE
"""


@st.cache_data(ttl=3600, show_spinner=False)
def load_data() -> pd.DataFrame:
    df = conn.query(QUERY, ttl=0)
    df.columns = [c.upper() for c in df.columns]
    df["BUSINESS_DATE"] = pd.to_datetime(df["BUSINESS_DATE"]).dt.date
    df["ORDER_COUNT"] = df["ORDER_COUNT"].astype(float)
    df["REVENUE_USD"] = df["REVENUE_USD"].astype(float)
    return df


def clear_cache() -> None:
    load_data.clear()


st.sidebar.button("Refresh data", on_click=clear_cache)

with st.spinner("Loading revenue data..."):
    data = load_data()

if data.empty:
    st.warning("DAILY_REVENUE has no rows.")
    st.stop()

# --- Filters ---
min_d, max_d = data["BUSINESS_DATE"].min(), data["BUSINESS_DATE"].max()
date_range = st.sidebar.date_input(
    "Business day range", value=(min_d, max_d), min_value=min_d, max_value=max_d
)
start, end = (date_range if len(date_range) == 2 else (date_range[0], date_range[0]))

brands = sorted(data["BRAND"].dropna().unique())
selected_brands = st.sidebar.multiselect("Brand", brands, default=brands)

df = data[
    (data["BUSINESS_DATE"] >= start)
    & (data["BUSINESS_DATE"] <= end)
    & (data["BRAND"].isin(selected_brands))
]

if df.empty:
    st.info("No data for the selected filters.")
    st.stop()

# --- KPIs ---
revenue = df["REVENUE_USD"].sum()
orders = df["ORDER_COUNT"].sum()
aov = revenue / orders if orders else 0.0
stores = df["STORE_ID"].nunique()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total revenue", f"${revenue:,.0f}")
k2.metric("Orders", f"{orders:,.0f}")
k3.metric("Avg order value", f"${aov:,.2f}")
k4.metric("Stores", f"{stores:,}")

# --- Daily revenue by brand ---
st.subheader("Daily revenue by brand")
daily = df.groupby(["BUSINESS_DATE", "BRAND"], as_index=False)["REVENUE_USD"].sum()
daily["BUSINESS_DATE"] = pd.to_datetime(daily["BUSINESS_DATE"])
line = (
    alt.Chart(daily)
    .mark_line(point=True)
    .encode(
        x=alt.X("BUSINESS_DATE:T", title="Business day"),
        y=alt.Y("REVENUE_USD:Q", title="Revenue (USD)", axis=alt.Axis(format="$,.0f")),
        color=alt.Color("BRAND:N", title="Brand"),
        tooltip=[
            alt.Tooltip("BUSINESS_DATE:T", title="Day"),
            alt.Tooltip("BRAND:N", title="Brand"),
            alt.Tooltip("REVENUE_USD:Q", title="Revenue", format="$,.2f"),
        ],
    )
)
st.altair_chart(line, use_container_width=True)

left, right = st.columns([2, 1])

# --- Store leaderboard ---
with left:
    st.subheader("Store leaderboard")
    board = (
        df.groupby(["STORE_NAME", "BRAND", "CITY"], as_index=False)
        .agg(REVENUE_USD=("REVENUE_USD", "sum"), ORDERS=("ORDER_COUNT", "sum"))
        .sort_values("REVENUE_USD", ascending=False)
    )
    board["AOV_USD"] = board["REVENUE_USD"] / board["ORDERS"].where(board["ORDERS"] != 0)
    st.dataframe(
        board,
        hide_index=True,
        use_container_width=True,
        column_config={
            "STORE_NAME": "Store",
            "BRAND": "Brand",
            "CITY": "City",
            "REVENUE_USD": st.column_config.NumberColumn("Revenue", format="$%.0f"),
            "ORDERS": st.column_config.NumberColumn("Orders", format="%d"),
            "AOV_USD": st.column_config.NumberColumn("Avg order", format="$%.2f"),
        },
    )

# --- Revenue by channel ---
with right:
    st.subheader("Revenue by channel")
    ch = df.groupby("CHANNEL", as_index=False)["REVENUE_USD"].sum()
    ch["SHARE"] = ch["REVENUE_USD"] / ch["REVENUE_USD"].sum()
    bars = (
        alt.Chart(ch)
        .mark_bar()
        .encode(
            x=alt.X("CHANNEL:N", title=None, sort=["In-store", "Web"]),
            y=alt.Y("REVENUE_USD:Q", title="Revenue (USD)", axis=alt.Axis(format="$,.0f")),
            color=alt.Color("CHANNEL:N", legend=None),
            tooltip=[
                alt.Tooltip("CHANNEL:N", title="Channel"),
                alt.Tooltip("REVENUE_USD:Q", title="Revenue", format="$,.2f"),
                alt.Tooltip("SHARE:Q", title="Share", format=".1%"),
            ],
        )
    )
    st.altair_chart(bars, use_container_width=True)
    for _, r in ch.iterrows():
        st.write(f"**{r['CHANNEL']}:** ${r['REVENUE_USD']:,.0f} ({r['SHARE']:.1%})")
