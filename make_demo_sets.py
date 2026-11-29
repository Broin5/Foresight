"""Build the demo sets in demo_docs/ (run once; the result is committed): python make_demo_sets.py

Three sets, each loaded into its own folder in the app (the person can pick single files on the Files tab):

* current  -> folder "Demo · 2026 documents": the 2026 procurement documents, a notice table and a scanned page
* facility -> one folder per building: condition reports and project plans for Finnish schools (not procurement
              documents at all). The Mankala school example is in the past documents set.
* old      -> folder "Demo · past documents": documents and notices with historical publication dates and outcomes.

Known outcomes are kept in manifest.json, never inside the document text, so they cannot leak into the analysis.
Only outcomes that hold up are used: Precursor's AI check judged most document-based matches false alarms; those are left out.
Sources: Viran's dataset (notices.parquet, documents.parquet in ~/Downloads or $VIRAN_DATA), Precursor's confirmed
matches ($PRECURSOR_OUT) and the facility pack (~/Downloads/docs_import).
"""
import json, os, re, shutil, unicodedata
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent
DEMO = ROOT / "demo_docs"
DATA = Path(os.environ.get("VIRAN_DATA", Path.home() / "Downloads"))
PREC = Path(os.environ.get("PRECURSOR_OUT", Path.home() / "Files" / "Claude god" / "outputs"))
PACK = Path(os.environ.get("FACILITY_PACK", Path.home() / "Downloads" / "docs_import"))
CURRENT, OLD = "Demo · 2026 documents", "Demo · past documents"  # 'Old docs' in the app is automatic: completed jobs only
SETS = {"current": "2026 procurement documents", "facility": "Building projects (condition reports, project plans)",
        "old": "Past demo documents"}


