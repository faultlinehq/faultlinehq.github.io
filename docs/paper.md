# Can public filings warn of bankruptcy? An out-of-sample test of classic forensic scores and a machine-learning composite, 2016-2023

Mahir, Faultline project (draft, November 2026). Built with AI-assisted development.

## Abstract

The Altman Z-Score, Piotroski F-Score and Beneish M-Score are taught in accounting and finance courses as early-warning tools, but they are rarely tested on the full set of US companies with the failures included and with only the information that was public at the time. I build a point-in-time panel of 116,121 company-years from SEC XBRL filings (15,686 companies, 10,349 of which later stopped filing) and test the scores against 1,117 companies' bankruptcy filings (after checking the filings' text to drop mis-tagged ones and those where only a subsidiary went bankrupt) and 2,904 companies' restatement notices. Altman's distress zone caught 84% of bankruptcies 12 to 24 months ahead but flagged about half of all company-years. A gradient-boosted model using the same ingredients plus size, profitability, filing behaviour and warning phrases in the 10-K text, trained only on outcomes known before each test year, raised the ranking accuracy (AUC) for bankruptcy within two years from 0.71 to 0.86 on 25,215 unseen company-years from 2016 to 2023, also ahead of the Ohlson O-Score (0.72) and Zmijewski score (0.74). Flagging the riskiest 10% of companies caught 55% of bankruptcies, against 13% for the lowest Altman scores. The model beat Altman in every test year and every size group. Scoring each 10-Q as well, with trailing-twelve-month numbers, raised the AUC at 10-Q dates from 0.82 to 0.83 and warned 37 more of 457 later-bankrupt companies. Restatements were much harder to predict: the Beneish M-Score's ranking was close to random (AUC 0.52) and the model reached 0.74. Fraud later charged by the SEC was harder still: trained only on cases already announced, a model reached an AUC of 0.63 against 0.58 for Beneish. For banks, a five-ratio stress index fixed before testing ranked 563 US bank failures since 2006 with an AUC of 0.92 a year ahead; the Texas ratio alone did better overall (0.95) but missed the 2023 failures of Silicon Valley Bank, Signature Bank and First Republic, which the index caught. The tone of the whole 10-K, measured with the Loughran-McDonald finance word lists, added nothing to any model.

## 1. Introduction

Altman (1968) built the Z-Score from 66 manufacturing firms. Beneish (1999) built the M-Score from 74 companies caught manipulating earnings. Piotroski (2000) built the F-Score to separate strong and weak value stocks. All three are still used, and all three were fitted on small samples from decades ago.

Two problems make it hard to know how well they work today. The first is survivorship bias: lists of current companies leave out the ones that failed, which are exactly the cases a warning score should catch. The second is look-ahead bias: databases often store numbers as later corrected, not as first reported, so a test can accidentally use information nobody had at the time.

This study avoids both. It asks nine questions:

1. How often did the classic scores flag bankruptcies and restatements in advance, and how many false alarms did they raise?
2. Do warning events (auditor changes, late filings, amended reports) add information beyond the financial statements?
3. Can a model trained on the same public data beat the classic scores on years it has never seen?
4. Did flagged companies' stock do worse afterwards?
5. Does the wording of the 10-K add warning signal beyond the numbers?
6. Can the same data flag the accounting fraud that the SEC later charged?
7. Do quarterly reports (10-Qs) warn earlier or better than waiting for the next 10-K?
8. Banks are excluded from the classic scores. Can a transparent check built from bank data flag bank failures, including the 2023 runs?
9. Does the tone of the whole 10-K (negative, uncertain, litigious wording, and how much it changed from last year) add signal beyond the numbers?

## 2. Data

**Companies.** SEC's bulk submissions file lists every entity that has filed with the SEC. I keep entities with at least one 10-K filed since 2009 and drop asset-backed trusts (SIC 6189), blank-check companies (SIC 6770) and entities with no industry code. This leaves 15,686 companies. Of these, 10,349 had not filed a 10-K in the 18 months before November 2026, meaning they failed, were acquired or went private.

