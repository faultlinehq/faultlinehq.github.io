"""Check that recent "bankruptcy" 8-Ks really are about bankruptcy.

Run:  python -m src.pipeline.verify_bk     (after events)

Our bankruptcy events come from SEC's filing index, which lists the 8-K items the filer tagged. Tags can be
wrong: Granite Construction's 8-K of Feb 18, 2026 is tagged Item 1.03 (bankruptcy) but is about a note exchange.
For the public Receipts page we read every bankruptcy 8-K from the last 2 years and keep it only if the text
mentions Item 1.03, chapter 11/7, a bankruptcy court or receivership.

Whose bankruptcy is it? Some parents file Item 1.03 when only a subsidiary went bankrupt: Kartoon Studios' 8-K of
Dec 11, 2026 says "Kartoon Studios, Inc. is not a party to these proceedings". Those don't count either:
- PARENT_SAYS_NO catches filings that state it outright;
- data/reference/bk_subsidiary.json lists the rest, found on 2026-12-27 by searching the text of every filing since 2009 and reading the suspects.
  It also lists filings tagged Item 1.03 by mistake, and old bankruptcies (begun before 2009) that only ended later. A key "accession/CIK"
  drops the filing for that company only, when another company on the same 8-K really did file;
- a new filing that looks subsidiary-only but doesn't say so is still counted, and prints a GitHub warning to review.
Failed banks and seized insurers count as their holding company's bankruptcy (the bank or insurer is the business). Filings that fail are deleted from the events
table, so model labels, backtests, alerts and the site never count them.

Results are kept in data/reference/bk_check.json, committed to the repo (each filing is read once, ever). Table bk_verified(accn, verified).
"""
import html
import json
import re
import time

import duckdb
import requests

from src.config import DB_PATH, ROOT, sec_user_agent

CACHE = ROOT / "data" / "reference" / "bk_check.json"   # committed to the repo: every run starts with the full history
SUBSIDIARY = ROOT / "data" / "reference" / "bk_subsidiary.json"   # {accession: "Company: who really filed"}, reviewed by hand
WORDS = re.compile(r"item\s*1\.03|chapter\s*(11|7)\b|bankruptcy\s+court|receiver(ship)?\b", re.I)

_NAME = r"[A-Z][\w.,&’' -]{2,70}?(?:Inc|Corp|Corporation|Ltd|plc|PLC|Holdings|Company)\.?"
_SELF = rf"(?:[Tt]he (?:Company|Registrant|Partnership)|{_NAME})(?:\s*\([^)]{{0,60}}\))?"
PARENT_SAYS_NO = re.compile(
    rf"[Nn]either the (?:Company|Registrant|Parent|Partnership)[^.]{{0,120}}\b(?:has|have) filed|{_SELF}\s+(?:itself\s+)?"
    r"(?:is not (?:itself )?(?:an? )?(?:party to (?:these|this|the) (?:proceeding|[Bb]ankruptc|[Cc]hapter|[Cc]ase|filing)|[Dd]ebtor\b(?! in))"
    r"|has not (?:itself )?filed (?:for [Bb]ankruptcy|under [Cc]hapter|a (?:voluntary )?petition|for [Cc]hapter))")
_SUB_FILED = re.compile(r"subsidiary\s+of\b[^.]{0,200}\b(?:filed|commenced|appointed)\b", re.I)
_SELF_FILED = re.compile(r"(?:together|collectively) with|(?:company|registrant)[”\"’)( ]*,?\s*(?:and|together|along)\b|debtors", re.I)


