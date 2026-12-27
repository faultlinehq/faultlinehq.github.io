"""Build the Faultline website as plain static files in site/.

Run:  python -m src.web.build      Preview:  python -m http.server -d site 8000

One page per scored company (site/c/<cik>.html), plus home, screener, track record,
methodology and about. No framework: Python writes HTML, charts are inline SVG,
the screener and search use one JSON file and a little vanilla JavaScript.
"""
import html
import json
import math
import shutil
from pathlib import Path

import duckdb
import pandas as pd

from src.config import DB_PATH, ROOT
from src.web.style import page
from src.model.banks import LABELS as BANK_LABELS
from src.web.alerts import KINDS_MAIN, alerts_json, alerts_page, atom, build_alerts, watch_box, week_digest

SITE = ROOT / "site"
PROC = ROOT / "data" / "processed"
def e(s):
    """HTML-escape text; missing values (NaN/None) become empty strings."""
    return html.escape(s) if isinstance(s, str) else ""


def txt(s):
    return s if isinstance(s, str) else ""


# ---------- formatting ----------
def money(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    if x == 0:
        return "$0"
    a = abs(x)
    s = f"${a/1e9:,.1f}B" if a >= 1e9 else f"${a/1e6:,.1f}M" if a >= 1e6 else f"${a/1e3:,.0f}K"
    return ("-" if x < 0 else "") + s


def num(x, d=2):
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:,.{d}f}"


def band(p):
    """Percentile among filings of the past 365 days -> (word, css color)."""
    if p is None or (isinstance(p, float) and math.isnan(p)):
        return ("Not scored", "--ink-2")
    if p >= 0.95:
        return ("High", "--risk")
    if p >= 0.80:
        return ("Elevated", "--watch")
    return ("Normal", "--safe")


def pct_text(p):
    return "n/a" if p is None or (isinstance(p, float) and math.isnan(p)) else f"riskier than {p*100:.0f}% of filers in the past year"


def reading(p):
    w, c = band(p)
    return f'<span class="read" style="--c:var({c})">{w}</span>'


def isnan(x):
    return x is None or (isinstance(x, float) and math.isnan(x))


# ---------- data ----------
def load(con):
    latest = con.execute("""
    WITH r AS (
      SELECT r.*, s.z_score, s.z_zone, s.z2_score, s.f_score, s.m_score, s.dsri, s.tata, s.sgi,
             a.revenue, a.net_income, a.cfo, a.total_assets, a.equity, a.public_float,
             ROW_NUMBER() OVER (PARTITION BY r.cik ORDER BY r.available_date DESC) AS rn
      , tx.tx_gc_doubt, tx.tx_mw_identified, tx.tx_icfr_not_effective, tx.tx_restated
      FROM risk r JOIN scores s USING (cik, period_end) JOIN annual_first a USING (cik, period_end)
      LEFT JOIN text_signals tx USING (cik, period_end)
      WHERE r.bankruptcy_risk IS NOT NULL)
    SELECT r.* EXCLUDE (rn), coalesce(d.display_name, c.name) AS name, c.former_names, c.tickers, c.sic, replace(c.sic_description, 'Transmisison', 'Transmission') AS sic_description, c.status,
           c.last_10k, c.fiscal_year_end
    FROM r JOIN companies c USING (cik) LEFT JOIN display_names d USING (cik) WHERE rn = 1""").df()
    hist = con.execute("""
    SELECT r.cik, r.period_end, r.available_date, r.bankruptcy_risk, r.bankruptcy_pctile, r.restatement_risk,
           r.restatement_pctile, s.z_score, s.z_zone, s.f_score, s.m_score, a.revenue, a.net_income, a.cfo, a.total_assets
    FROM risk r JOIN scores s USING (cik, period_end) JOIN annual_first a USING (cik, period_end)
    ORDER BY r.cik, r.period_end""").df()
    events = con.execute("SELECT cik, event, filed, accn FROM events ORDER BY cik, filed").df()
    accn = con.execute("""SELECT cik, period_end, accn_first FROM annual WHERE concept = 'total_assets'""").df()
    as_of = con.execute("SELECT MAX(filed) FROM facts").fetchone()[0]
    return latest, hist, events, accn, as_of


EVENT_WORDS = {"bankruptcy": "Bankruptcy filing", "non_reliance": "Restatement notice (8-K Item 4.02)",
               "auditor_change": "Auditor change (8-K Item 4.01)", "late_10k": "Late annual report (NT 10-K)",
               "amended_10k": "Amended annual report (10-K/A)", "change_in_control": "Change in control (8-K Item 5.01)",
               "deregistration": "Ended SEC registration (Form 15)"}
RED_FLAG_EVENTS = {"bankruptcy", "non_reliance", "auditor_change", "late_10k"}


def red_flags(r, ev_recent):
    """Plain-English findings from the latest filing. Each one is a fact with its number."""
    out = []
    if r.z_zone == "distress":
        out.append(("Altman Z", "--risk", f"Altman Z-Score is {r.z_score:.2f}, below the 1.8 distress line."))
    if not isnan(r.equity) and r.equity < 0:
        out.append(("Equity", "--risk", f"Liabilities exceed assets: shareholders' equity is {money(r.equity)}."))
    if not isnan(r.net_income) and not isnan(r.cfo) and r.net_income < 0 and r.cfo < 0:
        out.append(("Cash burn", "--watch", f"Lost money ({money(r.net_income)}) and burned cash in operations ({money(r.cfo)})."))
    if not isnan(r.tata) and r.tata > 0.05:
        out.append(("Accruals", "--watch", f"Net income beat operating cash flow by an amount equal to {r.tata*100:.0f}% of total assets."))
    if not isnan(r.dsri) and r.dsri > 1.4:
        out.append(("Receivables", "--watch", f"Money owed by customers grew {r.dsri:.1f} times as fast as sales."))
    if not isnan(r.m_score) and r.m_score > -1.78:
        out.append(("Beneish M", "--watch", f"Beneish M-Score is {r.m_score:.2f}, above the -1.78 manipulation threshold."))
    if not isnan(r.sgi) and r.sgi < 0.8:
        out.append(("Sales", "--watch", f"Revenue fell {(1 - r.sgi)*100:.0f}% from the year before."))
    phrases = [("tx_gc_doubt", "Going concern", "--risk", "raise substantial doubt", "usually part of a going-concern warning"),
               ("tx_mw_identified", "Controls", "--watch", "identified a material weakness", "a flaw found in internal controls"),
               ("tx_icfr_not_effective", "Controls", "--watch", "internal control over financial reporting was not effective", ""),
               ("tx_restated", "Restatement", "--watch", "have been restated", "past figures were changed")]
    for col, label, c, phrase, why in phrases:
        if getattr(r, col, 0) == 1:
            out.append((label, c, f'The 10-K uses the phrase "{phrase}"' + (f" ({why})." if why else ".")))
    for ev in ev_recent:
        out.append(("Filing event", "--watch", f"{EVENT_WORDS[ev.event]} on {pd.Timestamp(ev.filed).date()}."))
    return out


def chart(h: pd.DataFrame, evs: pd.DataFrame) -> str:
    """Bankruptcy-risk percentile by filing date, with event markers."""
    h = h.dropna(subset=["bankruptcy_pctile"])
    if len(h) < 2:
        return ""
    d = pd.to_datetime(h["available_date"])
    x0, x1 = pd.Timestamp("2016-01-01"), max(d.max(), pd.Timestamp("2026-12-31"))
    W, H, L, R, T, B = 680, 200, 40, 12, 12, 26
    X = lambda t: L + (t - x0) / (x1 - x0) * (W - L - R)
    Y = lambda p: T + (1 - p) * (H - T - B)
    s = [f'<rect x="{L}" y="{Y(1)}" width="{W-L-R}" height="{Y(.95)-Y(1)}" fill="var(--risk-bg)"/>',
         f'<rect x="{L}" y="{Y(.95)}" width="{W-L-R}" height="{Y(.8)-Y(.95)}" fill="var(--watch-bg)"/>']
    for p in (0, .5, .8, .95, 1):
        s.append(f'<line x1="{L}" x2="{W-R}" y1="{Y(p)}" y2="{Y(p)}" stroke="var(--rule)"/><text x="{L-6}" y="{Y(p)+4}" text-anchor="end">{p*100:.0f}</text>')
    for yr in range(2016, x1.year + 1, 2):
        s.append(f'<text x="{X(pd.Timestamp(f"{yr}-01-01"))}" y="{H-6}" text-anchor="middle">{yr}</text>')
    pts = " ".join(f"{X(t):.1f},{Y(p):.1f}" for t, p in zip(d, h["bankruptcy_pctile"]))
    s.append(f'<polyline points="{pts}" fill="none" stroke="var(--ink)" stroke-width="1.6"/>')
    for t, p in zip(d, h["bankruptcy_pctile"]):
        s.append(f'<rect x="{X(t)-3.5:.1f}" y="{Y(p)-3.5:.1f}" width="7" height="7" fill="var({band(p)[1]})"/>')
    for i, ev in enumerate(evs[evs["event"].isin(["bankruptcy", "non_reliance"])].itertuples()):
        t = pd.Timestamp(ev.filed)
        if x0 <= t <= x1:
            ly = T + 10 + (i % 3) * 13  # stagger labels so nearby events don't overlap
            c = "--risk" if ev.event == "bankruptcy" else "--watch"
            word = "Bankruptcy" if ev.event == "bankruptcy" else "Restatement"
            s.append(f'<line x1="{X(t):.1f}" x2="{X(t):.1f}" y1="{T}" y2="{H-B}" stroke="var({c})" stroke-dasharray="3 3"/>'
                     f'<text x="{X(t)+4:.1f}" y="{ly}" style="fill:var({c})">{word}</text>')
    return (f'<div class="tbl"><svg viewBox="0 0 {W} {H}" width="100%" style="min-width:420px" role="img" '
            f'aria-label="Bankruptcy risk percentile by filing date">{"".join(s)}</svg></div>'
            '<p class="note">Percentile of bankruptcy risk among all 10-Ks filed in the 365 days up to that filing (never later ones). '
            'Shaded bands: top 5% (high) and top 20% (elevated). Each point is scored by a model that had only seen '
            'outcomes known before that year.</p>')


