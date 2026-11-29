"""Step 2: the 9 algorithm checks. Plain regex rules, no AI, every hit quotes its sentence.

P1-P5 reuse Precursor's tested multilingual lexicon (fine print inside documents).
P6-P9 were notice types in Precursor; here they are read from the document text itself
(an RFI / market dialogue, a cancellation, a contract modification, a stated contract period).
"""
from __future__ import annotations
import re
from .lexicon import RULES as DOC_RULES, NOISE, ITEMS, WHOLE_WORD, items_in, dates_in

FAM2PB = {"EXPIRY": "P1_FINE_PRINT_EXPIRY", "SEPARATE": "P2_EXCLUSION_LIST", "INTERIM": "P3_INTERIM_BRIDGE",
          "PHASE": "P4_STAGED_PROJECT", "INTENT": "P5_DECLARED_INTENT", "DIALOGUE": "P6_MARKET_DIALOGUE",
          "CANCEL": "P7_SECOND_CHANCE", "MODIFY": "P8_STRETCHED_INCUMBENT", "CLOCK": "P9_CONTRACT_CLOCK",
          "FACILITY": "P10_FACILITY_PROJECT"}

PLAYBOOKS = {
    "P1_FINE_PRINT_EXPIRY": ("Fine-print expiry", "the buyer's current contract expires on a stated date", "re-tender of the same scope before that date"),
    "P2_EXCLUSION_LIST": ("Exclusion list", "scope is carved out: 'X will be procured separately'", "a tender for X by the same buyer"),
    "P3_INTERIM_BRIDGE": ("Interim bridge", "a temporary contract runs until a new one is in place", "the permanent tender"),
    "P4_STAGED_PROJECT": ("Next phase", "a later phase / stage will be procured", "the follow-on tender"),
    "P5_DECLARED_INTENT": ("Declared intent", "the buyer states a new procurement is planned", "that procurement"),
    "P6_MARKET_DIALOGUE": ("Market dialogue", "an RFI, market consultation or prior-information notice", "the call for tenders"),
    "P7_SECOND_CHANCE": ("Second chance", "a procedure was cancelled or got no valid bids", "the relaunch"),
    "P8_STRETCHED_INCUMBENT": ("Stretched incumbent", "a contract is modified or extended", "a re-tender of the scope"),
    "P9_CONTRACT_CLOCK": ("Contract clock", "the document states when a contract period ends", "a re-tender before the end"),
    "P10_FACILITY_PROJECT": ("Facility project", "a building is planned, renovated or extended (condition report, project plan, "
                             "investment decision)", "the construction tender, then one fit-out purchase per item named (furniture, AV, ICT …)"),
}

