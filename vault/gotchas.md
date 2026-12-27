# Gotchas

Traps that cost time once. Format: **symptom** → cause → fix.

## Setup
- **`CERTIFICATE_VERIFY_FAILED` on any HTTPS request** → the python.org installer doesn't set up SSL certificates → run `/Applications/Python 3.12/Install Certificates.command` (done 2026-11-25).
- **`HTTP Error 403` from sec.gov** → no User-Agent header. SEC blocks anonymous requests → send `SEC_USER_AGENT` from `.env`.
- **`python3` is 3.9** → that's Apple's built-in version → always use `.venv/bin/python` or activate the venv.

## Data (known in advance; confirm in Phase 1)
- **Look-ahead bias** → using the fiscal period end and not the `filed` date → always filter by `filed`.
- **Restated numbers** → companyfacts can hold several values for the same period (original plus amendments) → keep the first one filed for point-in-time work.
- **`fy` column doesn't match the period** (confirmed 2026-11-25, Apple) → `fy`/`fp` describe the *filing*, so FY2025 revenue repeated in the FY2026 10-K shows `fy=2026` → identify a period by `start`/`end`, never by `fy`.
- **Same value appears in several filings** (confirmed 2026-11-25) → each 10-K repeats prior years for comparison → for point-in-time, keep the row with the earliest `filed`.
- **Survivorship bias** → building the stock universe from today's tickers → build it from every company that filed in each year.
- **`companyfacts.zip` returns 503/403** (2026-11-26) → SEC may be throttling or restricting the bulk file → fallback: per-company API at 8 req/sec (~20-40 min for every filer). Investigate in Module 2.1.
- **Bankrupt companies get renamed** (confirmed 2026-11-26) → after bankruptcy the shell takes a new name: RadioShack = "RS Legacy Corp", Bed Bath & Beyond = "20230930-DK-Butterfly-1, Inc.", JCPenney = "Old COPPER Company, Inc." → always identify companies by CIK, never by name or ticker.
- **Revenue tags disagree inside one filing** (measured 2026-11-26: 14.2% of filing-years) → e.g. General Mills FY2023: `Revenues` = $1.96B (a component) vs `RevenueFromContract...` = $20.09B (the total); Hasbro FY2022 (2025 filing): `Revenues` = $6.67B is wrong, $5.86B right → pick by the identity revenue − COGS = gross profit in the same filing, then largest; never trust one tag blindly.
- **Revised ≠ restated** → a later filing can change an old number because of an error (restatement, red flag) or because of a rule change or divestiture (recast, normal; e.g. Conagra after the Lamb Weston spin-off) → our `revised` flag can't tell them apart; use 10-K/A and 8-K Item 4.02 to find real restatements.
- **DuckDB 2.0: `con.sql(...).fetchone()` is gone** → use `con.execute(...).fetchone()`.
- **DuckDB reads its own table before your DataFrame** (2026-11-27) → `CREATE OR REPLACE TABLE scores AS SELECT * FROM scores` silently rebuilt the table from its OLD self, not the new pandas `scores` → always `con.register("scores_df", df)` under a distinct name.
- **Row dated by the latest input is late** (2026-11-27) → a value first appearing in a later filing (e.g. COGS) pushed a whole year's date forward (Sears FY2015 dated 2018) → date rows by the original 10-K and drop inputs that weren't in it.
- **DuckDB 2.0: unread results block the connection** (2026-11-27) → `ResourceInUseException` after a `fetchone()` → open a fresh connection per pipeline step (or use `con.cursor()`).
- **Model results changed between identical runs** (2026-11-27) → (1) SQL without ORDER BY returns rows in varying order, which changes the model's internal validation split; (2) a fiscal-year change made the prior-year join match twice (194 duplicate rows) → always ORDER BY and dedupe joins with QUALIFY.
- **CI publish failed with exit 126** (2026-11-27) → script shebang was `#!/bin/zsh`; GitHub's Ubuntu runners have no zsh → use `#!/usr/bin/env bash` and call `bash script.sh` in workflows. Also: `actions/cache` only saves when the job succeeds, so a late failure threw away a 45-minute download → use `cache/restore` + `cache/save` with `if: always()`.

## AAER list mixes fraud with bribery and procedure
- **Symptom:** 3M, HP, Honeywell, Barclays "fraud" cases. **Cause:** FCPA books-and-records cases are AAERs too; so are Rule 12b-25 late-notice and procedural orders. **Fix:** classify each release from its text before using it as a label.

## Respondent names split on commas
- **Symptom:** "Latch, Inc." became "Latch" + "Inc.". **Fix:** join ", Inc/LLC/Ltd/Corp" before splitting; strip EDGAR state tags like /DE/ from company names.

## DuckDB arg_min/arg_max ties are random
- **Symptom:** 10-Q results changed slightly between identical runs. **Cause:** ties in arg_min(value, filed) etc. are resolved by parallel scan order; pandas drop_duplicates on unsorted SQL output too. **Fix:** order key as a struct with tie-breakers, e.g. arg_min(value, (filed, accn)); sort before drop_duplicates; verify with an md5 of two builds.

