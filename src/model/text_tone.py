"""Research question 9: does the tone of the whole 10-K add warning signal beyond the numbers?

Run:  python -m src.model.text_tone      (after the models; needs data/raw/lm/lm_10x_summaries.csv)

Data: Loughran-McDonald 10-X Summaries (Notre Dame SRAF, 1993-2025): for every 10-K, counts of words from the
finance-specific word lists (negative, positive, uncertainty, litigious, strong/weak modal, constraining), plus
length and complexity. Licensed for academic research only, so this is a research test: these features are NOT
used in the live scores on the website. Joined to our 10-Ks by accession number (the exact filing), so each row uses
only the 10-K that was public on its date.

Features (fixed before testing):
  tone: each word list as a share of all dictionary words (neg, pos, unc, lit, strong, weak, constr), complexity share,
        log length (words)
  change vs. the company's previous 10-K (filed 300-500 days earlier): change in negative, uncertainty, litigious and
        weak-modal shares, and log change in length ("Lazy Prices", Cohen, Malloy and Nguyen 2020: firms that change
        their 10-K a lot do worse)
Tests: the same walk-forward models as the main results, with and without these features, on the same rows:
  bankruptcy (2016-2023), restatement notices, SEC fraud cases (real-time logistic regression, src/model/fraud.py).
"""
import json

import duckdb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from src.config import DB_PATH, RAW_DIR, ROOT
from src.model.composite import FEATURES, load, walk_forward

LM = RAW_DIR / "lm" / "lm_10x_summaries.csv"
OUT = ROOT / "data" / "reference" / "text_results.json"   # committed: a one-off research result (the weekly run has no LM file)
TONE = ["t_neg", "t_pos", "t_unc", "t_lit", "t_strong", "t_weak", "t_constr", "t_complex", "t_log_words"]
CHANGE = ["d_neg", "d_unc", "d_lit", "d_weak", "d_log_words"]
TEXT = TONE + CHANGE


def lm_features() -> pd.DataFrame:
    lm = pd.read_csv(LM, usecols=["CIK", "FILING_DATE", "ACC_NUM", "FORM_TYPE", "N_Words", "N_Negative", "N_Positive",
                                  "N_Uncertainty", "N_Litigious", "N_StrongModal", "N_WeakModal", "N_Constraining", "N_Complexity"])
    lm = lm[lm["FORM_TYPE"].isin(["10-K", "10-K405", "10-KSB", "10-KT"]) & (lm["N_Words"] > 1000)].copy()
    lm["filed"] = pd.to_datetime(lm["FILING_DATE"].astype(str), format="%Y%m%d")
    w = lm["N_Words"]
    for c, src in [("t_neg", "N_Negative"), ("t_pos", "N_Positive"), ("t_unc", "N_Uncertainty"), ("t_lit", "N_Litigious"),
                   ("t_strong", "N_StrongModal"), ("t_weak", "N_WeakModal"), ("t_constr", "N_Constraining"), ("t_complex", "N_Complexity")]:
        lm[c] = lm[src] / w
    lm["t_log_words"] = np.log(w)
    # one row per filing: the file lists some accessions twice (e.g. a 10-K filed for several co-registrants); keep the first
    lm = lm.sort_values(["CIK", "filed", "ACC_NUM"]).drop_duplicates("ACC_NUM")
    prev = lm.groupby("CIK").shift(1)
    gap = (lm["filed"] - prev["filed"]).dt.days
    ok = gap.between(300, 500)                          # the previous year's 10-K, not an older one
    for c in ["neg", "unc", "lit", "weak"]:
        lm[f"d_{c}"] = (lm[f"t_{c}"] - prev[f"t_{c}"]).where(ok)
    lm["d_log_words"] = (lm["t_log_words"] - prev["t_log_words"]).where(ok)
    return lm.rename(columns={"ACC_NUM": "accn"})[["accn"] + TEXT]