EXTRA_RULES = [
    # ---------- P6 DIALOGUE: this document is (or announces) a market dialogue / RFI / PIN
    ("DIA-EN", "DIALOGUE", "en", r"\brequest for information\b|\bmarket (?:consultation|dialogue|engagement|survey)\b|\bprior information notice\b|\bsupplier conference\b"),
    ("DIA-FI", "DIALOGUE", "fi", r"\bmarkkinavuoropuhelu\w*|\btietopyynt\w*|\bmarkkinakartoitu\w*|\bennakkoilmoitu\w*"),
    ("DIA-SV", "DIALOGUE", "sv", r"\bmarknadsdialog\w*|\bmarknadsundersökning\w*|\bförfrågan om information\b|\bförhandsannons\w*"),
    ("DIA-NO", "DIALOGUE", "no", r"\bmarkedsdialog\w*|\bmarkedsundersøkelse\w*|\bforhåndskunngjøring\w*|\bleverandørkonferanse\w*"),
    ("DIA-DA", "DIALOGUE", "da", r"\bmarkedsdialog\w*|\bmarkedsundersøgelse\w*|\bforhåndsmeddelelse\w*"),
    ("DIA-DE", "DIALOGUE", "de", r"\bMarkterkundung\w*|\bMarktkonsultation\w*|\bVorinformation\w*"),
    ("DIA-NL", "DIALOGUE", "nl", r"\bmarktconsultatie\w*|\bmarktverkenning\w*|\bvooraankondiging\w*"),
    ("DIA-FR", "DIALOGUE", "fr", r"\bconsultation (?:préalable )?du marché\b|\bsourcing\b|\bavis de préinformation\b|\bdemande d'information\b"),
    ("DIA-PL", "DIALOGUE", "pl", r"\bwstępne konsultacje rynkowe\b|\bogłoszenie o wstępnych konsultacjach\b"),
    ("DIA-ES", "DIALOGUE", "es", r"\bconsulta preliminar (?:del|de) mercado\b|\banuncio de información previa\b"),
    ("DIA-IT", "DIALOGUE", "it", r"\bconsultazione preliminare di mercato\b|\bavviso di preinformazione\b"),
    # ---------- P7 CANCEL: the procedure was cancelled / got no valid bids
    ("CAN-EN", "CANCEL", "en", r"\b(?:procedure|tender|procurement|competition) (?:was|has been|is) (?:cancell?ed|discontinued|abandoned)\b|\bno (?:valid |compliant |acceptable )?(?:tenders|bids|offers) (?:were |was )?(?:received|submitted)\b"),
    ("CAN-FI", "CANCEL", "fi", r"\bhankinta(?:menettely)? keskeyte\w*|\bkeskeyttää hankinnan\b|\bkeskeytysilmoitu\w*|\bei saatu yhtään (?:hyväksyttävää )?tarjous\w*"),
    ("CAN-SV", "CANCEL", "sv", r"\bupphandlingen (?:har )?avbr\w*|\bavbryta upphandlingen\b|\binga (?:giltiga )?anbud (?:har )?inkom\w*"),
    ("CAN-NO", "CANCEL", "no", r"\bkonkurransen (?:er |ble )?avlys\w*|\bavlyse konkurransen\b|\bingen (?:gyldige )?tilbud\b"),
    ("CAN-DA", "CANCEL", "da", r"\budbuddet (?:er |blev )?annuller\w*|\bannullere udbuddet\b"),
    ("CAN-DE", "CANCEL", "de", r"\bAufhebung (?:des|der) (?:Vergabeverfahrens|Ausschreibung)\b|\bVergabeverfahren (?:wurde |wird )?aufgehoben\b"),
    ("CAN-NL", "CANCEL", "nl", r"\baanbesteding (?:is |wordt )?(?:ingetrokken|gestaakt)\b|\bintrekking van de aanbesteding\b"),
    ("CAN-FR", "CANCEL", "fr", r"\bdéclarée? (?:sans suite|infructueu(?:x|se))\b"),
    ("CAN-PL", "CANCEL", "pl", r"\bunieważni(?:a|ło|enie|ono) postępowani\w*"),
    # ---------- P8 MODIFY: contract modified / extended
    ("MOD-EN", "MODIFY", "en", r"\bcontract modification\b|\bmodification of (?:the )?contract\b|\b(?:contract|agreement) (?:is|was|has been|will be) (?:extended|prolonged)\b"),
    ("MOD-FI", "MODIFY", "fi", r"\bsopimusmuutos\w*|\bsopimuksen muutos\w*|\bsopimusta (?:on )?jatke(?:taan|ttiin)\b"),
    ("MOD-SV", "MODIFY", "sv", r"\bändring av (?:avtal|kontrakt)\w*|\bavtalet (?:har )?förläng\w*"),
    ("MOD-NO", "MODIFY", "no", r"\bendring av (?:kontrakt|avtale)\w*|\b(?:kontrakten|avtalen) (?:er |blir )?forleng\w*"),
    ("MOD-DE", "MODIFY", "de", r"\bAuftragsänderung\w*|\bVertragsänderung\w*|\bVertragsverlängerung\w*"),
    ("MOD-NL", "MODIFY", "nl", r"\bcontractwijziging\w*|\bwijziging van de overeenkomst\b|\bverlenging van de overeenkomst\b"),
    ("MOD-FR", "MODIFY", "fr", r"\bavenant n\W|\bmodification du (?:marché|contrat)\b|\bprolongation du (?:marché|contrat)\b"),
    # ---------- P9 CLOCK: the contract period ends on a stated date
    ("CLK-EN", "CLOCK", "en", r"\bcontract (?:period|term)\b[^.]{0,80}?\b(?:until|ends?|expires?|to)\b[^.]{0,30}?\d{4}"),
    ("CLK-FI", "CLOCK", "fi", r"\bsopimuskau\w*[^.]{0,80}?\d{1,2}\.\s?\d{1,2}\.\s?20\d{2}"),
    ("CLK-SV", "CLOCK", "sv", r"\bavtals(?:tid|period)\w*[^.]{0,80}?20\d{2}"),
    ("CLK-NO", "CLOCK", "no", r"\bavtale(?:periode|ns varighet)\w*[^.]{0,80}?20\d{2}"),
    ("CLK-DA", "CLOCK", "da", r"\bkontraktperiode\w*[^.]{0,80}?20\d{2}|\baftaleperiode\w*[^.]{0,80}?20\d{2}"),
    ("CLK-DE", "CLOCK", "de", r"\bVertragslaufzeit\w*[^.]{0,80}?20\d{2}"),
    ("CLK-NL", "CLOCK", "nl", r"\blooptijd van de (?:overeenkomst|raamovereenkomst)\b[^.]{0,80}?20\d{2}"),
    ("CLK-FR", "CLOCK", "fr", r"\bdurée du (?:marché|contrat|accord-cadre)\b[^.]{0,80}?20\d{2}"),
    ("CLK-PL", "CLOCK", "pl", r"\btermin (?:realizacji|wykonania) (?:zamówienia|umowy)\b[^.]{0,80}?20\d{2}"),
]

