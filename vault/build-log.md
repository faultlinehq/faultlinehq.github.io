# Build Log

One entry per session, newest at the bottom. Each entry must be enough to resume with no chat history.

```
## YYYY-MM-DD: Session title
- Did:
- Decisions: (details in [[design-notes]])
- Bugs / gotchas: (details in [[gotchas]])
- State: (what works, what's uncommitted)
- Next:
```

## 2026-11-25: Phase 0 setup
- **Did:** installed Python 3.12.10 and its SSL certificates; created the venv and pinned requirements; made the folder structure, `src/config.py`, `.env`/`.env.example`, this vault, `.gitignore`, and a git repo (files staged).
- **Decisions:** Python 3.12, pinned deps, DuckDB, User-Agent kept in `.env`, raw data not committed. See [[design-notes]].
- **Bugs / gotchas:** SSL certificate error, then a 403 from SEC without a User-Agent (expected). See [[gotchas]].
- **State:** Phase 0 done. Pushed to github.com/mahirzmansuri-hash/earnings-scanner. Commits use my GitHub noreply email. The token is in macOS Keychain. `.env` still has the placeholder.
- **Next:** put my real name and email in `.env`; decide hours per week; plan the weeks for Phase 1.

## 2026-11-26: Module 1 done: EDGAR basics
- **Did:** wrote `src/pipeline/edgar.py` (`fetch_company_facts`: User-Agent from `.env`, rate limit of 8 req/sec, caches raw JSON in `data/raw/companyfacts/`). Fetched Apple (CIK 320193): 4.3 MB, 512 us-gaap tags.
- **Spot-check 1/5:** AAPL FY2025 revenue. EDGAR `RevenueFromContractWithCustomerExcludingAssessedTax` = $416,161,000,000 (period 2024-09-29 to 2025-09-27, first filed 2025-10-31, accn 0000320193-25-000079). The 10-K Statement of Operations shows "Total net sales" of 416,161 (in millions). **Match.**
- **Bugs / gotchas:** `fy` describes the filing, not the period; the same value repeats in later 10-Ks. See [[gotchas]].
- **Decisions:** Claude does all lookups and checks itself and teaches the results as lessons (CLAUDE.md and `/spot-check` updated).
- **Decisions:** the schedule changed from weeks to modules with topics (see [[requirements]]).
- **Explain-back quiz:** Q4 (restatement scenario) correct. Gaps fixed: a fact is *one number* with tag, value, unit, period, **filed** date and accn (I'd named tags); look-ahead bias is about information **not being public yet**, not about numbers changing; values repeat because each 10-K reprints 2 prior years; the backtest uses **first-filed**, Lookup uses **latest-filed**.
- **Found:** `companyfacts.zip` bulk file returned 503 then 403 (2026-11-26); `submissions.zip` (1.58 GB) is fine. Investigate in Module 2.1.
- **State:** committed and pushed. Spot-checks done: 1/5.
- **Next:** Module 2, the full company universe. Start with 2.1 (bulk vs one-by-one) and 2.2 (survivorship bias).

## 2026-11-26 (cont.): Modules 2-4 and spot-checks 2-5
- **Did:** downloaded `submissions.zip` (1.58 GB) with `download_bulk_file()`; built the company universe (`src/pipeline/universe.py`): 15,686 companies with a 10-K since 2009, minus bond trusts (6189), SPACs (6770) and no-SIC entities; banks etc. flagged `is_financial`; 5,337 active, 10,349 inactive. Downloaded companyfacts for all of them (gzip, threaded, resumable, 8 req/s): 13,480 with data, 2,206 none (404), 0 failed, 1.2 GB. Loaded DuckDB (`load_db.py`): 39.0M annual-report facts, 793 MB. Built `tag_map.py` (20 concepts) and `annual.py`: 1.63M clean annual values, 116,107 company-years, first-filed + latest + `revised` flag. 8 pytest tests pass.
- **Measured:** 64% of operating companies have no ticker today (survivorship); 500-900 companies stop filing every year; 10-Ks with XBRL: 0.4% (2009), 6.7% (2010), 21.7% (2011), 91.1% (2012); 2,482 of the companies with no XBRL data died 2009-2011. Core inputs (revenue, assets, net income, CFO) present for 73% (2012) to 87% (2024) of non-financial company-years; Beneish's extra inputs only ~55-60%. Identity checks: revenue - COGS = GP passes 97.5%; assets = liabilities + equity (2%) passes 89.6%.
- **Spot-check 2/5:** Sears Holdings (dead) FY2017 revenue $16,702M = 10-K "Total revenues" 16,702 (accn 0001310067-18-000006, filed 2018-03-23). 53-week year (370 days). The $4,376M fact in the same filing is Q4 (97 days), correctly excluded. **Match.**
- **Spot-check 3/5:** General Mills (May FY) FY2023 net sales $20,094.2M = 10-K Consolidated Statements of Earnings 20,094.2 (accn 0001193125-23-177500). **Match** (after the revenue-referee fix).
- **Spot-check 4/5:** SVB Financial (bank, failed) total assets 2022-12-31 $211,793M = 10-K balance sheet 211,793 (accn 0000719739-23-000021). **Match.**
- **Spot-check 5/5:** Conagra FY2015 revenue first-filed $15,832.4M = original 10-K net sales 15,832.4 (accn 0001628280-15-005333). Latest is $9,034M (recast after the Lamb Weston spin-off). **Match**; shows why the backtest uses first-filed.
- **Bugs / gotchas:** revenue tags disagree in 14.2% of filings (General Mills, Hasbro) -> identity referee then largest; revised != restated; bankrupt companies get renamed (use CIK); DuckDB 2.0 removed `.fetchone()` on `con.sql()`. See [[gotchas]].
- **Decisions:** name **Faultline**, research-report look, signal-cyan pop; gzip cache; DB keeps annual forms only; first-filed picked by filing date before tag. See [[design-notes]].
- **Explain-back quiz (Modules 2-5):** Q4 (why 2012) and Q5 (.part file; 350-380-day filter) solid; Q1 (survivorship) mostly right. Gaps fixed: (Q1) the missing 64% includes the bankruptcies where a low Z was RIGHT, so leaving them out biases the test against Altman; (Q2) Lookup uses the LATEST value ($9.0B Conagra), not first-filed, so the trend compares like with like; the backtest uses first-filed ($15.8B); (Q3) General Mills is alive; the issue was two revenue tags with different values in ONE filing, settled by revenue - COGS = gross profit from the same filing; 'largest' alone failed on Hasbro; (Q4) a 2010 start = size bias (only big companies had XBRL); (Q5d) the filter drops quarters inside 10-Ks (Sears Q4 = 97 days) and allows 52/53-week years (370 days).
- **State:** all committed and pushed. Phase 1 acceptance criteria met; explain-back done.
- **Next:** explain-back quiz (Modules 2-5); then Phase 2: Mahir writes the scores (`/review-my-score`), starting with Altman Z. Open items: 4.4 real restatement detection; improve Beneish input coverage (~55-60%); price data for Altman X4 and the backtest.

## 2026-11-27: Stage 1: score engine + first track record
- **Did:** new scope and working model (Claude writes all code and drives; no quizzes; $0 budget; done by Jun 1, 2028; multi-year research framing with RQ1-RQ5 in [[roadmap]]). Added `public_float` (10-K cover-page market value, 91% of company-years). Built `events.py` (bankruptcy 1,144 cos, non-reliance 2,904, auditor change 7,509, late 10-K 6,774, 10-K/A 8,860). Built `src/scores/` (Altman Z with public float, Z'', Piotroski F, Beneish M) for 116,121 company-years; `track_record.py` (RQ1).
- **Results:** see `vault/research/results.md`. Altman Z distress caught 83% of bankruptcies 12-24 months ahead but flags 49% of all company-years (lift 1.7x; 2.2x for revenue >= $100M); Beneish caught 26% of restatements (lift 1.9x). Sears: Z in distress from Mar 2015, 3.5 years before its Oct 2018 bankruptcy.
- **Bugs:** DuckDB table-name shadowing (scores/events rebuilt from stale tables); rows dated by the latest input (fixed: date by original 10-K). See [[gotchas]].
- **State:** 16 tests pass; committed and pushed.
- **Next:** pick Stage 1 follow-ups (better thresholds / composite, warning events, coverage gap), then a 2-page RQ1 brief for professors.

## 2026-11-27 (cont.): Faultline Composite v1
- **Did:** installed scikit-learn 1.9.1; `src/model/composite.py` (41 features, walk-forward 2016-2023, `composite` table with out-of-sample risk for every company-year); `src/model/ablation.py` (feature groups, top-X% table).
- **Results:** AUC 0.847 vs Altman 0.708; flag riskiest 10% -> catch 52% of bankruptcies vs 13% for lowest-Z; same catch rate with 26% fewer alarms. Warning events add ~nothing on top of financials. See `vault/research/results.md`.
- **State:** committed and pushed. 16 tests pass.
- **Next:** options: restatement model (Beneish side), case-study pages, 2-page brief for professors, start the website.

## 2026-11-27 (cont.): Restatement model + website v1
- **Did:** restatement model (AUC 0.74 vs Beneish 0.52); `src/model/live.py` (out-of-sample risk for every filing 2016-2026, with same-year percentiles); `src/web/` static site generator; local preview via `.claude/launch.json`. Dropped the professor brief (teacher check instead).
- **Bugs:** a "final model" would have shown in-sample scores for early-2024 filings, replaced by walk-forward for every year; NaN in screener JSON (now `allow_nan=False`); NaN-safe escaping; overlapping chart labels; misleading accrual sentence for loss-makers.
- **Result on the site:** 62 of 87 companies that went bankrupt in the last two years were in Faultline's riskiest 20% one to two years earlier.
- **State:** committed and pushed; site not public.
- **Next:** decide hosting (GitHub Pages or Cloudflare Pages, free) and weekly auto-update; company pages for banks (classic scores only); share image.

## 2026-11-27 (cont.): Site published
- **Live:** https://mahirzmansuri-hash.github.io/earnings-scanner/ (GitHub Pages from the `gh-pages` branch, pushed by `scripts/publish_site.sh`; Pages switched on by Mahir).
- **Checked live:** all page types return 200; search works; screener loads (added a loading message); no console errors.
- **Note:** URL contains the GitHub username; companies that died before 2016 (e.g. RadioShack) have no page because scores start in 2016.
- **Next:** weekly auto-update (needs SEC data in CI or a local scheduled run), bank pages, share image, analytics.

## 2026-11-27 (cont.): Weekly auto-update
- **Did:** `src/pipeline/update.py` (incremental companyfacts refresh via `_manifest.json`, then full rebuild; 4 min locally with `--skip-download`); `.github/workflows/weekly-update.yml` (Sundays 12:00 UTC + manual button; caches company facts; publishes with GITHUB_TOKEN); `publish_site.sh` accepts `PUBLISH_REMOTE`.
- **Blocked:** push rejected: the saved fine-grained token lacks the Workflows permission. Commit 6cc8ffb is local only.
- **Mahir to do:** (1) token: Workflows = Read and write; (2) repo secret `SEC_USER_AGENT`; then push + first manual run (first run downloads everything, ~45 min).
- **Note:** GitHub pauses scheduled workflows in public repos after 60 days with no repo activity; re-enable from the Actions tab if that happens.

## 2026-11-27 (overnight, autonomous)
- **Did:** README; `src/model/robustness.py` (by year, by size, calibration, permutation importance); new events (8-K 5.01 change in control, Form 15 deregistration); `src/model/distress_exit.py` (second outcome); `docs/paper.md` draft; share image (`scripts/make_share_image.py` -> `src/web/assets/og.png`) + favicon + og/twitter meta; `tests/test_scores.py` (24 tests pass); paper link and distress-exit section on the site; update.py runs the new steps.
- **Bugs:** model input had 194 duplicate rows + no fixed order -> results drifted between runs; fixed (QUALIFY + ORDER BY), all numbers re-run and synced. New event types broke the site's red flags -> only warning events are shown.
- **Final numbers:** see last entry of `vault/research/results.md`.
- **State:** committed and pushed. First GitHub Actions run in progress; site to be republished after it finishes.
- **Next:** verify the CI run; republish; paper polish; Stage 2 (free price data) research.

## 2026-11-27 (overnight, cont.): First CI run
- **Result:** run #1 (43m 50s): all data, model and site steps succeeded on GitHub's servers; "Publish to GitHub Pages" failed (exit 126: zsh shebang on Linux). Cache not saved because the job failed.
- **Fix:** bash shebang + `bash scripts/publish_site.sh`; cache restore/save split with `if: always()`. Pushed (2f399a1). Published tonight's site from the Mac with the bash script (works).
- **Next:** Sunday's scheduled run will confirm the fix (it will re-download everything once, since no cache was saved). A manual "Run workflow" click would confirm sooner.

## 2026-11-27 (second night, autonomous): Stage 2 + New filings
- **Did:** `src/backtest/returns.py` (option A: public-float changes, window starts after the score is public; bankrupt -100%, stopped filing -50%/-100%/0%, buyouts excluded; >= $10M float); results on Track record page, paper, README; weekly pipeline runs it. `new.html` (last 30 days of 10-Ks + biggest percentile jumps), nav link, sitemap. Republished and verified.
- **Findings:** riskiest 10% median -14.8% vs +2.8% for safest half; lost half+ 33.5% vs 11.1%; wiped out 10.9% vs 1.0%; mean not lower (lottery-like skew + share issuance). Median gap in 5 of 7 years.
- **Data notes:** 3.4% of float pairs are identical (illiquid shells); 2.6% jump 10x+ (reverse mergers/IPOs/errors) -> medians as main measure, $10M floor.
- **Next:** decide RQ5 (10-K text at $0), calibration fix, Search Console (Mahir).

## 2026-11-27 (day): RQ5 10-K text signals
- **Did:** `src/pipeline/text_signals.py` (EDGAR full-text search, 5 phrases, monthly since 2009, cached in data/raw/fulltext, retries + skip-and-log on 500s); text flags as 5 model features; ablation groups 4 + text-only; weekly pipeline + CI cache include it; company pages show phrase flags (3,671 pages); methodology says 46 inputs.
- **Result:** null for prediction (bankruptcy 0.847 unchanged; restatement 0.738 -> 0.737); phrase flags alone 0.63 / 0.61; going-concern phrase doubles the bankruptcy rate (3.2% vs 1.5%). See results.md.
- **Bug:** SEC full-text search returned HTTP 500 on a page mid-run -> retries with backoff, incomplete months retried next run.
- **State:** committed, pushed, site republished.

## 2026-11-27 (evening): Paper PDF live + tougher benchmarks
- **Did:** CI run passed every step (publish fix confirmed); republished with the paper PDF (live, 200). Added `src/model/features.py`: Ohlson O-score (1980), Zmijewski (1984), multi-year trends, industry-relative ratios and industry bankruptcy rate (previous calendar year only). Ablation now reports all three classic formulas + a "v2 test" group. Site track-record table, paper (table, abstract, refs) and README updated; README AUC typo 0.84 -> 0.85 fixed.
- **Result:** Faultline 0.847 vs Altman 0.707, Ohlson 0.719, Zmijewski 0.743 (riskiest 10% caught: 53% vs 13/11/13%). v2 features: no gain (0.847; 52% vs 53% at top 10%) -> live model stays v1.
- **Decision:** keep the simpler model; report the null v2 result in the paper.
- **Next:** per-company "why this score" explanations; SEC AAER fraud cases as true fraud labels; quarterly 10-Q signals.

## 2026-11-27 (evening, cont.): Why-this-score breakdown
- **Did:** `src/model/explain.py` (swap test / occlusion: 46 inputs in 10 plain-English groups; each group set to the training median, effect = change in log-odds). `walk_forward(models={})` keeps each year's model so the explanation uses the exact model that scored the filing. `live.py` writes table `risk_why` for each company's latest filing (7,693). Company pages: "Why this score" table (area, the company's number vs typical, strength word + bar). Methodology section `#why`; README line; `tests/test_explain.py` (26 tests pass).
- **Checks:** Sears 2018: classic scores, debt (liabilities 151% of assets), losses, sales -25% push risk up. Apple: profits and Z pull it down. Bed Bath 2022: debt 97% of assets; its Altman Z/Z'' looked fine only because buybacks left retained earnings at 188% of assets.
- **Bugs:** pandas NA in `neg_equity` broke an `if`; "Amended 10-k" capitalization; 3-column table overflowed on phones -> 2 columns with the detail under the area name, short headers.
- **Quirk (documented on Methodology):** size can "raise" risk for big companies, because small failing companies usually go dark instead of filing for bankruptcy.
- **Next:** SEC AAER fraud-case labels; quarterly 10-Q signals.

## 2026-11-27 (night): SEC fraud cases (AAER) - RQ6
- **Did:** `src/pipeline/aaer.py` (SEC AAER index, 3,324 releases, 34 pages; company respondents matched to CIKs by normalised current/former name; release documents read (PDF via pypdfium2, HTML for litigation releases); kinds: accounting / bribery (FCPA) / late-filing notice / procedural; misstated fiscal years read from the text). `src/model/fraud.py` (real-time walk-forward where a case counts only once announced; hindsight 5-fold CV split by company; 3 model types fixed in advance, all reported). Company pages: "SEC accounting cases" (129 pages, unambiguous matches only, facts + links). Track record section, paper RQ6 (+ Bao et al. 2020), README; weekly update + CI cache include it.
- **Result:** 266 misstated company-years at 95 companies (FY2013-2019). Real-time AUC 0.63 (logistic), top 10% holds 24%; Beneish 0.58 / 16%; on Beneish's rows AUC 0.57 vs 0.58 but top 10% 26% vs 16%. Hindsight 0.69 (Bao et al. 0.72). Restatement model 0.50 on fraud. Median 6 years from first misstated year to release; only 11 known cases when scoring 2013.
- **Decision:** no fraud score on company pages (too weak to rank named companies); show SEC cases as facts.
- **Bugs:** name splitter broke "Latch, Inc."; EDGAR "/OR/" state tags; relative litigation-release links; FCPA bribery and Rule 12b-25 releases were being counted as fraud -> filtered.
- **Next:** quarterly 10-Q signals; or Stage 5 (alerts, newsletter, API).

## 2026-11-27 (night, cont.): Quarterly 10-Q signals - RQ7
- **Did:** `src/pipeline/quarterly.py` (10-Q facts from the cached companyfacts files, 22 s, 11.6M rows; one row per quarter, original 10-Q only; trailing twelve months = YTD now + last FY (original 10-K, public before the 10-Q) - same YTD last year (first-filed); balance sheet at quarter end; public float carried from the latest 10-K). `src/model/quarterly_test.py` (10-Q model vs last-10-K score at every 10-Q date, same label; by 10-K age; lead time; `live()` writes `risk_q`). Company pages show "Updated with the 10-Q filed ..." (6,712 pages). Track record + Methodology sections, paper RQ7, README, weekly update steps. `tests/test_quarterly.py` rebuilds Apple's TTM (27 tests pass).
- **Spot-check:** Apple 10-Q (Jun 29, 2024): 9M revenue 296,105 / prior 293,787 match the filing; TTM revenue 385,603, TTM net income 101,956.
- **Result:** 99,507 10-Q dates (2016-2023, 6,984 companies). AUC 0.81 (last 10-K) -> 0.83 (fresh 10-Q) -> 0.84 (both); riskiest 10% 46% -> 51%. Gain grows with 10-K age (0.807/0.812 under 4 months; 0.847/0.875 over 8). Bankrupt companies warned: 326 vs 270 of 464, median 517 vs 472 days before filing.
- **Bugs:** results drifted between runs -> amended 10-Qs duplicated quarters, and DuckDB arg_min/arg_max ties + unsorted pandas merges picked arbitrary values. Fixed with original-only rows and explicit tie-breakers; two builds now hash identical. Date subtraction broke on TIMESTAMP columns (caught by the new test) -> date_diff.
- **Next:** Stage 5 (alerts when a company's risk jumps, newsletter, API), or show the combined 10-K+10-Q score.

## 2026-11-27 (night, cont.): Stage 5 begins - alerts
- **Did:** `src/web/alerts.py`: alert engine (entered riskiest 5%, risk jump of 20+ percentile points into the top 20% along each company's 10-K + 10-Q timeline, 8-K 1.03 / 4.02 / 4.01, NT 10-K, new going-concern wording, SEC AAER cases). Site: Alerts page (last 90 days, type filter, watchlist filter), watchlist button on every company page (browser localStorage), Atom feeds (main `feed.xml` + `c/<cik>.xml` for all 7,693 companies), weekly digest pages for the last 12 weeks (`digest/`), `data/processed/digest_latest.md` (newsletter text). `risk_q` now keeps every 10-Q (142,260) so 10-Q jumps can be found. Nav "Alerts"; sitemap. `tests/test_alerts.py` (29 tests pass).
- **Numbers:** 25,838 alerts since 2016; 238 in the last 90 days. This week's digest: America's Car-Mart filed for bankruptcy; Faultline's last score before it was riskier than 90% of filers.
- **Checks:** all 7,693 company feeds parse as XML; watchlist add/filter tested in the browser; alerts table folded to 3 columns for phones.
- **Waiting on Mahir:** email delivery (free newsletter account, e.g. Buttondown or Substack) - the digest text is ready.
- **Next:** email delivery; marketing plan (Reddit, Show HN, Search Console, school investing clubs).

## 2026-11-27 (night, cont.): Digest email via Buttondown (code ready, account pending)
- **Did:** `src/web/newsletter.py` turns `digest_latest.md` into a Buttondown email (subject from the title line, footer with site links + "not investment advice"). Skips cleanly with no `BUTTONDOWN_API_KEY`; never prints the key; won't create a second email with the same subject. Status set explicitly: `draft` by default, `send` only if `FL_DIGEST_MODE=send`. Digest markdown now links every company to its page. Optional sign-up form (`NEWSLETTER_USER` in `src/web/style.py`, hidden while empty) on Alerts + digest index. Weekly workflow step after publish (continue-on-error). `.env.example` placeholders. `tests/test_newsletter.py` (32 tests pass).
- **Decision:** Buttondown over Substack (free to 100 subscribers, API, Markdown). Drafts first, auto-send later.
- **Unverified:** Buttondown docs pages we fetched didn't show the status values or the embed form snippet; used the standard `embed-subscribe/<username>` + `email` field. Confirm against Buttondown's embed generator when the account exists.
- **Waiting on Mahir:** create the Buttondown account, add repo secret `BUTTONDOWN_API_KEY`, tell Claude the username.
- **Next:** turn on sign-up box, first draft email, then marketing plan.
- **Update:** username `mahir`. Buttondown's own page (buttondown.com/mahir) uses `embed-subscribe/mahir` + `email` field, matching our form. Sign-up box now live on Alerts + digest pages (checked on a phone-size screen). Still needed: `BUTTONDOWN_API_KEY` repo secret for the weekly draft.
- **Test:** new workflow `digest-email-test.yml` (draft only, fails without a key) ran on GitHub: success, so the secret works and Buttondown accepted the API calls. Draft for 2026-11-19 to 2026-11-25 created.
- Marketing plan v1 written (`vault/marketing-plan.md`): measure first (GoatCounter, Search Console), share-ready site + Receipts page, then one channel a week (school club, r/SecurityAnalysis, r/dataisbeautiful, Show HN). Reddit blocked automated rule checks; LinkedIn needs age 16.

## 2026-11-27 (night, cont.): Marketing Phase 0+1 - share-ready site
- **Did:** `src/pipeline/names.py` -> table `display_names`: readable company names (8,374 changed; "AMERICAS CARMART INC" -> "America's Car-Mart, Inc.", uses the filer's own XBRL entityName when it's the same name, keeps acronyms like JPMorgan/CVS/3M, drops SEC state tags like /DE/). Receipts page (`receipts.html`, in the nav): every bankruptcy 8-K in the last 12 months + Faultline's last score before it, misses included, with a share card made at build time (`src/web/share.py`, `og-receipts.png`). Analytics hooks off until codes exist (`GOATCOUNTER_CODE`, `GOOGLE_VERIFY` in style.py). Tests: test_names, test_receipts (38 pass).
- **Result:** 48 bankruptcy filings; 39 had a score in the 13 months before; 30 of 39 (77%) were already in the riskiest 10% (chance: ~4). Median 330 days from first entering the riskiest 10% to the filing (capped by the 13-month window).
- **Bug found:** SEC's filing index tagged Granite Construction's Feb 18, 2026 8-K as Item 1.03 (bankruptcy); the 8-K is a note exchange. New `src/pipeline/verify_bk.py` reads each bankruptcy 8-K from the last 2 years (165) and drops ones whose text never mentions bankruptcy (1: Granite). First version matched SEC's own header text and missed Avinger's real 8-K (read exhibits first) -> fixed.
- **Display fix:** percentiles round down on Receipts (89.7% showed as "90%" while labelled "riskiest 25%").
- **Waiting on Mahir:** GoatCounter account (site code), Google Search Console (HTML-tag verification value).
- **Next:** turn on analytics + submit sitemap; then launch week 1 (school club demo).
- **Update:** GoatCounter on (code `earnings-scanner`), on every page; confirmed live: the page loads count.js and sends a hit to earnings-scanner.goatcounter.com/count. Search Console verification tag added by Mahir (commit 0656ab4), now on every page.
- **Update:** Search Console verified by Mahir; sitemap.xml submitted (7,693 company pages + main pages). Phase 0+1 of the marketing plan done.

## 2026-11-28: Launch kit (online-first)
- **Did:** Mahir finds in-person pitching hard, so Phase 2 is online-first: written feedback request to a teacher, then r/SecurityAnalysis, r/dataisbeautiful [OC] chart, Show HN. `docs/marketing/launch-kit.md` (all drafts + numbers table + reply bank), `scripts/make_oc_chart.py` -> `docs/marketing/oc-bankruptcy-deciles.png`.
- **Numbers:** 576 bankrupt companies since 2017; 475 had a score in the 13 months before; 331 (70%) in the riskiest 10%, 4% in the safer half; median 327 days from first entering the riskiest 10%.
- **Next:** Mahir sends the teacher message (week 1).

## 2026-11-28: Point-in-time percentiles (look-ahead fix)
- **Bug:** every "riskier than X%" ranked a filing against all filings of its calendar year, including ones filed later that year: a small look-ahead that HN/Reddit readers would catch.
- **Fix:** `src/model/pctile.py` `trailing_pctile`: rank only against scores filed in the 365 days up to each filing (ties count half). Used in `live.py` (10-K) and `quarterly_test.live` (10-Q); stored tables recomputed from raw scores (no retraining needed). Undated rows get no percentile, as before. Site wording now says "in the past year". Test added (39 pass).
- **Size of the leak:** mean change 2 percentile points (10-K), 1.5 (10-Q); 99% of filings stay on the same side of the riskiest-10% line. Since-2017 receipts: 331 -> 338 of 475 (70% -> 71%); last 12 months unchanged (30/39). Model AUCs unaffected (they use raw scores).
- **Next:** week 1 of the launch (Mahir asks a finance mentor for written feedback), then the r/SecurityAnalysis post.

## 2026-11-28 (cont.): Case studies, free API, full label check, retrain
- **Did:** `src/web/cases.py`: 5 case studies under `research/` (Sears: caught and stayed flagged; Bed Bath & Beyond: Altman Z said safe at 4.32 because retained earnings were 188% of assets; GE: a high warning that didn't end in bankruptcy, plus a missed SEC case; Kraft Heinz: Altman's false alarm from goodwill-heavy assets; SVB: $15.2B unrealized bond losses vs $16.0B equity, outside what the scores can see). Story numbers come from the data through helpers. Linked from Track record.
- **Did:** `src/web/api.py`: free static JSON API (`api/v1/companies.json`, `c/<cik>.json`, `receipts.json`, `meta.json`) + docs page + footer link.
- **Did:** `verify_bk.py --all` read all 2,139 bankruptcy-tagged 8-Ks; 17 mis-tagged (Duke Energy 2011, Ping Identity 2022, Innophos 2010, A. M. Castle 2013, ...) are now deleted from `events`; 11 unreadable kept. Results committed in `data/reference/bk_check.json`.
- **Retrained everything.** AUC 0.847 -> 0.848; riskiest 10% 53% -> 52%; quarterly "45 days earlier" no longer holds (10-Qs warn more companies, 324 vs 263 of 464, at about the same lead time). Receipts: last 12 months 28 of 39 (was 30), since 2017 328 of 475, 69% (was 338, 71%): companies right at the 90% line flip with small model changes. Paper, README, launch kit, chart, share image, PDF updated. 42 tests pass.
- **Bugs:** case-study draft had 3 wrong facts (SVB long bonds 86% -> 94%, GE "riskiest 15% for years", "a few percent" -> 1 in 9); verifier held the DuckDB write lock while fetching (blocked other work) -> opens DB only at start and end.
- **Needs Mahir:** a license for the API data (now just "please link back").
- **Next:** wait for mentor feedback; Reddit post (week 2).
- **Industry pages:** `src/web/industries.py`: 121 pages (`industry/<slug>.html`, SEC industries with 8+ active scored companies) ranking every company by bankruptcy risk, with the share in the riskiest 10%, the median, and bankruptcies since 2016; index sorted by share at risk (radio broadcasting tops it: 6 of 9 in the riskiest 10%). 6,222 company pages link to their industry. Screener links to industries and the API; Dataset schema (JSON-LD) on the API page for Google Dataset Search.

## 2026-11-28 (cont.): Bank stress checks (research question 8)
- **Did:** `src/pipeline/fdic.py` (FDIC BankFind API: quarterly call reports 2005-2026 for every insured bank, 559,052 bank-quarters / 9,828 banks; failures list, 562 since 2008; institutions with holding-company names; `link_sec` links 874 SEC filers to 1,995 FDIC banks by holding-company name with FDIC abbreviations expanded, checked by state; SVB linked by hand). `src/model/banks.py`: five checks (Texas ratio, HTM bond losses / tangible equity, tangible capital, ROA, uninsured deposit share), trailing-365-day percentiles, Bank Stress Index = average, design fixed before testing. `src/web/banks.py`: 859 bank pages + Banks index (290 active, largest first; 12 cross a classic line) + every bank failure since 2023. Search finds banks. Track record, Methodology, SVB case study, paper RQ8 updated. `tests/test_banks.py` (SVB's real call report: bond losses 100% of tangible equity, 86% uninsured). 44 tests pass.
- **First tried SEC 10-K data** (`src/pipeline/banks.py`): only 11 of 78 failed SEC-filing banks had XBRL 10-K data before failing -> switched to FDIC call reports.
- **Results (12 months ahead, 563 failures since 2006):** index AUC 0.92; Texas ratio alone 0.95; capital 0.92; ROA 0.92; bond losses 0.47; uninsured 0.34. Top 10% of reports held 84% of failure reports; 474 of 563 failed banks in the most stressed 10% at their last report. 2023: SVB/Signature/First Republic at 92/92/88 on the index vs 30-36 on Texas alone. Banks over $10B since 2012: index 0.83, Texas 0.15.
- **Decision:** no single ranking on named-bank pages. All-bank ranking puts big healthy banks near the top (median $10B+ bank at the 82nd percentile); similar-size ranking (AUC 0.89, added after seeing results) drops the 2023 failures to 54-65. Pages show the five checks as facts with classic lines (Texas > 100%, capital < 4%, losses); the index stays a research result.
- **Next:** wait for mentor feedback; Reddit post; license for API data (Mahir).

## 2026-11-28 (cont.): 10-K tone test (research question 9)
- **Did:** `src/model/text_tone.py`: Loughran-McDonald 10-X Summaries (Notre Dame SRAF, 1993-2025, 188 MB, research-use license) joined to each original 10-K by accession number; tone shares (negative, positive, uncertainty, litigious, strong/weak modal, constraining, complexity, log length) + year-over-year changes ("Lazy Prices"); same walk-forward models with/without. Result committed to `data/reference/text_results.json` (weekly run has no LM file). Paper RQ9 + references, Track record section. `tests/test_text_tone.py` (45 pass).
- **Result:** adds nothing. Bankruptcy 0.850 -> 0.847; restatements 0.705 -> 0.695; fraud (real time) 0.618 -> 0.607. Tone alone: bankruptcy 0.66 (negative share 0.64), restatements 0.59; long/complex 10-Ks rank fraud at 0.65 (size). Year-over-year changes ~0.53.
- **Bug:** the LM file lists ~9,700 accessions twice (co-registrant filings) -> duplicated rows in the join; deduplicated by accession.
- **Decision:** not used on the site (license + it doesn't help).
- **Next:** mentor feedback; Reddit post; API license (Mahir).

## 2026-11-28 (late): Refinement, reproducibility, outside checks
- **License:** scores/site/API under CC BY 4.0 (API docs, meta.json, companies.json, README, footer).
- **Reproducibility bug:** rebuilding from the same files gave slightly different tables (bankruptcy AUC 0.848 vs 0.851 between runs). Causes: `annual.py` ranked tied rows (same filing reporting a tag twice) with no final tie-breaker, and FIRST_VALUE/ROW_NUMBER could pick different rows; `text_signals.py` used `arg_min(accn, filed)` with same-day ties. Fixed with value/form/accession tie-breakers. Full update run twice: ALL TABLES IDENTICAL (20 tables hashed).
- **Final numbers** (deterministic): AUC 0.849 vs Altman 0.708; riskiest 10% 52%; 10-Qs warn 317 vs 276 of 464 (lead-time gap 514 vs 466 days not stable across data fixes, not relied on); Receipts 29/39; since 2017 327/475 (69%); returns -12.6% vs +2.6%. Paper, README, launch kit, chart, PDF updated.
- **Company test:** `scripts/spot_check_many.py`: 44 filings (19 famous incl. Sears, Bed Bath, Car-Mart + 25 random): revenue/net income/assets printed in the 10-K text 91% (all three); all misses explained (zeros, small numbers, a 10-K/A whose numbers are XBRL-only), no wrong numbers.
- **Sanity checks:** `scripts/sanity_checks.py`. Balance sheet off >5% in 6% of rows (mezzanine equity), 846 zero-asset shells, 119 negative revenues, 101 tiny negative bank ratios. 12,700 company-years are dated by a later year's 10-K (comparative columns); only 9 reach the scored test sample, removing them changes nothing (0.849 vs 0.845 retrained).
- **Weekly run:** outside-data steps (AAER, FDIC, 8-K check) are optional: a failure logs a GitHub warning and the site builds from last good copies in data/reference/.
- **Speed/quality:** search data loads only on use; favicon URL fixed (W3C's only error). PageSpeed (mobile): home 100/100/100/100, company page 95/100/100/100. Lighthouse locally was blocked (running an npm package).
- **API:** `api/v1/banks.json` (five checks per active SEC bank).
- **Reddit:** connected via Composio; rules fetch rate-limited (429); post waits for Mahir's approval and a warmed-up account.
- **Researched:** no free daily prices for dead stocks (EODHD free tier ~20 calls/day); JEI student journal ($35-49 fee, needs adult senior author).
- **Next:** Reddit post (approval), public GoatCounter dashboard (Mahir flips setting), 10-K meaning study (needs plan approval).

## 2026-11-29 to 2026-12-01: Launch posts, new address, feedback fixes
- **Did:** Reddit posts on r/dataisbeautiful (chart + source comment) and r/SideProject. Moved the site to a free GitHub org: https://faultlinehq.github.io/ (repo `faultlinehq/faultlinehq.github.io`). Old address forwards every page via a redirect repo (`redirect-old-address/`). Fixed outside feedback: already-bankrupt companies hidden from the "riskiest now" list (8 removed, with a note), SEC typo "Transmisison", `$0` instead of `$0K`, long industry names cut cleanly, "none" for delisted tickers, band labels explained, restatement result (0.74 vs Beneish 0.52) on the home page. Search Console property + sitemap added. Paper PDF/HTML rebuilt with the new address. Show HN draft numbers re-checked against the live site (7,698 companies, Receipts 29/39). Teacher-review email drafted in Gmail (link to paper PDF).
- **Decisions:** free org address instead of a paid domain ($0 budget). Publish through the repo's own workflow or Composio (this Mac's saved git login can't push to the org).
- **Bugs:** GitHub Pages doesn't redirect after a repo transfer (fixed with redirect repo). New orgs block OAuth apps until approved.
- **Results:** Reddit posts got almost no reach (scores 0 and 1, no outside comments): new-account filter.
- **Next:** Show HN (Mahir makes an HN account, approves text); teacher review; mentor reply; GoatCounter public dashboard.

## 2026-12-18 to 2026-12-27: Push access, public stats, check-up
- **Did:** fixed push access from this Mac (new token, one saved login per repo). GoatCounter dashboard public, link on the About page. Show HN title cut to 76 characters. Check-up: weekly runs of Dec 6, 14, 18 and 20 all passed; read the latest Item 1.03 8-K for the 7 newest Receipts companies (Optimum, Kartoon Studios, LiveWire, Dermata, Car-Mart, ESS Tech, Mercer): six are real; Kartoon Studios is not (see the next entry).
- **Found:** the share of bankruptcies in the riskiest 10% moved from 52% (paper) to 54% (live), on the same 25,195 company-years and 539 bankruptcies, AUC still 0.849. That is about 10 companies crossing the cutoff. Likely cause is weekly retraining on refreshed data (not proven). Track record page and paper now say so.
- **Results:** Show HN blocked for new accounts. Launch-kit numbers refreshed (7,703 companies, Receipts 29/41).
- **Next:** Show HN mid-January; new GitHub token before 2027-01-17.

## 2026-12-27: Whose bankruptcy is it? (label fix 2)
- **Found:** Receipts listed Kartoon Studios as bankrupt, but its 8-K says only its subsidiary WOW Unlimited Media filed. Text search over 2,071 bankruptcy 8-Ks since 2009, suspects read by hand: 39 filings from 23 companies weren't the registrant's own bankruptcy (one of the 39 was a mis-tagged employment agreement).
- **Did:** `data/reference/bk_subsidiary.json` (reviewed list with reasons), an automatic "parent says it didn't file" rule in `verify_bk.py`, a GitHub warning for unclear new filings, 4 new tests (49 total).
- **Effect (same November data, corrected labels):** bankrupt companies 1,134 -> 1,117; test bankruptcies 539 -> 526; AUC 0.849 -> 0.856; riskiest 10% 52% -> 55%; since 2017 325 of 467 (70%); 10-Qs warn 313 vs 276 of 457; stocks -11.1% vs +2.5%. Paper, PDF, README, launch kit and chart updated. Fraud and bank results left at the November snapshot (not affected by these labels).
- **Limits:** a text search can miss cases; a few filings couldn't be downloaded and stay counted.
- **Next:** Show HN mid-January; new GitHub token before 2027-01-17.
- **Live check (data as of 2026-12-23):** Kartoon and Cambium gone, Receipts 28 of 40, AUC 0.85, riskiest 10% 54%, PDF matches the repo. Found and fixed a missing library (`pypdfium2`) that made the weekly run skip the SEC fraud-case refresh.

## 2026-12-27 (later): Data fixes carried into the README, paper and charts
- **Did:** earlier today: removed 89 more wrongly labelled companies, added 25, fixed Receipts dates, $0 market values now missing, retrained. This session: reran the 10-K tone test on the new labels; updated README, paper (md, HTML, PDF), figure 1, the bankruptcy-rank chart, the link-preview image and the case studies; rebuilt the local site. Numbers in `vault/research/results.md`.
- **Found:** GE is no longer flagged (36th percentile in 2019; the old page called it a false alarm), so its case study was rewritten. Sears is still flagged, at 93% in 2018.
- **Corrected claim:** the fraud model is no better than Beneish on the same companies (0.56 vs 0.58). The old "0.63 vs 0.58" compared different companies.
- **State:** 58 tests pass. Reviewed by Mahir, committed to main, published through the "Weekly update" workflow (fresh SEC data, so live numbers can differ slightly from the paper).
- **Next:** `docs/marketing/launch-kit.md` still quotes the old numbers: update it before posting. Still open: the late-2015 search gap, private files on GitHub.

## 2026-12-27 (evening): Launch numbers updated, private notes out of the repo
- **Did:** launch kit and marketing plan updated to the corrected numbers, checked against `vault/research/results.md` and the live site. Both files and `CLAUDE.md` are no longer tracked in the public repo; they stay on Mahir's Mac (`.gitignore`).
- **Decision:** no history rewrite, so old versions are still visible in the git history.
- **State:** 58 tests pass. No code changed.
- **Next:** run "Weekly update" so the Bed Bath & Beyond wording fix goes live. Still open: the late-2015 search gap; Show HN mid-January (Mahir writes it himself).
