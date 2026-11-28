"""Bank Stress Index: a transparent check of the five ways banks fail, tested on every US bank failure since 2008.

Run:  python -m src.model.banks     (after src.pipeline.fdic)

Design fixed BEFORE looking at any results (Nov 28, 2026), so it can't be tuned to the answer:
  Five ratios, each from the bank's quarterly FDIC call report, public 60 days after quarter end:
    1. Texas ratio      = (noncurrent loans + foreclosed real estate) / (tangible equity + loan-loss reserves)   higher = worse
                          bad assets vs. the cushion to absorb them; ~100% was the 1980s Texas warning line
    2. Bond-loss ratio  = (held-to-maturity bonds at cost - at market value) / tangible equity                     higher = worse
                          the SVB problem: losses that sit outside equity until the bonds must be sold
    3. Capital          = tangible equity / tangible assets                                                          lower = worse
    4. Profit           = return on assets (annualized)                                                              lower = worse
    5. Uninsured share  = estimated uninsured deposits / deposits                                                    higher = worse
                          how fast depositors can run
  Each ratio becomes a percentile among all bank reports public in the 365 days before (src/model/pctile.py),
  flipped so higher always means riskier. The index is their plain average (at least 3 of 5 needed). No fitting,
  no weights learned from failures: a rule anyone can check.
  Main test: does the index rank banks that failed (FDIC closure) within 12 months after the report was public above
  those that didn't? Also reported: each ratio alone, 24 months, the 2008-2011 wave vs. 2012 on, and two classic lines
  (Texas ratio above 100%, tangible capital below 4%).

Outputs: table bank_stress (every bank-quarter with ratios, percentiles and index), data/processed/bank_results.json.
"""
import json

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from src.config import DB_PATH, ROOT
from src.model.pctile import trailing_pctile

OUT = ROOT / "data" / "processed" / "bank_results.json"
RATIOS = {"texas": +1, "bond_loss": +1, "capital": -1, "roa": -1, "uninsured": +1}   # +1: higher is riskier
SIZE_GROUPS = ["under $1B", "$1B-$10B", "over $10B"]
LABELS = {"texas": "Texas ratio", "bond_loss": "Bond losses vs. equity", "capital": "Tangible capital",
          "roa": "Return on assets", "uninsured": "Uninsured deposits"}


def ratios(q: pd.DataFrame) -> pd.DataFrame:
    q = q.copy()
    te = q["EQ"] - q["INTAN"].fillna(0)
    q["tangible_equity"] = te
    q["texas"] = (q["NCLNLS"].fillna(0) + q["ORE"].fillna(0)) / (te + q["LNATRES"].fillna(0)).where(lambda x: x > 0)
    q.loc[(te + q["LNATRES"].fillna(0)) <= 0, "texas"] = 10.0          # no cushion left at all: as bad as it gets
    q["bond_loss"] = ((q["SCHA"] - q["SCHF"]).clip(lower=0) / te.where(te > 0)).fillna(0)
    q.loc[te <= 0, "bond_loss"] = np.nan
    q["capital"] = te / (q["ASSET"] - q["INTAN"].fillna(0))
    q["roa"] = q["ROA"] / 100
    q["uninsured"] = q["DEPUNINS"] / q["DEP"].where(q["DEP"] > 0)
    return q


def stress(con) -> pd.DataFrame:
    q = ratios(con.execute("SELECT * FROM fdic_quarterly WHERE ASSET > 0 ORDER BY CERT, repdte").df())
    for r, sign in RATIOS.items():
        p = trailing_pctile(q["public_date"], sign * q[r])
        q[f"{r}_pct"] = p
    pcts = q[[f"{r}_pct" for r in RATIOS]]
    q["stress_raw"] = pcts.mean(axis=1).where(pcts.notna().sum(axis=1) >= 3)
    q["stress_pct"] = trailing_pctile(q["public_date"], q["stress_raw"])
    # Added after seeing the first results (Nov 28; not part of the fixed design): big banks rank high on the all-bank
    # index just for being big (more uninsured deposits, thinner but normal capital; median $10B+ bank: 82nd percentile).
    # So pages show the rank among banks of similar size; the test reports both.
    q["size_group"] = pd.cut(q["ASSET"], [0, 1e6, 1e7, float("inf")], labels=SIZE_GROUPS).astype(str)   # ASSET is in $ thousands
    q["stress_peer_pct"] = np.nan
    for g in SIZE_GROUPS:
        m = (q["size_group"] == g).to_numpy()
        q.loc[m, "stress_peer_pct"] = trailing_pctile(q.loc[m, "public_date"], q.loc[m, "stress_raw"])
        for r, sign in RATIOS.items():                       # each check among similar-size banks (shown on bank pages)
            q.loc[m, f"{r}_peer_pct"] = trailing_pctile(q.loc[m, "public_date"], sign * q.loc[m, r])
    fail = con.execute("SELECT CERT, MIN(fail_date) AS fail_date FROM fdic_failures GROUP BY CERT").df()
    q = q.merge(fail, on="CERT", how="left")
    days = (q["fail_date"] - q["public_date"]).dt.days
    q["fail_12m"] = days.between(1, 365)
    q["fail_24m"] = days.between(1, 730)
    q["after_failure"] = days <= 0
    keep = ["CERT", "repdte", "public_date", "ASSET", "EQ", "DEP", "DEPUNINS", "NCLNLS", "ORE", "LNATRES", "INTAN", "SCHA", "SCHF",
            "RBC1AAJ", "tangible_equity"] + list(RATIOS) + [f"{r}_pct" for r in RATIOS] + ["stress_raw", "stress_pct", "size_group", "stress_peer_pct"] + [f"{r}_peer_pct" for r in RATIOS] + ["fail_date",
                                                                                          "fail_12m", "fail_24m"]
    out = q[~q["after_failure"]][keep]
    con.register("bs", out)
    con.execute("CREATE OR REPLACE TABLE bank_stress AS SELECT * FROM bs")
    con.unregister("bs")
    return out


