"""Bank pages: five stress checks for each SEC-filing bank holding company, from its bank's FDIC call reports.

Built with the site (src/web/build.py):
  c/<cik>.html        one page per SEC bank filer linked to an FDIC bank (src/pipeline/fdic.py link_sec)
  banks/index.html    every active linked bank (largest first) with its checks, plus every FDIC bank failure since 2023
  data/banks.json     name/ticker list so the site search finds banks too
Pages show the five checks as facts: each value, how it compares with banks of similar size, and whether it crosses a
classic warning line. They deliberately show NO single combined ranking for a named bank. In testing (track record),
the combined Bank Stress Index ranked failing banks well, but both ways of ranking a named bank misled: against all banks,
big healthy banks look "most stressed" just for being big; against similar-size banks, SVB looked ordinary in late 2022
because many big banks had bond losses then. A wrong alarm about a bank can itself start a run.
"""
import html
import json

import pandas as pd

from src.model.banks import LABELS, RATIOS
from src.web.style import page

EXPLAIN = {
    "texas": ("Bad loans and foreclosed property vs. the capital and reserves to absorb them.", "Above 100% was the classic warning line."),
    "bond_loss": ("Losses on bonds the bank plans to hold to maturity, vs. its tangible equity. They don't reduce reported "
                  "capital unless the bonds have to be sold.", "This was 100% at Silicon Valley Bank before it failed."),
    "capital": ("Tangible equity as a share of tangible assets: the bank's own cushion.", "Under 4% is thin."),
    "roa": ("Profit as a share of assets, annualized.", "Losses eat capital."),
    "uninsured": ("Deposits above the $250,000 FDIC insurance limit, as a share of all deposits.",
                  "High shares can leave fast in a panic (86% at SVB)."),
}


def _fmt(r, v):
    if v is None or v != v:
        return "n/a"
    return f"{v * 100:.2f}%" if r == "roa" else f"{v * 100:.0f}%"


def _p(p):
    return "n/a" if p is None or p != p else f"{min(int(p * 100), 99)}%"


SHORT = {"texas": "Texas", "bond_loss": "Bonds", "capital": "Capital", "roa": "ROA", "uninsured": "Unins."}
LINES = {"texas": lambda v: v > 1.0, "capital": lambda v: v < 0.04, "roa": lambda v: v < 0}   # classic warning lines
LINE_WORDS = {"texas": "Above 100%", "capital": "Under 4%", "roa": "Losing money"}


