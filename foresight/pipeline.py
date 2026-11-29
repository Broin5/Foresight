"""The whole flow: upload into a folder -> read -> work info by rules -> 10 checks -> algorithm confidence -> cases
-> filter -> AI check on the top X % of cases -> 50/50 score -> product + timing window (+ proof for old documents).

Every signal also gets a PRODUCT: what will be bought. Without AI it comes from the table's title column or from the item
dictionary (with CPV prefixes for matching); after an AI check, the AI's reading of the passage wins. Signals are then
grouped into CASES (foresight/cases.py): one future purchase, one score, one AI check.
"""
from __future__ import annotations
import datetime as dt, json, math, random, re
import pandas as pd
from . import ai, cases as cases_mod, extract, feedback, learn, reader, rules, scoring
from .lexicon import item_cpv_prefixes
from .db import connect, rows, j, DATA, INBOX, folder_id

FILES = DATA / "files"


def _effective(user: str, folder: str | None, found: str | None) -> tuple[str | None, str]:
    """A value typed by the user wins, then the folder's default, then what the rules found in the document."""
    if user and str(user).strip():
        return str(user).strip(), "typed on upload"
    if folder and str(folder).strip():
        return str(folder).strip(), "folder default"
    if found:
        return found, "found in the document by rules"
    return None, "not found"


def add_document(name: str, data: bytes, source: str = "", buyer: str = "", country: str = "", doc_date: str = "",
                 ai_read_scans: bool = False, max_scan_pages: int = 5, folder: str | None = None,
                 known_outcome: dict | None = None) -> dict:
    """Read + find work info + run the checks once per unique file (same bytes = reused, no work repeated).

    Text and tables are read by the algorithm. Scanned PDF pages are only read by AI if ai_read_scans is on (capped).
    Buyer, country and date: typed > folder default > found in the document. The date is never silently 'today'."""
    sha = reader.sha256(data)
    fid = folder_id(folder or INBOX)
    old = rows("SELECT id, read_by, folder_id FROM documents WHERE sha256=?", (sha,))
    if old:
        with connect() as c:
            if folder and old[0]["folder_id"] != fid:
                c.execute("UPDATE documents SET folder_id=? WHERE id=?", (fid, old[0]["id"]))
            if known_outcome:
                c.execute("UPDATE documents SET known_outcome_json=? WHERE id=?", (j(known_outcome), old[0]["id"]))
        return {"document_id": old[0]["id"], "reused": True, "read_by": old[0]["read_by"],
                "signals": len(rows("SELECT id FROM signals WHERE document_id=?", (old[0]["id"],)))}
    fd = rows("SELECT * FROM folders WHERE id=?", (fid,))[0]
    if reader.is_table(name):
        df = reader.read_table(name, data)
        found = rules.detect_table(df, set(rules.PLAYBOOKS), rules.rule_set())
        pages = [" | ".join(map(str, r)) for r in df.astype(str).values.tolist()]
        kind, read_by = "table", f"algorithm: {len(df)} table rows"
    else:
        pages = reader.read_bytes(name, data)
        scans = reader.scanned_pages(name, data, pages)
        read_ai = []
        if scans and ai_read_scans:
            for i in scans[:max_scan_pages]:
                pages[i] = ai.ocr_page(reader.page_png(data, i), name)
                read_ai.append(i + 1)
        found = rules.detect(pages, rules.rule_set())
        if scans:  # keep the file: unread pages can be read later, and a person can check the AI's reading against the page
            FILES.mkdir(exist_ok=True); (FILES / f"{sha}.pdf").write_bytes(data)
        kind = "text"
        read_by = f"algorithm: {len(pages) - len(scans)} text pages"
        if scans:
            read_by += (f"; AI read {len(read_ai)} scanned page(s)" if read_ai else "") + \
                       (f"; {len(scans) - len(read_ai)} scanned page(s) not read (switch on AI reading)" if len(scans) > len(read_ai) else "")
    info = extract.extract(name, pages, data, kind)
    eb, bsrc = _effective(buyer, fd["buyer"], extract.value(info, "buyer"))
    ec, csrc = _effective(country, fd["country"], extract.value(info, "country"))
    ed, dsrc = _effective(doc_date, None, extract.value(info, "doc_date"))
    info["_effective"] = {"buyer": bsrc, "country": csrc, "doc_date": dsrc}
    with connect() as c:
        did = c.execute("INSERT INTO documents (sha256, name, source, buyer, country, doc_date, kind, pages_json, n_pages, n_chars,"
                        " read_by, folder_id, info_json, known_outcome_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (sha, name, source, eb, ec, ed, kind, j(pages), len(pages), sum(map(len, pages)), read_by, fid, j(info),
                         j(known_outcome) if known_outcome else None)).lastrowid
        _insert_signals(c, did, found)
    return {"document_id": did, "reused": False, "signals": len(found), "pages": len(pages), "read_by": read_by,
            "info": info}


