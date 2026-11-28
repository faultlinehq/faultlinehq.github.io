"""Bank stress data: bank-specific numbers from each bank's 10-K, plus bank failures to test against.

Run:  python -m src.pipeline.banks      (after load_db and events; reads the facts table + FDIC's free API)

Why banks need their own approach: for a bank, deposits are debts by design, so "liabilities are 90% of assets"
is normal and the Altman/Piotroski/Beneish scores don't apply. Bank failures come from bad loans, thin capital,
losses on bonds (SVB) and runs on deposits. So we collect those numbers instead.

Table bank_annual: one row per original bank 10-K (SIC 6020-6036), values exactly as filed in that 10-K
(point in time), dated by its filing date:
  assets, equity, goodwill, intangibles, deposits, loans, allowance (loan-loss reserve), nonaccrual (bad loans),
  oreo (foreclosed property), htm_carrying / htm_fair / htm_loss / htm_gain (bonds held to maturity),
  net_income, provision, fhlb (Federal Home Loan Bank borrowings), tier1_leverage, big_time_deposits
Ratios (computed in src/model/banks.py): Texas ratio, unrealized bond losses vs equity ("SVB ratio"),
tangible equity / tangible assets, return on assets, borrowings and deposits vs assets.

Table bank_failures: failures we can test against, each verified (see failures()).

Status (Nov 28, 2026): exploratory. Only 11 of these 78 failures had a bank 10-K with XBRL data in the 2 years before (most
failed in 2010-2011, before small banks' XBRL), too few to test. The bank checks therefore use FDIC call reports
(src/pipeline/fdic.py, src/model/banks.py). This module is kept for its helpers (BANK_SIC, _norm) and the SEC-side numbers.
"""
import json
import re
import time
import zipfile

import duckdb
import pandas as pd
import requests

from src.config import DB_PATH, RAW_DIR

