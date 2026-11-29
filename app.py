"""Foresight: find tomorrow's tenders in today's documents.

Files in folders -> read (algorithm; AI only for scanned pages, opt-in) -> work info by rules (who, what, when, ref, value,
building) -> 10 algorithm checks (no AI) -> CASES (one future purchase each, linked across documents) -> low confidence
filtered -> AI check on the top X % of cases only (one call per case) -> final = 50 % algorithm + 50 % AI -> product +
timing window -> proof on old documents whose later tender is known.
Run:  .venv/bin/streamlit run app.py   (or press Run in PyCharm / `python app.py`: it starts Streamlit and opens the browser)
"""
import sys

if __name__ == "__main__":
    from streamlit import runtime
    if not runtime.exists():  # started as a plain script (e.g. PyCharm Run): relaunch under Streamlit
        from streamlit.web import cli
        sys.argv = ["streamlit", "run", __file__, *sys.argv[1:]]
        sys.exit(cli.main())

import datetime as dt
import json
from collections import Counter
from pathlib import Path
import altair as alt
import pandas as pd
import streamlit as st
from foresight import ai, cases as cases_mod, feedback, learn, pipeline
from foresight.db import rows
from foresight.rules import PLAYBOOKS, ALL_RULES, family_to_code

st.set_page_config(page_title="Foresight", page_icon="🔭", layout="wide")
ROOT = Path(__file__).resolve().parent
VERDICT = {"strong": "green", "plausible": "blue", "weak": "orange", "false alarm": "red"}
VERDICT_HELP = {"strong": "a clear future procurement with specifics (what, who or when)",
                "plausible": "probably a future procurement, but details are missing",
                "weak": "a hint only: vague wording or no plan",
                "false alarm": "boilerplate about the current procedure, or no future purchase at all"}
FIELD_NAMES = {"buyer": "Buyer", "title": "What (title)", "refs": "Reference numbers", "doc_date": "Document date",
               "deadline": "Tender deadline", "value": "Value / budget", "cpv": "CPV codes", "products": "Products named",
               "address": "Address", "facility": "Building", "country": "Country", "language": "Language",
               "contact_domains": "Contact domains", "note": "Note"}
N_CHECKS = len(PLAYBOOKS)
pipeline.ensure_analysed()
if "starter_demo_synced" not in st.session_state:
    pipeline.sync_demo(ROOT)
    st.session_state["starter_demo_synced"] = True
EST = learn.current()


def explain(title: str, body: str, expanded: bool = False):
    """A collapsible explanation box. Every part of the website has one."""
    with st.expander(f"ℹ️ {title}", expanded=expanded):
        st.markdown(body)


def short(x, n=60):
    x = "" if x is None or (isinstance(x, float) and pd.isna(x)) else str(x)
    return x if len(x) <= n else x[: n - 1] + "…"


def has(x) -> bool:
    return x is not None and not (isinstance(x, float) and pd.isna(x)) and str(x).strip() != ""


TODAY = dt.date.today()


def time_filters(df: pd.DataFrame, key: str, *, past_option: bool = True) -> pd.DataFrame:
    """Filter by the predicted window and the date of the first public clue."""
    if df.empty:
        return df
    df = df.assign(window_status="Current")
    df.loc[df.window_to < TODAY, "window_status"] = "Past"
    df.loc[df.window_from > TODAY, "window_status"] = "Upcoming"
    t1, t2, t3 = st.columns([2, 2, 2])
    options = ["All", "Past", "Current", "Upcoming"] if past_option else ["All", "Current", "Upcoming"]
    state = t1.selectbox("Window status", options, key=f"{key}_state",
                         help="Current includes today. Upcoming starts after today.")
    win = t2.date_input("Expected tender between", value=(), key=f"{key}_win", format="YYYY-MM-DD",
                        help="Shows cases whose expected window overlaps these dates. Leave empty for all.")
    seen = t3.date_input("Clue public between", value=(), key=f"{key}_seen", format="YYYY-MM-DD",
                         help="When the first document pointing to the case was public. Leave empty for all.")
    if state != "All":
        df = df[df.window_status == state]
    if isinstance(win, (tuple, list)) and len(win) == 2:
        df = df[(df.window_to >= win[0]) & (df.window_from <= win[1])]
    if isinstance(seen, (tuple, list)) and len(seen) == 2:
        fs = pd.to_datetime(df.first_seen, errors="coerce").dt.date
        df = df[fs.notna() & (fs >= seen[0]) & (fs <= seen[1])]
    return df


def folder_label(f: dict) -> str:
    icon = {"inbox": "📥"}.get(f["kind"], "📁")
    return f"{icon} {f['name']} ({f['n_docs']})"


# ------------------------------------------------------------------ sidebar
FOLDERS = pipeline.folders()
folders_by_id = {f["id"]: f for f in FOLDERS}
folder_labels = {0: "🗂️ All files", **{f["id"]: folder_label(f) for f in FOLDERS}}
if st.session_state.get("folder_pick", 0) not in folder_labels:
    st.session_state["folder_pick"] = 0
saved_folders = st.session_state.get("case_folders", [])
if any(fid not in folders_by_id for fid in saved_folders):
    st.session_state["case_folders"] = [fid for fid in saved_folders if fid in folders_by_id]


def browse_case_folder():
    selected = st.session_state["case_folders"]
    st.session_state["folder_pick"] = selected[0] if len(selected) == 1 else 0


def filter_cases_by_browsed_folder():
    selected = st.session_state["folder_pick"]
    st.session_state["case_folders"] = [selected] if selected else []


with st.sidebar:
    st.header("Settings")
    min_conf = st.slider("Filter: minimum algorithm confidence", 0, 100, 35, 5,
                         help="Cases below this are hidden by default. Enable low-confidence cases to show and check them.")
    top_pct = st.slider("AI check: top X % of eligible cases", 0, 100, 50, 10,
                        help="The bulk check ranks eligible cases that are still waiting for an AI answer.")
    folder_filter = st.multiselect("Show cases from these folders", list(folders_by_id),
                                   format_func=lambda fid: folders_by_id[fid]["name"], key="case_folders",
                                   on_change=browse_case_folder, help="Choose folders for Cases and Timeline. Empty shows all folders.")
    st.divider()
    st.caption(f"AI model: `{ai.model()}`")
    st.caption("API key: ✅ found" if ai.has_key() else "API key: ❌ missing (copy .env.example to .env and paste the key)")
    st.caption("Final score = 50 % algorithm + 50 % AI probability. Without an AI check, the final score is the algorithm's.")
    explain("What these settings do", f"""
**Filter** (default 35). Enable **Include low-confidence cases** to show and bulk-check cases below the threshold.

**Top X %** (default 50). Each click checks the strongest X % of the eligible cases still waiting for an AI answer.
Each check sends one passage per case.

Across all folders, the bulk check skips cases whose rules found a buyer, product and date. Pick a folder to
double-check those cases too. Table-only cases can be checked on their cards.

**Folders.** Picking a folder in Files also filters Cases and Timeline. The sidebar can select several folders.

**Manual control.** On any case you can still press **AI check**, **Re-check** or **Remove**, whatever the sliders say.
""")
skip_known = not folder_filter

st.title("🔭 Foresight")
st.markdown(f"**Find tomorrow's tenders in today's documents.** Put public documents in folders. Plain rules read who buys, "
            f"what, when and the reference. {N_CHECKS} algorithm checks find early signals, and signals about the same future "
            "purchase become **one case**, also across documents. The AI only double-checks the strongest cases, once each.")
explain("New here? How to use this page in 5 steps", """
1. **1 · Files**: open **Demo files** and load what you want (or upload your own files into a folder). The work info the
   rules found in each file (buyer, title, reference, dates, value, building) is shown there. No AI is used for it.
2. **2 · Cases**: each card is **one future purchase**, with every sentence that points to it, from every document.
   Press **AI check the top X %** to let the AI double-check the strongest, or **AI check** on one case.
3. Read a card from top to bottom: **product** → **the evidence** → **why it scored like this** → **AI verdict** →
   **final score** and **expected tender window**.
4. **3 · Timeline** shows the expected windows. **4 · Completed** shows completed jobs and any known tender dates.
5. Press **📌 Take this job** to pin a case. When the job is over, answer **Yes** or **No** to record the result.
""")