def _insert_signals(c, did: int, found: list[dict], source_kind: str | None = None):
    for s in found:
        c.execute("INSERT OR IGNORE INTO signals (document_id, playbook, family, rule, lang, page, match, quote, passage,"
                  " items_json, dates_json, item_in_quote, strong, source_kind, signal_date, row_buyer, stated_date, row_ref)"
                  " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (did, s["playbook"], s["family"], s["rule"], s["lang"], s["page"], s["match"], s["quote"], s["passage"],
                   j(s["items"]), j(s["dates"]), int(s["item_in_quote"]), int(s["strong"]),
                   source_kind or s.get("source_kind", "text"), s.get("signal_date"), s.get("row_buyer"), s.get("stated_date"),
                   s.get("row_ref")))


def reanalyse(document_id: int) -> dict:
    """Run the info rules and the checks again on a stored document (after the rules changed). 0 tokens.
    AI checks stay attached to signals whose sentence is unchanged."""
    d = rows("SELECT * FROM documents WHERE id=?", (document_id,))[0]
    pages = json.loads(d["pages_json"])
    if d["kind"] == "table":
        return {"signals": len(rows("SELECT id FROM signals WHERE document_id=?", (document_id,)))}
    info = extract.extract(d["name"], pages, None, d["kind"])
    old_info = json.loads(d["info_json"] or "{}")
    if "doc_date" in old_info and "doc_date" not in info:
        info["doc_date"] = old_info["doc_date"]  # e.g. PDF metadata, only readable from the original bytes
    info["_effective"] = old_info.get("_effective", {})
    found = rules.detect(pages, rules.rule_set())
    with connect() as c:
        c.execute("UPDATE documents SET info_json=? WHERE id=?", (j(info), document_id))
        _insert_signals(c, document_id, found)
    return {"signals": len(found)}


def ensure_analysed():
    """Older databases: documents without work info get it now (rules only, 0 tokens)."""
    for d in rows("SELECT id FROM documents WHERE info_json IS NULL"):
        reanalyse(d["id"])

def read_scans_later(document_id: int, max_pages: int = 5) -> dict:
    """AI reads the scanned pages of a document that was uploaded without AI reading, then the 9 checks run again."""
    d = rows("SELECT * FROM documents WHERE id=?", (document_id,))[0]
    data = (FILES / f"{d['sha256']}.pdf").read_bytes()
    pages = json.loads(d["pages_json"])
    scans = reader.scanned_pages(d["name"], data, pages)[:max_pages]
    for i in scans:
        pages[i] = ai.ocr_page(reader.page_png(data, i), d["name"])
    found = rules.detect(pages, rules.rule_set())
    read_by = f"algorithm: {len(pages) - len(scans)} text pages; AI read {len(scans)} scanned page(s)"
    with connect() as c:
        info = extract.extract(d["name"], pages, data, "text")
        info["_effective"] = json.loads(d["info_json"] or "{}").get("_effective", {})
        c.execute("UPDATE documents SET pages_json=?, n_chars=?, read_by=?, info_json=?, buyer=COALESCE(buyer, ?),"
                  " country=COALESCE(country, ?), doc_date=COALESCE(doc_date, ?) WHERE id=?",
                  (j(pages), sum(map(len, pages)), read_by, j(info), extract.value(info, "buyer"), extract.value(info, "country"),
                   extract.value(info, "doc_date"), document_id))
        _insert_signals(c, document_id, found, "ai-read page")
    return {"pages_read": len(scans), "signals": len(found)}

COUNTRY_COL = r"^country$|^maa$|^land$|^pays$|^kraj$|^country.?code$"

def _table_field(line: str, pattern: str) -> str | None:
    """A table row is stored as 'column: value | column: value'. Return the first column whose name matches."""
    for part in line.split(" | "):
        k, _, v = part.partition(": ")
        if v.strip() and re.search(pattern, k.strip(), re.I):
            return v.strip()
    return None

def _table_title(line: str) -> str | None:
    """The title / subject column of a table row names the product."""
    return _table_field(line, rules.COLS["title"])