# ---------- P10 FACILITY: a building project is coming. Not a procurement document at all: condition reports, project plans,
# council decisions. One such document predicts several purchases (the brief's example: a new university building will need
# furniture, lab instruments and AV), so every fit-out item the document names becomes its own case (see detect()).
FACILITY_RULES = [
    ("FAC-FI", "FACILITY", "fi", r"\b(?:peruskorjau(?:s|ksen|kseen|shanke\w*)|perusparannu\w*|uudisrakennu\w*|uudisrakentami\w*|"
     r"korjaushank\w*|hankesuunnitelm\w*|tarveselvity\w*|investointipäätö\w*|hankepäätö\w*|rakentaminen alkaa|"
     r"rakennustyöt alkavat|suositellaan (?:uusittavaksi|korjattavaksi|purettavaksi|vaihdettavaksi|peruskorjattavaksi))"),
    ("FAC-EN", "FACILITY", "en", r"\b(?:new (?:school|building|campus|hospital|facility|library|sports hall|laboratory building)|"
     r"(?:major )?renovation (?:project|of the)|refurbishment (?:project|of the)|extension (?:building|project)|"
     r"construction (?:will start|is planned|starts|begins)|building project|investment decision|"
     r"recommended to be (?:replaced|renewed|renovated))\b"),
    ("FAC-SV", "FACILITY", "sv", r"\b(?:nybyggnad\w*|ombyggnad\w*|tillbyggnad\w*|renoveringsprojekt\w*|förstudie\w*|byggstart\w*|"
     r"investeringsbeslut\w*)"),
    ("FAC-NO", "FACILITY", "no", r"\b(?:nybygg\w*|rehabilitering\w*|ombygging\w*|tilbygg\w*|forprosjekt\w*|byggestart\w*|"
     r"investeringsbeslut\w*)"),
    ("FAC-DA", "FACILITY", "da", r"\b(?:nybyggeri\w*|ombygning\w*|tilbygning\w*|byggestart\w*|renoveringsprojekt\w*)"),
    ("FAC-DE", "FACILITY", "de", r"\b(?:Neubau\w*|Generalsanierung\w*|Sanierungs(?:maßnahme|projekt)\w*|Erweiterungsbau\w*|"
     r"Baubeginn\w*|Investitionsentscheidung\w*)"),
    ("FAC-NL", "FACILITY", "nl", r"\b(?:nieuwbouw\w*|renovatieproject\w*|verbouwing\w*|uitbreiding van (?:de|het) (?:school|gebouw))"),
    ("FAC-PL", "FACILITY", "pl", r"\b(?:budow[aęy] (?:nowej|nowego) (?:szkoły|budynku|hali|przedszkola)|przebudow[aęy] budynku|"
     r"rozbudow[aęy] (?:szkoły|budynku)|termomodernizacj\w*)"),
    ("FAC-FR", "FACILITY", "fr", r"\b(?:construction d'une? (?:nouveau|nouvelle) (?:école|bâtiment|collège|lycée|gymnase)|"
     r"réhabilitation (?:du|de l')|extension du (?:bâtiment|groupe scolaire))"),
]
# what a building project buys after the construction contract: each one named in the document becomes its own case
FITOUT = ["furniture", "audio-visual", "ICT equipment", "lab equipment", "kitchen", "security", "lifts", "solar / energy",
          "EV charging", "artwork", "signage", "landscaping", "sports surfaces", "medical equipment"]