def top_share(y, s, frac):
    order = np.argsort(-np.asarray(s))
    k = int(len(order) * frac)
    return float(np.asarray(y)[order[:k]].sum() / np.sum(y))


def evaluate(d: pd.DataFrame, label: str) -> dict:
    d = d[d["stress_raw"].notna()]
    y = d[label].astype(int).to_numpy()
    res = {"bank_quarters": int(len(d)), "failed_within": int(y.sum()), "banks_failed": int(d.loc[d[label], "CERT"].nunique()),
           "index_auc": float(roc_auc_score(y, d["stress_raw"])),
           "index_top5": top_share(y, d["stress_raw"], .05), "index_top10": top_share(y, d["stress_raw"], .10)}
    res["peer_index_auc"] = float(roc_auc_score(y, d["stress_peer_pct"]))
    res["by_size"] = {g: {"reports": int((d["size_group"] == g).sum()), "failed": int(y[(d["size_group"] == g).to_numpy()].sum()),
                          "index_auc": float(roc_auc_score(y[m], d.loc[m, "stress_raw"])) if 0 < y[m].sum() < m.sum() else None,
                          "texas_auc": float(roc_auc_score(y[m], d.loc[m, "texas"].fillna(0))) if 0 < y[m].sum() < m.sum() else None}
                      for g in SIZE_GROUPS for m in [(d["size_group"] == g).to_numpy()]}
    res["ratio_auc"] = {r: float(roc_auc_score(y[m], (RATIOS[r] * d[r])[m])) for r in RATIOS
                        for m in [d[r].notna().to_numpy()] if y[m].sum() > 0}
    tex = d["texas"] > 1
    cap = d["capital"] < 0.04
    for name, flag in [("texas_over_100", tex), ("capital_under_4", cap)]:
        res[name] = {"alarm_rate": float(flag.mean()), "caught": float(flag[d[label]].mean())}
    return res


def main():
    with duckdb.connect(str(DB_PATH)) as con:
        d = stress(con)
    d = d[d["public_date"] <= d["public_date"].max() - pd.Timedelta(days=365)]          # outcome known for 12 months
    test = d[d["public_date"] >= "2006-01-01"]
    yr = test["public_date"].dt.year
    res = {"design": "fixed before testing; see src/model/banks.py",
           "all_12m": evaluate(test, "fail_12m"), "all_24m": evaluate(test[test["public_date"] <= test["public_date"].max() - pd.Timedelta(days=365)], "fail_24m"),
           "wave_2008_2011": evaluate(test[yr.between(2008, 2011)], "fail_12m"), "since_2012": evaluate(test[yr >= 2012], "fail_12m")}
    # each failed bank: its last index percentile before it failed (and how many days before)
    last = test[test["fail_date"].notna()].sort_values("public_date").groupby("CERT").tail(1)
    last = last[(last["fail_date"] - last["public_date"]).dt.days <= 365]
    res["failed_banks_last_report"] = {"banks": int(len(last)), "in_riskiest_10pct": int((last["stress_pct"] >= .9).sum()),
                                       "in_riskiest_5pct": int((last["stress_pct"] >= .95).sum()),
                                       "in_safer_half": int((last["stress_pct"] < .5).sum()),
                                       "median_days_before": float((last["fail_date"] - last["public_date"]).dt.days.median())}
    OUT.write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
