"""FDIC bank data: quarterly call reports for every US bank, the list of failed banks, and who owns each bank.

Run:  python -m src.pipeline.fdic      (downloads from FDIC's free BankFind API; cached in data/raw/fdic/)

Why FDIC and not SEC filings: most bank failures were small banks in 2009-2011, before small companies' SEC
filings had machine-readable (XBRL) numbers, and many failed banks had private owners. Every insured bank files a
call report each quarter, so FDIC data covers all of them, including ~500 failures since 2008.

Tables
  fdic_quarterly : one row per bank (CERT) per quarter; dollar amounts in thousands, as FDIC publishes them.
                   public_date = quarter end + 60 days (call reports are due 30-35 days after the quarter and
                   then published; 60 days is a safe point-in-time lag).
  fdic_failures  : CERT, name, state, fail date.
  fdic_banks     : CERT, name, state, active flag, holding company name (NAMEHCR) and id (RSSDHCR).
Fields: ASSET total assets, EQ equity, DEP deposits, DEPUNINS estimated uninsured deposits, LNLSNET net loans,
LNATRES loan-loss allowance, NCLNLS noncurrent loans (90+ days late or not accruing), ORE foreclosed real estate,
INTAN intangibles, SCHA/SCHF held-to-maturity securities at amortized cost / fair value, SCAA/SCAF available-for-sale
at amortized cost / fair value, RBC1AAJ tier 1 leverage ratio (%), ROA return on assets (%, annualized), OTHBOR other
borrowed money.
"""
import gzip
import io
import time

import duckdb
import pandas as pd
import requests

from src.config import DB_PATH, RAW_DIR

API = "https://api.fdic.gov/banks"
CACHE = RAW_DIR / "fdic"
FIELDS = "CERT,REPDTE,ASSET,EQ,DEP,DEPUNINS,LNLSNET,LNATRES,NCLNLS,ORE,NETINC,INTAN,SCHA,SCHF,SCAA,SCAF,RBC1AAJ,ROA,OTHBOR"
START_YEAR = 2005


def _csv(path: str, params: dict) -> pd.DataFrame:
    r = requests.get(f"{API}/{path}", params={**params, "format": "csv"}, timeout=120)
    r.raise_for_status()
    time.sleep(0.4)                                   # be polite to a free public API
    return pd.read_csv(io.StringIO(r.text))


def quarters(today: pd.Timestamp) -> list[str]:
    out = []
    for y in range(START_YEAR, today.year + 1):
        for md in ("0331", "0630", "0930", "1231"):
            q = pd.Timestamp(f"{y}{md}")
            if q + pd.Timedelta(days=60) <= today:   # only quarters whose reports should be out
                out.append(f"{y}{md}")
    return out


def download(today=None) -> None:
    today = pd.Timestamp(today or pd.Timestamp.today().normalize())
    CACHE.mkdir(parents=True, exist_ok=True)
    qs = quarters(today)
    for i, q in enumerate(qs, 1):
        p = CACHE / f"fin_{q}.csv.gz"
        recent = pd.Timestamp(q) > today - pd.Timedelta(days=200)   # banks can amend recent reports: refresh those
        if p.exists() and not recent:
            continue
        df = _csv("financials", {"filters": f"REPDTE:{q}", "fields": FIELDS, "limit": 10000})
        if len(df) >= 10000:
            raise RuntimeError(f"{q}: hit the 10,000-row limit; page the request")
        with gzip.open(p, "wt") as f:
            df.to_csv(f, index=False)
        print(f"  {q}: {len(df):,} banks ({i}/{len(qs)})", flush=True)
    _csv("failures", {"limit": 10000, "fields": "CERT,NAME,FAILDATE,PSTALP,QBFASSET"}).to_csv(CACHE / "failures.csv", index=False)
    inst = []
    for off in range(0, 100000, 10000):
        d = _csv("institutions", {"limit": 10000, "offset": off, "fields": "CERT,NAME,STALP,ACTIVE,NAMEHCR,RSSDHCR,ASSET"})
        inst.append(d)
        if len(d) < 10000:
            break
    pd.concat(inst).to_csv(CACHE / "institutions.csv.gz", index=False)