WHY = {}
ALERT_COUNT = {}
RISK_Q = {}


def q_stat(r) -> str:
    """Bankruptcy risk from the latest 10-Q, shown when it is newer than the 10-K (src/model/quarterly_test.py)."""
    q = RISK_Q.get(r.cik)
    if q is None or pd.Timestamp(q.available_date) <= pd.Timestamp(r.available_date) or isnan(q.q_risk):
        return ""
    w, c = band(q.q_pctile)
    return (f'<div class="stat"><span class="label">Updated with the 10-Q filed {pd.Timestamp(q.available_date).date()}</span>'
            f'<span class="v">{q.q_risk*100:.1f}%</span><span class="read" style="--c:var({c})">{w}</span> '
            f'<span class="dim">· bankruptcy risk, next 2 years · quarter ended {pd.Timestamp(q.period_end).date()} · '
            f'riskier than {q.q_pctile*100:.0f}% of 10-Qs filed in the past year</span></div>')
AAER = {}


def aaer_section(cik) -> str:
    """SEC accounting enforcement releases naming this company: facts with links, not a score."""
    g = AAER.get(cik)
    if g is None:
        return ""
    def yrs(j):
        y = json.loads(j)
        return "" if not y else f" The release describes fiscal {y[0]}" + (f" to {y[-1]}" if len(y) > 1 else "") + "."
    url = lambda u: u if u.startswith("http") else "https://www.sec.gov" + u
    items = "".join(f'<li><a href="{e(url(x.url))}">AAER-{x.aaer}</a>, {pd.Timestamp(x.date).date()}: the SEC named '
                    f'{e(x.respondent)} in an accounting enforcement release.{yrs(x.years)}</li>' for x in g.itertuples())
    return (f'<section><h2>SEC accounting cases</h2><ul>{items}</ul><p class="note">From the SEC\'s list of Accounting and Auditing '
            'Enforcement Releases, matched by company name. A release can be a settlement without admitting wrongdoing. '
            'Faultline does not give companies a fraud score: in tests, fraud was too hard to predict from filings to rank named companies.</p></section>')


def why_section(r) -> str:
    """'Why this score': which areas push this company's bankruptcy risk up or down (src/model/explain.py)."""
    g = WHY.get((r.cik, pd.Timestamp(r.period_end)))
    if g is None:
        return ""
    up = g[g["effect"] >= 0.1].sort_values("effect", ascending=False).head(4)
    down = g[g["effect"] <= -0.1].sort_values("effect").head(3)
    if not len(up) and not len(down):
        return ('<section><h2>Why this score</h2><p class="dim">No area of the filing moves the risk much '
                'away from a typical company\'s.</p></section>')
    top = max(g["effect"].abs().max(), 1e-9)
    strength = lambda x: "Strongly" if abs(x) >= 1 else "Moderately" if abs(x) >= 0.4 else "Slightly"
    def row(x):
        c = "--risk" if x.effect > 0 else "--safe"
        word = f'{strength(x.effect)} {"raises" if x.effect > 0 else "lowers"}'
        return (f'<tr><td>{e(x.label)}<span class="sub">{e(x.detail)}</span></td><td class="why"><span class="read" style="--c:var({c})">{word}</span>'
                f'<span class="bar"><span style="width:{abs(x.effect) / top * 100:.0f}%;background:var({c})"></span></span></td></tr>')
    rows = "".join(row(x) for x in pd.concat([up, down]).itertuples())
    return f"""<section><h2>Why this score</h2><p class="dim">What pushes this company's bankruptcy risk up or down compared
with a typical company. For each area, the model re-scores the filing with that area set to typical values and measures the change.</p>
<div class="tbl"><table><thead><tr><th>Area</th><th>Effect</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="note">Areas overlap (a loss hurts both profits and cash flow), so effects show what matters most, not exact shares.
"Typical" is the median company in the years the model learned from. <a href="../methodology.html#why">How this works</a>.</p></section>"""


def company_page(r, h, evs, accn_map, as_of):
    tick = r.tickers.split(" | ")[0] if isinstance(r.tickers, str) else ""
    title = f"{r['name']} ({tick}) bankruptcy and accounting risk" if tick else f"{r['name']} bankruptcy and accounting risk"
    dead = r.status == "inactive"
    recent = [ev for ev in evs.itertuples() if pd.Timestamp(ev.filed) > pd.Timestamp(r.available_date) - pd.Timedelta(days=730)
              and pd.Timestamp(ev.filed) <= pd.Timestamp(r.available_date) and ev.event in RED_FLAG_EVENTS]
    flags = red_flags(r, recent)
    later = evs[(pd.to_datetime(evs["filed"]) > pd.Timestamp(r.available_date)) & evs["event"].isin(["bankruptcy", "non_reliance"])]
    accn = accn_map.get((r.cik, pd.Timestamp(r.period_end)), "")
    ind = r.sic_description if isinstance(r.sic_description, str) else ""
    ind_html = f'<a href="../industry/{IND_SLUGS[ind]}.html">{e(ind)}</a>' if ind in IND_SLUGS else e(ind)
    parts = [f'<section><div class="label">{ind_html} · CIK {r.cik}'
             f'{" · " + e(r.tickers) if isinstance(r.tickers, str) else ""}</div><h1>{e(r["name"])}</h1>']
    if isinstance(r.former_names, str) and r.former_names:
        parts.append(f'<p class="dim">Formerly: {e(r.former_names)}</p>')
    if dead:
        parts.append(f'<p class="banner">This company stopped filing annual reports. Its last 10-K was filed on {pd.Timestamp(r.last_10k).date()}. '
                     'The scores below are from that last report.</p>')
    parts.append('</section>')
    parts.append(watch_box(int(r.cik), ALERT_COUNT.get(r.cik, 0)))
    bw, bc = band(r.bankruptcy_pctile)
    rw, rc = band(r.restatement_pctile)
    parts.append(f"""<section><div class="label">From the 10-K filed {pd.Timestamp(r.available_date).date()}
    (fiscal year ended {pd.Timestamp(r.period_end).date()})</div>
    <div class="grid3">
      <div class="stat"><span class="label">Bankruptcy risk, next 2 years</span><span class="v">{r.bankruptcy_risk*100:.1f}%</span>
        <span class="read" style="--c:var({bc})">{bw}</span> <span class="dim">· {pct_text(r.bankruptcy_pctile)}</span></div>
      {q_stat(r)}
      <div class="stat"><span class="label">Restatement risk, next 2 years</span><span class="v">{"n/a" if isnan(r.restatement_risk) else f"{r.restatement_risk*100:.1f}%"}</span>
        <span class="read" style="--c:var({rc})">{rw}</span> <span class="dim">· {pct_text(r.restatement_pctile)}</span></div>
      <div class="stat"><span class="label">Size</span><span class="v">{money(r.revenue)}</span>
        <span class="dim">revenue · {money(r.public_float)} public float</span></div>
    </div>
    <div class="tbl"><table><thead><tr><th>Classic score</th><th class="n">Value</th><th>Reading</th><th>Rule</th></tr></thead><tbody>
      <tr><td>Altman Z-Score</td><td class="n">{num(r.z_score)}</td><td>{zone_read(r.z_zone)}</td><td class="dim">Distress below 1.8, safe above 3.0</td></tr>
      <tr><td>Piotroski F-Score</td><td class="n">{"n/a" if isnan(r.f_score) else f"{r.f_score:.0f} / 9"}</td><td>{f_read(r.f_score)}</td><td class="dim">0-3 weak, 7-9 strong</td></tr>
      <tr><td>Beneish M-Score</td><td class="n">{num(r.m_score)}</td><td>{m_read(r.m_score)}</td><td class="dim">Above -1.78 suggests manipulation</td></tr>
    </tbody></table></div></section>""")
    if flags:
        items = "".join(f'<li><span class="chip" style="--c:var({c});--cb:var({c}-bg)">{e(k)}</span><span>{e(t)}</span></li>' for k, c, t in flags)
        parts.append(f'<section><h2>What stands out</h2><ul class="flags">{items}</ul></section>')
    else:
        parts.append('<section><h2>What stands out</h2><p class="dim">None of our warning rules fired on the latest filing.</p></section>')
    parts.append(why_section(r))
    parts.append(aaer_section(r.cik))
    if len(later):
        lines = "".join(f"<li>{EVENT_WORDS[x.event]} on {pd.Timestamp(x.filed).date()}.</li>" for x in later.itertuples())
        parts.append(f'<section><h2>What happened after this filing</h2><ul>{lines}</ul></section>')
    hh = h[pd.to_datetime(h["available_date"]) >= pd.Timestamp("2016-01-01")]
    parts.append(f'<section><h2>Risk over time</h2>{chart(hh, evs)}')
    rows = "".join(
        f'<tr><td class="d">{pd.Timestamp(x.available_date).date()}</td><td class="d">{pd.Timestamp(x.period_end).date()}</td>'
        f'<td class="n">{money(x.revenue)}</td><td class="n">{money(x.net_income)}</td><td class="n">{money(x.cfo)}</td>'
        f'<td class="n">{num(x.z_score)}</td><td class="n">{"" if isnan(x.f_score) else f"{x.f_score:.0f}"}</td>'
        f'<td class="n">{num(x.m_score)}</td><td>{reading(x.bankruptcy_pctile)}</td></tr>'
        for x in h.sort_values("period_end", ascending=False).itertuples())
    parts.append(f"""<div class="tbl"><table><thead><tr><th>10-K filed</th><th>Year ended</th><th class="n">Revenue</th>
    <th class="n">Net income</th><th class="n">Operating cash</th><th class="n">Z</th><th class="n">F</th><th class="n">M</th>
    <th>Bankruptcy risk</th></tr></thead><tbody>{rows}</tbody></table></div>
    <p class="note">Figures are as first reported in each year's original 10-K, so they show what investors could see at the time.
    Source: SEC EDGAR XBRL. Latest filing: accession <span class="mono">{e(accn)}</span>.
    Data as of {as_of}. Research, not investment advice.</p></section>""")
    return page(e(title), "".join(parts), e(f"Faultline risk scores for {r['name']}: bankruptcy and accounting risk from SEC filings."), root="../")


