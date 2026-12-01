"""
Place Laurier — Investment Committee Due-Diligence Dashboard (Sprint 1 Stretch Goal).

Run locally:
    streamlit run app/dashboard.py

Reads the seven raw tables via src.data_access (Neon PostgreSQL if DATABASE_URL is set,
else local CSVs in data/raw/), applies the full 12-defect data-quality audit, and presents
the five decisive board-level charts. All views are strictly aggregated per Québec Law 25.
"""
from __future__ import annotations

import sys
from pathlib import Path

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.data_access import load_tables  # noqa: E402

st.set_page_config(
    page_title="Place Laurier — due-diligence dashboard",
    page_icon=":material/monitoring:",
    layout="wide",
)


@st.cache_data(show_spinner="Auditing raw tables and building order fact table…")
def load_and_clean_data() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, float]]:
    """Load raw tables, apply all 12 audit fixes, and build the 75,000-row order fact table."""
    T = load_tables()
    raw_o, raw_i = T["orders"], T["order_items"]
    raw_non_canc = set(raw_o.loc[~raw_o["order_status"].isin(["canceled", "unavailable"]), "order_id"])
    raw_gmv = float(
        raw_i[raw_i["order_id"].isin(raw_non_canc)]
        .eval("unit_price * quantity + freight_value")
        .sum()
    )

    orders = T["orders"].copy()
    items = T["order_items"].copy()
    payments = T["payments"].copy()
    reviews = T["reviews"].copy()
    customers = T["customers"].copy()
    products = T["products"].copy()

    log: list[tuple[str, str, int, str]] = []

    # 1. Exact duplicates
    n = int(orders.duplicated().sum())
    orders = orders.drop_duplicates().reset_index(drop=True)
    log.append(("orders", "Exact duplicate rows", n, "Dropped"))

    n = int(items.duplicated().sum())
    items = items.drop_duplicates().reset_index(drop=True)
    log.append(("order_items", "Exact duplicate rows", n, "Dropped"))

    # 2. Impossible / placeholder values
    mask_p = items["unit_price"] >= 99999
    n = int(mask_p.sum())
    items.loc[mask_p, "unit_price"] = items.loc[mask_p, "product_id"].map(
        products.set_index("product_id")["list_price"]
    )
    log.append(("order_items", "Placeholder unit_price = 99,999", n, "Replaced with catalog list_price"))

    mask_q0 = items["quantity"] <= 0
    n = int(mask_q0.sum())
    items = items[~mask_q0].reset_index(drop=True)
    log.append(("order_items", "Zero quantity lines", n, "Dropped"))

    mask_nf = items["freight_value"] < 0
    n = int(mask_nf.sum())
    items.loc[mask_nf, "freight_value"] = items.loc[mask_nf, "freight_value"].abs()
    log.append(("order_items", "Negative freight_value", n, "Converted via abs()"))

    mask_ts = (
        orders["delivered_ts"].notna()
        & orders["shipped_ts"].notna()
        & (orders["delivered_ts"] < orders["shipped_ts"])
    )
    n = int(mask_ts.sum())
    orders.loc[mask_ts, "delivered_ts"] = pd.NaT
    log.append(("orders", "delivered_ts earlier than shipped_ts", n, "Set delivered_ts to NULL"))

    # 3. Referential integrity
    n = int((~orders["order_id"].isin(items["order_id"])).sum())
    log.append(("orders", "Orders left without items", n, "Kept; excluded from GMV/AOV"))

    orders["has_payment"] = orders["order_id"].isin(set(payments["order_id"]))
    log.append(("payments", "Orders without payment record", int((~orders["has_payment"]).sum()), "Flagged for finance"))

    canc_ids = set(orders.loc[orders["order_status"].isin(["canceled", "unavailable"]), "order_id"])
    reviews["on_canceled_order"] = reviews["order_id"].isin(canc_ids)
    log.append(("reviews", "Reviews on canceled orders", int(reviews["on_canceled_order"].sum()), "Excluded from delivery satisfaction"))

    # 4. Inconsistent labels
    cat_map = {
        "Electronique": "Électronique",
        "ÉLECTRONIQUE": "Électronique",
        "Maison et jardin": "Maison & Jardin",
    }
    n = int(products["category"].isin(cat_map).sum())
    products["category"] = products["category"].replace(cat_map)
    log.append(("products", "Category spelling variants", n, "Normalized to canonical labels"))

    mtl_mask = customers["city"].str.strip().str.lower().isin(["montréal", "montreal"]) & (customers["city"] != "Montréal")
    n = int(mtl_mask.sum())
    customers.loc[mtl_mask, "city"] = "Montréal"
    log.append(("customers", "Montréal spelling variants", n, "Normalized to 'Montréal'"))

    # 5. Missing values
    log.append(("customers", "Missing postal_fsa", int(customers["postal_fsa"].isna().sum()), "Kept as NULL (region 100% populated)"))

    # Build order fact table F
    items["item_subtotal"] = items["unit_price"] * items["quantity"]
    items["line_total"] = items["item_subtotal"] + items["freight_value"]
    items_p = items.merge(products[["product_id", "category"]], on="product_id", how="left")

    item_agg = items_p.groupby("order_id").agg(
        item_value=("item_subtotal", "sum"),
        freight_value=("freight_value", "sum"),
        order_value=("line_total", "sum"),
    ).reset_index()

    main_line = (
        items_p.sort_values(["order_id", "line_total"], ascending=[True, False])
        .drop_duplicates("order_id")[["order_id", "category", "seller_id"]]
        .rename(columns={"category": "main_category", "seller_id": "main_seller_id"})
    )

    rev_valid = reviews[~reviews["on_canceled_order"]][["order_id", "review_score"]]

    F = (
        orders
        .merge(customers[["customer_id", "region"]], on="customer_id", how="left")
        .merge(item_agg, on="order_id", how="left")
        .merge(main_line, on="order_id", how="left")
        .merge(rev_valid, on="order_id", how="left")
    )

    F["is_valid"] = ~F["order_status"].isin(["canceled", "unavailable"])
    F["year"] = F["order_purchase_ts"].dt.year
    F["month"] = F["order_purchase_ts"].dt.to_period("M").dt.to_timestamp()
    F["delivery_days"] = (F["delivered_ts"] - F["order_purchase_ts"]).dt.total_seconds() / 86400.0
    F["promised_days"] = (F["estimated_delivery_date"] - F["order_purchase_ts"].dt.normalize()).dt.days
    F["is_late"] = np.where(
        F["delivered_ts"].notna(),
        F["delivered_ts"].dt.normalize() > F["estimated_delivery_date"],
        np.nan,
    )

    valid_sorted = F[F["is_valid"]].sort_values(["customer_id", "order_purchase_ts"])
    valid_sorted["order_rank"] = valid_sorted.groupby("customer_id").cumcount() + 1
    first_o = valid_sorted[valid_sorted["order_rank"] == 1][["customer_id", "promo_code"]].copy()
    first_o["acq_bienvenue10"] = first_o["promo_code"] == "BIENVENUE10"
    F = F.merge(first_o[["customer_id", "acq_bienvenue10"]], on="customer_id", how="left")

    clean_gmv = float(F.loc[F["is_valid"] & F["order_value"].notna(), "order_value"].sum())
    audit_meta = {
        "raw_gmv": raw_gmv,
        "clean_gmv": clean_gmv,
        "phantom_gmv": raw_gmv - clean_gmv,
    }
    cleaning_log = pd.DataFrame(log, columns=["Table", "Defect", "Rows", "Remediation"])
    return F, cleaning_log, audit_meta