def product(s: dict, aj: dict) -> tuple[str | None, str, list[str]]:
    """What will be bought, where that answer comes from, and CPV prefixes (from the item dictionary).

    Order: the AI's reading (if checked) > the table's title column > item-dictionary categories found in the text."""
    items = s.get("items") or []
    cpv = sorted({c for it in items for c in item_cpv_prefixes(it)})
    if aj.get("what"):
        return aj["what"], "AI check", cpv
    if s.get("source_kind") == "table":
        title = _table_title(s.get("quote") or "")
        if title:
            return title, "table title column", cpv
    if items:
        where = "named in the sentence" if s.get("item_in_quote") else "named near the sentence"
        return ", ".join(items), f"item dictionary ({where})", cpv
    if aj:
        return None, "the AI check found no clear product (often a false alarm)", cpv
    return None, "not named in the text: run the AI check to read it", cpv

def table() -> pd.DataFrame:
    """Every signal with its algorithm confidence, reasons, timing window, AI check and final score."""
    est = learn.current()
    sigs = rows("SELECT s.*, d.name AS doc_name, d.buyer, d.country, d.doc_date, d.source, d.folder_id, d.info_json,"
                " d.known_outcome_json, f.name AS folder, f.kind AS folder_kind"
                " FROM signals s JOIN documents d ON d.id=s.document_id LEFT JOIN folders f ON f.id=d.folder_id")
    retired = feedback.retired_ids()
    sigs = [s for s in sigs if s["rule"] not in retired]  # a person retired this rule: its signals stop counting
    if not sigs:
        return pd.DataFrame()
    checks = {r["signal_id"]: r for r in rows("SELECT * FROM ai_checks")}
    outs = {r["signal_id"]: r for r in rows("SELECT * FROM outcomes")}
    hist = {}
    for h in rows("SELECT * FROM ai_check_history ORDER BY id"):
        hist.setdefault(h["signal_id"], []).append(h)
    fams = {}
    for s in sigs:  # per document: family -> the sentences it fired on
        fams.setdefault(s["document_id"], {}).setdefault(s["family"], set()).add((s["quote"] or "")[:160])
    infos = {}
    recs = []
    for s in sigs:
        s["items"], s["dates"] = json.loads(s["items_json"]), json.loads(s["dates_json"])
        doc = {"doc_date": s["signal_date"] or s["doc_date"], "buyer": s["row_buyer"] or s["buyer"], "name": s["doc_name"]}
        # a table is one document but its rows are independent records: other rows don't count as agreement.
        # In a text document, a check counts as agreement only if it fired on ANOTHER sentence.
        own = (s["quote"] or "")[:160]
        doc_fams = {s["family"]} if s["source_kind"] == "table" else \
            {f for f, qs in fams[s["document_id"]].items() if f == s["family"] or qs - {own}}
        if s["document_id"] not in infos:
            infos[s["document_id"]] = json.loads(s["info_json"] or "{}")
        info = infos[s["document_id"]]
        algo, why = scoring.algorithm_confidence(s, doc, est, doc_fams)
        lo, hi, basis = scoring.timing_window(s, doc, est)
        a = checks.get(s["id"])
        aj = json.loads(a["result_json"]) if a else {}
        if aj.get("when"):
            try:
                y, m = map(int, aj["when"].split("-")[:2]); mid = dt.date(y, m, 15)
                lo, hi, basis = mid - dt.timedelta(days=45), mid + dt.timedelta(days=45), f"AI reading of the text: around {aj['when']}"
            except Exception:
                pass
        o = outs.get(s["id"])
        prod, prod_src, cpv = product(s, aj)
        prev = hist.get(s["id"], [])
        country = s["country"] or (_table_field(s["quote"] or "", COUNTRY_COL) if s["source_kind"] == "table" else None)
        recs.append(dict(id=s["id"], document=s["doc_name"], buyer=aj.get("buyer") or doc["buyer"], country=country,
                         doc_date=doc["doc_date"], source=s["source"], source_kind=s["source_kind"], playbook=s["playbook"],
                         playbook_name=rules.PLAYBOOKS[s["playbook"]][0], rule=s["rule"], lang=s["lang"], page=s["page"], match=s["match"],
                         quote=s["quote"], passage=s["passage"], items=", ".join(s["items"]), algo=algo, algo_reasons=why,
                         window_from=lo, window_to=hi, window_basis=basis,
                         ai_checked=a is not None, ai_probability=a["probability"] if a else None,
                         ai_verdict=a["verdict"] if a else None, ai=aj,
                         final=scoring.final_score(algo, a["probability"] if a else None),
                         product=prod, product_source=prod_src, cpv=", ".join(cpv),
                         ai_model=a["model"] if a else None, ai_at=a["created_at"] if a else None,
                         ai_history=[dict(probability=h["probability"], verdict=h["verdict"], at=h["checked_at"],
                                          what=json.loads(h["result_json"]).get("what")) for h in prev],
                         outcome=o["outcome"] if o else None,
                         document_id=s["document_id"], folder_id=s["folder_id"], folder=s["folder"], folder_kind=s["folder_kind"],
                         family=s["family"], items_list=s["items"], item_in_quote=bool(s["item_in_quote"]), row_ref=s["row_ref"],
                         doc_refs=extract.value(info, "refs") or [], facility_key=extract.facility_key(info),
                         facility_keys=extract.facility_keys(info),
                         facility_label=extract.value(info, "facility") or extract.value(info, "address"),
                         buyer_norm=extract.norm_buyer(doc["buyer"]), doc_title=extract.value(info, "title"),
                         title_source=(info.get("title") or {}).get("source"),
                         known_outcome=cases_mod.known_outcome_json(s["known_outcome_json"])))
    return pd.DataFrame(recs).sort_values(["final", "algo"], ascending=False).reset_index(drop=True)