def zone_read(z):
    m = {"safe": ("Safe", "--safe"), "gray": ("Gray zone", "--watch"), "distress": ("Distress", "--risk")}
    w, c = m.get(z, ("n/a", "--ink-2"))
    return f'<span class="read" style="--c:var({c})">{w}</span>'


def f_read(f):
    if isnan(f):
        return '<span class="read">n/a</span>'
    w, c = ("Strong", "--safe") if f >= 7 else ("Weak", "--risk") if f <= 3 else ("Neutral", "--watch")
    return f'<span class="read" style="--c:var({c})">{w}</span>'


def m_read(m):
    if isnan(m):
        return '<span class="read">n/a</span>'
    w, c = ("Flagged", "--risk") if m > -1.78 else ("Not flagged", "--safe")
    return f'<span class="read" style="--c:var({c})">{w}</span>'


# ---------- other pages ----------
SEARCH_JS = """<script>
(()=>{const box=document.getElementById('q'),out=document.getElementById('res');let data=[],loading=null;
// load the company list (1-2 MB) only when someone starts searching, not on every page view
const load=()=>loading||(loading=(async()=>{try{data=await (await fetch('ROOTdata/companies.json')).json()}catch(e){}
try{data=data.concat(await (await fetch('ROOTdata/banks.json')).json())}catch(e){}})());
box.addEventListener('focus',load,{once:true});
box.addEventListener('input',async()=>{await load();const q=box.value.trim().toLowerCase();out.innerHTML='';if(q.length<2){out.hidden=true;return}
const hits=data.filter(c=>c.t.toLowerCase()===q||c.t.toLowerCase().split(' | ').includes(q)||c.n.toLowerCase().includes(q)||(c.f||'').toLowerCase().includes(q)).slice(0,12);
out.hidden=!hits.length;for(const c of hits){const a=document.createElement('a');a.href='ROOTc/'+c.c+'.html';
a.innerHTML='<span></span><span class="dim"></span>';a.children[0].textContent=c.n+(c.t?' ('+c.t.split(' | ')[0]+')':'');
a.children[1].textContent=c.s==='inactive'?'stopped filing':'';out.appendChild(a)}});})();
</script>"""


def short(s, n=34):
    """Cut a long label at a word, with an ellipsis; the full text goes in a tooltip."""
    s = txt(s)
    if len(s) <= n:
        return e(s)
    cut = s.split(" (")[0].rstrip(", ")          # drop "(No Diagnostic ...)"-style asides first
    cut = cut if len(cut) <= n else cut[:n].rsplit(" ", 1)[0].rstrip(",&- ")
    return f'<span title="{e(s)}">{e(cut)}…</span>'


def ticker(t):
    t = (t or "").split(" | ")[0] if isinstance(t, str) else ""
    return e(t) if t else '<span class="dim" title="Not in SEC\'s current ticker list, usually because the stock was delisted">none</span>'


def table_rows(df, cols_fn):
    return "".join(cols_fn(r) for r in df.itertuples())


def home(latest, events, results, as_of):
    tr = results["composite"]
    abl = results["ablation"]
    top10 = abl["4. + 10-K text signals (full)"]["caught_if_flag_top"]["top_10pct"]
    alt10 = abl["altman_z (lowest first)"]["caught_if_flag_top"]["top_10pct"]
    recent = latest[pd.to_datetime(latest["available_date"]) >= pd.Timestamp(as_of) - pd.Timedelta(days=400)]
    bk_all = events[events["event"] == "bankruptcy"].groupby("cik")["filed"].max()
    already = recent["cik"].map(bk_all)
    already = pd.to_datetime(already) >= pd.to_datetime(recent["available_date"])
    n_since = int(already[recent["bankruptcy_risk"].rank(ascending=False) <= 40].sum())
    top = recent[~already].sort_values("bankruptcy_risk", ascending=False).head(40)
    rows = table_rows(top, lambda r: (
        f'<tr><td><a href="c/{r.cik}.html">{e(r.name)}</a></td><td class="mono">{ticker(r.tickers)}</td>'
        f'<td class="dim">{short(r.sic_description)}</td><td class="d">{pd.Timestamp(r.available_date).date()}</td>'
        f'<td class="n">{money(r.revenue)}</td><td class="n">{r.bankruptcy_risk*100:.1f}%</td><td class="n">{num(r.z_score)}</td></tr>'))
    # recent bankruptcies: what did the out-of-sample score say 12-24 months before?
    bk = case_starts(events)
    bk = bk[bk["filed"] >= pd.Timestamp(as_of) - pd.Timedelta(days=730)].sort_values("filed").drop_duplicates("cik")
    seen = []
    for ev in bk.itertuples():
        h = HIST.get(ev.cik)
        if h is None:
            continue
        h = h.dropna(subset=["bankruptcy_pctile"])      # some years have only a restatement score
        w = h[(pd.to_datetime(h["available_date"]) <= pd.Timestamp(ev.filed) - pd.Timedelta(days=365)) &
              (pd.to_datetime(h["available_date"]) >= pd.Timestamp(ev.filed) - pd.Timedelta(days=730))]
        if len(w):
            x = w.iloc[-1]
            seen.append((ev.cik, NAMES.get(ev.cik, ""), pd.Timestamp(ev.filed).date(), x.available_date, x.bankruptcy_pctile))
    seen_rows = "".join(f'<tr><td><a href="c/{c}.html">{e(n)}</a></td><td class="d">{f}</td><td class="d">{pd.Timestamp(a).date()}</td>'
                        f'<td class="n">{min(int(p*100), 99)}</td><td>{reading(p)}</td></tr>' for c, n, f, a, p in seen)
    flagged = sum(p >= 0.8 for *_, p in seen)
    body = f"""<section><div class="label">Bankruptcy and accounting risk for {len(latest):,} US public companies</div>
<h1>Warnings from SEC filings, <span class="hl">tested against what actually happened.</span></h1>
<p class="dim">Faultline reads every annual report filed with the SEC since 2009, including companies that later went bankrupt,
scores each one, and checks the scores against real bankruptcies and restatements.</p>
<div class="search"><input id="q" type="search" placeholder="Search a company or ticker, e.g. Apple or AAPL" aria-label="Search companies" autocomplete="off">
<div id="res" class="results" hidden></div></div></section>
<section><h2>Track record</h2><div class="grid3">
<div class="stat"><span class="v">{top10*100:.0f}%</span>of companies that went bankrupt within two years of a filing were already in Faultline's riskiest 10%. Altman Z-Score's riskiest 10% held {alt10*100:.0f}%.</div>
<div class="stat"><span class="v">{tr['faultline_auc']:.2f}</span>ranking accuracy (AUC) for bankruptcy, against {tr['altman']['auc']:.2f} for Altman Z. 0.5 is a coin flip.</div>
<div class="stat"><span class="v">{tr['bankruptcies']}</span>bankruptcies in the test, across {tr['company_years']:,} company-years from {tr['test_years']}. The model never saw the years it was tested on.</div>
</div><p>Accounting risk is scored too: for restatements (8-K Item 4.02 notices), Faultline's ranking accuracy is
{results["restatement"]["faultline_auc"]:.2f} against {results["restatement"]["beneish"]["auc"]:.2f} for the Beneish M-Score.
Restatements are much harder to predict than bankruptcies; <a href="track-record.html#restatements">see the results</a>.</p>
<p class="note"><a href="track-record.html">Full results and method</a>. Counted as a bankruptcy: a company's 8-K Item 1.03 filing within 24 months.</p></section>
<section><h2>Recent bankruptcies: did Faultline see them coming?</h2>
<p class="dim">Every company that filed for bankruptcy in the last two years and had a score 12 to 24 months earlier. Misses are included.
{flagged} of {len(seen)} were in the riskiest 20% (percentile 80 or higher).</p>
<div class="tbl"><table><thead><tr><th>Company</th><th>Bankruptcy filed</th><th>Score from 10-K filed</th><th class="n">Risk percentile</th><th>Reading</th></tr></thead>
<tbody>{seen_rows}</tbody></table></div></section>
<section><h2>Highest bankruptcy risk now</h2><p class="dim">Companies whose latest 10-K was filed in the past 13 months, ranked by Faultline's bankruptcy risk.</p>
<div class="tbl"><table><thead><tr><th>Company</th><th>Ticker</th><th>Industry</th><th>10-K filed</th><th class="n">Revenue</th>
<th class="n">Bankruptcy chance, 2 yrs</th><th class="n">Altman Z</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="note">Bankruptcy chance, 2 yrs: the model's estimated chance that the company files for bankruptcy (8-K Item 1.03) within two years
of this 10-K. Readings on company pages compare each filing with all filings of the past year: <b>High</b> is the riskiest 5%,
<b>Elevated</b> the next 15% (riskiest 20%), <b>Normal</b> everything else.
{f"{n_since} companies that would rank here have already filed for bankruptcy since their last 10-K, so they are left out; they are on the <a href='receipts.html'>Receipts</a> page." if n_since else ""}</p>
<p class="note">A high score is a reason to read the filings closely, not a prediction that any single company will fail. Data as of {as_of}.</p></section>
{SEARCH_JS.replace("ROOT", "")}"""
    return page("Faultline: bankruptcy and accounting risk from SEC filings", body,
                "Free bankruptcy and accounting-risk scores for US public companies, tested against real outcomes.", active="index.html")


