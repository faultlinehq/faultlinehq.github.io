# Design Notes

One entry per decision: what we chose, why, and what we gave up. Newest at the bottom.

## 2026-11-25: Python 3.12 in a venv
- **Why:** macOS ships Python 3.9, which is too old for current pandas. A venv keeps project packages separate from the system Python.
- **Trade-off:** you must activate it (`source .venv/bin/activate`) or call `.venv/bin/python`.

## 2026-11-25: Pinned versions in requirements.txt
- **Why:** Streamlit Cloud installs exactly what's listed, so the app runs the same there as on my Mac.
- **Trade-off:** upgrades are a deliberate step, not automatic.

## 2026-11-25: DuckDB as the database
- **Why:** a single file with no server, fast on the column-heavy queries a screener and backtest need, and it reads pandas DataFrames directly.

## 2026-11-25: SEC User-Agent lives in `.env`
- **Why:** SEC requires a name and email. Hardcoding it would publish my email on GitHub. `src/config.py` is the only reader, and it fails loudly if the value is missing.

## 2026-11-25: Raw data and the database are not committed
- **Why:** the files are large and can be rebuilt from EDGAR. `data/` is gitignored except the `.gitkeep` placeholders.

## 2026-11-26: Claude does the lookups and teaches
- **Why:** my time (2-3 hrs/week) goes further learning *why* than hunting through SEC pages. Claude fetches and verifies the filings itself, then explains the results as a lesson.
- **Trade-off:** I must still be able to explain everything, so every module ends with a quiz.

## 2026-11-26: Two versions of each number
- **Backtest:** first-filed value (what investors knew then). **Lookup page:** latest-filed value (most accurate today).
- **Why:** using corrected numbers in a backtest is look-ahead bias. Comparing the two versions also detects restatements, which are a red flag.

## 2026-11-26: Schedule in modules, not weeks
- **Why:** progress is measured by topics learned and built, not by the calendar. Each module has 3-5 topics and ends with a quiz.

## 2026-11-26: Name and look: "Faultline"
- **Name:** Faultline. Tagline: "Find the cracks in a company's numbers before the stock breaks." A quick web search found no finance product with this name (not a trademark check).
- **Format:** a website (Streamlit app, custom theme). Shown with a 30-60 s demo clip, a GitHub page, and the 2-page write-up.
- **Look (v2, research-report style):** v1 (dark background, neon cyan, Space Grotesk/Inter, glowing animation) read as generic AI design and was rejected. v2 is styled like an equity research note: white paper / near-black ink, ink blue #1B3A5C as the only brand color, forest / ochre / brick for safe / gray zone / risk. Fonts: Source Serif 4 (headings), Libre Franklin (text, tabular numbers), IBM Plex Mono (identifiers only). Dark mode mirrors the same tokens.
- **Pop color (v4): signal cyan #0FB3C8** (dark mode #3CCFE0). Used as a pale cyan wash (#D5F4F8) with a thin cyan underline behind the single most important fact on a screen, plus the break in the logo. Text on it stays ink. v3 highlighter yellow was rejected as not smooth enough. **Why:** big brands keep 90%+ neutral and use one signature accent sparingly (60-30-10 rule); cyan pairs cleanly with the ink-blue brand and doesn't clash with the safe/watch/risk colors.
- **Rules:** no gradients, glows, shadows, animation, icons or emoji; corners 2px max; color never the only signal; every number shows its source and filing date; tables before cards.
- **Signature visuals:** point-in-time slider, Beneish ratio table vs Beneish (1999) group means, Screener table, Z-Score chart with distress zones.
- **Why:** looks like professional research, not a template. It sets the project apart from data-extraction dashboards because it judges the numbers and proves the judgment with a backtest. Concept board: https://claude.ai/artifact/KqXTTugqFM6opLPiQYc8TY (private).
- **Case studies must be 10-K filers:** Luckin Coffee (20-F filer) is out. Candidates to verify: GE, Kraft Heinz, MiMedx (accounting), Sears, Bed Bath & Beyond, Rite Aid (bankruptcy).

## 2026-11-26: Budget is $0
- **Rule:** Faultline uses only free data and services. No paid price data.
- **How:** market value from the 10-K cover page (`dei:EntityPublicFloat`, in 99% of 10-Ks since 2012, dead companies included); track record measured against SEC event filings (bankruptcy 8-K 1.03, non-reliance 8-K 4.02) instead of stock prices; free hosting and GitHub Actions.
- **Trade-off:** public float excludes insider shares and is dated mid-year; return backtests are limited to free price coverage, with gaps flagged.

## 2026-11-27: Faultline Composite v1 model choice
- **Model:** gradient-boosted decision trees (scikit-learn `HistGradientBoostingClassifier`). Handles missing values natively (many inputs are missing), captures non-linear effects (a Z of -6 is not 'more distressed' than -2 for tiny shells), fast. Not tuned yet (300 trees, lr 0.05).
- **Test design:** walk-forward by year with a 24-month label gap, so training never sees an outcome that wasn't known yet. Compare at matched alarm rates, not just accuracy (bankruptcies are ~2% of rows, so accuracy is meaningless).
- **Why not deep learning:** 78k rows of tabular data; trees are the standard and are explainable.

