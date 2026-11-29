"""The evidence the scores rest on (fixed for now), and the data collection for the PLANNED learning model.

Today: every check's track record and timing window come from the Precursor backtest on 12,850 real procedures
(priors.json). They do not change while the tool runs.

Collected now, used later: each outcome a person records (tender published on date Y / no tender) is stored together
with the prediction made at the time (algorithm score, AI probability, final score, timing window). That table is
the training data for the planned learning loop (see docs/ROADMAP.md): methods proven or retired by their record,
company-added methods on trial, learned algorithm/AI weights, and tighter windows.
"""
from __future__ import annotations
import json
from pathlib import Path
from .db import rows

_PRIORS = json.loads((Path(__file__).with_name("priors.json")).read_text(encoding="utf-8"))
META = _PRIORS.pop("_meta")
DEFAULT_LEAD = {"P1_FINE_PRINT_EXPIRY": (30, 540), "P2_EXCLUSION_LIST": (60, 365), "P3_INTERIM_BRIDGE": (30, 180),
                "P4_STAGED_PROJECT": (30, 365), "P5_DECLARED_INTENT": (60, 300), "P6_MARKET_DIALOGUE": (45, 115),
                "P7_SECOND_CHANCE": (28, 114), "P8_STRETCHED_INCUMBENT": (30, 365), "P9_CONTRACT_CLOCK": (30, 400),
                "P10_FACILITY_PROJECT": (180, 540)}

def current() -> dict:
    """Per check: chance a tender follows, status, and timing window. Completed jobs update the backtest starting rate."""
    import numpy as np
    from . import feedback
    live = feedback.by_check()
    est = {}
    for pb, p in _PRIORS.items():
        leads = p["leads"]
        if len(set(leads)) >= 5:
            lo, hi = (int(x) for x in np.percentile(leads, [25, 75]))
            basis = f"25th–75th percentile of {len(leads)} observed lead times"
        else:
            lo, hi = DEFAULT_LEAD[pb]
            basis = f"default window (only {len(set(leads))} distinct observed lead times)"
        t = live.get(pb, {"right": 0, "wrong": 0})
        p_live = feedback.live_rate(p["p_follow"], t["right"], t["wrong"])
        est[pb] = dict(p_follow=p_live, p_backtest=p["p_follow"], right=t["right"], wrong=t["wrong"], status=p["status"],
                       note=p["note"], evidence=p["n"], measured=p.get("measured", True),
                       lead_lo=lo, lead_hi=hi, lead_basis=basis, n_leads=len(leads), leads=leads)
    return est

def collected() -> dict:
    """How much training data the planned learning model has so far."""
    r = rows("SELECT outcome FROM outcomes")
    return {"outcomes": len(r), "tenders": sum(x["outcome"] == "tender" for x in r)}