## 10-Q flows are year-to-date
- **Fix:** TTM = YTD now + last full year - same YTD last year; Q4 is never in a 10-Q.

## SEC 8-K item tags can be wrong
- **Symptom:** Granite Construction (healthy) appeared as a bankruptcy on Receipts.
- **Cause:** our events come from the item tags in SEC's filing index; the filer tagged Item 1.03 on an 8-K about a note exchange. SEC's full-submission .txt header repeats the tag, so text checks must skip it.
- **Fix:** `src/pipeline/verify_bk.py` reads every bankruptcy 8-K (main document first) and deletes ones that never mention bankruptcy from `events`. Full history checked Nov 28: 17 of 2,139 were mis-tagged (e.g. Duke Energy 2011, Ping Identity 2022, Innophos 2010, A. M. Castle 2013); 11 couldn't be read and stay counted. Results live in `data/reference/bk_check.json` (committed) so the weekly run has the full history.

## Percentiles ranked within a calendar year peek ahead
- **Symptom:** none visible; found while writing answers to likely criticism.
- **Cause:** `groupby("year").rank(pct=True)` compares a January filing with filings made later that year.
- **Fix:** `trailing_pctile` (365 days up to the filing). Effect was small (~2 points), but claims of "only data public at the time" must be literally true.

## FDIC abbreviates holding-company names; SEC addresses move
- **Symptom:** only 185 of 342 active SEC banks linked to FDIC banks; SVB not linked.
- **Cause:** FDIC writes "PFS BCORP INC", "FINL", "CMTY"; SVB Financial's SEC address moved to Texas after its California bank failed.
- **Fix:** expand abbreviations before matching (301 linked); state check against business OR mailing address; documented manual link for SVB.

## LM 10-X Summaries repeat some accession numbers
- **Symptom:** text test had more rows/events than the main test (25,586 vs 25,195).
- **Cause:** ~9,700 accessions appear twice in the file (one filing for several co-registrants).
- **Fix:** drop duplicate accessions before joining.

## Same-filing duplicate tags made rebuilds non-deterministic
- **Symptom:** same input files, different AUC (0.848 vs 0.851) after a rebuild.
- **Cause:** ORDER BY without a final unique key in window functions (annual.py) and arg_min with tied dates (text_signals.py); DuckDB breaks ties arbitrarily.
- **Fix:** always end ORDER BY / arg_min keys with a unique column (value, form, accession). Test: run the full update twice and hash every table (scratch script in the build log).

## Moving a repo kills its GitHub Pages address
- **Symptom:** after transferring the repo to the faultlinehq org, the old site URL (in emails and the Reddit post) returned 404.
- **Cause:** GitHub redirects git URLs after a transfer, but not Pages websites.
- **Fix:** a tiny repo with the old name (`mahirzmansuri-hash/earnings-scanner`) serving `redirect-old-address/` (index.html + 404.html forward every path to the same page on faultlinehq.github.io). Keep it forever.

## New GitHub orgs block outside apps, and this Mac's saved login is personal-only
- **Symptom:** 403 pushing to faultlinehq; Composio got "OAuth App access restrictions".
- **Cause:** new orgs restrict third-party apps by default; the Mac's saved git login only covers the personal account.
- **Fix:** Composio was granted org access (user settings → Authorized OAuth Apps → Grant). Publishing now runs through the repo's own workflow.

## "Highest risk now" listed companies that had already gone bankrupt
- **Symptom:** an outside reviewer saw Sleep Number, Trinseo, Inotiv in the "now" list and in the bankruptcy table.
- **Cause:** the list ranked each company's latest 10-K without checking for a later 8-K Item 1.03.
- **Fix:** drop companies with a bankruptcy filed on/after their latest 10-K; a note counts them and links to Receipts. Also: SEC's own industry list says "Transmisison" (fixed on display); SEC drops tickers of delisted stocks (shown as "none").

## Mac can't push to the faultlinehq org (fixed 2026-12-18)
- **Symptom:** `git push` → 403 "Permission denied to mahirzmansuri-hash".
- **Cause:** the saved Mac login was a token limited to the old personal repo.
- **Fix:** `git config credential.useHttpPath true` (separate saved login per repo) + a classic token with only `public_repo`, expires 2027-01-17. When it expires, make a new one and push once to save it.

## A parent's 8-K Item 1.03 can be about a subsidiary only (2026-12-27)
- **Symptom:** Kartoon Studios shown as bankrupt; only its Canadian subsidiary had filed.
- **Cause:** the check asked "is this about a bankruptcy?", never "whose?".
- **Fix:** reviewed list + "parent is not a party" rule + a warning for unclear filings in `verify_bk.py`. Setting `false` by hand in `bk_check.json` does NOT stick (false entries are re-checked); add the filing to `bk_subsidiary.json`.

## Weekly run quietly skipped the SEC fraud-case update (2026-12-27)
- **Symptom:** green run, but a warning: "No module named 'pypdfium2'". The site kept showing the last good fraud data.
- **Cause:** the library was installed on this Mac but not listed in `requirements.txt`; optional steps only warn.
- **Fix:** added to `requirements.txt`. Check a run's warnings, not only its green tick.