MAX_FITOUT = 8

ALL_RULES = DOC_RULES + EXTRA_RULES + FACILITY_RULES
# notice-like families describe the document as a whole: keep at most this many hits per document
PER_DOC_CAP = {"DIALOGUE": 2, "CANCEL": 2, "MODIFY": 2, "CLOCK": 3, "FACILITY": 3}
STRONG = re.compile(r"\b(?:will|shall|planned|plans?|re-?procure\w*|later|future|next|new procurement|myöhemmin|tullaan|"
                    r"jälkeen|toteutetaan|senere|senare|kommer att|vil bli|skal|planlegg\w*|ultérieur\w*|zukünftig|später|wordt|zal|kolejne)\b", re.I)
WIN = 260
_COMPILED: dict = {}

def rule_set() -> list[tuple]:
    """The rules that run now: the built-in ones a person has not retired, plus the rules people added (or approved
    from an AI draft). See foresight/feedback.py."""
    from . import feedback
    retired = feedback.retired_ids()
    return [x for x in ALL_RULES if x[0] not in retired] + [x for x in feedback.active_custom() if x[0] not in retired]

def _combined(rs: list[tuple]):
    key = tuple(r[0] for r in rs)
    if key not in _COMPILED:
        _COMPILED[key] = (re.compile("|".join(f"(?P<{rid.replace('-', '_')}>{rx})" for rid, _, _, rx in rs), re.I),
                          {rid.replace('-', '_'): (rid, fam, lang) for rid, fam, lang, _ in rs})
    return _COMPILED[key]

def family_to_code(fam: str) -> str:
    return FAM2PB.get(fam, fam)

def sentence_around(text: str, s: int, e: int) -> str:
    a, b = max(0, s - WIN), min(len(text), e + WIN)
    chunk = text[a:b]
    left = max(chunk.rfind(". ", 0, s - a), chunk.rfind("\n\n", 0, s - a))
    rights = [i for i in (chunk.find(". ", e - a), chunk.find("\n\n", e - a)) if i != -1]
    right = min(rights) if rights else len(chunk)
    return re.sub(r"\s+", " ", chunk[left + 1 if left != -1 else 0: right + 1]).strip()

PHONE_LINE = re.compile(r"(?im)^.*\b(?:puh(?:elin)?|tel(?:efon|ephone|\.)?|phone|vaihde|sentralbord|växel)\b.*$")


def _keyword_rx(item: str):
    kws = ITEMS[item][0]
    parts = [WHOLE_WORD[k].pattern if k in WHOLE_WORD else re.escape(k) + r"\w*" for k in kws]
    return re.compile("(?:" + "|".join(parts) + ")", re.I)  # stems match inside words, like items_in()


BUY_WORDS = re.compile(r"(?i)hankin|hanki|kilpailut|budjet|erillis(?:hankin|kilpailu|tilau)|kalustehank|procure|purchas|tender|budget|anskaff|innkjøp|"
                       r"upphandl|inköp|beschaff|ausschreib|zamówien|zakup|€|\beur\b|euro")