t = pipeline.table()
all_cases, member_of = pipeline.cases(t)
cs = all_cases
DECISIONS = {d["case_key"]: d for d in feedback.decisions()}
TAKEN = feedback.taken()
FINISHED_IDS = DECISIONS.keys()
done_cases = all_cases[all_cases.case_id.isin(FINISHED_IDS)] if len(all_cases) else all_cases
if folder_filter and len(cs):
    selected_names = {folders_by_id[fid]["name"] for fid in folder_filter}
    cs = cs[cs.folders.map(lambda names: not selected_names.isdisjoint(names))].reset_index(drop=True)
scoped_signals = t[t.folder_id.isin(folder_filter)] if folder_filter and len(t) else t
f = pipeline.funnel(scoped_signals, min_conf, cs)
visible_documents = sum(folders_by_id[fid]["n_docs"] for fid in folder_filter) if folder_filter else f["documents"]
c = st.columns(6)
c[0].metric("Documents", visible_documents, help="Unique files in the selected folders.")
c[1].metric(f"Signals ({N_CHECKS} checks)", f["signals"], help="Sentences or table rows where a check fired.")
c[2].metric("Cases", f["cases"], help="Future purchases: signals about the same purchase are grouped, also across documents.")
c[3].metric(f"Pass the filter (≥{min_conf})", f["passed"], help="Cases with algorithm confidence at or above the filter.")
c[4].metric("AI-checked cases", f["ai_checked"], help="Cases with an AI second opinion (one call each).")
c[5].metric("Strong cases (final ≥ 60)", int((cs.final >= 60).sum()) if len(cs) else 0, help="Worth acting on.")

tab_files, tab_cases, tab_time, tab_completed, tab_rules, tab_learn, tab_log, tab_how = st.tabs(
    ["1 · Files", "2 · Cases", "3 · Timeline", "4 · Completed", "5 · Rules", "6 · Learning", "7 · Cost log",
     "How it works"])
if st.session_state.get("learned_msg"):
    st.toast(st.session_state.pop("learned_msg"), icon="🧠")
if len(cs):
    cs["label"] = [cases_mod.likelihood(r, DECISIONS) for r in cs.to_dict("records")]