SCREENER_JS = """<script>
(async()=>{const data=await (await fetch('data/companies.json')).json();
const sec=document.getElementById('sector'),st=document.getElementById('status'),minr=document.getElementById('minrev'),q=document.getElementById('f'),
tb=document.getElementById('tb'),cnt=document.getElementById('cnt');let key='b',dir=-1;
[...new Set(data.map(c=>c.i).filter(Boolean))].sort().forEach(s=>{const o=document.createElement('option');o.value=s;o.textContent=s;sec.appendChild(o)});
const fmt=(v,d=2)=>v==null?'':v.toFixed(d), money=v=>v==null?'':(Math.abs(v)>=1e9?'$'+(v/1e9).toFixed(1)+'B':'$'+(v/1e6).toFixed(1)+'M');
function rows(){const s=sec.value,t=st.value,m=+minr.value*1e6,qq=q.value.toLowerCase();
return data.filter(c=>(!s||c.i===s)&&(!t||c.s===t)&&(c.r||0)>=m&&(!qq||c.n.toLowerCase().includes(qq)||c.t.toLowerCase().includes(qq)))
.sort((a,b)=>((a[key]??-1e18)-(b[key]??-1e18))*dir)}
function draw(){const r=rows();cnt.textContent=r.length.toLocaleString()+' companies';tb.innerHTML='';
for(const c of r.slice(0,300)){const tr=document.createElement('tr');
tr.innerHTML=`<td><a href="c/${c.c}.html"></a></td><td class="mono"></td><td class="dim ind"></td><td class="n">${money(c.r)}</td>
<td class="n">${c.b==null?'':(c.b*100).toFixed(1)+'%'}</td><td class="n">${c.bp==null?'':Math.round(c.bp*100)}</td>
<td class="n">${c.rr==null?'':(c.rr*100).toFixed(1)+'%'}</td><td class="n">${fmt(c.z)}</td><td class="n">${c.fs==null?'':c.fs}</td><td class="n">${fmt(c.m)}</td><td class="d">${c.d}</td>`;
tr.children[0].firstChild.textContent=c.n;tr.children[1].textContent=c.t.split(' | ')[0];tr.children[2].textContent=c.i||'';tr.children[2].title=c.i||'';tb.appendChild(tr)}}
document.querySelectorAll('th.sort').forEach(th=>th.addEventListener('click',()=>{dir=key===th.dataset.k?-dir:-1;key=th.dataset.k;draw()}));
[sec,st,minr,q].forEach(x=>x.addEventListener('input',draw));
document.getElementById('csv').addEventListener('click',()=>{const r=rows(),h='cik,name,ticker,industry,revenue,bankruptcy_risk,bankruptcy_pctile,restatement_risk,altman_z,piotroski_f,beneish_m,filed\\n';
const body=r.map(c=>[c.c,'"'+c.n.replace(/"/g,'""')+'"',c.t.split(' | ')[0],'"'+(c.i||'')+'"',c.r??'',c.b??'',c.bp??'',c.rr??'',c.z??'',c.fs??'',c.m??'',c.d].join(',')).join('\\n');
const u=URL.createObjectURL(new Blob([h+body],{type:'text/csv'}));const a=document.createElement('a');a.href=u;a.download='faultline-screener.csv';a.click()});
draw()})();</script>"""


def screener():
    body = """<section><h1>Screener</h1><p class="dim">Every scored company, using each one's latest 10-K. Click a column to sort. Shows the first 300 matches.
Or <a href="industry/index.html">browse by industry</a>, see the <a href="banks/index.html">bank stress check</a>, or download everything from the <a href="api/index.html">free data API</a>.</p>
<div class="filters"><label>Name or ticker<input id="f" type="search"></label>
<label>Industry<select id="sector"><option value="">All</option></select></label>
<label>Status<select id="status"><option value="">All</option><option value="active" selected>Still filing</option><option value="inactive">Stopped filing</option></select></label>
<label>Min revenue ($M)<input id="minrev" type="number" value="0" min="0" step="50" style="width:110px"></label>
<button id="csv" type="button">Download CSV</button><span id="cnt" class="dim">Loading 7,000+ companies…</span></div>
<div class="tbl"><table><thead><tr><th>Company</th><th>Ticker</th><th>Industry</th><th class="n sort" data-k="r">Revenue</th>
<th class="n sort" data-k="b">Bankruptcy risk</th><th class="n sort" data-k="bp">Pctile</th><th class="n sort" data-k="rr">Restatement risk</th>
<th class="n sort" data-k="z">Altman Z</th><th class="n sort" data-k="fs">F</th><th class="n sort" data-k="m">Beneish M</th><th>10-K filed</th></tr></thead>
<tbody id="tb"></tbody></table></div></section>""" + SCREENER_JS
    return page("Screener · Faultline", body, "Filter every scored US public company by bankruptcy risk, accounting risk, industry and size.", active="screener.html")