BANK_SIC = (6020, 6036)
TAGS = {   # concept -> XBRL tags in priority order (companies use different ones; the first one reported wins)
    "assets": ["Assets"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "goodwill": ["Goodwill"],
    "intangibles": ["IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet", "OtherIntangibleAssetsNet"],
    "deposits": ["Deposits"],
    "loans": ["LoansAndLeasesReceivableNetReportedAmount", "FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
              "LoansAndLeasesReceivableNetOfDeferredIncome", "LoansReceivableNet", "NotesReceivableNet"],
    "allowance": ["LoansAndLeasesReceivableAllowance", "FinancingReceivableAllowanceForCreditLosses",
                  "FinancingReceivableAllowanceForCreditLossExcludingAccruedInterest", "LoansAndLeasesReceivableAllowanceForLoanLosses"],
    "nonaccrual": ["FinancingReceivableRecordedInvestmentNonaccrualStatus", "FinancingReceivableExcludingAccruedInterestNonaccrual",
                   "LoansAndLeasesReceivableNonperformingNonaccrualOfInterest", "FinancingReceivableNonaccrual"],
    "oreo": ["RealEstateAcquiredThroughForeclosure", "OtherRealEstateAndForeclosedAssets", "OtherRealEstateNonCoveredByLossShareAgreements",
             "OtherRealEstate", "ForeclosedAssets", "OtherRealEstateOwned"],
    "htm_carrying": ["HeldToMaturitySecurities", "DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLoss",
                     "HeldToMaturitySecuritiesAmortizedCostBeforeOtherThanTemporaryImpairment"],
    "htm_fair": ["HeldToMaturitySecuritiesFairValue", "DebtSecuritiesHeldToMaturityFairValue"],
    "htm_loss": ["HeldToMaturitySecuritiesAccumulatedUnrecognizedHoldingLoss", "DebtSecuritiesHeldToMaturityAccumulatedUnrecognizedLoss"],
    "htm_gain": ["HeldToMaturitySecuritiesAccumulatedUnrecognizedHoldingGain", "DebtSecuritiesHeldToMaturityAccumulatedUnrecognizedGain"],
    "net_income": ["NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"],
    "provision": ["ProvisionForLoanAndLeaseLosses", "ProvisionForLoanLossesExpensed", "ProvisionForCreditLosses",
                  "ProvisionForLoanLeaseAndOtherLosses"],
    "fhlb": ["AdvancesFromFederalHomeLoanBanks", "FederalHomeLoanBankAdvances", "FederalHomeLoanBankBorrowings"],
    "tier1_leverage": ["TierOneLeverageCapitalToAverageAssets"],
    "big_time_deposits": ["TimeDepositsAtOrAboveFDICInsuranceLimit", "TimeDeposits100000OrMore", "TimeDeposits250000OrMore"],
}
DURATION = {"net_income", "provision"}


def build_bank_annual(con) -> pd.DataFrame:
    """Values from each bank's original 10-K, at its own balance-sheet date."""
    pairs = [(c, i, t) for c, tags in TAGS.items() for i, t in enumerate(tags)]
    con.register("tagmap", pd.DataFrame(pairs, columns=["concept", "prio", "tag"]))
    df = con.execute(f"""
    WITH banks AS (SELECT cik FROM companies WHERE sic BETWEEN {BANK_SIC[0]} AND {BANK_SIC[1]}),
    k AS (   -- each original 10-K: its accession, filing date and balance-sheet date (latest Assets date in it)
        SELECT f.cik, f.accn, MIN(f.filed) AS filed, MAX(f.period_end) AS period_end
        FROM facts f JOIN banks USING (cik)
        WHERE f.form = '10-K' AND f.tag = 'Assets' AND f.unit = 'USD' GROUP BY f.cik, f.accn
        QUALIFY ROW_NUMBER() OVER (PARTITION BY f.cik, MAX(f.period_end) ORDER BY MIN(f.filed), f.accn) = 1),
    v AS (
        SELECT k.cik, k.accn, k.filed, k.period_end, m.concept, m.prio, f.value,
               date_diff('day', f.period_start, f.period_end) AS days
        FROM k JOIN facts f ON f.cik = k.cik AND f.accn = k.accn AND f.period_end = k.period_end
        JOIN tagmap m ON m.tag = f.tag
        WHERE f.unit IN ('USD', 'pure'))
    SELECT cik, accn, filed, period_end, concept, arg_min(value, (prio, value)) AS value
    FROM v
    WHERE (concept IN ({", ".join(f"'{c}'" for c in DURATION)}) AND days BETWEEN 350 AND 380)
       OR (concept NOT IN ({", ".join(f"'{c}'" for c in DURATION)}) AND days IS NULL)
    GROUP BY cik, accn, filed, period_end, concept
    """).df()
    con.unregister("tagmap")
    wide = df.pivot_table(index=["cik", "accn", "filed", "period_end"], columns="concept", values="value", aggfunc="first").reset_index()
    for c in TAGS:
        if c not in wide:
            wide[c] = float("nan")
    wide = wide.sort_values(["cik", "period_end", "accn"]).reset_index(drop=True)
    con.register("ba", wide)
    con.execute("CREATE OR REPLACE TABLE bank_annual AS SELECT * FROM ba")
    con.unregister("ba")
    cov = {c: f"{wide[c].notna().mean():.0%}" for c in TAGS}
    print(f"bank_annual: {len(wide):,} bank 10-Ks from {wide['cik'].nunique():,} banks; coverage {cov}")
    return wide


# ---------- failures ----------
FDIC = "https://api.fdic.gov/banks"
FDIC_CACHE = RAW_DIR / "fdic"


def _fdic_get(path, params, cache_name, max_age_days=6):
    FDIC_CACHE.mkdir(parents=True, exist_ok=True)
    p = FDIC_CACHE / cache_name
    if p.exists() and time.time() - p.stat().st_mtime < max_age_days * 86400:
        return json.loads(p.read_text())
    r = requests.get(f"{FDIC}/{path}", params=params, timeout=60)
    r.raise_for_status()
    data = [x["data"] for x in r.json()["data"]]
    p.write_text(json.dumps(data))
    time.sleep(0.3)
    return data


def _norm(s) -> str:
    s = re.sub(r"\b(inc|incorporated|corp|corporation|co|company|the|ltd|holding|holdings)\b", "", str(s).lower())
    return re.sub(r"[^a-z0-9]", "", s)


def _sec_state(cik: int, z: zipfile.ZipFile) -> str | None:
    try:
        d = json.loads(z.read(f"CIK{cik:010d}.json"))
    except KeyError:
        return None
    return (d.get("addresses", {}).get("business", {}) or {}).get("stateOrCountry")


def failures(con) -> pd.DataFrame:
    """Bank failures since 2010 whose parent company files with the SEC.

    1. FDIC closures: FDIC's failure list gives each failed bank and, via its institution record, the holding company.
       Matched to an SEC bank filer by name (current or former), then verified: same state as the filer's business
       address, and the filer's last 10-K came before the failure date and within 3 years of it.
    2. Holding-company bankruptcy filings (8-K Item 1.03, already text-checked) of SEC bank filers.
    The earliest date per company is the failure date.
    """
    fails = pd.DataFrame(_fdic_get("failures", {"filters": "FAILYR:[2010 TO 2030]", "limit": 2000,
                                                "fields": "NAME,CERT,FAILDATE,CITYST,PSTALP,QBFASSET"}, "failures.json"))
    certs = fails["CERT"].tolist()
    hc = {}
    for i in range(0, len(certs), 50):
        chunk = certs[i:i + 50]
        for x in _fdic_get("institutions", {"filters": " OR ".join(f"CERT:{c}" for c in chunk), "limit": 100,
                                            "fields": "CERT,NAMEHCR,RSSDHCR"}, f"inst_{i}.json"):
            hc[x["CERT"]] = x.get("NAMEHCR")
    fails["holding_co"] = fails["CERT"].map(hc)
    fails["fail_date"] = pd.to_datetime(fails["FAILDATE"])
    comp = con.execute(f"SELECT cik, name, former_names, last_10k FROM companies WHERE sic BETWEEN {BANK_SIC[0]} AND {BANK_SIC[1]}").df()
    by_name = {}
    for r in comp.itertuples():
        for n in [r.name] + (str(r.former_names).split(" | ") if isinstance(r.former_names, str) else []):
            by_name.setdefault(_norm(re.sub(r"/[a-z]{2}/?$", "", n, flags=re.I)), set()).add(r.cik)
    last10k = dict(zip(comp["cik"], pd.to_datetime(comp["last_10k"])))
    rows, rejected = [], []
    with zipfile.ZipFile(RAW_DIR / "submissions.zip") as z:
        for f in fails.itertuples():
            for nm in {f.holding_co, f.NAME} - {None, ""}:
                for cik in by_name.get(_norm(nm), ()):
                    ok_state = _sec_state(cik, z) == f.PSTALP
                    lk = last10k.get(cik)
                    ok_date = lk is not None and lk < f.fail_date and (f.fail_date - lk).days <= 3 * 365
                    (rows if ok_state and ok_date else rejected).append(
                        {"cik": cik, "date": f.fail_date, "kind": "FDIC closure", "bank": f.NAME, "holding_co": f.holding_co,
                         "state_ok": ok_state, "date_ok": ok_date})
    fd = pd.DataFrame(rows).drop_duplicates(["cik", "date"]) if rows else pd.DataFrame(columns=["cik", "date", "kind", "bank", "holding_co"])
    bk = con.execute(f"""SELECT e.cik, MIN(e.filed) AS date FROM events e JOIN companies c USING (cik)
                         WHERE e.event = 'bankruptcy' AND c.sic BETWEEN {BANK_SIC[0]} AND {BANK_SIC[1]} GROUP BY e.cik""").df()
    bk = bk.assign(date=pd.to_datetime(bk["date"]), kind="holding-company bankruptcy", bank=None, holding_co=None)
    allf = pd.concat([fd[["cik", "date", "kind", "bank", "holding_co"]], bk[["cik", "date", "kind", "bank", "holding_co"]]])
    allf = allf.sort_values(["cik", "date", "kind"]).drop_duplicates("cik")          # earliest failure per company
    con.register("bf", allf)
    con.execute("CREATE OR REPLACE TABLE bank_failures AS SELECT * FROM bf")
    con.unregister("bf")
    rj = pd.DataFrame(rejected)
    print(f"bank_failures: {len(allf)} companies ({(allf['kind'] == 'FDIC closure').sum()} FDIC closures matched and verified, "
          f"{(allf['kind'] != 'FDIC closure').sum()} holding-company bankruptcies); {len(rj)} name matches rejected by state/date checks")
    return allf, rj


if __name__ == "__main__":
    with duckdb.connect(str(DB_PATH)) as con:
        build_bank_annual(con)
        f, rj = failures(con)
    print(f.assign(year=f["date"].dt.year).groupby(["year", "kind"]).size().unstack(fill_value=0).to_string())
    if len(rj):
        print("rejected examples:\n", rj.head(10).to_string(index=False))