# =============================================================================
# HEADER & LOAD
# =============================================================================
st.title(":material/monitoring: Place Laurier — due-diligence dashboard")
st.caption("Marché Nordique Capital · investment committee view · 2024–2025 cleaned fact table (75,000 orders)")

F, cleaning_log, audit_meta = load_and_clean_data()

# =============================================================================
# SIDEBAR FILTERS
# =============================================================================
with st.sidebar:
    st.header(":material/tune: Filters")
    years = st.pills("Year", options=[2024, 2025], default=[2024, 2025], selection_mode="multi", key="flt_year")
    channels = st.pills("Channel", options=["web", "app"], default=["web", "app"], selection_mode="multi", key="flt_channel")
    fulfillments = st.pills("Fulfilment", options=["laurier", "seller"], default=["laurier", "seller"], selection_mode="multi", key="flt_fulfill")
    all_regions = sorted(F["region"].dropna().unique())
    selected_regions = st.multiselect("Québec regions (empty = all 14)", options=all_regions, default=[], key="flt_regions")

    st.divider()
    audit_exp = st.expander("Data-quality audit (−$2.89M)", icon=":material/fact_check:", on_change="rerun")
    if audit_exp.open:
        st.caption(
            f"Raw GMV: **${audit_meta['raw_gmv']/1e6:.2f}M** → Cleaned: **${audit_meta['clean_gmv']/1e6:.2f}M** "
            f"(**−${audit_meta['phantom_gmv']/1e6:.2f}M / −13.7%** phantom GMV removed across 12 defect types)."
        )
        st.dataframe(cleaning_log, hide_index=True, alt="Twelve data quality defects audited and fixed")