**Financial data.** For each company I download its XBRL "companyfacts" from SEC (13,480 companies have data; 2,206 have none, mostly companies that stopped filing before XBRL reached small companies in 2011). I keep about 39 million values from annual reports. Each value keeps the date it was filed.

**Point-in-time values.** Each company-year uses the numbers from that year's original 10-K, dated by its filing date. Values that first appeared in a later filing are left out. Companies tag the same item in different ways, so a mapping turns 21 accounting items into consistent inputs. In 14.2% of filings, two revenue tags disagree; I keep the value where revenue minus cost of goods sold equals gross profit, which passes for 97.5% of the company-years where it can be checked. Five companies (Apple, Sears, General Mills, SVB, Conagra) were checked by hand against their 10-Ks and all matched.

**Checks.** Rebuilding the whole dataset twice from the same downloaded files gives identical tables (an early version did not: when one filing reported the same item twice, the database picked one at random, so results moved slightly between runs; every such choice now has a fixed tie-breaker). For 44 company-years (19 well-known companies, alive and bankrupt, and 25 random ones), an automated check found our revenue, net income and total assets printed in the actual 10-K text in 91% of cases; every miss was explained (zero values, numbers too small to search for, or an amended filing whose numbers are only in its machine-readable part), and none was a wrong number.

**XBRL coverage.** Only 0.4% of 10-Ks filed in 2009 had XBRL data, rising to 21.7% in 2011 and 91.1% in 2012. Tests therefore start in 2012.

**Market value.** Altman's Z-Score needs the market value of equity. I use the public float reported on each 10-K's cover page, which is free and available for 99% of 10-Ks since 2012 but leaves out shares held by insiders.

**Outcomes.** From the same SEC data I collect bankruptcy filings (8-K Item 1.03; 1,117 companies after the check below), restatement notices (8-K Item 4.02, "non-reliance on previously issued financial statements"; 2,904 companies), auditor changes (8-K Item 4.01; 7,509), late annual reports (Form NT 10-K; 6,774) and amended annual reports (10-K/A; 8,860).

**Checking the bankruptcy labels.** These events come from the item numbers filers tag in SEC's filing index, and the tags can be wrong: Granite Construction's 8-K of February 18, 2026 is tagged Item 1.03 but is about a note exchange. I therefore ran a text check on all 2,139 bankruptcy-tagged 8-Ks and dropped 18 that are not about a bankruptcy (for example Duke Energy in 2011 and Ping Identity in 2022). A second problem is whose bankruptcy it is: a parent sometimes files Item 1.03 when only a subsidiary went bankrupt. I searched the text for such cases, read the suspects, and dropped 37 more filings by 22 companies (for example Live Ventures, whose subsidiary ApplianceSmart filed in 2019). If the company itself filed later, that filing still counts. A few filings could not be downloaded and were kept, and a text search can miss cases. Correcting the subsidiary cases raised the main AUC slightly, from 0.849 to 0.856. All results below use the corrected labels.

Banks, insurers and other financial companies (SIC 6000-6799) are excluded from the company tests because the scores were not designed for them; question 8 tests banks separately with bank data.

## 3. Method

**Classic scores.** I compute the Altman Z-Score, Altman's Z'' (which replaces market value with book equity), the Piotroski F-Score and the Beneish M-Score for each company-year, using the original thresholds: Z below 1.8 is distress, F of 3 or less is weak, and M above -1.78 suggests manipulation.