def cases(t: pd.DataFrame | None = None) -> tuple[pd.DataFrame, dict]:
    """Signals grouped into cases (one future purchase each). See foresight/cases.py."""
    return cases_mod.build(table() if t is None else t)

def select_for_ai(t: pd.DataFrame, min_conf: int, top_pct: int) -> pd.DataFrame:
    """Low confidence is filtered out; the AI only sees the top X% of what remains.
    Table rows are structured records, already exact: they are scored by the algorithm alone."""
    passed = t[(t.algo >= min_conf) & (t.source_kind != "table")].sort_values("algo", ascending=False)
    k = math.ceil(len(passed) * top_pct / 100) if len(passed) else 0
    return passed.head(k)

def run_ai(ids: list[int], fresh: bool = False, cache_only: bool = False, teach: bool | None = None) -> list[dict]:
    """AI check these signals. Works for any signal, also by hand: filtered-out ones and table rows included.
    fresh=True re-checks: a new AI call that replaces the saved answer (the old one goes to the history)."""
    t = {r["id"]: r for r in rows("SELECT s.*, d.name, d.buyer, d.doc_date FROM signals s JOIN documents d ON d.id=s.document_id")}
    teach = feedback.teaching() if teach is None else teach  # switched on by 'Process decisions'
    saved_only = cache_only or (not fresh and not ai.has_key())  # without a key, use the saved answers and skip the rest
    done = []
    for i in ids:
        s = t[i]
        done.append(ai.check(s, {"buyer": s["row_buyer"] or s["buyer"], "name": s["name"], "doc_date": s["signal_date"] or s["doc_date"]},
                             fresh=fresh, cache_only=saved_only, examples=feedback.examples() if teach else None))
    done = [x for x in done if x is not None]
    if ids and not done and saved_only and not cache_only:
        raise RuntimeError("No saved AI answer here. For a new AI call, copy .env.example to .env and paste an OpenRouter key.")
    return done

def remove_ai(signal_id: int):
    """Undo an AI check by hand: the score goes back to the algorithm's alone."""
    ai.remove(signal_id)

def record_outcome(signal_id: int, outcome: str, tender_date: str | None = None, note: str = ""):
    """Store what really happened next to what we predicted at the time: training data for the planned learning loop.
    Scores do NOT change from this today."""
    t = table()
    r = t[t.id == signal_id].iloc[0]
    lead = None
    if outcome == "tender" and tender_date:
        try:
            lead = (dt.date.fromisoformat(tender_date) - dt.date.fromisoformat(str(r.doc_date)[:10])).days
        except ValueError:
            lead = None
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO outcomes (signal_id, playbook, rule, outcome, tender_date, lead_days, note, algo_at, ai_at,"
                  " final_at, window_from, window_to) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                  (signal_id, r.playbook, r.rule, outcome, tender_date, lead, note, int(r.algo),
                   None if pd.isna(r.ai_probability) else int(r.ai_probability), int(r.final), str(r.window_from), str(r.window_to)))