def fitout(pages: list[str], facility_page: int) -> list[dict]:
    """A building project was found: each fit-out item the document names becomes its own signal (its own case later).
    For each item the quote is its best sentence: one that also talks about buying or budget wins, then future wording,
    then the earliest. Items named on more pages come first."""
    found = []
    for item in FITOUT:
        rx, best, n = _keyword_rx(item), None, 0
        for pno, text in enumerate(pages, 1):
            clean = PHONE_LINE.sub(" ", text or "")
            hits = list(rx.finditer(clean))[:30]
            if hits:
                n += 1
            for m in hits:
                quote = sentence_around(clean, m.start(), m.end())[:900]
                if re.search(r"\.{5,}|…{3,}", quote):
                    continue  # table of contents line, not a statement
                score = 2 * bool(BUY_WORDS.search(quote)) + bool(STRONG.search(quote))
                if best is None or score > best[0]:
                    best = (score, pno, clean, m, quote)
        # keep an item only if its best sentence talks about buying / budget / the future, or many pages name it:
        # a single passing mention ('the kitchen drains') is not a purchase
        if best and (best[0] >= 1 or n >= 3):
            found.append((n, item, best))
    out = []
    for n, item, (score, pno, text, m, quote) in sorted(found, key=lambda x: (-x[2][0], -x[0]))[:MAX_FITOUT]:
        flat = re.sub(r"\s+", " ", text)
        i = flat.find(quote[:80])
        out.append(dict(playbook="P10_FACILITY_PROJECT", family="FACILITY", source_kind="text", rule=f"FAC-FIT-{item.split()[0].upper()}", lang="any",
                        page=pno, match=f"{item}: '{m.group(0)}' (named on {n} page(s); building project on p.{facility_page})",
                        quote=quote, passage=flat[max(0, i - 300): i + len(quote) + 900] if i >= 0 else quote,
                        items=[item], item_in_quote=True, dates=[d for d, _ in dates_in(quote)][:4],
                        strong=bool(STRONG.search(quote)), fitout_pages=n))
    return out


def detect(pages: list[str], rs: list[tuple] | None = None, with_fitout: bool = True) -> list[dict]:
    """Run every enabled check over every page. Returns candidate signals with quote, passage, page, items, dates.
    If a building project is found (P10), each fit-out item the document names is added as its own signal."""
    rs = rs if rs is not None else ALL_RULES
    if not rs:
        return []
    COMBINED, RID = _combined(rs)
    out, seen, per_fam = [], set(), {}
    for pno, text in enumerate(pages, 1):
        if not text or len(text) < 30:
            continue
        for m in COMBINED.finditer(text):
            rid, fam, lang = RID[m.lastgroup]
            quote = sentence_around(text, m.start(), m.end())[:900]
            if fam in NOISE and NOISE[fam].search(quote):
                continue  # documented boilerplate exception
            key = (rid, quote[:160].lower())
            if key in seen:
                continue
            if fam in PER_DOC_CAP and per_fam.get(fam, 0) >= PER_DOC_CAP[fam]:
                continue
            seen.add(key); per_fam[fam] = per_fam.get(fam, 0) + 1
            flat = re.sub(r"\s+", " ", text)
            i = flat.find(quote[:80])
            passage = flat[max(0, i - 300): i + len(quote) + 900] if i >= 0 else quote
            items = items_in(quote)
            out.append(dict(playbook=family_to_code(fam), family=fam, source_kind="text", rule=rid, lang=lang, page=pno,
                            match=re.sub(r"\s+", " ", m.group(0))[:160], quote=quote, passage=passage,
                            items=items or items_in(passage), item_in_quote=bool(items),
                            dates=[d for d, prec in dates_in(quote)][:4], strong=bool(STRONG.search(quote))))
    fac = [s for s in out if s["family"] == "FACILITY"]
    if fac and with_fitout:
        out += fitout(pages, fac[0]["page"])
    return out


