import json

import pandas as pd

from src.pipeline.events import MISSING, _events_for, add_missing

COLS = ["cik", "event", "filed", "form", "accn"]


def test_amended_8k_counts_only_when_there_is_no_original():
    f = {"form": ["8-K", "8-K/A", "8-K/A"], "filingDate": ["2016-09-16"] * 3, "accessionNumber": ["a", "b", "c"], "items": ["1.03", "1.03,9.01", "4.02"]}
    both = pd.DataFrame(_events_for(1, f), columns=COLS)
    only = pd.DataFrame(_events_for(2, {k: v[1:] for k, v in f.items()}), columns=COLS)
    out = add_missing(pd.concat([both, only]), [], {1, 2})
    assert out[out["cik"] == 1]["accn"].tolist() == ["a"]
    assert out[out["cik"] == 2]["accn"].tolist() == ["b"]             # and an amended 4.02 is still ignored


def test_reviewed_missing_bankruptcies_are_added_once():
    ev = pd.DataFrame([(1, "bankruptcy", "2020-01-01", "8-K", "a")], columns=COLS)
    m = [{"cik": 5, "filed": "2017-09-19", "accn": "x", "why": "w"}, {"cik": 9, "filed": "2017-01-01", "accn": "y", "why": "not in universe"},
         {"cik": 1, "filed": "2018-02-21", "accn": None, "why": "court record only", "source": "18-1"}]
    out = add_missing(ev, m, {1, 5})
    assert sorted(out["accn"].dropna()) == ["a", "x"]
    assert out[out["accn"].isna()]["form"].tolist() == ["court"]


def test_reviewed_list_is_well_formed():
    rows = json.loads(MISSING.read_text())
    assert len({m["cik"] for m in rows}) == len(rows) >= 20
    for m in rows:
        assert len(m["accn"]) == 20 if m["accn"] else m["source"].startswith("Bankr."), m
        assert m["why"] and pd.Timestamp(m["filed"]) >= pd.Timestamp("2009-01-01")
