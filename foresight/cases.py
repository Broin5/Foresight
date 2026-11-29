"""Cases: one future purchase = one case, however many sentences and documents point to it.

A signal is one sentence (or table row) where a check fired. A document can hold several future purchases, and one
purchase is often mentioned several times, in one document or in many. Cases fix both, with explicit rules only:

Inside one document (what is the sentence about?)
* table row                                   -> its own case (rows are separate records)
* 'X procured separately' / 'next phase X'    -> one case per item X it names; no item named -> a case of its own
* fit-out item of a building project (P10)    -> one case per item (furniture, AV, ICT, …)
* everything else (dialogue, expiry, intent…) -> the document's own subject: they all describe the same purchase

Across documents (are these the same purchase?) - every link is written on the case, so a person can check it
1. the same reference: a procedure number, TED / Hilma number or table 'ref' column appears in both
2. the same building: the same street address or building name (condition report -> project plan -> tender)
3. the same folder: documents a person grouped outside the Inbox
4. the same buyer and the same product item, or the same buyer and a similar title

The case then gets ONE score, ONE AI check (on its strongest sentence) and ONE timing window. That is also the AI saving:
the AI is asked once per case, not once per sentence.
"""
from __future__ import annotations
import datetime as dt, json, re
import pandas as pd
from . import scoring
from .extract import norm_buyer

NOTICE_LIKE = {"DIALOGUE", "EXPIRY", "CLOCK", "CANCEL", "MODIFY", "INTERIM", "INTENT", "FACILITY"}
STOP = set("""and the for with from that this into will shall procurement contract agreement framework tender services service
supply delivery market dialogue invitation questions document documents hankinta hankinnan hankinnat tarjouspyyntö kuvaus
koulun anskaffelse markedsdialog invitasjon til av og för och upphandling avtal specyfikacja warunków zamówienia dla oraz
liite appendix bilaga vedlegg""".split())


def subjects(r: dict) -> list[str]:
    """What one signal is about, inside its document (see the module text)."""
    if r["source_kind"] == "table":
        ref = r.get("row_ref")
        return [f"row:{r['document_id']}:{ref if isinstance(ref, str) and ref.strip() else r['page']}"]
    items = [x for x in (r.get("items_list") or []) if x != "design / consulting"]
    if str(r["rule"]).startswith("FAC-FIT"):
        return [f"item:{items[0] if items else (r.get('items_list') or ['?'])[0]}"]
    if r["family"] in ("SEPARATE", "PHASE"):
        if r.get("item_in_quote") and items:
            return [f"item:{x}" for x in items]
        return [f"sig:{r['id']}"]
    return ["doc"]


def _s(x) -> str | None:
    """A real, non-empty string, or None (pandas gives NaN for missing values)."""
    return x.strip() if isinstance(x, str) and x.strip() else None


def _refs(doc: dict, group_rows: list[dict]) -> set:
    refs = {r for r in (doc.get("doc_refs") or []) if _s(r)}
    return refs | {r for r in (_s(g.get("row_ref")) for g in group_rows[:1]) if r}


def _tokens(s: str | None) -> set:
    return {t for t in re.findall(r"[a-zåäöæøü]{4,}", (s or "").lower()) if t not in STOP}


class _UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def _compatible(a: str, b: str) -> bool:
    return a == b and not a.startswith(("sig:", "row:"))


def _window_rank(basis: str) -> int:
    b = basis or ""
    if b.startswith("AI reading"):
        return 3
    if b.startswith(("before the stated", "around the stated", "before the interim")):
        return 2
    return 1