def track_record(results):
    c, a, rs, tr, de = results["composite"], results["ablation"], results["restatement"], results["classic"], results["distress"]
    fr = results["fraud"]
    bk = results["banks"]
    tt = results["text"]
    qr = results["quarterly"]
    rt = results["returns"]["main_dark_minus_50"]
    names = {"faultline_riskiest_10pct": "Faultline riskiest 10%", "faultline_10_to_20pct": "Faultline next 10%",
             "faultline_safest_50pct": "Faultline safest 50%", "altman_distress": "Altman distress zone", "altman_safe": "Altman safe zone"}
    ret_rows = "".join(f'<tr><td>{v}</td><td class="n">{rt[k]["n"]:,}</td><td class="n">{rt[k]["median"]*100:+.1f}%</td>'
                       f'<td class="n">{rt[k]["share_lost_half"]*100:.0f}%</td><td class="n">{rt[k]["share_wiped_out"]*100:.1f}%</td></tr>' for k, v in names.items())
    ab = "".join(f'<tr><td>{e(k)}</td><td class="n">{v["auc_same_rows_as_altman"]:.3f}</td>'
                 + "".join(f'<td class="n">{x*100:.0f}%</td>' for x in v["caught_if_flag_top"].values()) + "</tr>"
                 for k, v in a.items() if "auc_same_rows_as_altman" in v)
    bench = {"altman_z (lowest first)": "Altman Z-Score (1968)", "ohlson_o (highest first)": "Ohlson O-Score (1980)",
             "zmijewski (highest first)": "Zmijewski score (1984)"}
    ab += "".join(f'<tr><td>{v}</td><td class="n">{a[k]["auc"]:.3f}</td>' + "".join(f'<td class="n">{x*100:.0f}%</td>' for x in a[k]["caught_if_flag_top"].values()) + "</tr>"
                  for k, v in bench.items())
    cl = "".join(f'<tr><td>{e(k.replace("__", ", ").replace("_", " "))}</td><td class="n">{v["events_in_period"]:,} ({v["events_with_score"]:,})</td>'
                 f'<td class="n">{v["hit_rate"]*100:.1f}%</td><td class="n">{v["alarm_rate"]*100:.1f}%</td><td class="n">{v["lift"]:.1f}x</td></tr>'
                 for k, v in tr.items())
    body = f"""<section><h1>Track record</h1><p class="dim">Full write-up: <a href="Faultline-paper.pdf">research paper (PDF)</a>. Stories behind the numbers:
<a href="research/index.html">case studies</a> (Sears, Bed Bath &amp; Beyond, GE, Kraft Heinz, SVB) and <a href="receipts.html">Receipts</a>.</p><p>Every number here comes from a test where the model was trained only on years whose
outcomes were already known, then scored years it had never seen ({c['test_years']}). Companies that later failed or stopped filing
are included. Banks, insurers and other financial companies are left out because these scores were not built for them.</p>
<p class="dim">The models are retrained every week on refreshed SEC data, so these figures can move by a point or two. The research paper reports a fixed
snapshot from November 2026.</p></section>
<section><h2>Bankruptcy within two years</h2><p class="dim">{c['company_years']:,} company-years with an Altman score, {c['bankruptcies']} followed by a bankruptcy filing.</p>
<div class="tbl"><table><thead><tr><th>Model</th><th class="n">AUC</th><th class="n">Caught in top 5%</th><th class="n">Top 10%</th><th class="n">Top 20%</th></tr></thead><tbody>{ab}</tbody></table></div>
<p>At the same share of companies flagged as Altman's distress zone ({c['altman']['alarm_rate']*100:.0f}%), Faultline caught
{c['faultline_same_alarm_rate']['hit_rate']*100:.1f}% of bankruptcies against Altman's {c['altman']['hit_rate']*100:.1f}%.
To catch as many as Altman, Faultline needed to flag {c['faultline_same_hit_rate']['alarm_rate']*100:.0f}% of companies instead of {c['altman']['alarm_rate']*100:.0f}%.</p>
<p>Adding auditor changes and late filings barely moved the result. Those events do carry warning signs on their own, but the financial statements already contain most of that information.</p></section>
<section id="restatements"><h2>Restatements within two years</h2><p class="dim">A restatement here is an 8-K Item 4.02 notice telling investors not to rely on past financial statements.
{rs['company_years_with_beneish']:,} company-years with a Beneish score, {rs['restatements']} followed by a restatement notice.</p>
<div class="tbl"><table><thead><tr><th>Model</th><th class="n">AUC</th><th class="n">Caught in top 5%</th><th class="n">Top 10%</th><th class="n">Top 20%</th></tr></thead><tbody>
<tr><td>Faultline restatement model</td><td class="n">{rs['faultline_auc']:.3f}</td>{"".join(f'<td class="n">{x*100:.0f}%</td>' for x in rs['faultline_caught_if_flag_top'].values())}</tr>
<tr><td>Beneish M-Score</td><td class="n">{rs['beneish']['auc']:.3f}</td>{"".join(f'<td class="n">{x*100:.0f}%</td>' for x in rs['beneish']['caught_if_flag_top'].values())}</tr>
</tbody></table></div><p>Restatements are much harder to see coming than bankruptcies. Beneish's ranking was close to a coin flip in these years.</p></section>
<section><h2>The classic scores on their own</h2><p class="dim">Hit rate: share of events where the latest score before it was flagged. Alarm rate: share of all company-years flagged.</p>
<div class="tbl"><table><thead><tr><th>Test</th><th class="n">Events (with a score)</th><th class="n">Hit rate</th><th class="n">Alarm rate</th><th class="n">Lift</th></tr></thead><tbody>{cl}</tbody></table></div></section>
<section><h2>What happened to the stock</h2><p class="dim">Free prices for companies that no longer trade are not available, so this uses the market value of outside shareholders' stock reported on each 10-K cover page. The change is measured over a year that starts after the score was public. Bankruptcies count as -100%, companies that stopped filing without being bought as -50%, and buyouts are left out. Companies worth at least $10 million, filings from 2016 to 2022.</p><div class="tbl"><table><thead><tr><th>Group</th><th class="n">Company-years</th><th class="n">Median change</th><th class="n">Lost half or more</th><th class="n">Wiped out</th></tr></thead><tbody>{ret_rows}</tbody></table></div><p>The typical flagged company lost value, and flagged companies were about three times as likely to lose half of it. The average was not lower, because a few flagged stocks rose enormously and new share issues raise market value. This is an approximation, not a trading test.</p></section>
<section><h2>Quarterly updates</h2><p>A 10-K comes once a year; a 10-Q comes every quarter. At each of {qr['rows']:,} 10-Q filing dates
({qr['test_years']}), a model fed the 10-Q's balance sheet and trailing-twelve-month results ranked bankruptcies within two years with an
AUC of {qr['fresh_10q']['auc']:.3f}, against {qr['last_10k']['auc']:.3f} for the score from the last 10-K. Its riskiest 10% held
{qr['fresh_10q']['top10']*100:.0f}% of them, against {qr['last_10k']['top10']*100:.0f}%. The gain grows as the 10-K gets older
({qr['by_10k_age']['over 8 months']['fresh_10q_auc']:.2f} vs {qr['by_10k_age']['over 8 months']['last_10k_auc']:.2f} when it is more than eight months old).
Of {qr['lead_time']['companies_bankrupt']} companies that went bankrupt, the 10-Q model placed {qr['lead_time']['fresh_10q']['companies_warned']} in the riskiest
10% at some point, against {qr['lead_time']['last_10k']['companies_warned']}, a median of {qr['lead_time']['fresh_10q']['median_days_before_bankruptcy']:.0f} days before
the filing against {qr['lead_time']['last_10k']['median_days_before_bankruptcy']:.0f}. Company pages show the 10-Q update when it is newer than the 10-K.</p></section>
<section><h2>Accounting fraud</h2><p>The SEC names companies in Accounting and Auditing Enforcement Releases,
usually years after the fact (a median of six years after the first misstated year). The test covers {fr['real_time']['fraud_companies']} companies'
cases, {fr['real_time']['fraud_company_years']} misstated company-years ({fr['test_fiscal_years']}). A model that only knew the cases
announced so far reached an AUC of {fr['real_time']['faultline_auc']:.2f} and its riskiest 10% held {fr['real_time']['faultline_top10']*100:.0f}%
of fraud years. On the company-years that also have a Beneish M-Score, the model ranked no better than Beneish
(AUC {fr['real_time']['beneish']['faultline_auc_same_rows']:.2f} vs {fr['real_time']['beneish']['auc']:.2f}).
With hindsight (every case known today) the model reached {fr['hindsight_cv']['faultline_auc']:.2f}. That is too weak to label named
companies, so company pages list SEC cases as facts and show no fraud score.</p></section>
<section><h2>The tone of the 10-K</h2><p>Does the way a 10-K is written add warning signal? Using the Loughran-McDonald finance word
lists (research summaries of every 10-K, 1993-2025), the share of negative, uncertain, litigious and other words, length, complexity and
how they changed from last year were added to the same walk-forward models. Bankruptcy: AUC {tt['bankruptcy']['numbers_auc']:.3f} without them,
{tt['bankruptcy']['numbers_plus_text_auc']:.3f} with them. Restatements: {tt['restatement']['numbers_auc']:.3f} vs {tt['restatement']['numbers_plus_text_auc']:.3f}.
SEC fraud cases: {tt['fraud']['numbers_auc']:.3f} vs {tt['fraud']['numbers_plus_text_auc']:.3f}. Tone alone carries some signal (negative words rank
bankruptcies at {tt['bankruptcy']['single_feature_auc']['t_neg']:.2f}), but the numbers already contain it. The word lists are licensed for research, so
the live scores don't use them.</p></section>
<section id="banks"><h2>Banks</h2><p>Banks are scored separately, from their quarterly FDIC call reports, with a stress index fixed
before testing: the average of five percentiles (Texas ratio, held-to-maturity bond losses vs. equity, tangible capital, return on
assets, uninsured deposit share). Tested on {bk['all_12m']['bank_quarters']:,} bank reports since 2006 and {bk['all_12m']['banks_failed']} bank failures,
with each report counted only after it was public:</p>
<div class="tbl"><table><thead><tr><th>Failure within 12 months</th><th>AUC</th></tr></thead><tbody>
<tr><td><b>Bank Stress Index (all five)</b></td><td class="n">{bk['all_12m']['index_auc']:.2f}</td></tr>
{"".join(f"<tr><td>{BANK_LABELS[r]} alone</td><td class='n'>{v:.2f}</td></tr>" for r, v in bk['all_12m']['ratio_auc'].items())}
</tbody></table></div>
<p>The most stressed 10% of reports held {bk['all_12m']['index_top10']*100:.0f}% of the reports followed by a failure within a year. At their last
report before closing, {bk['failed_banks_last_report']['in_riskiest_10pct']} of {bk['failed_banks_last_report']['banks']} failed banks were in the most stressed 10%.
The Texas ratio alone ranks better overall ({bk['all_12m']['ratio_auc']['texas']:.2f}), because most failures (2008-2011) came from bad loans. But it missed
the 2023 failures: Silicon Valley Bank, Signature Bank and First Republic had almost no bad loans and ranked near the middle on it, while
the index put all three in the most stressed 12% because of their bond losses and uninsured deposits. Bond losses and uninsured deposits
did not predict earlier failures (AUC below 0.5): they matter for runs, which were rare before 2023. The index keeps them on purpose.
For banks over $10 billion since 2012, the index reached an AUC of {bk['since_2012']['by_size']['over $10B']['index_auc']:.2f} and the Texas ratio
alone {bk['since_2012']['by_size']['over $10B']['texas_auc']:.2f}, worse than a coin flip, because the large failures of that period were runs, not bad loans.</p>
<p><b>Why bank pages show no single ranking.</b> Ranked against all banks, big healthy banks land near the top just for being big
(the typical bank over $10 billion sits at the 82nd percentile). Ranked against banks of similar size (an AUC of {bk['all_12m']['peer_index_auc']:.2f}),
Silicon Valley Bank, Signature and First Republic fall to the 54th-65th percentile, because many large banks had bond losses and uninsured
deposits in late 2022. Neither version is fair to print next to a named bank, and a wrong alarm about a bank can itself start a run, so
bank pages show the five checks as facts, with classic warning lines, and the combined index stays a research result.
<a href="banks/index.html">Bank stress check for every SEC-filing bank</a>.</p></section>
<section><h2>A wider definition of failure</h2><p>Small companies often stop filing instead of filing for bankruptcy. Counting a company as failed if it filed for bankruptcy or stopped filing without being bought gives {de['distress_exits']:,} events in the test years. Faultline ranked them with an AUC of {de['faultline_auc']:.2f}, against {de['altman_auc']:.2f} for Altman Z.</p></section>
<section><h2>Limits</h2><p>Only formal bankruptcy filings count, so distressed sales and out-of-court restructurings are scored as misses.
Companies that simply stop filing are not counted either way. About 40% of bankrupt companies had no score in the warning window,
usually because they stopped filing or left out a needed number. Results come from one model setting that has not been tuned.</p></section>"""
    return page("Track record · Faultline", body, "How often Faultline's scores flagged bankruptcies and restatements in advance, tested out of sample.", active="track-record.html")