## 2026-11-27: Website v1
- **Static site** generated by Python (`src/web/build.py`) into `site/` (gitignored): one page per scored company (7,693), plus home, screener, track record, methodology, about. No framework; SVG charts; one JSON file powers search and the screener. 103 MB, free to host anywhere.
- **Anti-template choices** (from research on AI-design tells): no hero/feature-cards/testimonials/pricing skeleton; home page is a data desk (search, sourced track record, "did we see it coming" table with misses, riskiest-now table); dense right-aligned tabular tables; color always paired with a word; no gradients, glows, icons or emoji; every number dated and sourced.
- **Honesty rules:** every risk score shown is out-of-sample (trained only on outcomes known before that year); misses are shown; financials not scored; "research, not investment advice" on every page.

## 2026-11-27: Benchmarks beyond Altman; v2 features rejected
- **What:** compare against Ohlson O (1980) and Zmijewski (1984) with published weights; Ohlson's price-level deflator skipped (same for every company in a year), FFO ~ net income + depreciation.
- **Why:** beating only a 1968 formula is a weak claim; these are the standard academic baselines.
- **v2 features** (trends, industry-relative, industry bankruptcy rate, O/Zmijewski as inputs) gave no gain, so the live model stays at 46 inputs. Trade-off: simpler model, same accuracy; the code stays for later tests.

## 2026-11-27: Explanations by group swap test, not SHAP
- **What:** per-company effects from re-scoring with one input group set to typical (training medians), in log-odds.
- **Why:** no new dependency (CI stays simple), 10 understandable groups instead of 46 raw inputs, easy to explain in an interview.
- **Trade-off:** effects don't add up exactly (groups overlap); SHAP would be additive but harder to explain and needs another library. Labels use strength words (slightly / moderately / strongly), not fake-precise numbers.

## 2026-11-27: Fraud labels from SEC AAERs; no public fraud score
- **Label:** fiscal years an accounting AAER says were misstated (read from the release text). Bribery-only and procedural releases excluded; companies whose case names no years dropped (unknown label).
- **Real-time test:** a case counts as known only after its release date. This is the honest setup; most papers use hindsight labels, which we report separately.
- **Model:** logistic regression on quantile-ranked inputs, chosen among 3 variants fixed in advance (all reported); simpler models do better with ~100 positives.
- **No fraud score on named companies:** AUC 0.63 would mislabel many honest companies. Company pages show SEC cases as facts with links.

## 2026-11-27: Quarterly scores as an update, not a replacement
- 10-Q rows get their own model (same 46 inputs from TTM numbers; days_to_file follows 10-Q deadlines). The page keeps the 10-K score and adds the 10-Q update when newer. Averaging both ranks best (0.84) but is harder to explain; left for later.
- Public float is only on 10-K covers, so Altman's market value in a 10-Q row is up to a year old.

## 2026-11-27: Alerts as feeds + watchlist first, email later
- **What:** alerts are dated facts (score crossings, filings) built during the site build, so no new pipeline step or server. Watchlist lives in the browser (no accounts, no personal data). RSS/Atom feeds per company let anyone follow a company today; any feed-to-email service can turn them into emails.
- **Why:** $0 and no backend; email needs a provider account and a secret, which is Mahir's call.
- **Thresholds:** riskiest 5% crossing, or +20 percentile points into the top 20%; auditor changes and late notices are "watch" level and stay out of the main feed to keep it quiet.

## 2026-11-27: Digest email = Buttondown, drafts first
- **What:** the weekly GitHub run creates the digest as a Buttondown draft; switch to auto-send with repo variable `FL_DIGEST_MODE=send`.
- **Why:** free to 100 subscribers, has an API (Substack has none), takes Markdown. Drafts first so a human checks the first few emails about named companies.
- **Trade-off:** a manual click each week until auto-send is on. Status is always set explicitly so a provider default can't send by surprise.

## 2026-11-28: Bank checks use FDIC call reports; no single ranking for named banks
- **What:** five checks per bank from FDIC call reports; combined index only as research; pages show facts + classic lines.
- **Why:** SEC XBRL data covered only 11 testable failures; FDIC covers all 563. Both ways of ranking a named bank misled in testing (size bias vs. 2023 cases looking ordinary among big banks), and a wrong alarm can start a run.
- **Trade-off:** no headline number for banks; readers must look at five values.

## 2026-11-29: Site moved to faultlinehq.github.io
- **What:** free GitHub org `faultlinehq`; repo renamed `faultlinehq.github.io` so the site sits at the root address.
- **Why:** "mahirzmansuri-hash.github.io/earnings-scanner" looked like a class project. A custom domain costs ~$10-15/yr, over the $0 budget; the org is free.
- **Trade-off:** one extra redirect repo to keep alive; Search Console needs the new address added as a property.

## 2026-12-27: Only the listed company's own bankruptcy counts
- **What:** subsidiary-only filings are dropped. A failed bank still counts for its holding company, because the bank is the business.
- **Why:** the score is about the listed company, and calling a company bankrupt when it isn't is a serious error on a public site.
- **Trade-off:** a parent badly hurt by a subsidiary's failure (Cambium, Wejo) isn't counted unless it files itself.