def build(t: pd.DataFrame) -> tuple[pd.DataFrame, dict[int, list[str]]]:
    """Group the signal table into cases. Returns (cases, signal id -> case ids)."""
    if t.empty:
        return pd.DataFrame(), {}
    recs = t.to_dict("records")
    groups: dict[tuple, list[dict]] = {}
    for r in recs:
        for sub in subjects(r):
            groups.setdefault((r["document_id"], sub), []).append(r)
    docs = {}
    for r in recs:
        docs.setdefault(r["document_id"], r)
    uf, reasons = _UF(), {}

    def link(a, b, why):
        if uf.find(a) != uf.find(b):
            uf.union(a, b)
        reasons.setdefault(a, set()).add(why); reasons.setdefault(b, set()).add(why)

    keys = list(groups)
    for g in keys:
        uf.find(g)
    by_doc_sub = {}
    for g in keys:
        by_doc_sub.setdefault(g[1], []).append(g)
    # rules 1-4, between groups of different documents
    for i, a in enumerate(keys):
        da = docs[a[0]]
        for b in keys[i + 1:]:
            if a[0] == b[0]:
                continue
            db = docs[b[0]]
            refs_a, refs_b = _refs(da, groups[a]), _refs(db, groups[b])
            shared = refs_a & refs_b
            row_doc = (a[1].startswith("row:") and b[1] == "doc") or (b[1].startswith("row:") and a[1] == "doc")
            if shared and (_compatible(a[1], b[1]) or row_doc or (a[1].startswith("row:") and b[1].startswith("row:"))):
                link(a, b, f"same reference {sorted(shared)[0]}")
                continue
            if not _compatible(a[1], b[1]):
                continue
            same_bld = set(da.get("facility_keys") or []) & set(db.get("facility_keys") or [])
            if same_bld:
                link(a, b, f"same building ({_s(da.get('facility_label')) or sorted(same_bld)[0]})")
            elif da.get("folder_kind") == "normal" and da.get("folder_id") == db.get("folder_id"):
                link(a, b, f"same folder '{da.get('folder')}'")
            elif _s(da.get("buyer_norm")) and da.get("buyer_norm") == db.get("buyer_norm"):
                if a[1].startswith("item:"):
                    link(a, b, f"same buyer and product ({a[1][5:]})")
                else:
                    ta, tb = _tokens(da.get("doc_title")), _tokens(db.get("doc_title"))
                    if ta and tb and len(ta & tb) / len(ta | tb) >= 0.35:
                        link(a, b, f"same buyer, similar title ({', '.join(sorted(ta & tb)[:3])})")
    clusters: dict = {}
    for g in keys:
        clusters.setdefault(uf.find(g), []).append(g)

    out, member_of = [], {}
    for root, gs in clusters.items():
        members, seen = [], set()
        for g in gs:
            for r in groups[g]:
                if r["id"] not in seen:
                    seen.add(r["id"]); members.append(r)
        cid = "C" + str(min(r["id"] for r in members))
        for r in members:
            member_of.setdefault(int(r["id"]), []).append(cid)
        sub = gs[0][1]
        item = sub[5:] if sub.startswith("item:") else None
        text_m = [r for r in members if r["source_kind"] != "table"]
        # the sentence the AI reads for the whole case: highest score; on a tie the one with future wording and the most
        # content (a title line says less than the paragraph that explains the plan)
        rep = max(text_m or members, key=lambda r: (r["algo"], bool(r.get("strong")), min(len(str(r["quote"])), 400), -r["id"]))
        checked = [r for r in members if r["ai_checked"]]
        ai_m = max(checked, key=lambda r: (r["id"] == rep["id"], r["algo"])) if checked else None
        n_docs = len({r["document_id"] for r in members})
        bonus = min(10, 5 * (n_docs - 1))
        algo = min(100, int(max(r["algo"] for r in members)) + bonus)
        why = list(rep["algo_reasons"]) + ([f"+{bonus} {n_docs} documents point to this case"] if bonus else [])
        ai_prob = None if ai_m is None else int(ai_m["ai_probability"])
        aj = ai_m["ai"] if ai_m is not None and isinstance(ai_m["ai"], dict) else {}
        # what, who
        d0 = docs[rep["document_id"]]
        place = _s(d0.get("facility_label")) or _s(d0.get("doc_title"))
        if aj.get("what"):
            product, psrc = aj["what"], "AI check"
        elif rep["source_kind"] == "table" and _s(rep.get("product")):
            product, psrc = rep["product"], rep["product_source"]
        elif item:
            product = f"{item} for {place}" if place and str(rep["rule"]).startswith("FAC-FIT") else item
            psrc = ("fit-out item named in a building-project document" if str(rep["rule"]).startswith("FAC-FIT")
                    else "item dictionary (named in the sentence)")
        elif sub == "doc" and _s(d0.get("doc_title")):
            product, psrc = d0["doc_title"], f"document title ({d0.get('title_source') or 'rules'})"
        else:
            product, psrc = rep.get("product"), rep.get("product_source")
        buyers = [r["buyer"] for r in members if isinstance(r.get("buyer"), str) and r["buyer"]]
        buyer = aj.get("buyer") or (max(set(buyers), key=buyers.count) if buyers else None)
        # when
        best_w = max(members, key=lambda r: (r["id"] == (ai_m or {}).get("id"), _window_rank(r["window_basis"]), r["algo"]))
        if ai_m is not None and _window_rank(ai_m["window_basis"]) == 3:
            best_w = ai_m
        dates = [str(r["doc_date"])[:10] for r in members if isinstance(r.get("doc_date"), str) and r["doc_date"]]
        first_seen = min(dates) if dates else None
        cpv = sorted({c for r in members for c in str(r.get("cpv") or "").split(", ") if c})
        # outcome: recorded by a person, or known (old docs)
        oc = next((r for r in members if r.get("outcome")), None)
        known = None
        for r in members:
            k = r.get("known_outcome")
            if not k:
                continue
            if "by_ref" in k:  # a table of old notices: each row has its own later tender
                hit = k["by_ref"].get(r.get("row_ref") or "")
                if hit:
                    known = {**hit, "subject": sub}
            elif k.get("subject") in (None, sub) or k.get("rule") == r["rule"]:
                known = k
        if known and known.get("no_tender"):
            known = {**known, "subject": sub}
        evidence = sorted(({"date": str(r["doc_date"])[:10] if isinstance(r.get("doc_date"), str) else "", "document": r["document"],
                            "folder": r.get("folder"), "page": r["page"], "check": r["playbook_name"], "rule": r["rule"],
                            "quote": r["quote"], "signal_id": int(r["id"]), "source_kind": r["source_kind"], "algo": int(r["algo"]),
                            "ai": r["ai_probability"] if r["ai_checked"] else None} for r in members),
                          key=lambda e: (e["date"], e["document"], e["page"]))
        rules_know = bool(product) and bool(buyer) and _window_rank(best_w["window_basis"]) >= 2
        out.append(dict(
            case_id=cid, subject=sub, product=product, product_source=psrc, buyer=buyer,
            country=next((r["country"] for r in members if isinstance(r.get("country"), str) and r["country"]), None),
            checks=sorted({r["playbook_name"] for r in members}), playbooks=sorted({r["playbook"] for r in members}),
            n_signals=len(members), n_docs=n_docs, documents=sorted({r["document"] for r in members}),
            folders=sorted({r["folder"] for r in members if r.get("folder")}),
            links=sorted(reasons.get(root, set()) | {w for g in gs for w in reasons.get(g, set())}),
            algo=algo, algo_reasons=why, rep_id=int(rep["id"]), rep_quote=rep["quote"], rep_passage=rep["passage"],
            rep_source_kind=rep["source_kind"], has_text=bool(text_m),
            ai_checked=ai_m is not None, ai_signal_id=int(ai_m["id"]) if ai_m is not None else None, ai_probability=ai_prob,
            ai_verdict=ai_m["ai_verdict"] if ai_m is not None else None, ai=aj,
            ai_model=ai_m["ai_model"] if ai_m is not None else None, ai_at=ai_m["ai_at"] if ai_m is not None else None,
            ai_history=ai_m["ai_history"] if ai_m is not None else [],
            final=scoring.final_score(algo, ai_prob),
            window_from=best_w["window_from"], window_to=best_w["window_to"], window_basis=best_w["window_basis"],
            first_seen=first_seen, cpv=", ".join(cpv[:8]), evidence=evidence, rules_know=rules_know,
            outcome=oc["outcome"] if oc else None, known_outcome=known,
            items=", ".join(sorted({x for r in members for x in (r.get("items_list") or [])}))))
    cases = pd.DataFrame(out)
    # proof: when the later tender is known, was it after the first signal and inside the window?
    def proof(c):
        k = c["known_outcome"]
        if not k or not k.get("tender_date"):
            return pd.Series({"proof_lead_days": None, "proof_in_window": None})
        td = dt.date.fromisoformat(k["tender_date"][:10])
        lead = (td - dt.date.fromisoformat(c["first_seen"])).days if c["first_seen"] else None
        return pd.Series({"proof_lead_days": lead, "proof_in_window": bool(c["window_from"] <= td <= c["window_to"])})
    cases = pd.concat([cases, cases.apply(proof, axis=1)], axis=1)
    return cases.sort_values(["final", "algo"], ascending=False).reset_index(drop=True), member_of