# Apply filters
mask = pd.Series(True, index=F.index)
if years:
    mask &= F["year"].isin(years)
if channels:
    mask &= F["channel"].isin(channels)
if fulfillments:
    mask &= F["fulfillment"].isin(fulfillments)
if selected_regions:
    mask &= F["region"].isin(selected_regions)

F_f = F[mask]
V = F_f[F_f["is_valid"] & F_f["order_value"].notna()]
D = F_f[F_f["delivered_ts"].notna()]
R = D[D["review_score"].notna()]

if len(V) == 0:
    st.warning("No orders match the current filter selection. Select at least one year, channel, and fulfilment mode.", title="Empty selection")
    st.stop()

# Verdict callout
st.info(
    "Genuine volume-led growth (+25.7% YoY GMV) and an in-house warehouse that beats third-party sellers in every Québec region. "
    "Key fixable risks: unrealistic regional ETAs (70.5% on-time), top-3 seller S1121's H2 2025 collapse (99.8% late), "
    "BIENVENUE10 retention drag (−12.8 pp), and Meubles on-time quality defects (3.49★).",
    icon=":material/verified:",
    title="Committee verdict — conditional proceed",
)

# =============================================================================
# KPI ROW (with monthly sparklines)
# =============================================================================
m_spark = V.groupby("month").agg(gmv=("order_value", "sum"), orders=("order_id", "count")).sort_index()
gmv_spark = (m_spark["gmv"] / 1e3).round(1).tolist()
ord_spark = m_spark["orders"].tolist()

on_time_rate = 100.0 * (1.0 - D["is_late"].mean()) if len(D) else 0.0
mean_rev = float(R["review_score"].mean()) if len(R) else 0.0

with st.container(horizontal=True):
    st.metric("Cleaned GMV", f"${V['order_value'].sum()/1e6:,.2f}M", "+25.7% YoY", border=True, chart_data=gmv_spark, chart_type="area")
    st.metric("Valid orders", f"{len(V):,}", "+25.3% YoY", border=True, chart_data=ord_spark, chart_type="bar")
    st.metric("Average order value", f"${V['order_value'].mean():,.2f}", f"Median ${V['order_value'].median():,.0f}", delta_color="off", border=True)
    st.metric("On-time delivery", f"{on_time_rate:.1f}%", "Target 90%", delta_color="off", border=True)
    st.metric("Mean review score", f"{mean_rev:.2f} ★", f"n = {len(R):,} reviews", delta_color="off", border=True)

