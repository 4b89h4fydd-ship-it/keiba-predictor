#!/usr/bin/env python3
"""Tests for arvexq_netkeiba_original (no network, no repo data).
Run: python3 scripts/test_arvexq_netkeiba_original.py
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arvexq_netkeiba_original as N

FAILED = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        FAILED.append(name)


def horse(idx, odds):
    return {"nk_best": idx, "nk_avg5": idx - 5, "nk_recent5": [idx, idx - 2, idx - 4],
            "press": {"marks": {"本紙": "◎" if idx > 60 else "△"}},
            "pace": {"start": {"pct": 0.2}}, "styleClass": "先行",
            "odds": {"publishWin": odds, "finalWin": odds, "forecastWin": odds},
            "oddsForecast": odds}


# 1. odds never reach the features: same materials, different odds
a = {"1": horse(70, 2.0), "2": horse(50, 30.0), "3": horse(40, 80.0)}
b = {"1": horse(70, 90.0), "2": horse(50, 1.5), "3": horse(40, 3.0)}
Xa, _, _ = N.race_matrix(a, [1, 2, 3], 1600)
Xb, _, _ = N.race_matrix(b, [1, 2, 3], 1600)
check("odds do not change the feature matrix", np.array_equal(Xa, Xb))

# 2. percentile direction: the best time index reads 1.0
_, pcts, _ = N.race_matrix(a, [1, 2, 3], 1600)
check("best nk_best is percentile 1.0", pcts[1]["nk_best"] == 1.0)
check("worst nk_best is percentile 0.0", pcts[3]["nk_best"] == 0.0)

# 3. a missing horse gets missing flags, not zeros
_, pcts2, _ = N.race_matrix(a, [1, 2, 3, 4], 1600)
check("unknown runner is all-missing", all(v is None for v in pcts2[4].values()))

# 4. no feature name refers to odds or popularity
check("no odds-like feature names",
      not any(k in f for f in N.FEATURE_NAMES for k in ("odds", "popular", "ninki")))

if FAILED:
    print(f"{len(FAILED)} failed")
    sys.exit(1)
print("all passed")
