"""Build foresight/priors.json from the Precursor backtest (../outputs). Run once; the tool then learns on top of it.

For each playbook:
  p_follow   probability that a matching tender follows (AI-verified where we measured it)
  n          how much evidence that number rests on (the prior's strength in the learning model)
  status     validated / promising / unproven / failed
  leads      observed lead times in days (signal -> tender), used for the timing window
"""
import json
from pathlib import Path
import pandas as pd

SRC = Path(__file__).resolve().parent.parent / "outputs"
OUT = Path(__file__).resolve().parent / "foresight" / "priors.json"

st = pd.read_csv(SRC / "playbook_stats.csv").set_index("playbook")
ev = json.loads((SRC / "ai_eval.json").read_text(encoding="utf-8"))
conf = pd.read_parquet(SRC / "confirmed.parquet")
chk = pd.read_parquet(SRC / "ai_case_checks.parquet")
meta = json.loads((SRC / "backtest_meta.json").read_text(encoding="utf-8-sig"))

doc_pb = ["P1_FINE_PRINT_EXPIRY", "P2_EXCLUSION_LIST", "P3_INTERIM_BRIDGE", "P4_STAGED_PROJECT", "P5_DECLARED_INTENT"]
rejected = set(chk[chk.playbook.isin(doc_pb) & (chk.match_fits != True)].signal_id)
conf = conf[~conf.signal_id.isin(rejected) & conf.lead_days.between(1, 720)]
conf = conf[~conf.reasons.fillna("").str.contains("same procedure")]  # trivial PIN -> its own call

base = ev["CONTROL"]["ai_verified_rate"]
P = {}
for pb, r in st.iterrows():
    p, n, status, note = float(r.hit_rate), int(r.observable), "unproven", ""
    if pb in ev:
        p = float(ev[pb]["ai_verified_rate"])
        note = f"{r.hit_rate:.0%} followed vs {meta['base_generic']:.0%} control; {ev[pb]['precision']:.0%} of matches AI-verified"
    if pb in ("P6_MARKET_DIALOGUE", "P7_SECOND_CHANCE"):
        status = "validated"
    elif pb == "P5_DECLARED_INTENT":
        status, n = "promising", 12
    elif pb in ("P8_STRETCHED_INCUMBENT", "P9_CONTRACT_CLOCK"):
        status, note = "failed", f"{r.hit_rate:.0%} followed vs {meta['base_generic']:.0%} control: did not beat control"
        p = float(r.hit_rate) * float(ev["CONTROL"]["precision"])
    elif pb == "P2_EXCLUSION_LIST":
        status, p, n = "promising", 0.15, 10
        note = "104 of 280 clauses AI-verified as real future purchases; follow-ups mostly after the data ends"
    else:
        p, n = 0.15, 5
        note = f"only {int(r.observable)} observable cases in the data"
    leads = sorted(int(x) for x in conf[conf.playbook == pb].lead_days)
    measured = pb in ev or status in ("validated", "failed")
    P[pb] = dict(p_follow=round(p, 3), n=max(n, 1), status=status, note=note, leads=leads, measured=measured,
                 lead_p25=float(r.p25_lead) if r.p25_lead == r.p25_lead else None,
                 lead_median=float(r.median_lead_days) if r.median_lead_days == r.median_lead_days else None,
                 lead_p75=float(r.p75_lead) if r.p75_lead == r.p75_lead else None)
P["_meta"] = dict(control_verified_rate=round(base, 3), data_end=meta["data_end"], control_raw_rate=round(meta["base_generic"], 3),
                  ai_precision={k: round(v["precision"], 3) for k, v in ev.items()},
                  lift_before={k: round(v["lift_before"], 2) for k, v in ev.items() if "lift_before" in v},
                  lift_after={k: round(v["lift_after"], 2) for k, v in ev.items() if "lift_after" in v},
                  clock_median_offset_days=meta["clock"]["median_offset"],
                  source="Precursor backtest on the Viran dataset (12,850 procedures, 55,393 documents) + AI check of sampled matches")
OUT.write_text(json.dumps(P, indent=1), encoding="utf-8")
print({k: (v["p_follow"], v["status"], len(v["leads"])) for k, v in P.items() if not k.startswith("_")})