def build(con) -> None:
    fin = pd.concat([pd.read_csv(p) for p in sorted(CACHE.glob("fin_*.csv.gz"))], ignore_index=True)
    fin["repdte"] = pd.to_datetime(fin["REPDTE"].astype(str))
    fin["public_date"] = fin["repdte"] + pd.Timedelta(days=60)
    fin = fin.drop(columns=["ID", "REPDTE"], errors="ignore").sort_values(["CERT", "repdte"])
    fail = pd.read_csv(CACHE / "failures.csv")
    fail["fail_date"] = pd.to_datetime(fail["FAILDATE"])
    inst = pd.read_csv(CACHE / "institutions.csv.gz")
    for name, df in [("fdic_quarterly", fin), ("fdic_failures", fail), ("fdic_banks", inst)]:
        con.register("x", df)
        con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM x")
        con.unregister("x")
    print(f"fdic_quarterly: {len(fin):,} bank-quarters ({fin['CERT'].nunique():,} banks, {fin['repdte'].min().date()} to "
          f"{fin['repdte'].max().date()}); fdic_failures: {len(fail):,} ({(fail['fail_date'] >= '2008-01-01').sum()} since 2008); "
          f"fdic_banks: {len(inst):,}")


if __name__ == "__main__":
    download()
    with duckdb.connect(str(DB_PATH)) as con:
        build(con)


MANUAL_LINKS = [(719739, 24735)]   # (SEC CIK, FDIC CERT) pairs verified by hand


def link_sec(con) -> pd.DataFrame:
    """Which FDIC bank(s) each SEC bank filer owns: holding-company name (current or former SEC names) = FDIC's NAMEHCR,
    or the SEC filer is the bank itself (same name). Verified by state: FDIC bank state = SEC business or mailing state.
    Table sec_fdic_link (cik, CERT, bank_name, bank_state, active). A filer can own several banks."""
    import json as _json
    import re as _re
    import zipfile
    from src.pipeline.banks import BANK_SIC, _norm
    abbr = {"bcorp": "bancorp", "finl": "financial", "cmty": "community", "svcs": "services", "svc": "service", "natl": "national",
            "amer": "american", "bkg": "banking", "bk": "bank", "sb": "savings bank", "mhc": "", "fsb": "", "mutual": ""}
    def key(n):     # FDIC abbreviates holding-company names ("PFS BCORP INC"); expand before comparing
        words = _re.sub(r"[^a-z0-9& ]", " ", str(n).lower()).split()
        return _norm(" ".join(abbr.get(w, w) for w in words))
    inst = con.execute("SELECT CERT, NAME, STALP, ACTIVE, NAMEHCR FROM fdic_banks").df()
    comp = con.execute(f"SELECT cik, name, former_names FROM companies WHERE sic BETWEEN {BANK_SIC[0]} AND {BANK_SIC[1]} OR sic = 6712").df()
    by = {}
    for r in comp.itertuples():
        for n in [r.name] + (str(r.former_names).split(" | ") if isinstance(r.former_names, str) else []):
            k = key(_re.sub(r"/[a-z]{2}/?\s*$", "", n, flags=_re.I))
            if len(k) >= 4:
                by.setdefault(k, set()).add(r.cik)
    states = {}
    with zipfile.ZipFile(RAW_DIR / "submissions.zip") as z:
        for c in comp["cik"]:
            try:
                a = _json.loads(z.read(f"CIK{c:010d}.json")).get("addresses", {})
            except KeyError:
                continue
            states[c] = {(a.get(t) or {}).get("stateOrCountry") for t in ("business", "mailing")}
    rows = []
    for b in inst.itertuples():
        for nm in {b.NAMEHCR, b.NAME} - {None, ""}:
            if not isinstance(nm, str):
                continue
            for cik in by.get(key(nm), ()):
                if b.STALP in states.get(cik, set()):
                    rows.append((cik, b.CERT, b.NAME, b.STALP, int(b.ACTIVE)))
    # checked by hand: SVB Financial's SEC address moved to Texas after its California bank failed
    for cik, cert in MANUAL_LINKS:
        b = inst[inst["CERT"] == cert].iloc[0]
        rows.append((cik, cert, b.NAME, b.STALP, int(b.ACTIVE)))
    link = pd.DataFrame(rows, columns=["cik", "CERT", "bank_name", "bank_state", "active"]).drop_duplicates(["cik", "CERT"])
    con.register("l", link)
    con.execute("CREATE OR REPLACE TABLE sec_fdic_link AS SELECT * FROM l")
    con.unregister("l")
    print(f"sec_fdic_link: {link['cik'].nunique():,} SEC filers linked to {link['CERT'].nunique():,} FDIC banks")
    return link