def write_bank_pages(site, data, chart_fn, has_page) -> dict:
    """data: dict with link (cik, CERT, bank_name), stress (bank_stress rows), comp (companies rows), fails (FDIC failures)."""
    e = lambda s: html.escape(str(s))
    link, st, comp, fails = data["link"], data["stress"], data["comp"], data["fails"]
    st = st.assign(public_date=pd.to_datetime(st["public_date"]), repdte=pd.to_datetime(st["repdte"]))
    latest_date = st["repdte"].max()
    by_cert = {k: g.sort_values("repdte") for k, g in st.groupby("CERT")}
    out_rows, search = [], []
    for cik, g in link.groupby("cik"):
        if cik in has_page:
            continue
        c = comp.get(cik)
        if c is None:
            continue
        certs = [x for x in g.itertuples() if x.CERT in by_cert]
        if not certs:
            continue
        # main bank: the one with the most recent report, largest assets on that date
        main = max(certs, key=lambda x: (by_cert[x.CERT]["repdte"].iloc[-1], by_cert[x.CERT]["ASSET"].iloc[-1]))
        h = by_cert[main.CERT]
        last = h.iloc[-1]
        failed = last["fail_date"] if pd.notna(last["fail_date"]) else None
        tick = c["tickers"].split(" | ")[0] if isinstance(c["tickers"], str) and c["tickers"] else ""
        others = len(certs) - 1
        flags = [r for r in LINES if last[r] == last[r] and LINES[r](last[r])]
        rows = "".join(
            f'<tr><td><b>{LABELS[r]}</b><span class=sub>{EXPLAIN[r][0]} {EXPLAIN[r][1]}</span></td>'
            f'<td class="n">{_fmt(r, last[r])}{f"<span class=sub style=color:var(--risk)>{LINE_WORDS[r]}</span>" if r in flags else ""}</td>'
            f'<td class="n">{_p(last[f"{r}_peer_pct"])}</td></tr>' for r in RATIOS)
        hist = h.tail(8).iloc[::-1]
        hrows = "".join(f'<tr><td class="d">{x.repdte.strftime("%Y-%m")}</td>' + "".join(f'<td class="n">{_fmt(r, getattr(x, r))}</td>' for r in RATIOS) + "</tr>"
                        for x in hist.itertuples())
        banner = ""
        if failed is not None:
            banner = (f'<p class="banner">{e(main.bank_name)} was closed by regulators on {pd.Timestamp(failed).date()} (FDIC).</p>')
        elif c["status"] != "active" or last["repdte"] < latest_date - pd.Timedelta(days=200):
            banner = f'<p class="banner">No recent call report: the latest is for {last["repdte"].date()}.</p>'
        flag_txt = ("Crosses a classic warning line: " + ", ".join(f"{LABELS[r].lower()} ({LINE_WORDS[r].lower()})" for r in flags) + "."
                    if flags else "None of the classic warning lines (Texas ratio above 100%, tangible capital under 4%, losing money) is crossed.")
        flag_txt += (" Bond losses and uninsured deposits have no classic line: judge them by the comparison with similar banks"
                     " (Silicon Valley Bank was at 100% and 86% when it failed).")
        body = f"""<section><div class="label"><a href="../banks/index.html">Banks</a> · CIK {cik}{' · ' + e(c['tickers']) if isinstance(c['tickers'], str) else ''}</div>
<h1>{e(c['name'])}</h1>
<p class="dim">Bank holding company. Main bank: {e(main.bank_name)} (FDIC certificate {main.CERT}){f", plus {others} other bank{'s' if others > 1 else ''} (past or present)" if others else ""}.
Latest call report: {last['repdte'].date()} (public about {last['public_date'].date()}); bank assets ${last['ASSET'] / 1e6:,.1f}B.</p>
{banner}
<h2>Five stress checks</h2><p>{flag_txt}</p>
<div class="tbl"><table><thead><tr><th>Check</th><th>Value</th><th>Riskier than</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="dim">"Riskier than" compares with banks of similar size ({e(last['size_group'])} in assets) in the year before.</p>
<h2>Last eight quarters</h2><div class="tbl"><table><thead><tr><th>Quarter</th>{"".join(f"<th>{SHORT[r]}</th>" for r in RATIOS)}</tr></thead>
<tbody>{hrows}</tbody></table></div>
<p class="note">Facts from the bank's FDIC call reports (free public data, {latest_date.date()} and earlier), not a chance of failure and not
investment advice. How these checks did on every US bank failure since 2006, and why Faultline doesn't combine them into one number for a
named bank: <a href="../track-record.html#banks">track record</a>.</p></section>"""
        title = f"{c['name']}{f' ({tick})' if tick else ''} bank stress check"
        (site / "c" / f"{cik}.html").write_text(page(e(title), body, e(f"Bank stress check for {c['name']}: Texas ratio, bond losses, capital, "
                                                                        "profit and uninsured deposits from FDIC call reports."), root="../"))
        search.append({"c": int(cik), "n": c["name"], "t": c["tickers"] if isinstance(c["tickers"], str) else "", "f": "",
                       "s": c["status"]})
        if c["status"] == "active" and failed is None and last["repdte"] >= latest_date - pd.Timedelta(days=200):
            out_rows.append((last["ASSET"], cik, c["name"], tick, main.bank_name, last, flags))
    out_rows.sort(key=lambda x: -x[0])
    tr = "".join(
        f'<tr><td><a href="../c/{cik}.html">{e(n)}</a>{f" <span class=mono>{e(t)}</span>" if t else ""}<span class=sub>{e(b)} · '
        f'${a / 1e6:,.1f}B{" · " + ", ".join(LINE_WORDS[x].lower() for x in fl) if fl else ""}</span></td>'
        + "".join(f'<td class="n">{_fmt(r, l[r])}</td>' for r in ["texas", "bond_loss", "capital", "uninsured"]) + "</tr>"
        for a, cik, n, t, b, l, fl in out_rows)
    n_flag = sum(1 for x in out_rows if x[6])
    f = fails.copy()
    f["fail_date"] = pd.to_datetime(f["fail_date"])
    f = f[f["fail_date"] >= "2023-01-01"].sort_values("fail_date", ascending=False)
    frows = []
    for x in f.itertuples():
        h = by_cert.get(x.CERT)
        h = h[h["public_date"] < x.fail_date] if h is not None else None
        if h is None or not len(h):
            continue
        l = h.iloc[-1]
        frows.append(f'<tr><td>{e(x.NAME.title())}<span class=sub>{e(x.PSTALP)} · closed {x.fail_date.date()}</span></td>'
                     + "".join(f'<td class="n">{_fmt(r, l[r])}</td>' for r in ["texas", "bond_loss", "uninsured"])
                     + f'<td class="n">{_p(l["stress_pct"])}</td></tr>')
    res = data["res"]
    body = f"""<section><h1>Bank stress checks</h1>
<p class="lede">Banks fail differently from other companies, so Faultline checks them differently: five facts from each bank's quarterly
FDIC call report (bad loans, bond losses, capital, profit and uninsured deposits).</p>
<p>In research on all {res['failed_banks_last_report']['banks']} US bank failures since 2006, the five checks combined ranked failing banks above
the rest with an AUC of {res['all_12m']['index_auc']:.2f} a year ahead, and flagged Silicon Valley Bank, Signature Bank and First Republic, which the
classic Texas ratio alone missed. But no single ranking of named banks was fair in testing, so these pages show the checks themselves.
<a href="../track-record.html#banks">Full test</a>.</p>
<h2>{len(out_rows)} SEC-filing banks, largest first</h2><p class="dim">{n_flag} cross at least one classic warning line (Texas ratio above 100%,
tangible capital under 4%, losing money). Columns: Texas ratio, bond losses vs. equity, tangible capital, uninsured deposit share.</p>
<div class="tbl"><table><thead><tr><th>Bank</th><th>Texas</th><th>Bonds</th><th>Capital</th><th>Unins.</th></tr></thead><tbody>{tr}</tbody></table></div>
<h2>Every US bank failure since 2023</h2><p class="dim">Including banks whose owners don't file with the SEC: the checks at the last call report public
before the closure, and the research index (among all US bank reports of the year before).</p>
<div class="tbl"><table><thead><tr><th>Bank</th><th>Texas</th><th>Bonds</th><th>Unins.</th><th>Index</th></tr></thead><tbody>{"".join(frows)}</tbody></table></div>
<p class="note">Facts from FDIC call reports, not a chance of failure and not investment advice.</p></section>"""
    (site / "banks").mkdir(exist_ok=True)
    (site / "banks" / "index.html").write_text(page("Bank stress check · Faultline", body,
        "Five stress checks for every SEC-filing US bank from FDIC call reports: bad loans, bond losses, capital, profit, uninsured deposits.",
        root="../", active="screener.html"))
    (site / "data" / "banks.json").write_text(json.dumps(search, separators=(",", ":")))
    # free API (src/web/api.py docs): the five checks for every active SEC-filing bank, as facts
    num = lambda v, d=4: None if v is None or v != v else round(float(v), d)
    api = [{"cik": int(cik), "name": n, "ticker": t or None, "bank": b, "call_report": str(l["repdte"].date()),
            "bank_assets_thousands": num(l["ASSET"], 0), "size_group": l["size_group"],
            "checks": {r: {"value": num(l[r]), "riskier_than_similar_size": num(l[f"{r}_peer_pct"], 3)} for r in RATIOS},
            "classic_lines_crossed": [LINE_WORDS[x] for x in fl], "url": f"c/{int(cik)}.html"}
           for a, cik, n, t, b, l, fl in out_rows]
    (site / "api" / "v1").mkdir(parents=True, exist_ok=True)
    (site / "api" / "v1" / "banks.json").write_text(json.dumps(
        {"license": "CC BY 4.0", "source": "FDIC call reports", "note": "Five stress checks as facts, not a chance of failure.",
         "checks": {r: LABELS[r] for r in RATIOS}, "banks": api}, separators=(",", ":"), allow_nan=False))
    return {"pages": len(search), "active_listed": len(out_rows), "flagged": n_flag, "fail_rows": len(frows)}