def plain(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def looks_subsidiary_only(text: str) -> bool:
    """A hint for a human, not a verdict: the first lines of Item 1.03 name a subsidiary as the filer and nobody else."""
    starts = [m.start() for m in re.finditer(r"item\s*1\.03", text, re.I)]
    head = text[starts[0]:starts[0] + 700] if starts else ""
    return bool(_SUB_FILED.search(head)) and not _SELF_FILED.search(head)


def check(cik: int, accn: str, head: dict) -> bool | None:
    base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"
    try:
        items = requests.get(base + "index.json", headers=head, timeout=30).json()["directory"]["item"]
        # skip the full-submission .txt: its SEC header repeats the filer's item tags ("Bankruptcy or Receivership")
        docs = sorted((x for x in items if x["name"].lower().endswith((".htm", ".html", ".txt")) and "index" not in x["name"]
                       and x["name"] != f"{accn}.txt"),
                      key=lambda x: ("8k" not in x["name"].lower().replace("-", ""), -int(x.get("size") or 0)))
        for d in docs[:5]:                      # the 8-K itself first, then the largest exhibits
            time.sleep(0.15)                    # stay well under SEC's 10 requests per second
            t = requests.get(base + d["name"], headers=head, timeout=30).text
            t = plain(t)
            if WORDS.search(t):
                if PARENT_SAYS_NO.search(t):
                    return False                # only a subsidiary went bankrupt
                if looks_subsidiary_only(t):
                    print(f"::warning::review bankruptcy filing {accn} (CIK {cik}): may be a subsidiary only", flush=True)
                return True
        return False
    except (requests.RequestException, ValueError, KeyError):
        return None                             # couldn't read it: try again next run


def main(all_years: bool = False):
    """Default: bankruptcy 8-Ks from the last 2 years (weekly run). all_years=True: every one since 2009 (one-off)."""
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    head = {"User-Agent": sec_user_agent()}
    since = "" if all_years else "AND filed >= (SELECT MAX(filed) FROM events) - INTERVAL 730 DAY"
    with duckdb.connect(str(DB_PATH), read_only=True) as con:     # open only briefly: other steps can read meanwhile
        ev = con.execute(f"""SELECT DISTINCT cik, accn, filed FROM events WHERE event = 'bankruptcy' AND accn IS NOT NULL {since} ORDER BY filed, accn""").fetchall()
    ev = [(c, a) for c, a, _ in ev]
    subsidiary = json.loads(SUBSIDIARY.read_text()) if SUBSIDIARY.exists() else {}
    one_company = [(a.split("/")[0], int(a.split("/")[1])) for a in subsidiary if "/" in a]
    cache.update({a: False for a in subsidiary if "/" not in a})      # reviewed by hand: beats the automatic check
    for i, (cik, accn) in enumerate(ev, 1):
        if i % 200 == 0:
            print(f"  {i:,}/{len(ev):,}", flush=True)
            CACHE.write_text(json.dumps(cache, indent=0, sort_keys=True))     # save progress
        if not cache.get(accn) and accn not in subsidiary:           # unread or failed: (re)check, so a fix to check() applies to old misses
            cache[accn] = check(cik, accn, head)
    CACHE.write_text(json.dumps(cache, indent=0, sort_keys=True))
    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE bk_verified (accn VARCHAR, verified BOOLEAN)")
        con.executemany("INSERT INTO bk_verified VALUES (?, ?)", [(a, v) for a, v in cache.items() if v is not None])
        # drop mis-tagged and subsidiary-only "bankruptcies" from events, so labels, backtests, alerts and the site all agree
        n = con.execute("""SELECT COUNT(*) FROM events WHERE event = 'bankruptcy'
                           AND accn IN (SELECT accn FROM bk_verified WHERE NOT verified)""").fetchone()[0]
        con.execute("DELETE FROM events WHERE event = 'bankruptcy' AND accn IN (SELECT accn FROM bk_verified WHERE NOT verified)")
        for accn, cik in one_company:
            con.execute("DELETE FROM events WHERE event = 'bankruptcy' AND accn = ? AND cik = ?", [accn, cik])
        print(f"  removed {n} mis-tagged bankruptcy events")
    bad = [a for a, v in cache.items() if v is False]
    print(f"bk_verified: {len(ev)} bankruptcy 8-Ks checked, {len(bad)} not about bankruptcy: {bad}")


if __name__ == "__main__":
    import sys
    main(all_years="--all" in sys.argv)
