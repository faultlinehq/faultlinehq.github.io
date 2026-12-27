"""Database-wide sanity checks: rules every company-year should follow. Prints how many rows break each rule and examples.

Run:  PYTHONPATH=. .venv/bin/python scripts/sanity_checks.py

A broken rule is not always a wrong number (companies do report odd things), but a high rate points at a data bug.
"""
import duckdb

from src.config import DB_PATH
from src.pipeline.annual import BAD_FLOAT

CHECKS = {
    "balance sheet balances (assets = liabilities + equity, within 5%)":
        """SELECT cik, period_end, total_assets, total_liabilities, equity FROM annual_first
           WHERE total_assets > 1e6 AND total_liabilities IS NOT NULL AND equity IS NOT NULL
             AND abs(total_assets - total_liabilities - equity) > 0.05 * total_assets""",
    "total assets positive":
        "SELECT cik, period_end, total_assets FROM annual_first WHERE total_assets <= 0",
    "public float is believable (not $0, not a unit error)":
        f"SELECT cik, period_end, public_float, total_assets FROM annual_first WHERE {BAD_FLOAT}",
    "revenue not negative":
        "SELECT cik, period_end, revenue FROM annual_first WHERE revenue < 0",
    "10-K filed after its year ended, within 2 years":
        """SELECT cik, period_end, available_date FROM annual_first
           WHERE available_date::DATE <= period_end OR date_diff('day', period_end, available_date::DATE) > 730""",
    "assets don't jump 100x in a year":
        """SELECT a.cik, a.period_end, p.total_assets AS prev, a.total_assets FROM annual_first a JOIN annual_first p
           ON p.cik = a.cik AND date_diff('day', p.period_end, a.period_end) BETWEEN 350 AND 380
           WHERE p.total_assets > 1e6 AND (a.total_assets > 100 * p.total_assets OR a.total_assets < p.total_assets / 100)""",
    "net loss not bigger than 10x assets":
        "SELECT cik, period_end, net_income, total_assets FROM annual_first WHERE total_assets > 1e6 AND net_income < -10 * total_assets",
    "risk percentiles between 0 and 1":
        "SELECT cik, period_end, bankruptcy_pctile FROM risk WHERE bankruptcy_pctile < 0 OR bankruptcy_pctile > 1",
    "risk scored only after the filing was public":
        """SELECT r.cik, r.period_end, r.available_date, a.available_date AS filed FROM risk r JOIN annual_first a USING (cik, period_end)
           WHERE r.available_date::DATE < a.available_date::DATE""",
    "one risk row per company-year":
        "SELECT cik, period_end, COUNT(*) n FROM risk GROUP BY 1, 2 HAVING COUNT(*) > 1",
    "bank Texas ratio not negative":
        "SELECT CERT, repdte, texas FROM bank_stress WHERE texas < 0",
    "bank uninsured share between 0 and 1":
        "SELECT CERT, repdte, uninsured FROM bank_stress WHERE uninsured < 0 OR uninsured > 1.01",
}


def main():
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        n_rows = con.execute("SELECT COUNT(*) FROM annual_first").fetchone()[0]
        print(f"annual_first: {n_rows:,} company-years\n")
        for name, sql in CHECKS.items():
            bad = con.execute(sql).df()
            status = "ok" if bad.empty else f"{len(bad):,} rows break it"
            print(f"- {name}: {status}")
            if not bad.empty:
                print("    e.g. " + bad.head(3).to_string(index=False).replace("\n", "\n         "))


if __name__ == "__main__":
    main()
