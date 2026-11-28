import pandas as pd

from src.model.banks import ratios


def test_svb_ratios_from_call_report():
    # Silicon Valley Bank, FDIC call report for Dec 31, 2022 ($ thousands)
    q = pd.DataFrame([{"ASSET": 209026000, "EQ": 15456000, "DEP": 175378000, "DEPUNINS": 151592000, "LNATRES": 636000,
                       "NCLNLS": 139000, "ORE": 0, "INTAN": 285000, "SCHA": 91327000, "SCHF": 76168000, "ROA": 0.957}])
    r = ratios(q).iloc[0]
    assert round(r["bond_loss"], 2) == 1.00          # $15.2B of losses vs $15.2B tangible equity
    assert round(r["uninsured"], 2) == 0.86
    assert r["texas"] < 0.01                         # almost no bad loans: the Texas ratio alone would miss it
    assert round(r["capital"], 3) == 0.073


def test_no_cushion_is_worst_texas():
    q = pd.DataFrame([{"ASSET": 100, "EQ": -5, "DEP": 90, "DEPUNINS": 10, "LNATRES": 1, "NCLNLS": 20, "ORE": 0, "INTAN": 0,
                       "SCHA": 0, "SCHF": 0, "ROA": -3.0}])
    r = ratios(q).iloc[0]
    assert r["texas"] == 10.0 and pd.isna(r["bond_loss"])