def attach(df: pd.DataFrame, con, lm: pd.DataFrame) -> pd.DataFrame:
    acc = con.execute("SELECT DISTINCT cik, period_end, accn_first AS accn FROM annual WHERE concept = 'total_assets'").df()
    acc["period_end"] = pd.to_datetime(acc["period_end"])
    df = df.assign(period_end=pd.to_datetime(df["period_end"])).merge(acc.drop_duplicates(["cik", "period_end"]),
                                                                      on=["cik", "period_end"], how="left")
    return df.merge(lm, on="accn", how="left")


def compare(df: pd.DataFrame, name: str) -> dict:
    base = walk_forward(df, FEATURES, verbose=False)
    plus = walk_forward(df, FEATURES + TEXT, verbose=False)
    only = walk_forward(df, TEXT, verbose=False)
    m = base["z_score"].notna() & base["t_neg"].notna()          # same rows as the main results, with text data
    y = base.loc[m, "label"].astype(int)
    top = lambda s: float(y.to_numpy()[np.argsort(-s.to_numpy())[: int(len(y) * .1)]].sum() / y.sum())
    out = {"rows": int(m.sum()), "events": int(y.sum()), "text_coverage": float(base["t_neg"].notna().mean()),
           "numbers_auc": float(roc_auc_score(y, base.loc[m, "composite"])),
           "numbers_plus_text_auc": float(roc_auc_score(y, plus.loc[m, "composite"])),
           "text_only_auc": float(roc_auc_score(y, only.loc[m, "composite"])),
           "numbers_top10": top(base.loc[m, "composite"]), "numbers_plus_text_top10": top(plus.loc[m, "composite"])}
    out["single_feature_auc"] = {f: float(roc_auc_score(y[base.loc[m, f].notna()], base.loc[m & base[f].notna(), f]))
                                 for f in TEXT if base.loc[m, f].notna().sum() > 100}
    print(f"{name}: {out['rows']:,} rows, {out['events']} events; numbers {out['numbers_auc']:.3f} -> + text "
          f"{out['numbers_plus_text_auc']:.3f}; text only {out['text_only_auc']:.3f}")
    return out


def fraud_test(con, lm) -> dict:
    from src.model import fraud
    df = attach(fraud.labelled(con), con, lm)
    base = fraud.walk_forward(df)
    old = fraud.FEATURES
    try:
        fraud.FEATURES = FEATURES + TEXT
        plus = fraud.walk_forward(df)
    finally:
        fraud.FEATURES = old
    m = base["t_neg"].notna().to_numpy()
    y = base["fraud"].astype(int).to_numpy()[m]
    return {"rows": int(m.sum()), "fraud_years": int(y.sum()),
            "numbers_auc": float(roc_auc_score(y, base["fraud_score"].to_numpy()[m])),
            "numbers_plus_text_auc": float(roc_auc_score(y, plus["fraud_score"].to_numpy()[m])),
            "single_feature_auc": {f: float(roc_auc_score(y[base[f].notna().to_numpy()[m]], base[f].to_numpy()[m][base[f].notna().to_numpy()[m]]))
                                   for f in TEXT}}


def main():
    lm = lm_features()
    print(f"LM summaries: {len(lm):,} 10-Ks with tone; {lm['d_neg'].notna().sum():,} with a previous-year comparison")
    res = {"source": "Loughran-McDonald 10-X Summaries 1993-2025 (research use)", "features": TEXT}
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        res["bankruptcy"] = compare(attach(load(con), con, lm), "bankruptcy")
        res["restatement"] = compare(attach(load(con, event="non_reliance"), con, lm).assign(already_bankrupt=False), "restatement")
        res["fraud"] = fraud_test(con, lm)
    print(f"fraud: numbers {res['fraud']['numbers_auc']:.3f} -> + text {res['fraud']['numbers_plus_text_auc']:.3f}")
    OUT.write_text(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
