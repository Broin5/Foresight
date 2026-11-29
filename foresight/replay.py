"""Does learning make the scores more accurate? A no-peeking replay on the Precursor backtest.

docs/evidence/replay_signals.csv holds 2,037 real signals from the Viran dataset whose outcome is observable (a tender
followed: hit = 1, or not: hit = 0), with their date and check. We walk through them in date order. For each signal,
the chance that a tender follows is predicted two ways:

* fixed:    the cautious starting value every check begins with (15 %), never updated
* learning: the same start, updated with every earlier outcome of the same check that was already known on that day
            (an outcome counts as known 180 days after its signal). This is exactly how Foresight's track records
            learn from people's decisions (foresight/feedback.py: start × 20 pseudo-cases + right / wrong).

Accuracy = 1 − Brier score (the mean squared gap between the predicted chance and what happened): 1 is perfect.
"""
from __future__ import annotations
from pathlib import Path
import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "docs" / "evidence" / "replay_signals.csv"
PRIOR, PSEUDO, KNOWN_AFTER = 0.15, 20, 180


def run() -> pd.DataFrame:
    s = pd.read_csv(DATA, parse_dates=["signal_date"]).sort_values("signal_date").reset_index(drop=True)
    preds, known_n = [], []
    for _, r in s.iterrows():
        k = s[(s.signal_date < r.signal_date - pd.Timedelta(days=KNOWN_AFTER)) & (s.playbook == r.playbook)]
        preds.append((PRIOR * PSEUDO + k.hit.sum()) / (PSEUDO + len(k)))
        known_n.append(int((s.signal_date < r.signal_date - pd.Timedelta(days=KNOWN_AFTER)).sum()))
    s["p_learning"], s["p_fixed"], s["outcomes_known"] = preds, PRIOR, known_n
    return s


def by_quarter(s: pd.DataFrame | None = None, since: str = "2024-01-01") -> pd.DataFrame:
    s = run() if s is None else s
    s = s[s.signal_date >= since].copy()
    s["quarter"] = s.signal_date.dt.to_period("Q").astype(str)
    g = s.groupby("quarter").apply(lambda g: pd.Series({
        "signals": len(g), "outcomes_known": int(g.outcomes_known.max()),
        "accuracy_fixed": 1 - ((g.p_fixed - g.hit) ** 2).mean(),
        "accuracy_learning": 1 - ((g.p_learning - g.hit) ** 2).mean()}), include_groups=False).reset_index()
    return g


def summary(s: pd.DataFrame | None = None) -> dict:
    s = run() if s is None else s
    late = s[s.signal_date >= "2025-01-01"]
    return {"signals": len(s), "accuracy_fixed": 1 - ((late.p_fixed - late.hit) ** 2).mean(),
            "accuracy_learning": 1 - ((late.p_learning - late.hit) ** 2).mean(), "since": "2025-01-01"}


# ------------------------------------------------------------------ the same test on the app's own finished projects
START, START_PSEUDO = 0.15, 5  # every check starts cautious, like a rule a person just added


def from_finished(finished: list[dict]) -> pd.DataFrame:
    """For every finished project (successful or failed), in the order its first clue appeared: predict its chance two ways.
    fixed    = the cautious start (15 %), never updated
    learning = the same start, updated only with projects that had already FINISHED before this clue appeared
    Returns one row per project with the squared errors and how many finished projects were known at that moment."""
    f = sorted(({**x, "sd": pd.Timestamp(x["signal_date"]), "dd": pd.Timestamp(x["done_date"]), "y": int(x["verdict"] == "right")}
                for x in finished), key=lambda x: x["sd"])
    out = []
    for r in f:
        known = [k for k in f if k["dd"] < r["sd"]]
        learned = []
        for pb in r["playbooks"] or ["?"]:
            ys = [k["y"] for k in known if pb in k["playbooks"]]
            learned.append((START * START_PSEUDO + sum(ys)) / (START_PSEUDO + len(ys)))
        p = sum(learned) / len(learned)
        out.append({"signal_date": r["sd"], "done_date": r["dd"], "successful": r["y"], "known": len(known),
                    "err_fixed": (START - r["y"]) ** 2, "err_learning": (p - r["y"]) ** 2})
    return pd.DataFrame(out)


def gain_by_known(d: pd.DataFrame) -> pd.DataFrame:
    """Accuracy (1 − Brier) of fixed vs learning, grouped by how many finished projects were known when predicting."""
    if d.empty:
        return pd.DataFrame()
    d = d.copy()
    d["known_bucket"] = pd.cut(d.known, [-1, 5, 15, 10_000], labels=["0–5", "6–15", "16+"])
    g = d.groupby("known_bucket", observed=True).agg(projects=("known", "size"), accuracy_fixed=("err_fixed", lambda x: 1 - x.mean()),
                                                     accuracy_learning=("err_learning", lambda x: 1 - x.mean())).reset_index()
    g["gain"] = g.accuracy_learning - g.accuracy_fixed
    return g


def gain_curve(d: pd.DataFrame, window: int = 15) -> pd.DataFrame:
    """One point per finished project, in the order its clue appeared: how many finished projects were known by then, and
    what learning added to accuracy over the last `window` projects. The more finished projects, the further the line goes."""
    if d.empty:
        return d
    d = d.reset_index(drop=True).copy()
    d["project"] = range(1, len(d) + 1)
    d["gain"] = (1 - d.err_learning) - (1 - d.err_fixed)
    d["gain_rolling"] = d.gain.rolling(window, min_periods=5).mean()
    d["accuracy_learning"] = (1 - d.err_learning).rolling(window, min_periods=5).mean()
    d["accuracy_fixed"] = (1 - d.err_fixed).rolling(window, min_periods=5).mean()
    return d.dropna(subset=["gain_rolling"])
