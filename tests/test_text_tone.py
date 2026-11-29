import pandas as pd

from src.model import text_tone


def test_tone_shares_and_year_change(tmp_path, monkeypatch):
    cols = ["CIK", "FILING_DATE", "ACC_NUM", "FORM_TYPE", "N_Words", "N_Negative", "N_Positive", "N_Uncertainty", "N_Litigious",
            "N_StrongModal", "N_WeakModal", "N_Constraining", "N_Complexity"]
    rows = [[1, 20200301, "a", "10-K", 10000, 100, 50, 80, 30, 10, 20, 15, 500],
            [1, 20200301, "a", "10-K", 10000, 100, 50, 80, 30, 10, 20, 15, 500],     # listed twice in the file
            [1, 20210305, "b", "10-K", 20000, 400, 50, 80, 30, 10, 20, 15, 500],
            [1, 20210601, "q", "10-Q", 5000, 1, 1, 1, 1, 1, 1, 1, 1],                  # not a 10-K: ignored
            [1, 20230310, "c", "10-K", 20000, 400, 50, 80, 30, 10, 20, 15, 500]]       # two years later: no change computed
    p = tmp_path / "lm.csv"
    pd.DataFrame(rows, columns=cols).to_csv(p, index=False)
    monkeypatch.setattr(text_tone, "LM", p)
    f = text_tone.lm_features().set_index("accn")
    assert list(f.index) == ["a", "b", "c"]
    assert f.loc["a", "t_neg"] == 0.01 and f.loc["b", "t_neg"] == 0.02
    assert abs(f.loc["b", "d_neg"] - 0.01) < 1e-12 and pd.isna(f.loc["a", "d_neg"]) and pd.isna(f.loc["c", "d_neg"])