def new_filings(latest, as_of):
    """10-Ks filed in the last 30 days, plus the biggest jumps in risk vs each company's previous report."""
    cut = pd.Timestamp(as_of) - pd.Timedelta(days=30)
    recent = latest[pd.to_datetime(latest["available_date"]) >= cut].copy()
    def prev_pct(r):
        h = HIST[r.cik]
        h = h[pd.to_datetime(h["available_date"]) < pd.Timestamp(r.available_date)].dropna(subset=["bankruptcy_pctile"])
        return h["bankruptcy_pctile"].iloc[-1] if len(h) else float("nan")
    recent["prev"] = [prev_pct(r) for r in recent.itertuples()]
    recent["jump"] = recent["bankruptcy_pctile"] - recent["prev"]
    def row(r):
        tick = r.tickers.split(" | ")[0] if isinstance(r.tickers, str) else ""
        chg = "" if isnan(r.jump) else f"{r.jump*100:+.0f}"
        return (f'<tr><td class="d">{pd.Timestamp(r.available_date).date()}</td><td><a href="c/{r.cik}.html">{e(r.name)}</a></td>'
                f'<td class="mono">{e(tick)}</td><td class="n">{money(r.revenue)}</td><td class="n">{r.bankruptcy_pctile*100:.0f}</td>'
                f'<td class="n">{chg}</td><td>{reading(r.bankruptcy_pctile)}</td></tr>')
    head = ('<thead><tr><th>10-K filed</th><th>Company</th><th>Ticker</th><th class="n">Revenue</th><th class="n">Risk percentile</th>'
            '<th class="n">Change vs last report</th><th>Reading</th></tr></thead>')
    jumps = recent.dropna(subset=["jump"]).sort_values("jump", ascending=False).head(15)
    allrows = recent.sort_values(["available_date", "bankruptcy_pctile"], ascending=[False, False])
    body = f"""<section><h1>New filings</h1><p class="dim">Every annual report filed in the 30 days before {as_of}, scored the day the data
was updated. Risk percentile compares each company with all 10-Ks filed in the 365 days up to it; change is in percentile points
against the company's previous 10-K.</p></section>
<section><h2>Biggest increases in risk</h2>{'<div class="tbl"><table>' + head + '<tbody>' + "".join(row(r) for r in jumps.itertuples()) + '</tbody></table></div>' if len(jumps) else '<p class="dim">No company with an earlier report filed in this window.</p>'}</section>
<section><h2>All {len(allrows):,} filings</h2><div class="tbl"><table>{head}<tbody>{"".join(row(r) for r in allrows.itertuples())}</tbody></table></div>
<p class="note">Research, not investment advice. Updated weekly from SEC EDGAR.</p></section>"""
    return page("New filings · Faultline", body, "The latest 10-K filings scored for bankruptcy risk, and the biggest jumps in risk.", active="new.html")


def methodology():
    body = """<section><h1>Methodology</h1>
<h2>Data</h2><p>All numbers come from the SEC's free EDGAR XBRL data: about 39 million reported values from 15,686 companies that filed an
annual report since 2009, including 10,349 that later stopped filing. A list of only today's companies would hide every failure, which
makes any warning score look worse than it is.</p>
<h2>Point in time</h2><p>Each year's numbers are taken from that year's original 10-K, dated by the day it was filed. Later corrections
are kept separately and never used in tests. A number that first appeared in a later filing is left out of that year.</p>
<h2>Cleaning</h2><p>Companies tag the same item in different ways. Faultline maps 21 items to their XBRL tags. When one filing reports two
different revenue figures, it keeps the one where revenue minus cost of goods equals gross profit. Five companies were checked by hand
against their 10-Ks (Apple, Sears, General Mills, SVB, Conagra), and all matched.</p>
<h2>Checking the outcomes</h2><p>Bankruptcies come from 8-K filings tagged Item 1.03, but filers sometimes tag the wrong item. Faultline
reads the text of every bankruptcy-tagged 8-K and drops the ones that never mention a bankruptcy (for example, a 2011 Duke Energy 8-K),
the ones where only a subsidiary or parent filed (FirstEnergy, 2018), and the ones about leaving a bankruptcy that began before 2009. It
adds real bankruptcies that were announced another way, such as Toys R Us. <a href="receipts.html">Receipts</a> lists every recent bankruptcy and what the score said before it.</p>
<h2>Percentiles</h2><p>"Riskier than X% of filers" compares a filing only with the filings made in the 365 days before it, never with
later ones, so the comparison uses only what was public at the time.</p>
<h2 id="banks">Banks</h2><p>The company scores don't fit banks (deposits are debts by design), so banks get five checks from the quarterly
call reports every US bank files with the FDIC, treated as public 60 days after the quarter ends: the Texas ratio (bad loans and foreclosed
property vs. tangible equity plus loan-loss reserves), held-to-maturity bond losses vs. tangible equity, tangible capital, return on assets,
and uninsured deposits as a share of deposits. Each SEC-filing bank holding company is linked to its banks by FDIC's holding-company name,
checked by state. The checks were tested on every US bank failure since 2006; the results and why pages show no single combined ranking
are on the <a href="track-record.html#banks">track record</a>.</p>
<h2>Classic scores</h2><p>Altman Z-Score (1968) uses five ratios to measure bankruptcy risk; market value comes from the public float
on the 10-K cover page. Z'' (1995) swaps market value for book equity. Piotroski F-Score (2000) counts nine pass/fail health tests.
Beneish M-Score (1999) combines eight ratios that tend to move before earnings manipulation is found.</p>
<h2>Faultline models</h2><p>Two gradient-boosted tree models read 46 values per company-year: every part of the classic scores, size,
profitability, debt, growth, how long the 10-K took to file, recent auditor changes, late filings and amendments, and whether the
10-K uses five warning phrases (found with SEC's full-text search). The phrases did not improve the models, but they are shown on company pages. One predicts a
bankruptcy filing (8-K Item 1.03) within two years, the other a restatement notice (8-K Item 4.02). For filings made in a given year,
each model is trained only on companies whose two-year outcome was known before that year started.</p>
<h2>Quarterly updates</h2><p>Between 10-Ks, each company's 10-Qs are scored too. A 10-Q's income statement covers only the year so far,
so Faultline builds trailing twelve months: this year so far, plus the last full year, minus the same part of last year, using only
numbers public on the 10-Q's filing date. Public float comes from the latest 10-K. A separate model is trained on 10-Q rows with the
same walk-forward rule.</p>
<h2 id="why">Why this score</h2><p>Each company page breaks its bankruptcy risk into ten areas: debt and financing, retained
earnings, profits, cash flow, short-term cash, sales, company size, accounting patterns, the classic scores, and warning signs in
filings. For each area, the same model that scored the filing scores it again with that area's values replaced by a typical
company's (the median of the years the model learned from). If the risk falls, the area was pushing it up. The areas overlap, so the
effects do not add up exactly. One result can look odd: larger companies sometimes get a size effect that raises risk. That is because
small companies in trouble usually stop filing instead of filing for bankruptcy, so most formal bankruptcy filings in the data come
from larger companies.</p>
<h2>What the scores are not</h2><p>A score is a ranking of how a company's filings compare with the filings of companies that later failed
or restated. It is not a forecast for any single company and not investment advice. Financial companies are not scored.</p>
<h2>Paper and code</h2><p>A write-up of the method and results is in the <a href="Faultline-paper.pdf">research paper (PDF)</a>. The full pipeline is open source on <a href="https://github.com/faultlinehq/faultlinehq.github.io">GitHub</a>.</p></section>"""
    return page("Methodology · Faultline", body, "How Faultline turns SEC filings into bankruptcy and accounting-risk scores.", active="methodology.html")


def about():
    body = """<section><h1>About</h1>
<p>Faultline is an independent research project by Mahir, a high school student, built with AI-assisted development.
It started as a question: do the famous accounting red-flag scores actually warn people before a company fails, when you test them
honestly with the companies that disappeared?</p>
<p>The data is public, the code is open, and the site costs nothing to run. It updates as companies file new reports.</p>
<p>Faultline is a publication for general information. It does not give personalized advice and is not investment advice.</p>
STATS</section>"""
    from src.web.style import GOATCOUNTER_CODE, STATS_PUBLIC
    stats = (f'<h2>Visitors</h2><p>Traffic is counted without cookies or personal data (GoatCounter), and the numbers are public: '
             f'<a href="https://{GOATCOUNTER_CODE}.goatcounter.com/">see the visitor dashboard</a>.</p>') if STATS_PUBLIC and GOATCOUNTER_CODE else ""
    return page("About · Faultline", body.replace("STATS", stats), "Who built Faultline and why.", active="about.html")


HIST: dict = {}
NAMES: dict = {}
IND_SLUGS: dict = {}   # SEC industry name -> industry page slug (src/web/industries.py)
BANK_PAGES: list = []  # CIKs of bank holding companies that got a bank page (src/web/banks.py)


def write_alerts(alerts, timeline, latest, as_of):
    """Alerts page, feeds (main + one per company) and the weekly digests (src/web/alerts.py)."""
    from src.web.style import SITE_URL, subscribe_box
    as_of = pd.Timestamp(as_of)
    (SITE / "alerts.html").write_text(alerts_page(alerts, as_of.date(), page))
    (SITE / "data" / "alerts.json").write_text(alerts_json(alerts, as_of))
    main = alerts[alerts["kind"].map(lambda k: KINDS_MAIN[k]) & (alerts["date"] >= as_of - pd.Timedelta(days=90))].head(300)
    (SITE / "feed.xml").write_text(atom("Faultline alerts", f"{SITE_URL}feed.xml", f"{SITE_URL}alerts.html", main, SITE_URL, as_of.date()))
    by = {k: g.head(50) for k, g in alerts.groupby("cik")}
    for r in latest.itertuples():
        g = by.get(r.cik, alerts.iloc[0:0])
        (SITE / "c" / f"{r.cik}.xml").write_text(atom(f"Faultline alerts: {r.name}", f"{SITE_URL}c/{r.cik}.xml",
                                                      f"{SITE_URL}c/{r.cik}.html", g, SITE_URL, as_of.date()))
    # weekly digests for the last 12 weeks (rebuilt each run from the same data, so the archive is stable)
    tl = {k: g for k, g in timeline.groupby("cik")}
    def risk_before(cik, d):
        g = tl.get(cik)
        if g is None:
            return None
        g = g[pd.to_datetime(g["d"]) < d]
        return g["p"].iloc[-1] if len(g) else None
    (SITE / "digest").mkdir()
    items = []
    for i in range(12):
        end = as_of - pd.Timedelta(days=7 * i)
        body, md = week_digest(alerts, end, risk_before)
        start = (end - pd.Timedelta(days=6)).date()
        name = f"{end.date()}.html"
        (SITE / "digest" / name).write_text(page(f"Faultline weekly, {start} to {end.date()}",
            f'<section><div class="label">Weekly digest</div><h1>{start} to {end.date()}</h1>{body}'
            '<p class="note">Built from SEC filings. Research, not investment advice. <a href="index.html">All weeks</a> · '
            '<a href="../feed.xml">RSS</a></p></section>', f"Faultline weekly digest for {start} to {end.date()}.", root="../", active="alerts.html"))
        items.append(f'<li><a href="{name}">{start} to {end.date()}</a></li>')
        if i == 0:
            (PROC / "digest_latest.md").write_text(md)    # the text a newsletter email would send
    (SITE / "digest" / "index.html").write_text(page("Weekly digest · Faultline",
        '<section><h1>Weekly digest</h1><p>Every week: new bankruptcy filings (and what Faultline said before them), companies that '
        f'entered the riskiest 5%, the biggest risk jumps, restatement notices, new going-concern wording and SEC accounting cases.</p>{subscribe_box()}<ul>{"".join(items)}</ul></section>',
        "Faultline's weekly summary of bankruptcy-risk changes and warning filings.", root="../", active="alerts.html"))
    print(f"alerts: {len(alerts):,} since 2016, {int((alerts['date'] >= as_of - pd.Timedelta(days=90)).sum()):,} in the last 90 days")