# ------------------------------------------------------------------ 1 files: folders, upload, demo picker, dataset, work info
with tab_files:
    explain("Folders, uploading and the work info", f"""
**Folders** group documents, for example one building, one buyer or one procedure.
- **📥 Inbox** gets every upload that has no folder.
- **📁 Your folders**: create as many as you like. A folder can have a default buyer and country, used when a document
  doesn't name them. Documents in the same folder about the same thing become **one case**.

**Reading** (no AI): text PDFs, Word, HTML and links are read by plain code with page numbers. Tables (CSV, Excel) are read
row by row. Only **scanned pages** need the AI, and only if you switch it on (high token use, so it is capped and saved).
The same file twice is recognised by its fingerprint and never processed again.

**Document details** are found automatically: plain rules read the labelled fields that public documents carry:
*Zamawiający*, *Hankintayksikkö*, *Oppdragsgiver*, *Contracting authority* → **buyer**; *nr referencyjny*, *diaarinumero*,
*Sak*, Hilma / TED numbers → **reference**; *Päiväys*, *Dato* → **date**; *Tarjousten jättöaika*, *Tilbudsfrist* →
**deadline**; CPV codes; amounts; the **street address and building name**. Each value shows where it was found.

**Buyer, country and date**: what you type wins, then the folder's default, then what the rules found. The date is
**never silently set to today**: if nothing is found, it stays empty and the card says so.
""")
    lc, rc = st.columns([1, 3])
    with lc:
        st.markdown("**Folders**")
        selected_folder = st.radio("Folders", list(folder_labels), format_func=folder_labels.__getitem__,
                                   label_visibility="collapsed", key="folder_pick",
                                   on_change=filter_cases_by_browsed_folder)
        sel = folders_by_id.get(selected_folder)
        with st.popover("➕ New folder", width="stretch"):
            nf = st.text_input("Name", placeholder="e.g. Mankala school · Järvenpää")
            nb = st.text_input("Default buyer (optional)")
            nc = st.text_input("Default country (optional)", placeholder="FI")
            nn = st.text_input("Note (optional)")
            if st.button("Create folder", type="primary", disabled=not nf.strip()):
                try:
                    pipeline.create_folder(nf, nb, nc, nn); st.rerun()
                except ValueError as e:
                    st.error(str(e))
        if sel and sel["kind"] == "normal":
            with st.popover("✏️ Edit or delete folder", width="stretch"):
                en = st.text_input("Name", sel["name"], key="ef_n")
                eb = st.text_input("Default buyer", sel["buyer"] or "", key="ef_b")
                ec = st.text_input("Default country", sel["country"] or "", key="ef_c")
                eo = st.text_input("Note", sel["note"] or "", key="ef_o")
                if st.button("Save", key="ef_save"):
                    pipeline.update_folder(sel["id"], en, eb, ec, eo); st.rerun()
                st.caption("Deleting a folder moves its documents to the Inbox. Nothing is lost.")
                sure = st.checkbox("Yes, I am sure", key="ef_sure")
                if st.button("Delete this folder", key="ef_del", disabled=not sure):
                    pipeline.delete_folder(sel["id"]); st.rerun()
        if sel and sel.get("note"):
            st.caption(sel["note"])

    with rc:
        with st.expander("⬆️ Upload files or a link", expanded=not f["documents"]):
            files = st.file_uploader("Public documents (PDF, Word, text, HTML) or tables (CSV, Excel)", accept_multiple_files=True,
                                     type=["pdf", "docx", "txt", "html", "htm", "csv", "xlsx", "tsv"])
            url = st.text_input("…or a link to a public document")
            names = [x["name"] for x in FOLDERS]
            up_folder = st.selectbox("Put them in folder", names, index=names.index(sel["name"]) if sel and sel["name"] in names else 0)
            a, b, cc = st.columns(3)
            buyer = a.text_input("Buyer", placeholder="empty = found in the document",
                                 help="Leave empty: the folder default or the rules fill it. +5 confidence when known.")
            country = b.text_input("Country", placeholder="empty = found in the document", help="Two-letter code, e.g. NO, FI, PL.")
            ddate = cc.date_input("Document date", None, help="Leave empty: the rules read it from the document. Timing windows "
                                                              "are counted from this date.")
            sc1, sc2 = st.columns([3, 1])
            ai_scans = sc1.toggle("Let AI read scanned PDF pages (no text layer)", False,
                                  help="Only image-only pages need AI. High token use, so it is capped.")
            max_scans = sc2.number_input("max pages", 1, 50, 5, help="The most scanned pages the AI may read per file.")
            if st.button("Analyse", type="primary", disabled=not (files or url)):
                items = [(fl.name, fl.getvalue(), "upload") for fl in files or []]
                if url:
                    try:
                        n, d = pipeline.reader.read_url(url); items.append((n, d, url))
                    except Exception as e:
                        st.error(f"Could not read the link: {e}")
                for n, d, src in items:
                    try:
                        r = pipeline.add_document(n, d, src, buyer, country, str(ddate) if ddate else "", ai_scans,
                                                  int(max_scans), folder=up_folder)
                        st.success(f"{n}: " + ("already analysed, saved result reused (0 work)" if r["reused"]
                                               else f"{r['read_by']} → {r['signals']} signals"))
                    except Exception as e:
                        st.error(f"{n}: could not be read ({e})")
                st.rerun()

        with st.expander("🧪 Demo files: pick what to load"):
            man = pipeline.demo_manifest(ROOT)
            loaded = set(pipeline.documents()["name"]) if f["documents"] else set()
            dm = pd.DataFrame([{"load": m["file"] not in loaded, "set": m["set_label"], "file": m["file"],
                                "buyer": m.get("buyer") or "(each row)", "date": m.get("doc_date") or "",
                                "later tender": (m.get("known_outcome") or {}).get("tender_date")
                                or (f"{len(m['known_outcome']['by_ref'])} rows" if (m.get("known_outcome") or {}).get("by_ref") else ""),
                                "loaded": "✅" if m["file"] in loaded else "", "about": m.get("procedure") or ""} for m in man])
            sets = st.multiselect("Sets", sorted(dm.set.unique()), default=sorted(dm.set.unique()))
            view = dm[dm.set.isin(sets)]
            ed = st.data_editor(view, hide_index=True, width="stretch", disabled=[c for c in dm.columns if c != "load"],
                                column_config={"load": st.column_config.CheckboxColumn("Load", help="Tick the files to load"),
                                               "later tender": st.column_config.TextColumn(
                                                   "Later tender", help="Publication date from the historical record.")})
            target = st.selectbox("Into folder", names, index=names.index(sel["name"]) if sel else 0)
            pick = ed[ed.load].file.tolist()
            if st.button(f"Load {len(pick)} file(s)", type="primary", disabled=not pick):
                with st.spinner("Reading (no AI)…"):
                    res = pipeline.load_demo(ROOT, [m for m in man if m["file"] in pick],
                                             target)
                st.success(f"Loaded {len(res)} file(s) and found {sum(r['signals'] for r in res)} signals.")
                st.rerun()
            st.caption("**2026 procurement documents**: market dialogues, tender documents, a notice table, a scanned page. "
                       "**Building projects**: condition reports and project plans for Finnish schools, not procurement "
                       "documents at all. **Past demo documents** include public records with later tender dates.")

        docs = pipeline.documents(sel["id"] if sel else None)
        st.markdown(f"**{sel['name'] if sel else 'All files'}** · {len(docs)} document(s)")
        if docs.empty:
            st.info("No documents here yet. Upload files or load demo files.")
        if not docs.empty:
            sig_doc = dict(zip(t.id, t.document_id)) if len(t) else {}
            n_cases_doc = Counter()
            for sid, cids in member_of.items():
                for cid in set(cids):
                    n_cases_doc[(sig_doc.get(sid), cid)] += 1
            per_doc = Counter(d for d, _ in n_cases_doc)

            def info_of(x):
                return json.loads(x) if isinstance(x, str) and x else {}
            show = docs.copy()
            show["title"] = show.info_json.map(lambda x: short((info_of(x).get("title") or {}).get("value"), 70))
            show["refs"] = show.info_json.map(lambda x: ", ".join((info_of(x).get("refs") or {}).get("value") or [])[:60])
            show["buyer from"] = show.info_json.map(lambda x: info_of(x).get("_effective", {}).get("buyer", ""))
            show["date from"] = show.info_json.map(lambda x: info_of(x).get("_effective", {}).get("doc_date", ""))
            show["cases"] = show.id.map(lambda i: per_doc.get(i, 0))
            show["later tender"] = show.known_outcome_json.map(
                lambda x: (lambda k: k.get("tender_date") or (f"{len(k['by_ref'])} rows" if k.get("by_ref") else ""))(info_of(x)))
            cols = ["id", "name", "folder", "buyer", "buyer from", "country", "doc_date", "date from", "title", "refs",
                    "n_signals", "cases", "later tender", "read_by"]
            st.dataframe(show[cols], hide_index=True, width="stretch", column_config={
                "id": "ID", "name": "File", "folder": "Folder", "buyer": "Buyer", "buyer from": "Buyer from",
                "country": "Country", "doc_date": "Date", "date from": "Date from", "title": "What (title)", "refs": "Reference",
                "n_signals": st.column_config.NumberColumn("Signals"), "cases": st.column_config.NumberColumn("Cases"),
                "later tender": "Later tender (known)", "read_by": "Read by"})
            file_names = docs.set_index("id")["name"]
            m1, m2, m3 = st.columns([3, 2, 1])
            chosen = m1.multiselect("Select documents", show.id.tolist(),
                                    format_func=lambda i, names=file_names: f"{i} · {short(names[i], 50)}")
            dest = m2.selectbox("Move to folder", [x["name"] for x in FOLDERS], key="mv_dest")
            m3.markdown("&nbsp;")
            if m3.button("Move", disabled=not chosen):
                pipeline.move_documents(chosen, next(x["id"] for x in FOLDERS if x["name"] == dest)); st.rerun()
            if chosen:
                with st.popover(f"🗑️ Remove {len(chosen)} document(s) from Foresight"):
                    st.markdown("This removes the documents, their signals, AI checks and outcomes from Foresight's database. "
                                "Your original files are not touched, and saved AI answers stay in the cache.")
                    if st.button("Yes, remove them", type="primary"):
                        pipeline.delete_documents(chosen); st.rerun()

            st.markdown("**Document details**")
            dc1, dc2 = st.columns([4, 1])
            pick_doc = dc1.selectbox("Document", show.id.tolist(), format_func=lambda i, names=file_names: f"{i} · {names[i]}",
                                     label_visibility="collapsed")
            row = show.set_index("id").loc[pick_doc]
            verify = dc2.button("🔍 Verify reading", width="stretch", help="Shows how this file was read, and for pages the AI read, "
                                                                          "the page next to the AI's text.")
            if verify:
                pages_ai = pipeline.ai_read_pages(int(pick_doc))
                if pages_ai:
                    st.warning("The AI read these scanned pages; the rules then ran on its text. Compare before you trust it.")
                    for pg in pages_ai:
                        a_, b_ = st.columns(2)
                        a_.image(pg["png"], caption=f"page {pg['page']} (the scan)")
                        b_.text_area(f"AI's text of page {pg['page']}", pg["ai_text"], height=300, disabled=True,
                                     key=f"ocrt{pick_doc}_{pg['page']}")
                elif "not read" in (row.read_by or ""):
                    st.info("Some pages are scans that nobody has read yet. Use the button below to let the AI read them.")
                else:
                    st.success(f"Nothing to verify: {row.read_by}. Plain code read the exact text, no AI involved.")
            info = info_of(row.info_json)
            fields = [{"field": FIELD_NAMES.get(k, k), "value": ", ".join(map(str, v["value"])) if isinstance(v["value"], list)
                       else str(v["value"]), "found": v["source"] + (" (please check)" if v.get("weak") else "")}
                      for k, v in info.items() if not k.startswith("_") and isinstance(v, dict) and "value" in v]
            if fields:
                st.dataframe(pd.DataFrame(fields), hide_index=True, width="stretch")
            ko = info_of(row.known_outcome_json)
            if ko and ko.get("tender_date"):
                st.success(f"Later tender (known): **{ko['tender_date']}**: {short(ko.get('title'), 120)}")
            with st.expander("Correct buyer, country or date"):
                with st.form(f"edit{pick_doc}"):
                    nb_ = st.text_input("Buyer", row.buyer or "")
                    nc_ = st.text_input("Country", row.country or "")
                    nd_ = st.text_input("Document date (YYYY-MM-DD)", row.doc_date or "")
                    if st.form_submit_button("Save"):
                        try:
                            if nd_.strip():
                                dt.date.fromisoformat(nd_.strip())
                            pipeline.update_document(int(pick_doc), nb_.strip() or None, nc_.strip() or None, nd_.strip() or None)
                            st.rerun()
                        except ValueError:
                            st.error("Use the format YYYY-MM-DD.")
            if "not read" in (row.read_by or ""):
                with st.popover(f"🤖 Let the AI read the scanned pages of {row['name']}"):
                    st.markdown("Scanned pages need the AI to read them (high token use). Go ahead?")
                    if st.button("Yes, read them", key=f"ocr{pick_doc}", type="primary"):
                        try:
                            with st.spinner("AI is reading the scanned page(s)…"):
                                r = pipeline.read_scans_later(int(pick_doc))
                            st.success(f"AI read {r['pages_read']} page(s); the checks found {r['signals']} signal(s).")
                            st.rerun()
                        except Exception as e:
                            st.error(str(e))


# ------------------------------------------------------------------ 2 cases
def ai_button(label: str, sid: int, fresh: bool, key: str, **kw):
    """A manual AI action on one case (on its strongest sentence). Errors stay visible."""
    if st.button(label, key=key, **kw):
        try:
            with st.spinner("Asking the AI…"):
                pipeline.run_ai([int(sid)], fresh=fresh)
            st.rerun()
        except Exception as e:
            st.error(str(e))


