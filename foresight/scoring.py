"""Step 3: algorithm confidence (0-100, every point explained) and the timing window. No AI.

confidence = track record  (0-40) how often this playbook was followed by a real tender (learned estimate)
           + specifics     (0-35) the clause names WHAT (item) and WHEN (a future date), in future-tense wording
           + context       (0-25) the document is recent, the buyer is known, other checks fire in the same document
Final score after an AI check = 50% algorithm + 50% AI probability.
"""
from __future__ import annotations
import datetime as dt

TODAY = dt.date.today()

def _d(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None

def algorithm_confidence(sig: dict, doc: dict, est: dict, doc_families: set) -> tuple[int, list[str]]:
    e = est[sig["playbook"]]
    pts, why = 0, []
    track = round(40 * min(1.0, e["p_follow"] / 0.5))
    if e["status"] == "failed":
        track = min(track, 10)
    pts += track
    results = f", completed jobs: {e['right']} Yes and {e['wrong']} No" if e.get("right") or e.get("wrong") else ""
    why.append(f"+{track} track record: estimated {e['p_follow']:.0%} chance a tender follows ({e['status']}{results})")
    items, dates = sig.get("items") or [], sig.get("dates") or []
    if items and sig.get("item_in_quote"):
        pts += 10; why.append(f"+10 the sentence names what is bought ({', '.join(items[:2])})")
    elif items:
        pts += 5; why.append(f"+5 the surrounding text names what is bought ({', '.join(items[:2])})")
    known_date = _d(doc.get("doc_date"))
    ddate = known_date or TODAY
    future = [d for d in map(_d, dates) if d and d > ddate]
    if future:
        pts += 15; why.append(f"+15 the sentence states a future date ({min(future)})")
    if sig.get("strong"):
        pts += 10; why.append("+10 future-tense wording (will / planned / later …)")
    if not known_date:
        why.append("+0 document date unknown (set it on the Files tab, or the rules could not find it)")
    elif (TODAY - ddate).days <= 548:
        pts += 10; why.append(f"+10 recent document ({ddate})")
    if doc.get("buyer"):
        pts += 5; why.append("+5 buyer known")
    if sig.get("source_kind") == "table":
        pts += 5; why.append("+5 structured record (table row: type and dates are exact fields)")
    others = doc_families - {sig["family"]}
    if others:  # only other sentences count: two rules firing on the same sentence are one piece of evidence
        pts += 10; why.append(f"+10 other checks fire in other sentences of the same document ({', '.join(sorted(others))})")
    return int(min(100, pts)), why

def timing_window(sig: dict, doc: dict, est: dict) -> tuple[dt.date, dt.date, str]:
    """When should the tender appear? A stated date wins; otherwise the learned lead-time window."""
    e = est[sig["playbook"]]
    ddate = _d(doc.get("doc_date")) or TODAY
    future = sorted(d for d in map(_d, sig.get("dates") or []) if d and d > ddate)
    fam = sig["family"]
    if future and fam in ("EXPIRY", "CLOCK"):
        end = future[0]
        return end - dt.timedelta(days=400), end - dt.timedelta(days=30), f"before the stated end {end} (re-tenders land ~11 months ahead)"
    if future and fam == "INTERIM":
        end = future[0]
        return end - dt.timedelta(days=120), end, f"before the interim contract ends {end}"
    if future and fam in ("SEPARATE", "PHASE", "INTENT", "FACILITY"):
        d = future[0]
        return d - dt.timedelta(days=90), d + dt.timedelta(days=90), f"around the stated date {d}"
    lo, hi = ddate + dt.timedelta(days=e["lead_lo"]), ddate + dt.timedelta(days=e["lead_hi"])
    start = "document date" if _d(doc.get("doc_date")) else "today (document date unknown)"
    return lo, hi, f"{start} + {e['lead_lo']}–{e['lead_hi']} days ({e['lead_basis']})"

def final_score(algo: int, ai_prob: int | None) -> int:
    return algo if ai_prob is None else round(0.5 * algo + 0.5 * ai_prob)