def write_rank_chart_page():
    """research/bankruptcy-ranks.html: the decile chart (scripts/make_oc_chart.py) with its explanation, as a citable source page."""
    png = ROOT / "docs" / "marketing" / "oc-bankruptcy-deciles.png"
    if not png.exists():
        return
    shutil.copy(png, SITE / "research" / "bankruptcy-ranks.png")
    body = """<section><div class="label"><a href="index.html">Research</a></div>
<h1>Where the model ranked companies before they went bankrupt</h1>
<p class="lede">For every US public company that filed for bankruptcy since 2017 and had a Faultline score in the 13 months before,
this chart shows where its last score ranked among all filings of the year before it.</p>
<p><img src="bankruptcy-ranks.png" alt="Bar chart: share of bankrupt companies by the tenth their last score fell in. About 70% were in the riskiest tenth, against 10% expected by chance." style="width:100%;height:auto;border:1px solid var(--rule)"></p>
<h2>How to read it</h2>
<p>Each bar is a tenth of all filers, from safest to riskiest. If the score were random, every bar would hold about 10% of the
bankruptcies. Instead most sit in the riskiest tenth, and very few in the safer half.</p>
<h2>Method</h2>
<ul><li><b>Data:</b> SEC EDGAR: XBRL financial data from 10-K and 10-Q filings; bankruptcies from 8-K Item 1.03 filings, each one
read to confirm it is about a bankruptcy.</li>
<li><b>Model:</b> gradient-boosted trees trained walk-forward: each year's model learned only from outcomes known before that year,
using only filings public at the time.</li>
<li><b>Ranking:</b> each score is compared with all filings made in the 365 days before it (never later ones).</li>
<li><b>Not shown:</b> bankrupt companies with no score in the 13 months before (mostly banks and insurers, which these scores don't
cover, or companies without machine-readable financial data).</li>
<li><b>Tools:</b> Python (pandas, DuckDB, scikit-learn), chart drawn with Pillow.</li></ul>
<p>Every company is listed with its last score on the <a href="../receipts.html">Receipts</a> page (last 12 months), and the full test is on
the <a href="../track-record.html">track record</a>. Research, not investment advice.</p></section>"""
    (SITE / "research" / "bankruptcy-ranks.html").write_text(page("Where the model ranked companies before they went bankrupt · Faultline", body,
        "Before US companies filed for bankruptcy, where did a point-in-time risk model rank them? Most were in the riskiest tenth.",
        root="../", active="track-record.html", image="research/bankruptcy-ranks.png"))


CASE_GAP = 730    # days without a bankruptcy 8-K before the next one counts as a new case


def case_starts(events):
    """The first bankruptcy filing of each case, for every company."""
    bk = events[events["event"] == "bankruptcy"].copy()
    bk["filed"] = pd.to_datetime(bk["filed"])
    bk = bk.sort_values(["cik", "filed", "accn"])
    gap = bk.groupby("cik")["filed"].diff()
    return bk[gap.isna() | (gap > pd.Timedelta(days=CASE_GAP))]


def receipts_rows(events, timeline, as_of, days=365, max_age=400, not_bankruptcy=frozenset()):
    """Every company whose bankruptcy case began in the window, with Faultline's last score before it.
    A case often has several 8-Ks (petition, plan, court approval). The case is dated by its FIRST 8-K, found before cutting
    to the window, so a follow-up filing never looks like a new bankruptcy. A gap over CASE_GAP days starts a new case.
    Scores are walk-forward: each comes from a model trained only on outcomes known before that year."""
    as_of = pd.Timestamp(as_of)
    real = events[~events["accn"].isin(not_bankruptcy)]                         # src/pipeline/verify_bk.py
    bk = case_starts(real[pd.to_datetime(real["filed"]) <= as_of])
    bk = bk[bk["filed"] > as_of - pd.Timedelta(days=days)].drop_duplicates("cik")
    tl = {k: g for k, g in timeline.groupby("cik")}
    out = []
    for r in bk.itertuples():
        g = tl.get(r.cik)
        row = {"cik": r.cik, "filed": r.filed, "p": None, "score_date": None, "src": None, "first_top": None}
        if g is not None:
            d = pd.to_datetime(g["d"])
            g = g[(d < r.filed) & (d >= r.filed - pd.Timedelta(days=max_age))]
            if len(g):
                last = g.iloc[-1]
                top = g[g["p"] >= 0.9]
                row.update(p=float(last["p"]), score_date=pd.Timestamp(last["d"]), src=last["src"],
                           first_top=pd.Timestamp(top["d"].iloc[0]) if len(top) else None)
        out.append(row)
    return pd.DataFrame(out, columns=["cik", "filed", "p", "score_date", "src", "first_top"]).sort_values(["filed", "cik"], ascending=[False, True])


def _floor_pct(p) -> str:
    """Round down, so a score just under a cut-off never displays as being over it (89.7% -> 89%)."""
    return f"{min(int(p * 100), 99)}%"


def write_receipts(events, timeline, names_all, has_page, as_of, not_bankruptcy=frozenset()) -> str:
    rows = receipts_rows(events, timeline, as_of, not_bankruptcy=not_bankruptcy)
    nm = {r.cik: (r.name, (r.tickers or "").split(" | ")[0] if isinstance(r.tickers, str) else "") for r in names_all.itertuples()}
    scored = rows[rows["p"].notna()]
    top10, top25 = int((scored["p"] >= 0.9).sum()), int((scored["p"] >= 0.75).sum())
    flagged = scored[scored["p"] >= 0.9]
    lead = (flagged["filed"] - pd.to_datetime(flagged["first_top"])).dt.days
    def verdict(p):
        if p != p or p is None:
            return '<span class="dim">No recent score</span>'
        if p >= 0.9:
            return '<b>Flagged: riskiest 10%</b>'
        if p >= 0.75:
            return 'Riskiest 25%'
        return '<span class="dim">Missed</span>'
    trs = []
    for r in rows.itertuples():
        name, tick = nm.get(r.cik, (str(r.cik), ""))
        link = f'<a href="c/{r.cik}.html">{e(name)}</a>' if r.cik in has_page else e(name)
        first = (f"; first in the riskiest 10% on {r.first_top.date()} ({(r.filed - r.first_top).days} days before)"
                 if r.first_top is not None and r.first_top == r.first_top and r.first_top != r.score_date else "")
        score = (f"Last score: riskier than {_floor_pct(r.p)} of filers ({r.src} filed {r.score_date.date()}, "
                 f"{(r.filed - r.score_date).days} days before){first}") if r.p == r.p and r.p is not None else "No 10-K or 10-Q score in the 13 months before"
        trs.append(f'<tr><td>{link}{f" <span class=mono>{e(tick)}</span>" if tick else ""}<span class=sub>Filed for bankruptcy {r.filed.date()}</span></td>'
                   f'<td>{verdict(r.p)}<span class=sub>{score}</span></td></tr>')
    n, m = len(rows), len(scored)
    pct = f"{top10 / m * 100:.0f}%" if m else "-"
    body = f"""<section><div class="label">Receipts</div><h1>What Faultline said before each bankruptcy</h1>
<p>Every US public company that filed for bankruptcy (8-K Item 1.03) in the last 12 months, and Faultline's last
bankruptcy-risk score before the filing. Misses included. Data as of {pd.Timestamp(as_of).date()}.</p>
<div class="grid3"><div class="stat"><span class="label">Bankruptcy filings</span><span class="v">{n}</span></div>
<div class="stat"><span class="label">Already in the riskiest 10%</span><span class="v">{top10} of {m}</span><span class="sub">{pct} of those with a score in the 13 months before</span></div>
<div class="stat"><span class="label">Median warning for those</span><span class="v">{int(lead.median()) if len(lead) else "-"} days</span><span class="sub">from first entering the riskiest 10% (within 13 months) to the filing</span></div></div>
<p class="dim">By chance, about 10% would be in the riskiest 10%. {top25} of {m} were in the riskiest 25%.</p>
<div class="tbl"><table><thead><tr><th>Company</th><th>Before the filing</th></tr></thead>
<tbody>{"".join(trs)}</tbody></table></div>
<p class="note">How to read this: each score came from a model trained only on outcomes known before that year (walk-forward),
using filings public at the time. The site itself launched in November 2026, so older scores are what the method would have
shown then, not screenshots. Bankruptcy filings come from SEC's 8-K item tags; we check the text of each one and left out
{len(not_bankruptcy)} tagged filings since 2009 that were not about a bankruptcy, or where only a related company filed and not the listed one, or that only ended an old case. Companies with no score are mostly banks and insurers (not scored) or filers without XBRL financials.
"Riskiest 10%" compares each score with all scores filed in the 365 days up to it, never later ones. Research, not investment advice.
See the <a href="track-record.html">full track record</a> for every year since 2016.</p></section>"""
    (SITE / "receipts.html").write_text(page("Receipts: what Faultline said before each bankruptcy", body,
        f"{top10} of {m} companies that filed for bankruptcy in the last 12 months were already in Faultline's riskiest 10%.", active="receipts.html",
        image="og-receipts.png"))
    from src.web.share import receipts_card
    receipts_card(SITE / "og-receipts.png", top10, m, int(lead.median()) if len(lead) else None, pd.Timestamp(as_of).date())
    return f"{top10}/{m} flagged (riskiest 10%), {n} filings"