def project_result(r, verdict: str):
    """Store how the project went, then show what the rules learned from it."""
    before = learn.current()
    if not feedback.record(r["case_id"], r["rep_id"], verdict, [e["rule"] for e in r["evidence"]], r["playbooks"],
                           r["rep_quote"], signal_date=r["first_seen"]):
        st.session_state["learned_msg"] = "Take the job before recording a result."
        st.rerun()
    after = learn.current()
    moves = "; ".join(f"{PLAYBOOKS[pb][0]} {before[pb]['p_follow']:.0%} → {after[pb]['p_follow']:.0%}" for pb in r["playbooks"])
    st.session_state["learned_msg"] = (f"Project {'successful' if verdict == 'right' else 'failed'}. The rules learned: {moves}. "
                                       "Every case these checks find now scores with the new record.")
    st.rerun()


def case_card(r, in_selection: bool, batch_min_conf: int):
    a = r["ai"] if isinstance(r["ai"], dict) else {}
    cid = r["case_id"]
    job = TAKEN.get(cid)
    dec = DECISIONS.get(cid)
    with st.container(border=True):
        lab = r.get("label", "")
        badge = {"Verified": "violet", "Very likely": "blue", "Likely": "blue", "Uncertain": "gray"}.get(lab, "gray")
        top = f":{badge}-background[**{lab}**] {cases_mod.LABELS.get(lab, ('', ''))[1]}"
        if job:
            done = f" · project **{'successful' if dec['verdict'] == 'right' else 'failed'}** ({dec.get('done_date') or ''})" if dec else ""
            owner = "DEMO RESULT" if dec and dec.get("source") == "sample" else "📌 YOUR JOB"
            top = f":orange-background[**{owner}**] taken {str(job['taken_at'])[:10]}{done} · " + top
        st.markdown(top)
        l, m, rr = st.columns([5, 2, 2])
        with l:
            folders = " · ".join(f"📁 {x}" for x in r["folders"])
            st.markdown(f"**{r['buyer'] or 'Unknown buyer'}** · {r['country'] or ''} · {' + '.join(f'`{x}`' for x in r['checks'])} · "
                        f"{r['n_signals']} signal(s) in {r['n_docs']} document(s) · {folders}")
            st.markdown(f"🛒 **Product:** {r['product']}" if has(r["product"]) else "🛒 **Product:** *not named yet*")
            st.caption(f"Product from: {r['product_source']}" + (f" · CPV prefixes: {r['cpv']}" if has(r["cpv"]) else ""))
            st.markdown(f"> {short(r['rep_quote'], 500)}")
            if a.get("gloss"):
                st.caption(f"EN: {a['gloss']}")
            if a.get("next_step"):
                st.markdown(f"**Next step for a supplier:** {a['next_step']}")
            if r["links"]:
                st.caption("🔗 Linked across documents: " + "; ".join(r["links"]))
            with st.expander(f"All evidence for this case ({r['n_signals']})"):
                for e in r["evidence"]:
                    ai_txt = "" if not has(e["ai"]) else f", AI {int(e['ai'])} %"
                    where = "row" if e["source_kind"] == "table" else "p."
                    st.markdown(f"- **{e['date'] or 'date unknown'}** · {e['document']} {where}{e['page']} · `{e['check']}` "
                                f"({e['rule']}, algo {e['algo']}{ai_txt})  \n  “{short(e['quote'], 300)}”")
            with st.expander("Why the algorithm scored it like this"):
                for w in r["algo_reasons"]:
                    st.markdown(f"- {w}")
            with st.expander("What the AI reads (the passage around the strongest sentence)"):
                st.caption("Only this passage is sent, not the documents: one call per case, small and cheap.")
                st.text(str(r["rep_passage"])[:2000])
            if r["ai_checked"]:
                with st.expander("The AI's full answer"):
                    st.markdown(f"- **Real future procurement?** {'yes' if a.get('signal_real') else 'no'}\n"
                                f"- **What:** {a.get('what') or '–'}\n- **Buyer:** {a.get('buyer') or '–'}\n"
                                f"- **When:** {a.get('when') or 'not stated'}\n- **Probability:** {r['ai_probability']:.0f} %"
                                f"{'' if a.get('quote_verified') else ' (capped at 50: quote not found in the passage)'}\n"
                                f"- **Verdict:** {a.get('verdict')} ({VERDICT_HELP.get(a.get('verdict'), '')})\n"
                                f"- **Decisive quote:** “{a.get('quote') or '–'}” "
                                f"{'✅ found word for word' if a.get('quote_verified') else '⚠ not found word for word'}\n"
                                f"- **Why:** {a.get('reason') or '–'}")
                    src = next((e for e in r["evidence"] if e["signal_id"] == r["ai_signal_id"]), None)
                    if src:
                        st.markdown(f"**Source the AI read:** {src['document']} p.{src['page']} (rule {src['rule']}). "
                                    "Check the quote there before you act.")
                        if src["source_kind"] == "ai-read page":
                            st.warning("This page was a scan read by the AI. Press **Verify reading** for this file on 1 · Files.")
                    st.caption(f"Checked {str(r['ai_at'])[:16]} UTC with `{r['ai_model']}`.")
            hist = r["ai_history"] if isinstance(r["ai_history"], list) else []
            if hist:
                with st.expander(f"Earlier AI answers ({len(hist)})"):
                    for h in reversed(hist):
                        st.markdown(f"- {str(h['at'])[:16]} UTC: **{h['probability']} %**, {h['verdict']}"
                                    + (f", product: {h['what']}" if h.get("what") else ""))
        with m:
            st.metric("Algorithm", r["algo"], help="0–100 from track record + specifics + context (+ agreeing documents). No AI.")
            sid = r["ai_signal_id"] if r["ai_checked"] else r["rep_id"]
            if r["ai_checked"]:
                prev = hist[-1] if hist else None
                st.metric("AI", f"{int(r['ai_probability'])}%",
                          delta=None if not prev or prev["probability"] is None else f"{int(r['ai_probability']) - int(prev['probability']):+d} vs before",
                          help="The AI's probability that a tender will really be published. Capped at 50 if its quote "
                               "is not found word for word.")
                st.markdown(f":{VERDICT.get(r['ai_verdict'], 'gray')}[**{str(r['ai_verdict']).upper()}**]"
                            + ("" if a.get("quote_verified") else " · ⚠ capped at 50"), help=VERDICT_HELP.get(r["ai_verdict"]))
                if a.get("reason"):
                    st.caption(a["reason"])
                ai_button("🔁 Re-check", sid, True, f"re{cid}", width="stretch",
                          help="Ask the AI again with a fresh call (costs tokens). The old answer is kept.")
                with st.popover("✖ Remove", width="stretch", help="Undo the AI check: back to the algorithm's score."):
                    st.markdown("Remove the AI check from this case? The answer is kept in its history.")
                    if st.button("Yes, remove it", key=f"rm{cid}", type="primary"):
                        pipeline.remove_ai(int(sid)); st.rerun()
            else:
                if not r["has_text"]:
                    st.caption("Table rows only: exact records, so the AI is not needed. You can still check by hand.")
                elif r["algo"] < batch_min_conf:
                    st.caption(f"Below the confidence filter ({batch_min_conf}). Enable low-confidence cases to include it in bulk checks.")
                elif skip_known and r["rules_know"]:
                    st.caption("Bulk checks across all folders skip this case. You can check it here or select its folder.")
                elif not in_selection:
                    st.caption(f"Passes the filter but is not in the top {top_pct} %.")
                else:
                    st.caption(f"In the top {top_pct} %: the bulk button above will check it.")
                ai_button("🤖 AI check", sid, False, f"ai{cid}", width="stretch",
                          help="Send the strongest sentence's passage to the AI now: one call for the whole case.")
        with rr:
            st.metric("Final score", r["final"], help="50 % algorithm + 50 % AI. Algorithm only until checked.")
            st.markdown(f"**Expected tender:** {r['window_from']:%b %Y} – {r['window_to']:%b %Y}")
            st.caption(r["window_basis"])
            k = r["known_outcome"] if isinstance(r["known_outcome"], dict) else None
            if k and k.get("tender_date"):
                timing = "Inside the predicted window" if r["proof_in_window"] else "Outside the predicted window"
                st.caption(f"Tender published {k['tender_date']} · {timing}")
            if not job:
                if st.button("📌 Take this job", key=f"tk{cid}", width="stretch", type="primary",
                             help="You go for this one. It is pinned on top of the list until you release it."):
                    feedback.take(cid, r["rep_id"], str(r["product"] or "")); st.rerun()
            else:
                st.markdown("**Was the project successful?**")
                if dec:
                    st.caption("Choose the other answer to correct the result.")
                if st.button("✅ Yes", key=f"ok{cid}", width="stretch", disabled=bool(dec and dec["verdict"] == "right")):
                    project_result(r, "right")
                if st.button("❌ No", key=f"no{cid}", width="stretch", disabled=bool(dec and dec["verdict"] == "wrong")):
                    project_result(r, "wrong")
                if not dec:
                    with st.popover("Release this job", width="stretch"):
                        st.markdown("Release this job and remove it from your pinned list?")
                        if st.button("Yes, release it", key=f"rl{cid}"):
                            feedback.release(cid); st.rerun()