def funnel(t: pd.DataFrame, min_conf: int, cs: pd.DataFrame | None = None) -> dict:
    cs = cs if cs is not None else pd.DataFrame()
    return {"documents": len(rows("SELECT id FROM documents")), "signals": len(t),
            "cases": len(cs), "passed": int((cs.algo >= min_conf).sum()) if len(cs) else 0,
            "ai_checked": int(cs.ai_checked.sum()) if len(cs) else 0,
            "signals_passed": int((t.algo >= min_conf).sum()) if len(t) else 0}


# ------------------------------------------------------------------ folders: group documents (a building, a buyer, a procedure)
def folders() -> list[dict]:
    return rows("SELECT f.*, (SELECT COUNT(*) FROM documents d WHERE d.folder_id=f.id) AS n_docs FROM folders f "
                "ORDER BY CASE f.kind WHEN 'inbox' THEN 0 ELSE 1 END, f.name")


def create_folder(name: str, buyer: str = "", country: str = "", note: str = "", kind: str = "normal") -> int:
    name = name.strip()
    if not name:
        raise ValueError("A folder needs a name.")
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO folders (name, kind, buyer, country, note) VALUES (?,?,?,?,?)",
                  (name, kind, buyer.strip() or None, country.strip().upper() or None, note.strip() or None))
    return folder_id(name)


def update_folder(fid: int, name: str, buyer: str, country: str, note: str):
    with connect() as c:
        c.execute("UPDATE folders SET name=?, buyer=?, country=?, note=? WHERE id=?",
                  (name.strip(), buyer.strip() or None, country.strip().upper() or None, note.strip() or None, fid))


def delete_folder(fid: int):
    """The documents go back to the Inbox; nothing is lost. The Inbox cannot be deleted."""
    f = rows("SELECT kind FROM folders WHERE id=?", (fid,))[0]
    if f["kind"] == "inbox":
        raise ValueError("The Inbox cannot be deleted.")
    with connect() as c:
        c.execute("UPDATE documents SET folder_id=? WHERE folder_id=?", (folder_id(INBOX), fid))
        c.execute("DELETE FROM folders WHERE id=?", (fid,))


def move_documents(doc_ids: list[int], fid: int):
    with connect() as c:
        c.executemany("UPDATE documents SET folder_id=? WHERE id=?", [(fid, int(d)) for d in doc_ids])


def update_document(doc_id: int, buyer: str | None, country: str | None, doc_date: str | None):
    """A person corrects the work info. Their value wins from now on."""
    d = rows("SELECT info_json FROM documents WHERE id=?", (doc_id,))[0]
    info = json.loads(d["info_json"] or "{}")
    eff = info.setdefault("_effective", {})
    for k, v in (("buyer", buyer), ("country", country), ("doc_date", doc_date)):
        if v is not None:
            eff[k] = "corrected by a person"
    with connect() as c:
        c.execute("UPDATE documents SET buyer=COALESCE(?, buyer), country=COALESCE(?, country), doc_date=COALESCE(?, doc_date),"
                  " info_json=? WHERE id=?", (buyer or None, (country or "").upper() or None, doc_date or None, j(info), doc_id))


def delete_documents(doc_ids: list[int]):
    """Remove documents from Foresight (their signals, AI checks and outcomes too). Saved AI answers stay in the cache."""
    with connect() as c:
        for d in doc_ids:
            sids = [r[0] for r in c.execute("SELECT id FROM signals WHERE document_id=?", (int(d),))]
            for tbl in ("ai_checks", "ai_check_history", "outcomes"):
                c.executemany(f"DELETE FROM {tbl} WHERE signal_id=?", [(x,) for x in sids])
            c.execute("DELETE FROM signals WHERE document_id=?", (int(d),))
            c.execute("DELETE FROM documents WHERE id=?", (int(d),))


def documents(fid: int | None = None) -> pd.DataFrame:
    q = ("SELECT d.id, d.name, d.kind, d.buyer, d.country, d.doc_date, d.n_pages, d.read_by, d.source, d.folder_id, f.name AS folder,"
         " d.info_json, d.known_outcome_json, (SELECT COUNT(*) FROM signals s WHERE s.document_id=d.id) AS n_signals"
         " FROM documents d LEFT JOIN folders f ON f.id=d.folder_id")
    r = rows(q + (" WHERE d.folder_id=?" if fid else "") + " ORDER BY d.id DESC", (fid,) if fid else ())
    return pd.DataFrame(r)


# ------------------------------------------------------------------ demo sets: pick which files to load, and into which folder
def demo_manifest(root) -> list[dict]:
    return json.loads((root / "demo_docs" / "manifest.json").read_text(encoding="utf-8"))


