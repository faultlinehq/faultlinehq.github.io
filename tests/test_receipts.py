import pandas as pd

from src.web.build import _floor_pct, receipts_rows


def test_receipts_uses_only_earlier_scores_and_skips_bad_tags():
    ev = pd.DataFrame({"cik": [1, 2, 3], "event": ["bankruptcy"] * 3, "accn": ["a", "b", "bad"],
                       "filed": pd.to_datetime(["2026-06-01", "2026-07-01", "2026-07-01"])})
    tl = pd.DataFrame({"cik": [1, 1, 1, 2], "d": pd.to_datetime(["2025-11-01", "2026-03-01", "2026-06-15", "2024-01-01"]),
                       "p": [0.95, 0.80, 0.99, 0.99], "src": ["10-K", "10-Q", "10-Q", "10-K"]})
    r = receipts_rows(ev, tl, "2026-11-25", not_bankruptcy={"bad"}).set_index("cik")
    assert set(r.index) == {1, 2}                                     # mis-tagged filing left out
    assert r.loc[1, "p"] == 0.80                                      # the score after the filing is ignored
    assert r.loc[1, "first_top"] == pd.Timestamp("2025-11-01")
    assert pd.isna(r.loc[2, "p"])                                     # only score is older than 13 months


def test_floor_pct():
    assert _floor_pct(0.897) == "89%" and _floor_pct(1.0) == "99%"


def test_trailing_pctile_ignores_later_and_old_filings():
    from src.model.pctile import trailing_pctile
    d = pd.to_datetime(["2024-01-01", "2025-03-01", "2025-03-02", "2025-12-31"])
    p = trailing_pctile(d, [9.0, 1.0, 2.0, 0.5])
    assert p[0] == 1.0                      # alone in its window
    assert p[1] == 1.0                      # the 2024 filing is >365 days earlier; the later ones don't count yet
    assert p[2] == 1.0 and p[3] == 1 / 3    # lowest of the three filed in the year to Dec 31


def test_a_follow_up_filing_is_not_a_new_bankruptcy():
    """ModivCare: filed Aug 2025, follow-up 8-K in Dec 2025. Tuesday Morning: two real cases, over two years apart."""
    ev = pd.DataFrame({"cik": [1, 1, 2, 2, 3, 3], "event": ["bankruptcy"] * 6, "accn": list("abcdef"),
                       "filed": pd.to_datetime(["2025-08-21", "2025-12-29", "2020-05-27", "2026-02-16", "2026-04-17", "2026-07-24"])})
    tl = pd.DataFrame({"cik": [1], "d": pd.to_datetime(["2025-05-01"]), "p": [0.95], "src": ["10-Q"]})
    r = receipts_rows(ev, tl, "2026-11-25").set_index("cik")
    assert 1 not in r.index                                           # the case began before the 12-month window
    assert r.loc[2, "filed"] == pd.Timestamp("2026-02-16")            # a second, separate bankruptcy counts
    assert r.loc[3, "filed"] == pd.Timestamp("2026-04-17")            # dated by its first filing
    old = receipts_rows(ev, tl, "2026-11-25", days=3650).set_index("cik")
    assert old.loc[1, "filed"] == pd.Timestamp("2025-08-21") and old.loc[1, "p"] == 0.95