with tab_cases:
    explain("What a case is, and how to read the card", f"""
A **case** is one future purchase. A document can hold several (a school plan names furniture, AV, ICT, a kitchen…),
and one purchase is often mentioned several times, in one document or in many. The rules group them:

| Inside one document | becomes |
|---|---|
| a table row | its own case |
| "X is procured separately", "next phase: X" | one case per item X (no item named → its own case) |
| a building project (condition report, project plan) | the construction case, **plus one case per fit-out item** the document names |
| market dialogue, contract expiry, declared intent… | the document's own subject: one case |

| Across documents, a link is made when… | shown on the card as |
|---|---|
| the same reference number appears (procedure no., Hilma, TED) | 🔗 same reference |
| the same street address or building name appears | 🔗 same building |
| a person put them in the same folder | 🔗 same folder |
| the same buyer and the same product (or a similar title) | 🔗 same buyer and product |

**One score per case:** its strongest signal, **+5 per extra document** that points to it (at most +10). Two rules firing
on the same sentence count once. **One AI check per case**, on its strongest sentence. **One window**: an AI-read month
beats a stated date, which beats past lead times.

**Window status** filters for past, current or upcoming windows. You can also filter by date range.

**Colours:** :violet-background[Verified] a completed job with a Yes result ·
:blue-background[Very likely] take it on · :blue-background[Likely] worth preparing for · :gray-background[Uncertain] keep an eye.

**📌 Take this job** pins the case. When it is over, answer **Yes** or **No** to record the result and update the rules.
**🤖 AI check the top {top_pct} %** checks the strongest unchecked cases (one call each); on a card, **🤖 AI check**,
**🔁 Re-check** (fresh call, old answer kept) and **✖ Remove** (asks first).
""")
    if cs.empty:
        st.info("No cases found in the selected folders." if folder_filter else
                "No cases yet. Load demo files or upload documents on the 1 · Files tab.")
    else:
        scope = ", ".join(folders_by_id[fid]["name"] for fid in folder_filter) or "All folders"
        batch_status = st.empty()
        b1, b2, b3 = st.columns([3, 2, 2])
        show_low = b3.toggle("Include low-confidence cases", False,
                             help=f"Show cases below {min_conf} and include them in bulk AI checks.")
        batch_min_conf = 0 if show_low else min_conf
        unchecked = cs[~cs.ai_checked]
        eligible = cases_mod.select_for_ai(unchecked, batch_min_conf, 100, skip_known)
        todo = cases_mod.select_for_ai(unchecked, batch_min_conf, top_pct, skip_known)
        sel_ids = set(todo.case_id)
        recheck_selection = cases_mod.select_for_ai(cs, batch_min_conf, top_pct, skip_known)
        done_sel = recheck_selection[recheck_selection.ai_checked]
        below_filter = int((cs.algo < min_conf).sum())
        hidden = f" · {below_filter} below confidence {min_conf}" if below_filter and not show_low else ""
        batch_status.caption(f"**{scope}** · {len(cs)} cases{hidden} · {len(eligible)} awaiting a bulk AI check.")
        if "ai_batch_checked" in st.session_state:
            checked = st.session_state.pop("ai_batch_checked")
            st.success(f"Checked {checked} case(s). The next batch uses the remaining unchecked cases.")
        if b1.button(f"🤖 AI check top {top_pct}% ({len(todo)} cases)", key="check_batch", type="primary",
                     disabled=todo.empty, help="One call per case. Saved answers are reused for free."):
            try:
                with st.spinner(f"AI is reading {len(todo)} passages…"):
                    answers = pipeline.run_ai([int(i) for i in todo.rep_id])
                st.session_state["ai_batch_checked"] = len(answers)
                st.rerun()
            except Exception as e:
                st.error(str(e))
        with b2.popover(f"🔁 Re-check the top {top_pct}% ({len(done_sel)})", disabled=done_sel.empty):
            st.markdown(f"This makes **{len(done_sel)} fresh AI calls** (high token use) and replaces "
                        "the saved answers. The old answers are kept on each card. Are you sure?")
            if st.button("Yes, re-check them", key="recheck_all", type="primary"):
                try:
                    with st.spinner(f"AI is re-reading {len(done_sel)} passages…"):
                        pipeline.run_ai([int(i) for i in done_sel.ai_signal_id], fresh=True)
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
        view_t = time_filters(cs, "cases")
        fc = st.columns([3, 2, 2, 2])
        q = fc[0].text_input("Search product, buyer, sentence or document", "", placeholder="e.g. furniture, satellite, Mankala")
        pick = fc[1].multiselect("Check", sorted({x for xs in cs.checks for x in xs}))
        ctry = fc[2].multiselect("Country", sorted(x for x in cs.country.dropna().unique() if x))
        state = fc[3].selectbox("Show", ["all", "AI-checked", "not checked", "linked across documents", "known outcome (demo past documents)",
                                         "completed jobs"])
        view = view_t if show_low or state == "completed jobs" else view_t[view_t.algo >= min_conf]
        if q:
            hay = (view["product"].fillna("") + " " + view["items"].fillna("") + " " + view["buyer"].fillna("") + " "
                   + view["evidence"].map(lambda es: " ".join(e["quote"] + " " + e["document"] for e in es)) + " "
                   + view["ai"].map(lambda x: (x or {}).get("gloss") or "" if isinstance(x, dict) else ""))
            view = view[hay.str.contains(q, case=False, regex=False)]
        if pick:
            view = view[view.checks.map(lambda xs: bool(set(xs) & set(pick)))]
        if ctry:
            view = view[view.country.isin(ctry)]
        if state == "AI-checked":
            view = view[view.ai_checked]
        elif state == "not checked":
            view = view[~view.ai_checked]
        elif state == "linked across documents":
            view = view[view.n_docs > 1]
        elif state.startswith("known"):
            view = view[view.known_outcome.notna()]
        elif state == "completed jobs":
            view = view[view.case_id.isin(FINISHED_IDS)]
        open_jobs = [k_ for k_ in TAKEN if k_ not in DECISIONS]  # completed jobs leave the pinned area
        mine = cs[cs.case_id.isin(open_jobs)]
        if len(mine) and state != "completed jobs":
            st.markdown(f"### 📌 Your open jobs ({len(mine)})")
            for r in mine.to_dict("records"):
                case_card(r, r["case_id"] in sel_ids, batch_min_conf)
            st.markdown("### All cases")
        if state != "completed jobs":
            view = view[~view.case_id.isin(FINISHED_IDS)]
        view = view[~view.case_id.isin(open_jobs)]
        st.caption(f"Showing {len(view)} of {len(cs)} cases, strongest final score first.")
        for r in view.head(80).to_dict("records"):
            case_card(r, r["case_id"] in sel_ids, batch_min_conf)
        if len(view) > 80:
            st.caption(f"{len(view) - 80} more: narrow the search or raise the filter.")