def select_for_ai(cases: pd.DataFrame, min_conf: int, top_pct: int, skip_when_rules_know: bool) -> pd.DataFrame:
    """The AI budget, per case: low confidence is filtered out, table-only cases need no AI, and (optionally) cases where
    the rules already know what, who and when skip the AI too. Of the rest, only the top X % go to the AI."""
    if cases.empty:
        return cases
    passed = cases[(cases.algo >= min_conf) & cases.has_text]
    if skip_when_rules_know:
        passed = passed[~passed.rules_know | passed.ai_checked]
    passed = passed.sort_values("algo", ascending=False)
    k = -(-len(passed) * top_pct // 100) if len(passed) else 0
    return passed.head(k)


def known_outcome_json(x) -> dict | None:
    if not x:
        return None
    try:
        return json.loads(x) if isinstance(x, str) else x
    except ValueError:
        return None


# ------------------------------------------------------------------ one plain label per case (timeline colours, card badge)
LABELS = {  # label: (colour, what to do)
    "Verified": ("#6D2E5B", "completed with a Yes result"),
    "Very likely": ("#1F5FAD", "take it on"),
    "Likely": ("#7FA7D9", "worth preparing for"),
    "Uncertain": ("#D5E1F0", "keep an eye on it"),
}

TIMELINE_COLORS = {
    "Verified": "#C9A3C1",
    "Very likely": "#79A9DB",
    "Likely": "#AEC9E8",
    "Uncertain": "#D5E1F0",
}


def likelihood(c: dict, decisions: dict | None = None) -> str:
    """Verified (purple) > very likely (blue) > likely (light blue) > uncertain (almost white)."""
    dec = (decisions or {}).get(c["case_id"])
    if dec and dec.get("verdict") == "wrong":
        return "Uncertain"
    if dec and dec.get("verdict") == "right":
        return "Verified"
    if c.get("final", 0) >= 60:
        return "Very likely"
    if c.get("final", 0) >= 45:
        return "Likely"
    return "Uncertain"
