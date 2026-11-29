"""Automated spot-check: do our numbers appear in the actual 10-K?

Run:  PYTHONPATH=. .venv/bin/python scripts/spot_check_many.py [n_random]

For a fixed list of well-known companies (alive and dead) plus a random sample, take one fiscal year from
annual_first (the original 10-K values we test with) and fetch that 10-K's main document from SEC. Then check that
revenue, net income and total assets appear in its text, written the way 10-Ks write numbers: with commas, in dollars,
thousands or millions (e.g. 416,161 for $416.161B in millions), negatives without the minus sign.
A number "found" means the exact figure is printed in the filing; "missing" needs a human look (it can still be
right: e.g. a total that the filing only shows rounded, or a tag that combines two lines).
Writes data/processed/spot_check_many.csv and prints a summary.
"""
import html
import random
import re
import sys
import time

import duckdb
import pandas as pd
import requests

from src.config import DB_PATH, ROOT, sec_user_agent

FAMOUS = {320193: "Apple", 789019: "Microsoft", 1018724: "Amazon", 21344: "Coca-Cola", 40545: "General Electric",
          1310067: "Sears (bankrupt)", 886158: "Bed Bath & Beyond (bankrupt)", 1637459: "Kraft Heinz", 40704: "General Mills",
          23217: "Conagra", 1318605: "Tesla", 66740: "3M", 18230: "Caterpillar", 799850: "America's Car-Mart (bankrupt)",
          1467858: "General Motors", 1065280: "Netflix", 764478: "Best Buy", 27419: "Target", 34088: "Exxon Mobil"}
CONCEPTS = ["revenue", "net_income", "total_assets"]


def variants(v: float) -> set[str]:
    """How a 10-K might print this number: dollars, thousands or millions, with commas, maybe one decimal."""
    v = abs(v)
    out = set()
    for scale in (1, 1e3, 1e6):
        x = v / scale
        if x >= 100:
            out.add(f"{round(x):,}")
        if scale == 1e6 and 1 <= x < 100000:
            out.add(f"{x:,.1f}")
    return out


def doc_text(cik: int, accn: str, head: dict) -> str:
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"
    items = requests.get(base + "index.json", headers=head, timeout=30).json()["directory"]["item"]
    docs = [x for x in items if x["name"].lower().endswith((".htm", ".html")) and not x["name"].startswith("R")
            and "index" not in x["name"] and not re.search(r"ex[-_]?\d", x["name"].lower())]
    main = max(docs, key=lambda x: int(x.get("size") or 0))
    time.sleep(0.15)
    t = requests.get(base + main["name"], headers=head, timeout=60).text
    t = html.unescape(re.sub(r"<[^>]+>", " ", t)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", t)


def main(n_random: int = 25):
    head = {"User-Agent": sec_user_agent()}
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        rows = con.execute("""
            SELECT a.cik, a.period_end, a.revenue, a.net_income, a.total_assets, f.accn_first AS accn, c.name
            FROM annual_first a JOIN annual f ON f.cik = a.cik AND f.period_end = a.period_end AND f.concept = 'total_assets'
            JOIN companies c ON c.cik = a.cik
            WHERE a.revenue IS NOT NULL AND a.total_assets IS NOT NULL AND a.net_income IS NOT NULL
              AND year(a.period_end) BETWEEN 2012 AND 2025 AND NOT c.is_financial""").df()
    random.seed(7)
    pick = []
    for cik in FAMOUS:
        g = rows[rows["cik"] == cik]
        if len(g):
            pick.append(g.sample(1, random_state=cik).iloc[0])
    others = rows[~rows["cik"].isin(FAMOUS)]
    pick += [r for _, r in others.sample(n_random, random_state=11).iterrows()]
    out = []
    for r in pick:
        try:
            t = doc_text(int(r.cik), r.accn, head)
        except Exception as err:      # noqa: BLE001 - report and move on
            out.append({"cik": r.cik, "name": r["name"], "year": r.period_end.year, "error": type(err).__name__})
            continue
        res = {"cik": int(r.cik), "name": FAMOUS.get(int(r.cik), r["name"]), "year": pd.Timestamp(r.period_end).year, "accn": r.accn}
        for c in CONCEPTS:
            res[c] = any(v in t for v in variants(r[c]))
            res[c + "_value"] = r[c]
        out.append(res)
        flag = " ".join(f"{c}:{'ok' if res[c] else 'MISSING'}" for c in CONCEPTS)
        print(f"{res['name'][:34]:35} {res['year']}  {flag}", flush=True)
        time.sleep(0.2)
    df = pd.DataFrame(out)
    df.to_csv(ROOT / "data" / "processed" / "spot_check_many.csv", index=False)
    ok = df.dropna(subset=["revenue"])
    print(f"\n{len(ok)} filings checked: revenue found {ok['revenue'].mean():.0%}, net income {ok['net_income'].mean():.0%}, "
          f"total assets {ok['total_assets'].mean():.0%}; all three {ok[CONCEPTS].all(axis=1).mean():.0%}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 25)