# ------------------------------------------------------------------ 3 timeline
with tab_time:
    explain("How the timeline works", """
Each bar shows a predicted tender window. The orange line marks today. A dot marks a known publication date.
""")
    if cs.empty:
        st.info("No cases yet.")
    else:
        lg = st.columns(4)
        for col_, (lab, hexc) in zip(lg, cases_mod.TIMELINE_COLORS.items()):
            col_.markdown(f"<div style='display:flex;align-items:center;gap:8px'><span style='width:28px;height:12px;border-radius:6px;"
                          f"background:{hexc};border:1px solid #9C98A6;display:inline-block'></span><b>{lab}</b></div>",
                          unsafe_allow_html=True)
        past_control, completed_control, _ = st.columns(3)
        show_past = past_control.toggle("Show past windows")
        show_completed = completed_control.toggle("Show completed jobs")
        v = time_filters(cs, "time", past_option=False)
        v = v[(v.algo >= min_conf) | v.case_id.isin(TAKEN)].copy()
        if not show_past:
            v = v[v.window_to >= TODAY]
        if not show_completed:
            v = v[~v.case_id.isin(FINISHED_IDS)]
        if v.empty:
            st.info("No cases match these Timeline filters.")
        else:
            v["name"] = (v.case_id.map(lambda c: "📌 " if c in TAKEN and c not in DECISIONS else "")
                         + v.buyer.fillna("?").str[:26] + " · " + v["product"].fillna("?").map(lambda x: short(x, 40)))
            duplicate_names = v.name.duplicated(keep=False)
            v.loc[duplicate_names, "name"] += " · " + v.loc[duplicate_names, "case_id"]
            v["start"] = pd.to_datetime(v.window_from)
            v["end"] = pd.to_datetime(v.window_to)
            v["midpoint"] = v.start + (v.end - v.start) / 2
            v["bar_text"] = v.window_status.where(v.window_status != "Past", "")
            v["result"] = v.case_id.map(lambda c: {"right": "Yes", "wrong": "No"}.get(DECISIONS.get(c, {}).get("verdict"), "Open"))
            y_ = alt.Y("name:N", sort=alt.EncodingSortField("start"), title=None,
                       axis=alt.Axis(labelLimit=320, grid=True, gridColor="#94919A", gridOpacity=0.4,
                                     gridWidth=0.8, domain=False, ticks=False))
            bars = alt.Chart(v).mark_bar(cornerRadius=4, height=19, stroke="#9C98A6", strokeWidth=0.4).encode(
                x=alt.X("start:T", title=None, axis=alt.Axis(grid=False, domain=False, ticks=False, format="%b %Y",
                        tickCount={"interval": "month", "step": 6})), x2="end:T", y=y_,
                color=alt.Color("label:N", scale=alt.Scale(domain=list(cases_mod.TIMELINE_COLORS),
                                range=list(cases_mod.TIMELINE_COLORS.values())), legend=None),
                tooltip=[alt.Tooltip("product:N", title="Product"), "buyer", alt.Tooltip("label:N", title="Likelihood"),
                         alt.Tooltip("result:N", title="Job result"),
                         alt.Tooltip("start:T", title="Expected from", format="%d %b %Y"),
                         alt.Tooltip("end:T", title="Expected through", format="%d %b %Y"),
                         alt.Tooltip("window_basis:N", title="Window basis")])
            bar_width = "abs(scale('x', toDate(datum.end)) - scale('x', toDate(datum.start)))"
            txt = alt.Chart(v).mark_text(fontSize=10, fontWeight="bold", color="#25232B", clip=True,
                                       opacity=alt.ExprRef(expr=f"{bar_width} >= 58 ? 1 : 0")).encode(
                x="midpoint:T", y=y_, text="bar_text:N")
            today_marker = alt.Chart(pd.DataFrame({"today": [pd.Timestamp(TODAY)]})).mark_rule(
                color="#C77D24", strokeDash=[4, 3], strokeWidth=1.5).encode(
                    x="today:T", tooltip=alt.Tooltip("today:T", title="Today", format="%d %b %Y"))
            layers = [bars, today_marker]
            known = v[v.known_outcome.map(lambda k: isinstance(k, dict) and bool(k.get("tender_date")))].copy()
            if len(known):
                known["real"] = pd.to_datetime(known.known_outcome.map(lambda k: k["tender_date"]))
                layers.append(alt.Chart(known).mark_circle(color="#25232B", size=27).encode(
                    x="real:T", y=y_, tooltip=alt.Tooltip("real:T", title="Tender published", format="%d %b %Y")))
            st.altair_chart(alt.layer(*layers, txt)
                            .properties(height=max(240, 29 * len(v)))
                            .configure_view(strokeWidth=0), width="stretch")

# ------------------------------------------------------------------ 4 completed
with tab_completed:
    st.caption("Completed jobs have a Yes or No result. Demo rows are labeled. Tender timing compares the publication date with the prediction.")
    fin_cs = done_cases.copy()
    if fin_cs.empty:
        st.info("No completed jobs yet. In Cases, take a job and answer Yes or No when it is over.")
    else:
        fin_cs["result"] = fin_cs.case_id.map(lambda c_: DECISIONS[c_]["verdict"])
        fin_cs["tender_date"] = fin_cs.known_outcome.map(lambda k: k.get("tender_date") if isinstance(k, dict) else None)
        fin_cs["finished"] = fin_cs.case_id.map(lambda c_: DECISIONS[c_].get("done_date"))
        fin_cs["taken"] = fin_cs.case_id.map(lambda c_: TAKEN[c_]["taken_at"][:10])
        fin_cs["source"] = fin_cs.case_id.map(lambda c_: "Demo" if DECISIONS[c_].get("source") == "sample" else "User")
        ok_ = fin_cs[fin_cs.result == "right"]
        bad_ = fin_cs[fin_cs.result == "wrong"]
        timed = ok_[ok_.tender_date.notna()]
        early = timed[timed.proof_lead_days > 0]
        k = st.columns(5)
        k[0].metric("Completed jobs", len(fin_cs), help="Jobs with a recorded Yes or No.")
        k[1].metric("✅ Successful", len(ok_), help="Jobs marked Yes.")
        k[2].metric("❌ Failed", len(bad_), help="Jobs marked No.")
        k[3].metric("Median head start", f"{int(early.proof_lead_days.median())} days" if len(early) else "–",
                    help="Successful jobs: days from the first public clue to the real tender.")
        k[4].metric("On time", f"{int(timed.proof_in_window.astype(bool).sum())} / {len(timed)}",
                    help="Successful jobs whose real tender came inside the predicted window.")
        show = fin_cs.copy()
        show["Result"] = show.result.map({"right": "✅ successful", "wrong": "❌ failed"})
        show["window"] = show.window_from.map(lambda d: f"{d:%b %Y}") + " – " + show.window_to.map(lambda d: f"{d:%b %Y}")
        show["timing"] = show.proof_in_window.map({True: "Inside window", False: "Outside window"})
        show["link"] = show.known_outcome.map(lambda k: k.get("url") if isinstance(k, dict) else None)
        st.dataframe(show[["Result", "product", "buyer", "source", "taken", "finished", "first_seen", "tender_date",
                           "proof_lead_days", "window", "timing", "link"]].sort_values("finished", ascending=False), hide_index=True, width="stretch", column_config={
            "first_seen": "First public clue", "tender_date": "Tender published", "taken": "Taken", "finished": "Completed",
            "source": "Source",
            "proof_lead_days": st.column_config.NumberColumn("Head start (days)"), "window": "Predicted window",
            "timing": "Tender timing",
            "buyer": "Buyer", "product": "Job", "link": st.column_config.LinkColumn("Notice")})