def load_demo(root, entries: list[dict], folder_override: str | None = None) -> list[dict]:
    out = []
    for m in entries:
        folder = folder_override or INBOX
        r = add_document(m["file"], (root / "demo_docs" / m["path"]).read_bytes(), m.get("source_url", ""), m.get("buyer", ""),
                         m.get("country", ""), m.get("doc_date", ""), folder=folder, known_outcome=m.get("known_outcome"))
        out.append({"file": m["file"], **r})
    return out


def reanalyse_all() -> int:
    """After a person adds, approves or retires a rule: run the rules again on every stored document (0 tokens)."""
    ids = [d["id"] for d in rows("SELECT id FROM documents")]
    for i in ids:
        reanalyse(i)
    return len(ids)


def ai_read_pages(document_id: int) -> list[dict]:
    """Pages the AI read (scans): the page image next to the AI's text, so a person can verify the source."""
    d = rows("SELECT * FROM documents WHERE id=?", (document_id,))[0]
    f = FILES / f"{d['sha256']}.pdf"
    if not f.exists() or "AI read" not in (d["read_by"] or ""):
        return []
    data = f.read_bytes()
    pages = json.loads(d["pages_json"])
    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        native = [p.get_text() for p in pdf]
    return [{"page": i + 1, "png": reader.page_png(data, i), "ai_text": pages[i]}
            for i, t in enumerate(native) if len((t or "").strip()) < reader.SCANNED_CHARS and i < len(pages)]


def pages_by_doc() -> list[tuple[str, list[str]]]:
    return [(d["name"], json.loads(d["pages_json"])) for d in rows("SELECT name, pages_json FROM documents WHERE kind='text'")]


def sync_demo(root) -> None:
    """Move files out of retired folders and load the starter demo once."""
    man = demo_manifest(root)
    by_name = {m["file"]: m for m in man}
    with connect() as c:
        retired = "kind IN ('old', 'demo') OR name IN ('Demo · 2026 documents', 'Demo · past documents')"
        c.execute("UPDATE documents SET folder_id=(SELECT id FROM folders WHERE name=?)"
                  f" WHERE folder_id IN (SELECT id FROM folders WHERE {retired})", (INBOX,))
        c.execute(f"DELETE FROM folders WHERE {retired}")
        for d in c.execute("SELECT id, name FROM documents WHERE known_outcome_json IS NULL").fetchall():
            known = by_name.get(d["name"], {}).get("known_outcome")
            if known:
                c.execute("UPDATE documents SET known_outcome_json=? WHERE id=?", (j(known), d["id"]))
    remove_auto_completed()
    if feedback.setting("demo_all_loaded") != "1":
        have = {d["name"] for d in rows("SELECT name FROM documents")}
        load_demo(root, [m for m in man if m["file"] not in have])
        feedback.set_setting("demo_all_loaded", "1")
    seed_demo_results(man)


def seed_demo_results(entries: list[dict]) -> None:
    """Sample nine documented outcomes of each kind. Leave the other demo cases open."""
    if feedback.setting("sample_results_loaded") == "1":
        return
    sample_files = {m["file"] for m in entries if m.get("known_outcome", {}).get("by_ref")}
    available, _ = cases()
    candidates = {"right": [], "wrong": []}
    today = dt.date.today().isoformat()
    for case in available.to_dict("records"):
        if case["rep_source_kind"] != "table" or not sample_files.intersection(case["documents"]):
            continue
        known = case["known_outcome"] or {}
        verdict = "right" if known.get("tender_date") else "wrong"
        done = known.get("tender_date") or (known.get("done_date") if known.get("no_tender") else None)
        if done and case["first_seen"] and case["first_seen"] <= done <= today:
            candidates[verdict].append((case, verdict, done))
    rng = random.Random(42)
    samples = [sample for group in candidates.values() for sample in
               rng.sample(sorted(group, key=lambda x: x[0]["rep_quote"]), min(9, len(group)))]
    feedback.seed_sample_results(samples)


def remove_auto_completed() -> int:
    """Remove old synthetic results and the takes created with them."""
    with connect() as c:
        c.execute("DELETE FROM taken WHERE EXISTS (SELECT 1 FROM feedback f"
                  " WHERE f.case_key=taken.case_key AND f.source='demo' AND f.signal_date=taken.taken_at)")
        return c.execute("DELETE FROM feedback WHERE source='demo'").rowcount