def build():
    with duckdb.connect(str(DB_PATH), read_only=True) as con:
        latest, hist, events, accn, as_of = load(con)
        why = con.execute("SELECT * FROM risk_why").df()
        rq = con.execute("SELECT * FROM risk_q QUALIFY ROW_NUMBER() OVER (PARTITION BY cik ORDER BY available_date DESC, accn DESC) = 1").df()
        # keep last good copies of results from optional steps, so a failed outside download can't break the site
        for f in ("aaer_cases.csv", "fraud_results.json", "bank_results.json"):
            if (PROC / f).exists():
                shutil.copy(PROC / f, ROOT / "data" / "reference" / f)
        cases_all = pd.read_csv(PROC / "aaer_cases.csv" if (PROC / "aaer_cases.csv").exists() else ROOT / "data" / "reference" / "aaer_cases.csv")
        alerts = build_alerts(con, cases_all, latest)
        timeline = con.execute("""SELECT cik, available_date::DATE AS d, bankruptcy_pctile AS p, '10-K' AS src FROM risk WHERE bankruptcy_pctile IS NOT NULL
                                  UNION ALL SELECT cik, available_date::DATE, q_pctile, '10-Q' FROM risk_q WHERE q_pctile IS NOT NULL ORDER BY cik, d, src""").df()
        not_bankruptcy = frozenset(a for (a,) in con.execute("SELECT accn FROM bk_verified WHERE NOT verified").fetchall()) \
            if con.execute("SELECT COUNT(*) FROM duckdb_tables() WHERE table_name = 'bk_verified'").fetchone()[0] else frozenset()
        rq_all = con.execute("SELECT * FROM risk_q ORDER BY cik, available_date, accn").df()
        try:     # bank tables come from optional steps (FDIC); without them the site is built without bank pages
            bank = {"link": con.execute("SELECT * FROM sec_fdic_link ORDER BY cik, CERT").df(),
                    "stress": con.execute("""SELECT * FROM bank_stress WHERE CERT IN (SELECT CERT FROM sec_fdic_link)
                                             OR CERT IN (SELECT CERT FROM fdic_failures WHERE fail_date >= DATE '2023-01-01')
                                             ORDER BY CERT, repdte""").df(),
                    "comp": {r["cik"]: r for r in con.execute("""SELECT c.cik, coalesce(d.display_name, c.name) AS name, c.tickers, c.status
                              FROM companies c LEFT JOIN display_names d USING (cik) WHERE c.cik IN (SELECT cik FROM sec_fdic_link)""").df().to_dict("records")},
                    "fails": con.execute("SELECT CERT, NAME, PSTALP, fail_date FROM fdic_failures").df()}
        except duckdb.CatalogException:
            bank = None
        names_all = con.execute("SELECT d.cik, d.display_name AS name, c.tickers FROM display_names d JOIN companies c USING (cik)").df()
    RISK_Q.update({r.cik: r for r in rq.itertuples()})
    ALERT_COUNT.update(alerts["cik"].value_counts().to_dict())
    cases = cases_all[(cases_all["kind"] == "accounting") & (cases_all["n_candidates"] == 1)]   # only unambiguous name matches
    AAER.update({k: g.sort_values("date") for k, g in cases.groupby("cik")})
    WHY.update({(k[0], pd.Timestamp(k[1])): g for k, g in why.groupby(["cik", "period_end"])})
    def result(f):     # fresh result, or the last good copy kept in data/reference/ if an optional step failed this run
        p = PROC / f
        return json.loads((p if p.exists() else ROOT / "data" / "reference" / f).read_text())
    results = {k: result(f) for k, f in [
        ("composite", "composite_results.json"), ("ablation", "composite_ablation.json"),
        ("restatement", "restatement_results.json"), ("classic", "track_record.json"),
        ("distress", "distress_exit_results.json"), ("returns", "returns_results.json"),
        ("fraud", "fraud_results.json"), ("quarterly", "quarterly_results.json"), ("banks", "bank_results.json")]}
    results["text"] = json.loads((ROOT / "data" / "reference" / "text_results.json").read_text())   # src/model/text_tone.py
    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "c").mkdir(parents=True)
    (SITE / "data").mkdir()
    HIST.update({k: g for k, g in hist.groupby("cik")})
    NAMES.update(dict(zip(latest["cik"], latest["name"])))
    ev_by = {k: g for k, g in events.groupby("cik")}
    empty_ev = events.iloc[0:0]
    accn_map = {(r.cik, pd.Timestamp(r.period_end)): r.accn_first for r in accn.itertuples()}
    from src.web.industries import industry_slugs, write_industries
    IND_SLUGS.update(industry_slugs(latest))
    for r in latest.itertuples():
        r = pd.Series(r._asdict())
        (SITE / "c" / f"{r.cik}.html").write_text(company_page(r, HIST[r.cik], ev_by.get(r.cik, empty_ev), accn_map, as_of))
    write_alerts(alerts, timeline, latest, as_of)
    receipts_n = write_receipts(events, timeline, names_all, set(latest["cik"]), as_of, not_bankruptcy)
    from src.web.cases import CASES, write_cases
    write_cases(SITE, timeline, HIST, events, chart, set(latest["cik"]))
    write_rank_chart_page()
    n_ind = write_industries(SITE, latest, events, IND_SLUGS, pd.Timestamp(as_of).date())
    from src.web.banks import write_bank_pages
    n_bank = "skipped (no FDIC tables)"
    if bank is not None:
        bank["res"] = results["banks"]
        n_bank = write_bank_pages(SITE, bank, chart, set(latest["cik"]))
        BANK_PAGES[:] = [c for c in bank["link"]["cik"].unique() if (SITE / "c" / f"{c}.html").exists() and c not in set(latest["cik"])]
    from src.web.api import write_api
    n_api = write_api(SITE, latest, HIST, rq_all, ev_by, WHY, AAER,
                      receipts_rows(events, timeline, as_of, not_bankruptcy=not_bankruptcy), pd.Timestamp(as_of).date())
    comp = [{"c": int(r.cik), "n": r.name, "t": r.tickers if isinstance(r.tickers, str) else "",
             "f": r.former_names if isinstance(r.former_names, str) else "", "i": txt(r.sic_description), "s": r.status,
             "r": None if isnan(r.revenue) else float(r.revenue), "b": round(float(r.bankruptcy_risk), 4),
             "bp": None if isnan(r.bankruptcy_pctile) else round(float(r.bankruptcy_pctile), 3),
             "rr": None if isnan(r.restatement_risk) else round(float(r.restatement_risk), 4),
             "z": None if isnan(r.z_score) else round(float(r.z_score), 2),
             "fs": None if isnan(r.f_score) else int(r.f_score), "m": None if isnan(r.m_score) else round(float(r.m_score), 2),
             "d": str(pd.Timestamp(r.available_date).date())} for r in latest.itertuples()]
    (SITE / "data" / "companies.json").write_text(json.dumps(comp, separators=(",", ":"), allow_nan=False))
    shutil.copy(Path(__file__).parent / "assets" / "og.png", SITE / "og.png")  # share image (scripts/make_share_image.py)
    for f in (Path(__file__).parent / "assets").glob("google*.html"):          # Google Search Console verification file
        shutil.copy(f, SITE / f.name)
    paper_pdf = ROOT / "docs" / "Faultline-paper.pdf"   # made by scripts/make_paper_pdf.py
    if paper_pdf.exists():
        shutil.copy(paper_pdf, SITE / "Faultline-paper.pdf")
    (SITE / "index.html").write_text(home(latest, events, results, as_of))
    (SITE / "new.html").write_text(new_filings(latest, as_of))
    (SITE / "screener.html").write_text(screener())
    (SITE / "track-record.html").write_text(track_record(results))
    (SITE / "methodology.html").write_text(methodology())
    (SITE / "about.html").write_text(about())
    # sitemap + robots.txt so search engines can find every company page
    from src.web.style import SITE_URL
    urls = ["", "new.html", "alerts.html", "receipts.html", "research/index.html", "research/bankruptcy-ranks.html"] + [f"research/{c['slug']}.html" for c in CASES] + ["digest/index.html", "screener.html", "track-record.html", "methodology.html", "about.html", "api/index.html", "industry/index.html", "banks/index.html"] + [f"industry/{v}.html" for v in IND_SLUGS.values()] + [f"c/{c}.html" for c in BANK_PAGES] + [f"c/{c}.html" for c in latest["cik"]]
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                                      + "".join(f"<url><loc>{SITE_URL}{u}</loc><lastmod>{as_of}</lastmod></url>" for u in urls) + "</urlset>")
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
    size = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    print(f"site/: {len(latest):,} company pages, {size/1e6:.0f} MB; receipts: {receipts_n}; API: {n_api:,} companies; {n_ind} industry pages; banks: {n_bank}")


if __name__ == "__main__":
    build()