# ------------------------------------------------------------------ 5 rules
with tab_rules:
    explain("How the rules get better", """
1. **You take a job** on a case and later say whether the **project was successful**. That moves the track record of every
   check and rule that found it, right away.
2. **Process decisions** takes stock of all of that, starts a new learning round (tab 6) and lets the AI check learn from
   your decisions as examples.
3. Ask the AI to **suggest the top 3 rules** from completed jobs marked Yes. A draft runs after you approve it.
4. **Retire** a rule that keeps being wrong. The app suggests which; you decide.
""")
    est_now = learn.current()
    rs_now = pipeline.rules.rule_set()
    st.subheader("All algorithms used")
    fam_rules = Counter(family_to_code(x[1]) for x in rs_now)
    fam_langs = {}
    for x in rs_now:
        fam_langs.setdefault(family_to_code(x[1]), set()).add(x[2])
    st.dataframe(pd.DataFrame([{"check": name, "looks for": trig, "rules": fam_rules.get(k, 0),
                                "languages": ", ".join(sorted(fam_langs.get(k, set()))), "track record now": f"{est_now[k]['p_follow']:.0%}",
                                "status": est_now[k]["status"]} for k, (name, trig, _) in PLAYBOOKS.items()]),
                 hide_index=True, width="stretch")
    with st.expander(f"Every rule ({len(rs_now)})"):
        st.dataframe(pd.DataFrame([{"rule": x[0], "check": PLAYBOOKS[family_to_code(x[1])][0], "language": x[2],
                                    "pattern": short(x[3], 140)} for x in rs_now]), hide_index=True, width="stretch")

    p1, p2 = st.columns(2)
    with p1:
        st.subheader("Process decisions")
        nd = len(DECISIONS)
        st.caption(f"{nd} completed jobs · AI examples {'on' if feedback.teaching() else 'off'}")
        if st.button("🧠 Process decisions", type="primary", disabled=not nd,
                     help="Saves a learning round and enables completed-job examples for future AI checks."):
            sm = feedback.process(est_now)
            st.session_state["learned_msg"] = (f"Learning round saved with {sm['successful']} Yes and "
                                               f"{sm['not_successful']} No results. AI examples are on.")
            st.rerun()
    with p2:
        st.subheader("Suggested by the AI")
        src_q = feedback.successful_quotes()
        st.caption(f"From {len(src_q)} jobs marked Yes. One AI call.")
        if st.button("✨ Suggest the top 3 rules", disabled=not src_q):
            try:
                with st.spinner("The AI is reading the completed projects…"):
                    for sg in ai.suggest_rules(src_q):
                        if sg.get("phrase"):
                            feedback.add_rule(sg.get("family") or "INTENT", sg.get("lang") or "any", sg["phrase"], "phrase",
                                              f"AI suggestion: {sg.get('why', '')}", author="ai", status="draft")
                st.rerun()
            except Exception as e:
                st.error(str(e))
    for dr in feedback.custom_rules(("draft",)):
        with st.container(border=True):
            fam_ = family_to_code(dr["family"])
            st.markdown(f"**{dr['rule_id']}** · {PLAYBOOKS[fam_][0] if fam_ in PLAYBOOKS else dr['family']} · `{dr['pattern']}`  \n"
                        f"{dr['note']}")
            hits = feedback.test_rule(dr["pattern"], pipeline.pages_by_doc(), limit=6)
            st.caption(f"Would fire {len(hits)} time(s) in the loaded documents" + (": " + " · ".join(
                f"{h['document']} p.{h['page']} “{h['match']}”" for h in hits[:4]) if hits else "."))
            d1, d2 = st.columns(2)
            if d1.button("Approve", key=f"ap{dr['rule_id']}"):
                feedback.set_status(dr["rule_id"], "trial"); pipeline.reanalyse_all(); st.rerun()
            if d2.button("Reject", key=f"rj{dr['rule_id']}"):
                feedback.set_status(dr["rule_id"], "rejected"); st.rerun()

    st.subheader("Retire a rule")
    sugg = feedback.retire_suggestions(learn.META["control_verified_rate"], {k_: v_["p_backtest"] for k_, v_ in est_now.items()})
    for sgg in sugg:
        st.warning(f"`{sgg['rule']}`: {sgg["right"]} successful, {sgg["wrong"]} failed → live {sgg['live_rate']:.0%}, below ordinary tenders.")
    rr1, rr2 = st.columns([3, 1])
    pick_r = rr1.selectbox("Rule", [""] + [x["rule"] for x in sugg] + sorted({x[0] for x in rs_now}), label_visibility="collapsed")
    with rr2.popover("Retire", disabled=not pick_r, width="stretch"):
        st.markdown(f"Retire **{pick_r}**? It stops running and its signals stop counting. You can bring it back.")
        if st.button("Yes, retire it", type="primary"):
            feedback.set_status(pick_r, "retired", note="retired by a person"); st.rerun()
    ret = sorted(feedback.retired_ids())
    if ret:
        back = st.selectbox("Retired rules (bring one back)", [""] + ret)
        if back and st.button(f"Bring {back} back"):
            feedback.set_status(back, "trial"); pipeline.reanalyse_all(); st.rerun()

# ------------------------------------------------------------------ 6 learning
with tab_learn:
    explain("What this tab shows", """
**Does it get better?** Built only from **finished projects** (successful or failed) and their dates. Each one is predicted
two ways: **never learns** (the cautious 15 % start) and **learns** (the same start, updated with the projects that had
already finished before its first clue). **Accuracy = 1 − Brier score** (the squared gap between the predicted chance and
what happened, with 1 as perfect accuracy).

Below it: what people and the AI have done in this app so far, and each learning round.
""")
    from foresight import replay
    fin = [x for x in DECISIONS.values() if x["signal_date"] and x["done_date"]]
    st.subheader("Accuracy on completed jobs")
    n_demo = sum(d.get("source") == "sample" for d in fin)
    if n_demo:
        st.caption(f"Includes {n_demo} completed demo jobs.")
    if len(fin) < 8:
        st.info("The accuracy chart appears after eight completed jobs with dates.")
    else:
        fd = replay.from_finished(fin)
        gk = replay.gain_by_known(fd)
        k = st.columns(4)
        k[0].metric("Jobs in the replay", len(fd))
        k[1].metric("Successful", int(fd.successful.sum()))
        k[2].metric("Failed", int(len(fd) - fd.successful.sum()))
        k[3].metric("Accuracy difference", f"{gk.gain.iloc[-1]:+.2f}" if len(gk) else "–",
                    help="Learning minus the fixed baseline for the latest group with available results.")
        gc = replay.gain_curve(fd).groupby("known", as_index=False).last()  # one point per number of finished projects known
        st.altair_chart(alt.layer(
            alt.Chart(gc).mark_line(strokeWidth=4, color="#1C7C74", point=alt.OverlayMarkDef(size=30)).encode(
                x=alt.X("known:Q", title="finished projects it has learned from"),
                y=alt.Y("gain_rolling:Q", title="what learning adds to accuracy", axis=alt.Axis(format="+.2f")),
                tooltip=[alt.Tooltip("project:Q", title="project #"), alt.Tooltip("known:Q", title="finished projects known"),
                         alt.Tooltip("gain_rolling:Q", format="+.3f", title="gain (last 15)")]),
            alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#9C98A6", strokeDash=[4, 3]).encode(y="y:Q")
        ).properties(height=300), width="stretch")
        st.caption("The replay uses only results recorded before each job’s first clue. The line shows the rolling accuracy "
                   "difference against a fixed 15% starting probability.")
    st.subheader("What people and the AI have done here")
    cr = rows("SELECT author, status, kind FROM custom_rules")
    calls_ = rows("SELECT task, cached FROM ai_calls")
    k = st.columns(6)
    k[0].metric("Open jobs", sum(1 for k_ in TAKEN if k_ not in DECISIONS))
    k[1].metric("Successful projects", sum(d["verdict"] == "right" for d in DECISIONS.values()))
    k[2].metric("Failed projects", sum(d["verdict"] == "wrong" for d in DECISIONS.values()))
    k[3].metric("Rules added by people", sum(r_["author"] == "person" and r_["kind"] != "builtin" and r_["status"] in ("trial", "active") for r_ in cr))
    k[4].metric("Rules suggested by AI (approved)", sum(r_["author"] == "ai" and r_["status"] in ("trial", "active") for r_ in cr))
    k[5].metric("Rules retired", sum(r_["status"] == "retired" for r_ in cr))
    est_now = learn.current()
    st.dataframe(pd.DataFrame([{"check": PLAYBOOKS[k_][0], "started at (backtest)": f"{v_['p_backtest']:.0%}",
                                "successful": v_["right"], "failed": v_["wrong"], "now": f"{v_['p_follow']:.0%}"}
                               for k_, v_ in est_now.items()]), hide_index=True, width="stretch")
    rds = feedback.rounds()
    if rds:
        st.markdown("**Learning rounds** (one per *Process decisions*)")
        st.dataframe(pd.DataFrame([{"round": r_["id"], "at": r_["at"][:16], "successful": r_["successful"],
                                    "failed": r_["not_successful"], "rules by people": r_["rules_by_people"],
                                    "rules by AI": r_["rules_by_ai"], "retired": r_["rules_retired"]} for r_ in rds]),
                     hide_index=True, width="stretch")
    with st.expander("Backtest evidence behind the starting values"):
        meta = learn.META
        ev = pd.DataFrame([dict(check=PLAYBOOKS[k_][0], status=v_["status"], chance=v_["p_backtest"])
                           for k_, v_ in est_now.items() if v_["measured"]])
        base = meta["control_verified_rate"]
        st.altair_chart((alt.Chart(ev).mark_bar(cornerRadius=3).encode(
            y=alt.Y("check:N", sort="-x", title=None), x=alt.X("chance:Q", axis=alt.Axis(format="%"), title="a tender followed"),
            color=alt.Color("status:N", scale=alt.Scale(domain=["validated", "promising", "unproven", "failed"],
                                                         range=["#1C7C74", "#C77D24", "#9C98A6", "#B4443C"])))
                         + alt.Chart(pd.DataFrame({"x": [base]})).mark_rule(color="#6D2E5B", strokeDash=[4, 3]).encode(x="x:Q")
                         ).properties(height=240), width="stretch")
        st.caption(f"12,850 procedures. Dashed line = ordinary tenders ({base:.0%}).")