# =============================================================================
# ROW 1: CHART 1 (GROWTH) & CHART 2 (REGIONAL DELIVERY / ETA)
# =============================================================================
col1, col2 = st.columns(2)

with col1:
    with st.container(border=True):
        st.subheader("1 · Monthly GMV growth (Q1–Q2)")
        st.caption("Volume-led growth (+1.93%/mo seasonally adjusted) with Q4 peaks; full-day outage on 2025-03-18 (0 orders).")
        m_df = V.groupby("month", as_index=False).agg(gmv=("order_value", "sum"), orders=("order_id", "count"))
        m_df["gmv_k"] = m_df["gmv"] / 1e3
        ch1 = (
            alt.Chart(m_df)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
            .encode(
                x=alt.X("yearmonth(month):T", title="Month"),
                y=alt.Y("gmv_k:Q", title="Monthly GMV ($ thousands CAD)"),
                tooltip=[
                    alt.Tooltip("yearmonth(month):T", title="Month"),
                    alt.Tooltip("gmv:Q", title="GMV", format="$,.0f"),
                    alt.Tooltip("orders:Q", title="Orders", format=","),
                ],
            )
            .properties(height=300)
        )
        st.altair_chart(ch1, alt="Monthly GMV rising from 2024 through 2025 with strong Q4 seasonal peaks")

with col2:
    with st.container(border=True):
        st.subheader("2 · Regional delivery & 90% ETA gap (Q12–Q13)")
        mode_q12 = st.segmented_control(
            "Regional delivery view",
            options=["On-time rate (%)", "Current vs. 90% ETA (days)"],
            default="On-time rate (%)",
            label_visibility="collapsed",
            key="seg_q12",
        )
        reg_del = D.groupby("region", as_index=False).agg(
            orders=("order_id", "count"),
            on_time_pct=("is_late", lambda s: (1.0 - s.mean()) * 100.0),
            mean_days=("delivery_days", "mean"),
            promised=("promised_days", "median"),
            p90_days=("delivery_days", lambda s: float(np.ceil(np.percentile(s, 90)))),
        )
        if mode_q12 == "On-time rate (%)":
            st.caption("53-pp geographic divide: Montréal hits 83.2% while remote regions fall to 30–37%.")
            bars = (
                alt.Chart(reg_del)
                .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3)
                .encode(
                    y=alt.Y("region:N", sort="x", title=None),
                    x=alt.X("on_time_pct:Q", title="On-time delivery rate (%)", scale=alt.Scale(domain=[0, 100])),
                    color=alt.condition(alt.datum.on_time_pct < 55, alt.value("#D9534F"), alt.value("#1B365D")),
                    tooltip=[
                        "region:N",
                        alt.Tooltip("on_time_pct:Q", title="On-time %", format=".1f"),
                        alt.Tooltip("mean_days:Q", title="Mean days", format=".2f"),
                        alt.Tooltip("orders:Q", title="Delivered", format=","),
                    ],
                )
            )
            rule = alt.Chart(pd.DataFrame({"target": [90]})).mark_rule(strokeDash=[4, 4], color="#2A9D8F", strokeWidth=2).encode(x="target:Q")
            st.altair_chart((bars + rule).properties(height=300), alt="On-time delivery rate by Québec region compared to 90 percent target")
        else:
            st.caption("Updating checkout promises by +2–3 d urban and +5–7 d remote achieves 90% on-time at $0 capex.")
            eta_long = reg_del.melt(id_vars=["region"], value_vars=["promised", "p90_days"], var_name="Metric", value_name="Days")
            eta_long["Metric"] = eta_long["Metric"].replace({"promised": "Current promise", "p90_days": "Recommended 90% ETA"})
            ch2_eta = (
                alt.Chart(eta_long)
                .mark_point(filled=True, size=95)
                .encode(
                    y=alt.Y("region:N", sort=alt.EncodingSortField("Days", op="max", order="descending"), title=None),
                    x=alt.X("Days:Q", title="Calendar days"),
                    color=alt.Color("Metric:N", scale=alt.Scale(domain=["Current promise", "Recommended 90% ETA"], range=["#D9534F", "#2A9D8F"])),
                    tooltip=["region:N", "Metric:N", alt.Tooltip("Days:Q", format=".0f")],
                )
                .properties(height=300)
            )
            st.altair_chart(ch2_eta, alt="Current promised delivery days versus recommended 90 percent on-time promise by region")

