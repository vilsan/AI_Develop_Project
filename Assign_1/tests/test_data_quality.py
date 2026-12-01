"""
Sanity tests for the raw package (run: pytest -q).
Instructor: the ground-truth file is used to check the generator planted what it should.
Students: the first three tests also run without ground truth and confirm the raw files are intact.
"""
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
GT = ROOT / "tests" / "ground_truth" / "ground_truth.json"


@pytest.fixture(scope="module")
def t():
    return {f.stem: pd.read_csv(f) for f in RAW.glob("*.csv")}


def test_seven_tables_present(t):
    assert set(t) == {"customers", "sellers", "products", "orders", "order_items", "payments", "reviews"}


def test_raw_orders_contain_duplicates(t):
    assert t["orders"].duplicated().sum() > 0, "the raw export is supposed to contain duplicate rows"


def test_clean_orders_unique(t):
    o = t["orders"].drop_duplicates()
    assert o["order_id"].is_unique


@pytest.mark.skipif(not GT.exists(), reason="ground truth not distributed")
def test_planted_trap_counts(t):
    gt = json.loads(GT.read_text(encoding="utf-8"))["planted_traps"]
    assert t["orders"].duplicated().sum() == gt["duplicate_order_rows"]
    assert (t["order_items"]["unit_price"] >= 99999).sum() == gt["price_placeholder_99999"]
    assert (t["order_items"]["quantity"] == 0).sum() == gt["quantity_zero"]
    assert (t["order_items"]["freight_value"] < 0).sum() == gt["negative_freight"]
    assert t["customers"]["postal_fsa"].isna().sum() == gt["missing_postal_fsa"]


@pytest.mark.skipif(not GT.exists(), reason="ground truth not distributed")
def test_planted_effects_recoverable(t):
    o = t["orders"].drop_duplicates().copy()
    for c in ["order_purchase_ts", "delivered_ts", "estimated_delivery_date"]:
        o[c] = pd.to_datetime(o[c])
    d = o[o["delivered_ts"].notna()].copy()
    d["late"] = d["delivered_ts"].dt.normalize() > d["estimated_delivery_date"]
    r = t["reviews"].merge(d[["order_id", "late"]], on="order_id")
    on, late = r.loc[~r["late"], "review_score"].mean(), r.loc[r["late"], "review_score"].mean()
    assert on - late > 1.5, "late delivery must crush review scores"
    d["days"] = (d["delivered_ts"] - d["order_purchase_ts"]).dt.total_seconds() / 86400
    d = d.merge(t["customers"][["customer_id", "region"]], on="customer_id")
    overall = d.groupby("fulfillment")["days"].mean()
    within = d.groupby(["region", "fulfillment"])["days"].mean().unstack()
    assert overall["laurier"] > overall["seller"], "Simpson: Laurier must look slower overall"
    assert (within["laurier"] < within["seller"]).all(), "Simpson: Laurier must be faster within every region"