**Faultline models.** Two gradient-boosted tree models (scikit-learn's HistGradientBoostingClassifier) use 46 inputs per company-year: every component of the three scores, company size, return on assets, cash flow, leverage, revenue growth, the number of days between year end and the 10-K filing, counts of warning events in the prior 24 months, and five 0/1 flags for warning phrases in the 10-K text. One model predicts a bankruptcy filing within 24 months after the 10-K; the other predicts a restatement notice in the same window.

**Walk-forward testing.** To score filings made in year Y, a model is trained only on company-years whose 24-month outcome was known before January 1 of Y. Test years are 2016 to 2023, the last years whose outcomes are fully known. No test-year information reaches training.

**Measures.** AUC is the probability that a randomly chosen company that went bankrupt is ranked riskier than one that did not (0.5 is random, 1 is perfect). I also report the share of events caught when flagging the riskiest 5%, 10% or 20% of companies, and comparisons at a matched alarm rate. Because bankruptcies are about 2% of company-years, plain accuracy is not useful.

## 4. Results

**Classic scores alone (2012-2023).** In Altman's distress zone 12 to 24 months before a bankruptcy filing: 83.7% of the 410 bankruptcies that had a score in that window. But 49.2% of all company-years were in the distress zone. Flagged company-years were followed by bankruptcy 2.34% of the time, against 0.43% for the rest (5.5 times as often). The Piotroski F-Score flagged 41.2% of bankruptcies at a 17.9% alarm rate. The Beneish M-Score flagged 25.9% of 555 restatements at a 13.7% alarm rate.

**Faultline vs the classic models (2016-2023, out of sample).** On 25,215 company-years with an Altman score and 526 bankruptcies within two years. The Ohlson O-Score (1980) and Zmijewski score (1984), the two other standard bankruptcy formulas, are computed with their published weights on the same rows (98% have the inputs):

| | Altman Z | Ohlson O | Zmijewski | Faultline |
|---|---|---|---|---|
| AUC | 0.71 | 0.72 | 0.74 | 0.86 |
| Caught in riskiest 5% | 6% | 5% | 5% | 37% |
| Caught in riskiest 10% | 13% | 11% | 13% | 55% |
| Caught in riskiest 20% | 37% | 34% | 48% | 73% |
| Caught at Altman's alarm rate (50%) | 85.7% | | | 94.1% |
| Alarm rate needed to catch 85.7% | 50.4% | | | 34.1% |

**What drives the gain (question 2).** Using only the components of the three classic scores, the model already reaches an AUC of 0.84, so most of the improvement comes from combining the same ingredients better than the fixed 1968 weights do. Adding size and fundamentals raises it to 0.85. Adding filing behaviour and warning events adds nothing more (0.85). The events do carry signal on their own (AUC 0.63), but the financial statements already contain most of it. I also tried a second version with multi-year trends (two straight years of losses, change in return on assets, leverage and Z), each company's ratios relative to its industry's median the year before, the industry's bankruptcy rate the year before, and the O-Score and Zmijewski score themselves. It did not help (AUC 0.856 either way; riskiest 10% caught 56% vs 55%), most likely because the trees already rebuild these from the raw ratios. The live model keeps the simpler version.

**10-K wording (question 5).** Using SEC's full-text search, I flagged every 10-K containing five warning phrases: "raise substantial doubt" (going concern; 28,157 company-years), "recurring losses from operations" (9,132), "identified a material weakness" (6,147), "internal control over financial reporting was not effective" (12,037) and "have been restated" (5,072). Company-years with the going-concern phrase were followed by bankruptcy 3.1% of the time against 1.4% without it. On their own the five flags reached an AUC of 0.63 for bankruptcy and 0.61 for restatements, but adding them to the model changed little (bankruptcy 0.850 without them, 0.856 with; restatement 0.740 vs 0.742). Simple phrase flags are crude: the same words appear in boilerplate and hypothetical risk factors, and what they signal is mostly already in the financial statements.

**Restatements.** On 14,421 company-years with a Beneish score and 479 restatement notices within two years, the Beneish M-Score's AUC was 0.52 and Faultline's 0.74. Flagging the riskiest 10% caught 19% of restatements with Beneish and 28% with Faultline.

**SEC fraud cases (question 6).** The SEC lists every Accounting and Auditing Enforcement Release (AAER), the standard fraud label in research (Dechow et al., 2011). I downloaded all 3,324, matched the company respondents to filers by current and former name, dropped bribery-only (FCPA) and procedural releases, and read the fiscal years each release says were misstated from its text. That gives 411 misstated company-years at non-financial companies, 266 of them in fiscal years 2013 to 2019 (95 companies, out of 37,316 company-years). The SEC took a median of six years from the first misstated year to the release, so a model used in real time learns from few, old cases: 11 known cases when scoring 2013, 182 when scoring 2019. In that real-time test a logistic regression on the same 46 inputs reached an AUC of 0.63, and its riskiest 10% held 24% of fraud years. The Beneish M-Score reached 0.58 and 16% on the rows where it exists, where the model's AUC was no better (0.57) but its riskiest 10% held 27%. With hindsight, using every case known today in five company-separated folds, the model reached 0.69, close to the 0.72 that Bao et al. (2020) report with three decades of commercial data. Faultline's restatement model did not rank fraud at all (0.50). Three model types were fixed in advance and all are reported (real-time AUC 0.60 to 0.63). Because the signal is weak, the website shows each company's SEC cases as facts and does not show a fraud score.

**Quarterly reports (question 7).** A 10-Q's income statement covers only the year so far, so for each 10-Q I build trailing twelve months: this year so far, plus the last full fiscal year from the original 10-K, minus the same part of last year as first reported, all public on the 10-Q's filing date (checked against Apple's 10-Q for the quarter ended June 29, 2024: trailing revenue $385,603 million = 296,105 + 383,285 - 293,787). This gives 290,319 10-Q rows (one per quarter; amended 10-Qs are dropped) from the same cached SEC files, with no new downloads. A model of the same kind was trained on these rows with the same walk-forward rule. At 99,642 10-Q filing dates from 2016 to 2023 (2,029 dates followed by a bankruptcy within two years), I compare it with the score from the latest 10-K, which is what a reader would otherwise see:

| At each 10-Q date | Last 10-K | Fresh 10-Q | Average of both |
|---|---|---|---|
| AUC | 0.82 | 0.83 | 0.84 |
| Caught in riskiest 10% | 46% | 50% | 50% |
| AUC when the 10-K is over 8 months old | 0.85 | 0.87 | |
| Bankrupt companies ever in riskiest 10% (of 457) | 276 | 313 | |
| Median days from first warning to bankruptcy | 460 | 511 | |

When the 10-K is under four months old, the 10-Q score is slightly worse (0.808 vs 0.820); the gain appears as the 10-K ages. The 10-Q score warns more companies; its median lead time was also longer here (511 vs 460 days), but that gap moved a lot with small corrections to the data, so I don't rely on it. The website now shows each company's latest 10-Q score next to its 10-K score.

**Banks (question 8).** Bank holding companies file 10-Ks, but only 11 of 78 failed SEC-filing banks had machine-readable 10-K data in the two years before failing, because most failed in 2010-2011. So I use the quarterly call reports that every insured US bank files with the FDIC (559,052 bank-quarters from 9,828 banks, 2005-2026), treated as public 60 days after each quarter ends, and the FDIC's list of failed banks. Before looking at any results I fixed a Bank Stress Index: the average of five percentiles, each computed against all bank reports of the previous 365 days: the Texas ratio (noncurrent loans plus foreclosed real estate over tangible equity plus loan-loss reserves), held-to-maturity bond losses over tangible equity, tangible capital, return on assets, and the share of deposits above the insurance limit. No weights are learned from failures. On 513,225 reports and 563 failures since 2006:

| Failure within 12 months | AUC |
|---|---|
| Bank Stress Index (five checks) | 0.92 |
| Texas ratio alone | 0.95 |
| Tangible capital alone | 0.92 |
| Return on assets alone | 0.92 |
| Bond losses alone | 0.47 |
| Uninsured deposits alone | 0.34 |

The index's most stressed 10% of reports held 84% of the reports followed by a failure within a year (0.87 AUC at 24 months). Two of the five checks did not predict failures at all, and the classic Texas ratio beat the index, because 475 of the failures came in 2008-2011 from bad loans at small banks, which had few uninsured deposits. But the 2023 failures were different: Silicon Valley Bank, Signature Bank and First Republic had almost no bad loans (Texas-ratio percentiles 30-36) and failed after deposit runs. The index put them at the 88th to 92nd percentile at their last reports, because their bond losses (100% of tangible equity at SVB) and uninsured deposits (86% at SVB) were higher than at 99% of banks. For banks over $10 billion since 2012, the index reached an AUC of 0.83 and the Texas ratio 0.15, worse than chance.

Ranking named banks fairly proved harder than ranking failures. Against all banks, big healthy banks sit high just for being big (the median bank over $10 billion is at the 82nd percentile). Against banks of similar size (AUC 0.89), the three 2023 failures fall to the 54th-65th percentile, because many large banks had bond losses and uninsured deposits in late 2022. Since neither ranking is fair to print next to a named bank, and an alarm about a bank can itself cause a run, the website shows each bank's five checks as facts with classic warning lines and keeps the combined index as a research result.

**Tone of the whole 10-K (question 9).** The phrase flags above are crude, so I also tested the standard finance word lists of Loughran and McDonald (2011), using their free research summaries of every 10-K from 1993 to 2025: the share of words that are negative, positive, uncertain, litigious, strong or weak modal, or constraining, plus length and complexity, and how the negative, uncertain, litigious and weak-modal shares and the length changed from the company's previous 10-K (Cohen, Malloy and Nguyen, 2020, find that firms whose 10-Ks change a lot do worse). The features were matched to each original 10-K by its accession number and fixed before testing. On the same rows (95% of the main sample has tone data), adding them changed nothing or slightly hurt:

| AUC | Numbers only | Numbers + tone | Tone only |
|---|---|---|---|
| Bankruptcy within 2 years (524 events) | 0.857 | 0.850 | 0.65 |
| Restatement notice (906)* | 0.705 | 0.693 | 0.59 |
| SEC fraud case, real time | 0.615 | 0.609 | |

*All company-years with an Altman score, a wider sample than the Beneish comparison above, so the baseline differs.

Tone does carry some signal on its own: the share of negative words ranks bankruptcies at 0.64, and long, complex 10-Ks are more often later charged with fraud (0.65), which partly reflects company size. But the financial statements already contain it. Year-over-year changes in wording were weak (about 0.53 for restatements). This repeats the phrase-flag result with a much richer measure: for these outcomes, how a 10-K is written adds little to what its numbers say. Because the word lists are licensed for research only, the website does not use them.

**Stock outcomes.** Free daily prices for companies that no longer trade are not available, so I approximate returns with the public float on 10-K cover pages: the change from the float reported in the year t+1 10-K to the one in the year t+2 10-K, a window that starts after the year-t score was public. Bankruptcies count as -100%, companies that stopped filing without a change of control as -50%, and buyouts are left out. For companies with at least $10 million of public float (2016-2022), Faultline's riskiest 10% had a median change of -11.1% against +2.5% for its safest half; 31.5% lost half their value or more against 11.3%, and 10.3% were wiped out against 1.1%. The average was not lower (about +25% vs +15% with single returns capped at +300%), because a few flagged stocks rose enormously and share issues raise market value. The median gap held in 5 of 7 years; 2020, a broad rebound year, was the clear exception, and 2017 a smaller one.

**Example.** Sears Holdings entered Altman's distress zone with its 10-K filed in March 2015 and stayed there until its last 10-K in March 2018, when Faultline ranked it riskier than 99% of 10-Ks filed in the year before. It filed for bankruptcy in October 2018.

## 5. Robustness

Faultline's AUC beat Altman's in every test year, from 0.80 vs 0.72 (2018) to 0.93 vs 0.71 (2020), and in every size group: revenue under $100 million (0.78 vs 0.62), $100 million to $1 billion (0.89 vs 0.81) and over $1 billion (0.91 vs 0.78).

The raw model's probabilities are roughly right but not exact: in the riskiest tenth of company-years it predicted 10.8% and 9.6% went bankrupt, and in the ninth tenth it predicted 2.6% against 3.3% observed. The website therefore shows recalibrated probabilities: for each filing year, raw scores are mapped to observed rates using only earlier years' out-of-sample results.

The most important inputs, measured by how much AUC falls when one input is shuffled, were company size (assets), return on assets, Z'', public float, operating cash flow to assets, the going-concern phrase, revenue and market value to liabilities (Altman's X4). The model does use the going-concern phrase, but removing all text flags lowers accuracy only slightly (0.856 to 0.850), because the financial statements carry most of the same information.

## 6. Limits

- The main outcome counts only formal bankruptcy filings. Small companies often stop filing instead, which likely explains part of why size is the most important input. A second outcome, a "distress exit" (bankruptcy, or going dark without a change of control), gives 1,268 events in the test years instead of 526. Faultline still ranks them better than Altman (AUC 0.84 vs 0.75; 0.74 vs 0.67 for companies under $100 million in revenue), but the gap is smaller.
- About 40% of bankrupt companies had no score in the warning window, usually because they had stopped filing or left out a needed number.
- Public float leaves out insider shares, so Altman's market-value ratio is understated for closely held companies.
- One model setting was used without tuning.
- Fraud labels come from matching names, so cases that charge only executives, or name a company in a way that does not match its SEC name, are missed; misstated years are read from text with a rule and can be off by a year.
- Bank results rest mostly on one wave of small-bank failures (2008-2011); only a handful of large banks failed in the test years, and only three by deposit runs. Matching SEC filers to their banks uses names and states and can miss or mislink some.
- These are rankings, not forecasts for single companies, and not investment advice.

## 7. Conclusion

When tested on all US filers with the failures included and only the information public at the time, the classic scores do warn, but Altman's original cut-offs flag about half of all companies and Beneish's ranking of restatement risk is close to random. A model that combines the same public data, trained only on the past, ranks bankruptcy risk much better in every year and size group. Flagged companies' stock usually lost value, though a few large winners kept the average up. Simple warning phrases added little beyond the numbers, and the tone of the whole 10-K added nothing. Quarterly reports help: scoring every 10-Q warned more companies. Accounting fraud remains hard to see from public numbers in time: the SEC's own cases arrive years later, and a model that only knows past cases does only a little better than Beneish. Bank failures need their own measures: the classic Texas ratio still ranks most of them best, but only bond losses and uninsured deposits saw the 2023 runs coming. The next steps are better price data for a true trading test and, for text, methods that read meaning rather than count words.

## References

- Altman, E. I. (1968). Financial ratios, discriminant analysis and the prediction of corporate bankruptcy. *Journal of Finance*, 23(4), 589-609.
- Altman, E. I., Hartzell, J., & Peck, M. (1995). *Emerging markets corporate bonds: A scoring system.* Salomon Brothers.
- Bao, Y., Ke, B., Li, B., Yu, Y. J., & Zhang, J. (2020). Detecting accounting fraud in publicly traded U.S. firms using a machine learning approach. *Journal of Accounting Research*, 58(1), 199-235.
- Beneish, M. D. (1999). The detection of earnings manipulation. *Financial Analysts Journal*, 55(5), 24-36.
- Cohen, L., Malloy, C., & Nguyen, Q. (2020). Lazy prices. *Journal of Finance*, 75(3), 1371-1415.
- Dechow, P. M., Ge, W., Larson, C. R., & Sloan, R. G. (2011). Predicting material accounting misstatements. *Contemporary Accounting Research*, 28(1), 17-82.
- Loughran, T., & McDonald, B. (2011). When is a liability not a liability? Textual analysis, dictionaries, and 10-Ks. *Journal of Finance*, 66(1), 35-65.
- Ohlson, J. A. (1980). Financial ratios and the probabilistic prediction of bankruptcy. *Journal of Accounting Research*, 18(1), 109-131.
- Piotroski, J. D. (2000). Value investing: The use of historical financial statement information to separate winners from losers. *Journal of Accounting Research*, 38, 1-41.
- Shumway, T. (2001). Forecasting bankruptcy more accurately: A simple hazard model. *Journal of Business*, 74(1), 101-124.
- Zmijewski, M. E. (1984). Methodological issues related to the estimation of financial distress prediction models. *Journal of Accounting Research*, 22, 59-82.
- U.S. Securities and Exchange Commission. EDGAR XBRL companyfacts and submissions data, accessed November 2026.
- Federal Deposit Insurance Corporation. BankFind Suite API: institutions, financials (call reports) and failures, accessed November 2026.
- Software Repository for Accounting and Finance, University of Notre Dame. Loughran-McDonald 10-X Summaries, 1993-2025 (research use).

## Data and code

All code is at https://github.com/faultlinehq/faultlinehq.github.io. Scores and the data API are licensed CC BY 4.0. Results tables are in `vault/research/results.md`. The live site is https://faultlinehq.github.io/. The site retrains its models every week on refreshed SEC data, so its figures can differ from this paper's November 2026 snapshot (bankruptcy labels corrected December 2026) by a point or two.