# =============================================================================
# ROW 2: CHART 3 (SIMPSON'S PARADOX) & CHART 4 (SELLER S1121 CONTROL CHART)
# =============================================================================
col3, col4 = st.columns(2)

with col3:
    with st.container(border=True):
        st.subheader("3 · Fulfilment speed: Simpson's paradox (Q14)")
        simp_view = st.segmented_control(
            "Fulfilment comparison view",
            options=["Within every region (truth)", "Overall average (paradox)"],
            default="Within every region (truth)",
            label_visibility="collapsed",
            key="seg_q14",
        )
        # Use full delivered slice when both fulfilments exist so paradox is always clear
        D_simp = F[F["delivered_ts"].notna()]
        if selected_regions:
            D_simp = D_simp[D_simp["region"].isin(selected_regions)]

        if simp_view == "Within every region (truth)":
            st.caption("Inside every single Québec region, Laurier warehouse is 0.42 to 1.71 days FASTER than sellers.")
            reg_f = D_simp.groupby(["region", "fulfillment"])["delivery_days"].mean().unstack().dropna().reset_index()
            reg_f["diff"] = reg_f["laurier"] - reg_f["seller"]
            ch3 = (
                alt.Chart(reg_f)
                .mark_bar(cornerRadiusTopLeft=3, cornerRadiusBottomLeft=3, color="#2A9D8F")
                .encode(
                    y=alt.Y("region:N", sort="x", title=None),
                    x=alt.X("diff:Q", title="Laurier minus Seller mean days (negative = Laurier faster)"),
                    tooltip=[
                        "region:N",
                        alt.Tooltip("laurier:Q", title="Laurier (d)", format=".2f"),
                        alt.Tooltip("seller:Q", title="Seller (d)", format=".2f"),
                        alt.Tooltip("diff:Q", title="Advantage (d)", format="+.2f"),
                    ],
                )
                .properties(height=300)
            )
            st.altair_chart(ch3, alt="Laurier fulfilment is faster than seller fulfilment in all 14 Québec regions")
        else:
            st.caption("Unadjusted overall average makes Laurier look +0.34 d slower ONLY because it ships more remote orders!")
            ov_f = D_simp.groupby("fulfillment", as_index=False).agg(mean_days=("delivery_days", "mean"), orders=("order_id", "count"))
            ch3_ov = (
                alt.Chart(ov_f)
                .mark_bar(size=60, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                .encode(
                    x=alt.X("fulfillment:N", title="Fulfilment mode"),
                    y=alt.Y("mean_days:Q", title="Unadjusted mean delivery days"),
                    color=alt.Color("fulfillment:N", scale=alt.Scale(domain=["laurier", "seller"], range=["#D9534F", "#1B365D"]), legend=None),
                    tooltip=["fulfillment:N", alt.Tooltip("mean_days:Q", format=".2f"), alt.Tooltip("orders:Q", format=",")],
                )
                .properties(height=300)
            )
            st.altair_chart(ch3_ov, alt="Misleading unadjusted overall average showing Laurier slightly slower than sellers")

with col4:
    with st.container(border=True):
        st.subheader("4 · Top-3 seller S1121 collapse control chart (Q11)")
        st.caption("Seller S1121 ($688K GMV) breached +3σ in July 2025, spiking from 26.8% late to 99.8% late (9.4 days).")
        D_all = F[F["delivered_ts"].notna()]
        top10_sel = (
            F[F["is_valid"] & F["order_value"].notna()]
            .groupby("main_seller_id")["order_value"].sum()
            .nlargest(10).index.tolist()
        )
        m_s = D_all[D_all["main_seller_id"] == "S1121"].groupby("month", as_index=False).agg(
            n=("order_id", "count"), late_rate=("is_late", "mean")
        )
        m_p = D_all[D_all["main_seller_id"].isin([s for s in top10_sel if s != "S1121"])].groupby("month", as_index=False).agg(
            peer_late=("is_late", "mean")
        )
        ctrl = m_s.merge(m_p, on="month", how="left")
        base = ctrl[ctrl["month"] < "2025-07-01"]
        p_bar = float((base["n"] * base["late_rate"]).sum() / base["n"].sum())
        ctrl["S1121 (#3 seller)"] = ctrl["late_rate"] * 100.0
        ctrl["Other Top-10 sellers"] = ctrl["peer_late"] * 100.0
        ctrl["Baseline +3σ UCL"] = np.minimum(100.0, (p_bar + 3.0 * np.sqrt(p_bar * (1.0 - p_bar) / ctrl["n"])) * 100.0)

        ctrl_long = ctrl.melt(
            id_vars=["month"],
            value_vars=["S1121 (#3 seller)", "Other Top-10 sellers", "Baseline +3σ UCL"],
            var_name="Series",
            value_name="LateRate",
        )
        ch4 = (
            alt.Chart(ctrl_long)
            .mark_line(point=True)
            .encode(
                x=alt.X("yearmonth(month):T", title="Month"),
                y=alt.Y("LateRate:Q", title="Monthly late-delivery rate (%)", scale=alt.Scale(domain=[0, 105])),
                color=alt.Color(
                    "Series:N",
                    scale=alt.Scale(
                        domain=["S1121 (#3 seller)", "Other Top-10 sellers", "Baseline +3σ UCL"],
                        range=["#D9534F", "#1B365D", "#6C757D"],
                    ),
                ),
                strokeDash=alt.StrokeDash(
                    "Series:N",
                    scale=alt.Scale(
                        domain=["S1121 (#3 seller)", "Other Top-10 sellers", "Baseline +3σ UCL"],
                        range=[[1, 0], [1, 0], [5, 4]],
                    ),
                    legend=None,
                ),
                tooltip=[alt.Tooltip("yearmonth(month):T", title="Month"), "Series:N", alt.Tooltip("LateRate:Q", title="Late %", format=".1f")],
            )
            .properties(height=300)
        )
        st.altair_chart(ch4, alt="Monthly control chart showing seller S1121 late delivery rate spiking to 99.8 percent from July 2025")

# =============================================================================
# ROW 3: CHART 5 (SATISFACTION, MEUBLES & BIENVENUE10 RETENTION)
# =============================================================================
with st.container(border=True):
    st.subheader("5 · Satisfaction & customer retention levers (Q7, Q19, Q20)")
    sat_view = st.segmented_control(
        "Satisfaction and retention view",
        options=[
            "Late delivery vs. stars (Q19)",
            "Worst categories: on-time vs. late (Q20)",
            "BIENVENUE10 retention trap (Q7)",
        ],
        default="Late delivery vs. stars (Q19)",
        label_visibility="collapsed",
        key="seg_q19",
    )

    if sat_view == "Late delivery vs. stars (Q19)":
        st.caption("Late delivery crushes ratings by −2.03 stars (4.20★ on time → 2.17★ late; 1–2★ reviews jump 6.3× from 10.6% to 66.4%).")
        r_plot = R.copy()
        r_plot["Delivery"] = np.where(r_plot["is_late"] == 1, "Late", "On time")
        dist = r_plot.groupby(["Delivery", "review_score"], as_index=False).size()
        dist["pct"] = dist.groupby("Delivery")["size"].transform(lambda s: s / s.sum() * 100.0)
        ch5a = (
            alt.Chart(dist)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
            .encode(
                x=alt.X("review_score:O", title="Review score (stars)"),
                y=alt.Y("pct:Q", title="Share of reviews (%)"),
                xOffset="Delivery:N",
                color=alt.Color("Delivery:N", scale=alt.Scale(domain=["On time", "Late"], range=["#2A9D8F", "#D9534F"])),
                tooltip=["Delivery:N", "review_score:O", alt.Tooltip("pct:Q", title="Share %", format=".1f")],
            )
            .properties(height=280)
        )
        st.altair_chart(ch5a, alt="Review score distribution comparing on-time deliveries averaging 4.20 stars versus late deliveries averaging 2.17 stars")

    elif sat_view == "Worst categories: on-time vs. late (Q20)":
        st.caption("Meubles ($3.37M, #2 category) scores only 3.49★ even ON TIME — driven by damaged packaging and listing mismatches.")
        cat_r = R.groupby("main_category", as_index=False).agg(
            mean_all=("review_score", "mean"),
            on_time=("review_score", lambda s: s[R.loc[s.index, "is_late"] == 0].mean()),
            late=("review_score", lambda s: s[R.loc[s.index, "is_late"] == 1].mean()),
        ).nsmallest(8, "mean_all")
        cat_long = cat_r.melt(id_vars=["main_category"], value_vars=["on_time", "late"], var_name="Status", value_name="Stars")
        cat_long["Status"] = cat_long["Status"].replace({"on_time": "On time", "late": "Late"})
        ch5b = (
            alt.Chart(cat_long)
            .mark_point(filled=True, size=110)
            .encode(
                y=alt.Y("main_category:N", sort=alt.EncodingSortField("Stars", op="mean", order="ascending"), title=None),
                x=alt.X("Stars:Q", title="Mean review score (★)", scale=alt.Scale(domain=[1.5, 4.6])),
                color=alt.Color("Status:N", scale=alt.Scale(domain=["On time", "Late"], range=["#2A9D8F", "#D9534F"])),
                tooltip=["main_category:N", "Status:N", alt.Tooltip("Stars:Q", format=".2f")],
            )
            .properties(height=280)
        )
        st.altair_chart(ch5b, alt="Lowest rated categories split by on-time versus late deliveries highlighting Meubles at 3.49 stars on time")

    else:
        st.caption("BIENVENUE10-acquired buyers repeat 12.8 percentage points LESS than organic buyers (18.4% vs. 31.2%, RR = 0.59).")
        c_ret = (
            F_f[F_f["is_valid"]]
            .groupby("customer_id", as_index=False)
            .agg(n_orders=("order_id", "count"), acq_b10=("acq_bienvenue10", "first"))
            .dropna()
        )
        c_ret["is_repeat"] = c_ret["n_orders"] >= 2
        c_ret["Acquisition"] = np.where(c_ret["acq_b10"], "BIENVENUE10 promo", "Organic")
        ret_sum = c_ret.groupby("Acquisition", as_index=False).agg(
            customers=("customer_id", "count"),
            repeat_pct=("is_repeat", lambda s: s.mean() * 100.0),
        )
        ch5c = (
            alt.Chart(ret_sum)
            .mark_bar(size=70, cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Acquisition:N", title="First-order acquisition source"),
                y=alt.Y("repeat_pct:Q", title="Repeat purchase rate (%)", scale=alt.Scale(domain=[0, 40])),
                color=alt.Color("Acquisition:N", scale=alt.Scale(domain=["Organic", "BIENVENUE10 promo"], range=["#1B365D", "#D9534F"]), legend=None),
                tooltip=["Acquisition:N", alt.Tooltip("repeat_pct:Q", title="Repeat %", format=".2f"), alt.Tooltip("customers:Q", format=",")],
            )
            .properties(height=280)
        )
        st.altair_chart(ch5c, alt="Repeat purchase rate for organic versus BIENVENUE10 acquired customers")

st.caption("Law 25 compliance: All metrics and charts are strictly aggregated; no individual customer rows are displayed or exported.")