# ---------------------------------------------------------------------------------------------
# Tables (CSV / Excel: notice feeds, contract registers, procurement plans): read by algorithm, never by AI.
# Column names are recognised in several languages; each row can fire a check by its notice type or its end date,
# and the text columns go through the same 9 checks as documents.
# ---------------------------------------------------------------------------------------------
COLS = {
    "type": r"notice.?type|^type$|ilmoitustyyppi|kunngjøringstype|annonstyp|bekendtgørelsestype|art der bekanntmachung",
    "date": r"publi|^date$|^pvm|päivämäärä|dato|datum|julkaistu",
    "end": r"contract.?end|end.?date|expir|päättyy|loppu|utløp|slutt|slutdatum|ophør|vertragsende|einde",
    "buyer": r"buyer|organi[sz]ation|hankintayksikkö|oppdragsgiver|upphandlande|ordregiver|auftraggeber|authority",
    "title": r"title|subject|otsikko|tittel|titel|rubrik|description|kuvaus|beskrivelse",
    "ref": r"^ref$|^id$|reference|notice.?id",
}
TYPE2FAM = [(r"prior|pin|rfi|market|dialog|ennakko|forhånd|förhand|vorinfo", "DIALOGUE"),
            (r"cancel|keskey|avlys|avbr|annull|aufheb", "CANCEL"),
            (r"modif|muutos|endring|ändring|änderung", "MODIFY")]

def _col(df, key):
    for c in df.columns:
        if re.search(COLS[key], str(c), re.I):
            return c
    return None

def _date(v):
    """ISO dates as written; otherwise day-first (European: 1.2.2027 = 1 February)."""
    import pandas as pd
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return pd.NaT
    sv = str(v).strip()
    iso = re.match(r"^\d{4}-\d{1,2}-\d{1,2}", sv)
    return pd.to_datetime(sv[:10] if iso else sv, errors="coerce", dayfirst=not iso)

def detect_table(df, enabled: set[str] | None = None, rs: list[tuple] | None = None) -> list[dict]:
    import pandas as pd
    enabled = enabled or set(PLAYBOOKS)
    out = []
    c_type, c_date, c_end, c_buyer, c_title, c_ref = (_col(df, k) for k in ("type", "date", "end", "buyer", "title", "ref"))
    text_cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c]) and c not in (c_type, c_date, c_end, c_buyer, c_ref)]
    for i, r in df.reset_index(drop=True).iterrows():
        line = " | ".join(f"{c}: {r[c]}" for c in df.columns if pd.notna(r[c]) and str(r[c]).strip())
        base = dict(page=i + 1, quote=line[:900], passage=line[:1500], items=items_in(line), item_in_quote=bool(items_in(line)),
                    dates=[d for d, _ in dates_in(line)][:4], strong=False, lang="table", source_kind="table",
                    signal_date=str(_date(r[c_date]).date()) if c_date and pd.notna(_date(r[c_date])) else None,
                    row_buyer=str(r[c_buyer]) if c_buyer and pd.notna(r[c_buyer]) else None,
                    row_ref=str(r[c_ref]) if c_ref and pd.notna(r[c_ref]) else None)
        fired = False
        typ = str(r[c_type]).lower() if c_type and pd.notna(r[c_type]) else ""
        for rx, fam in TYPE2FAM:
            if typ and re.search(rx, typ) and FAM2PB[fam] in enabled:
                out.append({**base, "playbook": FAM2PB[fam], "family": fam, "rule": f"TABLE-{fam}", "match": f"{c_type} = {r[c_type]}"})
                fired = True
                break
        end = _date(r[c_end]) if c_end else pd.NaT
        if pd.notna(end) and "P9_CONTRACT_CLOCK" in enabled:
            out.append({**base, "playbook": "P9_CONTRACT_CLOCK", "family": "CLOCK", "rule": "TABLE-END",
                        "match": f"{c_end} = {end.date()}", "stated_date": str(end.date()), "dates": [str(end.date())]})
            fired = True
        if not fired and text_cols:  # free-text columns go through the normal checks
            txt = " ".join(str(r[c]) for c in text_cols if pd.notna(r[c]))
            for s in detect([txt], rs, with_fitout=False):
                out.append({**base, **{k: s[k] for k in ("playbook", "family", "rule", "match", "strong", "items", "item_in_quote")}})
    return out