# ------------------------------------------------------------------ 7 cost log
with tab_log:
    explain("How to read the cost log", """
Every AI call is logged here. Reading documents, the work info, the checks and the cases cost nothing, so they are not logged.

| Column | Meaning |
|---|---|
| **task** | `check` = AI check · `recheck` = a fresh re-check · `ocr` = AI reading a scanned page |
| **signal_id** | the sentence the AI read (a case's strongest one) |
| **cached** | 1 = a saved answer was reused (0 tokens), 0 = a real call |
| **tokens_in / tokens_out** | what was sent and what came back |

**Why the cost stays low:** work info is read by rules; low scores are filtered out; signals are grouped into cases, so the
AI is asked **once per purchase**, not once per sentence. Across all folders, cases with a buyer, product and date skip the bulk check. Only the top X %
are sent; each call gets one short passage; answers are cached; the same file is never read twice.
""")
    calls = pd.DataFrame(rows("SELECT * FROM ai_calls ORDER BY id DESC"))
    if calls.empty:
        st.info("No AI calls yet. Uploading, work info, the checks and the cases cost nothing; only AI calls are logged here.")
    else:
        k = st.columns(4)
        k[0].metric("Fresh AI calls", int((calls.cached == 0).sum()))
        k[1].metric("Saved answers reused", int(calls.cached.sum()))
        k[2].metric("Tokens in / out", f"{int(calls.tokens_in.sum()):,} / {int(calls.tokens_out.sum()):,}")
        k[3].metric("Errors", int(calls.error.notna().sum()))
        st.caption(f"{f['signals']} signals → {f['cases']} cases; {f['ai_checked']} cases have an AI check. The rest cost nothing.")
        by = calls.groupby("task").agg(calls=("id", "count"), fresh=("cached", lambda x: int((x == 0).sum())),
                                       tokens_in=("tokens_in", "sum"), tokens_out=("tokens_out", "sum")).reset_index()
        st.dataframe(by, hide_index=True, width="stretch")
        st.dataframe(calls, hide_index=True, width="stretch")

# ------------------------------------------------------------------ how it works
with tab_how:
    st.markdown(f"""
### The flow
```
Files in folders ─▶ Read (text & tables by algorithm, scanned pages by AI on request) ─▶ work info by rules
   ─▶ {N_CHECKS} algorithm checks ─▶ confidence 0–100 ─▶ CASES (grouped in a document, linked across documents)
   ─▶ filter ─▶ AI check on the top X % of cases, once each ─▶ final = 50 % algo + 50 % AI ─▶ product + window
   ─▶ take the job ─▶ answer Yes or No ─▶ Completed
```
""")
    explain("Step 1 · Reading and work info (no AI)", """
| Input | Read by | Cost |
|---|---|---|
| Text PDF, Word, text, HTML, a link | the algorithm, page by page | 0 tokens |
| Table: CSV, Excel, TSV | the algorithm, row by row | 0 tokens |
| Scanned PDF page | the AI, only when switched on, capped and cached | high token use |

**Work info** comes from labelled fields in 11 languages: buyer, title, reference numbers (procedure no., Hilma, TED),
document date, tender deadline, value or budget, CPV codes, products named (item dictionary), street address and
building name, country (e-mail / web domain, currency, language). Every value keeps its source. Weak sources (a first
date, PDF metadata) are marked so a person checks them.
""", expanded=True)
    rule_n = Counter(family_to_code(fam) for _, fam, _, _ in ALL_RULES)
    checks = pd.DataFrame([dict(code=k.split("_")[0], check=name, fires_when=trig, predicts=pred, rules=rule_n.get(k, 0),
                                tender_followed=f"{EST[k]['p_follow']:.0%}" if EST[k]["measured"] else "too few cases",
                                status=EST[k]["status"], window=f"{EST[k]['lead_lo']}–{EST[k]['lead_hi']} days")
                           for k, (name, trig, pred) in PLAYBOOKS.items()])
    with st.expander(f"ℹ️ Step 2 · The {N_CHECKS} algorithm checks ({len(ALL_RULES)} rules, no AI)", expanded=True):
        st.markdown("Each check is a named method: what in the text fires it, and what it predicts. Plain multilingual regular "
                    "expressions; every hit keeps its exact sentence and page. **P10 Facility project** reads documents that are "
                    "not procurement documents at all (condition reports, project plans): a building project predicts the "
                    "construction tender and **one fit-out purchase per item the document names**.")
        st.dataframe(checks, hide_index=True, width="stretch", column_config={
            "code": "", "check": "Check", "fires_when": "Fires when the document says…", "predicts": "Predicts",
            "rules": st.column_config.NumberColumn("Rules"), "tender_followed": "Tender followed", "status": "Status",
            "window": "Usual lead time"})
    explain("Step 3 · Algorithm confidence (0–100): every point", """
| Part | Points | When |
|---|---|---|
| **Track record** | 0–40 | 40 × (how often a tender followed this check ÷ 50 %), max 40. A *failed* check gets at most 10. |
| Specifics: product | +10 / +5 | the sentence names what is bought / only the text around it does |
| Specifics: date | +15 | the sentence states a date after the document date |
| Specifics: wording | +10 | future tense: *will, planned, later, next…* (in 11 languages) |
| Context: recent | +10 | the document is at most 18 months old (0 if its date is unknown) |
| Context: buyer | +5 | the buyer is known |
| Context: table row | +5 | a structured record with exact fields |
| Context: agreement | +10 | other checks fire on **other sentences** of the same document |
| Case: more documents | +5 each, max +10 | other documents point to the same case |
""")
    explain("Step 4 · Cases", """
See the ℹ️ box on **2 · Cases**. In short: grouped inside a document by what the sentence is about, linked across documents
by the same reference, the same building, the same folder, or the same buyer and product. Every link is written on the card.
""")
    explain("Step 5 · Filter and the AI check (once per case)", f"""
**Filter** (now {min_conf}) → **apply the folder selection** (a selected folder includes cases with known fields) →
**top {top_pct} %** of the rest → **one call per case**, on its strongest sentence's ~1,500-character passage.

The AI returns: real or not, **what**, **who**, **when**, a **probability**, a **verdict**, the decisive **quote**, a translation,
a reason and a next step. The quote must appear **word for word** in the passage, or the probability is capped at 50.
Answers are cached by passage, model and prompt version: the same check again costs 0 tokens.
""")
    explain("Step 6 · Final score, product, timing window, proof", """
**Final** = 50 % algorithm + 50 % AI. **Product**: the AI's reading, else a table title, else the fit-out item and the
building ("furniture for Mankalan koulu"), else the item dictionary, else the document title. **Window**: AI month >
stated date > past lead times. **Completed** shows job results and compares known tender dates with the predicted window.
""")
    explain("Glossary", """
- **Signal:** one sentence or table row where a check fired. **Case:** one future purchase (one or more signals).
- **Check / playbook:** one of the methods (P1–P10). **Rule:** one regex inside a check, in one language.
- **Folder:** a group of documents (a building, a buyer).
- **Work info:** buyer, title, reference, dates, value, building, found by rules.
- **CPV:** the EU's product codes. **Lead time:** days from the signal to the real tender.
""")
    explain("Where your data is stored, and how to start fresh", """
Everything stays on this computer, in `data/`: `foresight.db` (folders, documents, signals, AI checks, outcomes, AI call
log), `ai_cache/` (saved AI answers), `files/` (scanned PDFs waiting to be read). Delete `data/foresight.db` to start
fresh; keep `ai_cache/` to reuse AI answers for free. Only AI checks and scanned pages are sent out (through OpenRouter).
""")