def slug(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def notice(ref: str, n: pd.DataFrame) -> dict:
    r = n[n.notice_ref == ref].iloc[0]
    return {"date": str(r.published_at)[:10], "title": r.title, "url": r.url, "buyer": r.buyer_name, "country": r.country,
            "type": r.notice_type}


def main():
    old_man = {m["file"]: m for m in json.loads((DEMO / "manifest.json").read_text(encoding="utf-8"))}
    n = pd.read_parquet(DATA / "notices.parquet", columns=["notice_ref", "tender_id", "notice_type", "published_at", "title",
                                                           "buyer_name", "country", "url", "lots"])
    n["tender_id"] = n.tender_id.astype(str)
    conf = pd.read_parquet(PREC / "confirmed.parquet")
    for d in ("current", "facility", "old_docs"):
        (DEMO / d).mkdir(exist_ok=True)
    man = []

    # ---- current: the original demo documents, excluding records in the past documents set
    moved = {"en_dfo_air_travel_market_dialogue.txt": "S000364", "fi_seinajoki_school_furniture_rfi.txt": "S000283"}
    for f, m in old_man.items():
        if (m.get("set") not in (None, "current") and f not in moved) or f.startswith("old_notice_feed"):
            continue  # built below (re-running the script is safe)
        src = DEMO / f if (DEMO / f).exists() else DEMO / m.get("path", f)
        if f in moved:
            c = conf[conf.signal_id == moved[f]].iloc[0]
            dst = DEMO / "old_docs" / f
            shutil.move(src, dst) if src != dst and src.exists() else None
            man.append({**{k: v for k, v in m.items() if k not in ("path", "set", "folder")}, "path": f"old_docs/{f}",
                        "set": "old", "folder": OLD,
                        "known_outcome": {"tender_date": str(c.match_date)[:10], "title": c.match_title, "url": c.match_url,
                                          "subject": "doc", "how_found": "Precursor match (same buyer, CPV, title words), AI-verified: "
                                          + ("strong" if f.startswith("en_dfo") else "plausible")}})
        else:
            dst = DEMO / "current" / f
            shutil.move(src, dst) if src != dst and src.exists() else None
            man.append({**{k: v for k, v in m.items() if k not in ("path", "set", "folder")}, "path": f"current/{f}",
                        "set": "current", "folder": CURRENT})

    # ---- facility pack: strip our own header lines (they hold the report date and link, which belong in the manifest)
    pack = json.loads((PACK / "documents.json").read_text(encoding="utf-8"))
    fac = {f["facility_id"]: f for f in pack["facilities"]}
    folders = {"F1": OLD, "F2": "Kaukajärvi school · Tampere", "F3": "Kansakoulunkatu school · Järvenpää"}
    for d in pack["documents"]:
        raw = (PACK / "text" / f"{d['doc_id']}.txt").read_text(encoding="utf-8")
        text = "\n".join(ln for ln in raw.splitlines() if not ln.startswith("# "))
        f = f"fi_{d['doc_id']}_{slug(fac[d['facility_id']]['name'])}.txt"
        (DEMO / "facility" / f).write_text(text.strip() + "\n", encoding="utf-8")
        F = fac[d["facility_id"]]
        e = {"file": f, "path": f"facility/{f}", "set": "facility" if d["facility_id"] != "F1" else "old",
             "folder": folders[d["facility_id"]], "original_filename": d.get("original_filename") or d["title"],
             "buyer": F["buyer"].split(" (")[0].split(" / ")[0], "country": "FI", "doc_date": d["report_date"],
             "source_url": d["source_url"], "procedure": d["title"], "facility": f"{F['name']}, {F['address']}",
             "date_note": d.get("public_evidence")}
        po = F.get("procurement_outcome") or {}
        if po.get("first_notice_date"):
            e["known_outcome"] = {"tender_date": po["first_notice_date"], "title": po["first_notice"], "url": po["first_notice_url"],
                                  "subject": "doc", "how_found": "renovation tender of the same building (address), Hilma / TED",
                                  "value_eur": po.get("estimated_value_eur")}
        man.append(e)

    # ---- old documents from the dataset whose match the AI check confirmed
    docs = pd.read_parquet(DATA / "documents.parquet", columns=["tender_id", "notice_ref", "filename", "text"])
    docs["tender_id"] = docs.tender_id.astype(str)
    for sid, subject in (("S000202", "item:furniture"), ("S000118", "doc")):
        c = conf[conf.signal_id == sid].iloc[0]
        row = docs[(docs.notice_ref == c.notice_ref) & (docs.filename == c.filename)].iloc[0]
        nm = notice(c.notice_ref, n)
        f = f"{nm['country'].lower()}_{slug(c.buyer)[:30].strip('_')}_{sid}.txt"
        (DEMO / "old_docs" / f).write_text(row.text, encoding="utf-8")
        man.append({"file": f, "path": f"old_docs/{f}", "set": "old", "folder": OLD, "original_filename": c.filename,
                    "buyer": c.buyer, "country": nm["country"], "doc_date": str(c.signal_date)[:10], "source_url": c.evidence_url,
                    "procedure": nm["title"],
                    "known_outcome": {"tender_date": str(c.match_date)[:10], "title": c.match_title, "url": c.match_url,
                                      "subject": subject, "how_found": f"Precursor match ({c.reasons}), AI-verified: plausible"}})

    # ---- old notices: finished projects, successful AND failed. Every row is a notice whose story is over:
    #  * successful: a matching tender by the same buyer followed (Precursor match), on a known date
    #  * failed:     no matching tender within 12 months, and those 12 months ended before the data ends (2026-11-26)
    sm = pd.read_parquet(PREC / "signals_matched.parquet")
    sm = sm[(sm.observable == True) & sm.filename.isna()].copy()
    sm["sd"] = pd.to_datetime(sm.signal_date)
    sm = sm[sm.sd >= "2023-01-01"]
    hits = sm[(sm.hit == True) & (sm.lead_days >= 20)].sort_values(["score", "lead_days"], ascending=False).drop_duplicates("buyer_norm")
    miss = sm[(sm.hit == False) & (sm.sd <= pd.Timestamp("2025-11-26"))].sample(frac=1, random_state=7).drop_duplicates("buyer_norm")
    take = {"P6_MARKET_DIALOGUE": (15, 12), "P7_SECOND_CHANCE": (8, 6), "P8_STRETCHED_INCUMBENT": (5, 12), "P9_CONTRACT_CLOCK": (8, 5)}
    chosen = pd.concat([pd.concat([hits[hits.playbook == pb].head(h), miss[miss.playbook == pb].head(m)]) for pb, (h, m) in take.items()])
    chosen = chosen.drop_duplicates("notice_ref")
    rows_, by_ref = [], {}
    for c in chosen.itertuples():
        nm = notice(c.notice_ref, n)
        ref = c.notice_ref
        typ = {"prior_info": "prior information", "cancellation": "cancellation"}.get(nm["type"], nm["type"])
        rows_.append({"ref": ref, "notice type": typ, "published": nm["date"], "buyer": nm["buyer"], "country": nm["country"],
                      "title": nm["title"], "contract end": str(c.stated_date)[:10] if c.playbook == "P9_CONTRACT_CLOCK"
                      and pd.notna(c.stated_date) else ""})
        if c.hit:
            by_ref[ref] = {"tender_date": str(c.match_date)[:10], "title": c.match_title, "url": c.match_url,
                           "how_found": f"Precursor match: {c.reasons}"}
        else:
            by_ref[ref] = {"no_tender": True, "done_date": str((c.sd + pd.Timedelta(days=365)).date()),
                           "how_found": "no matching tender by this buyer within 12 months (Viran dataset, data to 2026-11-26)"}
    csv = "old_notice_feed_2023_2026.csv"
    for old in (DEMO / "old_docs").glob("old_notice_feed_*.csv"):
        old.unlink()
    pd.DataFrame(rows_).sort_values("published").to_csv(DEMO / "old_docs" / csv, index=False)
    n_ok = sum("tender_date" in v for v in by_ref.values())
    man.append({"file": csv, "path": f"old_docs/{csv}", "set": "old", "folder": OLD, "buyer": "", "country": "",
                "doc_date": "", "source_url": "Viran dataset notices.parquet",
                "procedure": f"{len(rows_)} finished past notices: {n_ok} led to a tender, {len(rows_) - n_ok} did not",
                "known_outcome": {"by_ref": by_ref}})
    for e in man:
        e["set_label"] = SETS[e["set"]]
    (DEMO / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(man)} demo files:", pd.Series([e['set'] for e in man]).value_counts().to_dict())


if __name__ == "__main__":
    main()
