"""Reproduce the demo from scratch and measure its cost: python demo_run.py [--keep-cache] [--dry-run]

1. load every demo set (demo_docs/manifest.json) into its folder: algorithm only, work info by rules
2. AI reads the scanned page (the only file plain code cannot read)
3. AI checks the top 50 % of the CASES that pass the filter, one call each (cases the rules already understand, and
   table-only cases, need no AI)
4. run everything a second time: the cache makes it cost 0 tokens
Writes docs/demo_costs.json, which the deck uses (not with --keep-cache: then it only rebuilds the database, at 0 tokens).
--dry-run: no AI at all; prints how many calls the run would make.
"""
import json, shutil, sys
from pathlib import Path
from foresight import cases, db, pipeline

ROOT = Path(__file__).resolve().parent
MIN_CONF, TOP = 35, 50

def run_once(dry=False):
    pipeline.load_demo(ROOT, pipeline.demo_manifest(ROOT))
    for d in db.rows("SELECT id, read_by FROM documents"):
        if "not read" in (d["read_by"] or "") and not dry:
            pipeline.read_scans_later(d["id"])
    t = pipeline.table()
    cs, _ = pipeline.cases(t)
    sel = cases.select_for_ai(cs, MIN_CONF, TOP, skip_when_rules_know=True)
    if dry:
        print(f"dry run: {len(t)} signals -> {len(cs)} cases -> {len(sel)} AI calls "
              f"({int(sel.ai_checked.sum())} already answered)")
        return {}, pipeline.funnel(t, MIN_CONF, cs)
    pipeline.run_ai([int(i) for i in sel.rep_id])
    calls = db.rows("SELECT task, SUM(cached=0) fresh, SUM(cached) cached, SUM(tokens_in) tin, SUM(tokens_out) tout FROM ai_calls GROUP BY task")
    t = pipeline.table()
    return ({c["task"]: {k: int(c[k] or 0) for k in ("fresh", "cached", "tin", "tout")} for c in calls},
            pipeline.funnel(t, MIN_CONF, pipeline.cases(t)[0]))

if __name__ == "__main__":
    if "--dry-run" in sys.argv:
        db.DB.unlink(missing_ok=True)
        print(json.dumps(run_once(dry=True)[1], indent=1))
        sys.exit()
    if "--keep-cache" not in sys.argv:
        shutil.rmtree(db.DATA / "ai_cache", ignore_errors=True); (db.DATA / "ai_cache").mkdir()
    db.DB.unlink(missing_ok=True); shutil.rmtree(db.DATA / "files", ignore_errors=True)
    first, funnel = run_once()
    db.DB.unlink(); shutil.rmtree(db.DATA / "files", ignore_errors=True)
    second, _ = run_once()
    t = pipeline.table()
    cs, _ = pipeline.cases(t)
    kinds = t.groupby("source_kind").size().to_dict()
    out = {"first_run": first, "second_run": second, "funnel": funnel, "signals_by_source": kinds,
           "strong_final_60": int((cs.final >= 60).sum()), "min_conf": MIN_CONF, "top_pct": TOP}
    if "--keep-cache" in sys.argv:
        # the first run reused saved answers, so its token counts are 0: keep the measured costs from the last full run
        print("--keep-cache: database rebuilt; docs/demo_costs.json left unchanged (it holds the measured first-run cost)")
    else:
        (ROOT / "docs" / "demo_costs.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps(out, indent=1))
