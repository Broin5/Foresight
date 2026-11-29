"""The Fine-Print lexicon: explicit, multilingual trigger rules.

Every rule is a plain regex with a human sentence that says what it means and what it predicts.
No model weights. A reviewer can read this file and know exactly why something was flagged.
"""
from __future__ import annotations
import re

# family -> what the clause predicts
FAMILIES = {
    "EXPIRY":   "The buyer states its current contract ends on a date: the same scope must be re-tendered before then.",
    "INTERIM":  "A stop-gap contract is in place until a 'real' procurement is done: a permanent tender is coming.",
    "SEPARATE": "The document carves out scope that 'will be procured separately': the excluded item is a future tender.",
    "PHASE":    "The project is staged: the next phase / stage will need its own procurement.",
    "INTENT":   "The buyer explicitly announces a planned / upcoming procurement.",
}

# (rule_id, family, language, regex)
RULES = [
    # ---------- EXPIRY: the current contract ends ----------
    ("EXP-EN", "EXPIRY", "en", r"(?:current|existing|previous)\s+(?:contract|agreement|framework(?: agreement)?)\b[^.]{0,120}?\b(?:expires?|ends?|terminates?|runs? out|will end)\b"),
    ("EXP-SV", "EXPIRY", "sv", r"(?:nuvarande|befintliga?|gällande|nu gällande)\s+(?:ram)?avtal(?:et)?\b[^.]{0,120}?\b(?:löper ut|upphör|går ut|gäller till)"),
    ("EXP-NO", "EXPIRY", "no", r"(?:dagens|eksisterende|nåværende|gjeldende)\s+(?:ramme)?(?:avtale|kontrakt)\w*\b[^.]{0,120}?\b(?:utløper|går ut|opphører|løper ut)"),
    ("EXP-DA", "EXPIRY", "da", r"(?:nuværende|eksisterende|gældende)\s+(?:ramme)?(?:aftale|kontrakt)\w*\b[^.]{0,120}?\b(?:udløber|ophører|løber ud)"),
    ("EXP-FI", "EXPIRY", "fi", r"(?:nykyinen|nykyisen|voimassa oleva|voimassaoleva|edellinen)\s+(?:hankinta)?(?:sopimus|puitejärjestely|puitesopimus)\w*\b[^.]{0,120}?\b(?:päättyy|päättyvät|umpeutuu|voimassa\s+\d{1,2}\.\s?\d{1,2}\.\s?\d{4}\s+asti|on voimassa [^.]{0,30}asti)"),
    ("EXP-DE", "EXPIRY", "de", r"(?:bestehende|aktuelle|derzeitige|laufende|bisherige)n?\s+(?:Rahmen)?(?:vertrag|vereinbarung|vertrags)\w*\b[^.]{0,120}?\b(?:endet|läuft\b[^.]{0,40}\baus|ausläuft|enden wird)"),
    ("EXP-NL", "EXPIRY", "nl", r"(?:huidige|bestaande|lopende)\s+(?:raam)?(?:overeenkomst|contract)\w*\b[^.]{0,120}?\b(?:loopt af|eindigt|afloopt|verloopt|expireert)"),
    ("EXP-FR", "EXPIRY", "fr", r"(?:marché|contrat|accord-cadre)\s+(?:actuel|en cours|existant|précédent)\b[^.]{0,120}?\b(?:expire|prend fin|arrive à (?:son )?(?:échéance|terme)|s'achève)"),
    ("EXP-ET", "EXPIRY", "et", r"(?:kehtiv|praegune|olemasolev)\s+(?:raam)?(?:leping|hankeleping)\w*\b[^.]{0,120}?\b(?:lõpeb|aegub)"),
    ("EXP-PL", "EXPIRY", "pl", r"(?:obecn|obowiązując|dotychczasow)\w+\s+(?:umow|kontrakt)\w*\b[^.]{0,120}?\b(?:wygasa|kończy się|obowiązuje do)"),

    # ---------- INTERIM: bridge contract until the real one ----------
    ("INT-EN", "INTERIM", "en", r"\b(?:interim|bridging|bridge|temporary|stop-?gap)\s+(?:contract|agreement|solution|arrangement)\b[^.]{0,160}?\b(?:until|pending)\b"),
    ("INT-NO", "INTERIM", "no", r"\bmidlertidig\w*\s+(?:avtale|løsning|kontrakt)\w*\b[^.]{0,160}?\b(?:frem til|inntil|til ny)"),
    ("INT-SV", "INTERIM", "sv", r"\b(?:tillfällig|interimistisk)\w*\s+(?:avtal|lösning)\w*\b[^.]{0,160}?\b(?:fram till|i väntan på|tills)"),
    ("INT-FI", "INTERIM", "fi", r"\b(?:väliaikai|siirtymäkauden)\w*\s+(?:sopimu|ratkaisu|hankin)\w*\b[^.]{0,160}?\b(?:kunnes|saakka|asti)"),
    ("INT-DE", "INTERIM", "de", r"\b(?:Interims|Übergangs|Überbrückungs)(?:vertrag|lösung|vergabe|auftrag)\w*"),
    ("INT-NL", "INTERIM", "nl", r"\b(?:overbruggings|interim|tijdelijke)\s?(?:contract|overeenkomst|opdracht)\w*"),
    ("INT-DA", "INTERIM", "da", r"\b(?:midlertidig|interim)\w*\s+(?:aftale|kontrakt|løsning)\w*\b[^.]{0,160}?\b(?:indtil|frem til)"),
    ("INT-FR", "INTERIM", "fr", r"\b(?:marché|contrat)\s+(?:transitoire|de transition|provisoire)\b"),

    # ---------- SEPARATE: carved-out scope = future tender ----------
    ("SEP-EN", "SEPARATE", "en", r"\b(?:procured|tendered|purchased|acquired|contracted)\s+(?:separately|under a separate)|\bseparate (?:procurement|tender|contract)s?\s+(?:will|shall|is|are)\b|\b(?:will|shall) be (?:the subject of|subject to) a (?:separate|future|new|later) (?:procurement|tender)"),
    ("SEP-FI", "SEPARATE", "fi", r"\berillis(?:hankinta|hankinnat|hankintana|hankintoina|hankintoihin|hankintaan|hankinnoista)\b|\bhankitaan erikseen\b|\bkilpailutetaan erikseen\b|\bkilpailutetaan myöhemmin\b"),
    ("SEP-SV", "SEPARATE", "sv", r"\bupphandlas (?:separat|senare|i en separat|i särskild)|\bseparat upphandling\b|\bkommer att upphandlas\b|\bsärskild upphandling\b"),
    ("SEP-NO", "SEPARATE", "no", r"\banskaffes (?:separat|særskilt)|\bsærskilt anskaffelse\b|\bseparat anskaffelse\b|\bvil bli (?:anskaffet|utlyst|kunngjort) (?:separat|senere|i egen)|\begen anskaffelse\b"),
    ("SEP-DA", "SEPARATE", "da", r"\budbydes (?:separat|særskilt|senere)|\bsærskilt udbud\b|\bselvstændigt udbud\b|\bvil blive udbudt\b"),
    ("SEP-DE", "SEPARATE", "de", r"\b(?:wird|werden) (?:gesondert|separat|getrennt|später) (?:ausgeschrieben|vergeben|beschafft)|\bgesonderte[nr]? (?:Ausschreibung|Vergabe)\b|\bseparate[nr]? (?:Ausschreibung|Vergabe)\b"),
    ("SEP-NL", "SEPARATE", "nl", r"\b(?:wordt|worden) (?:apart|afzonderlijk|separaat|later) (?:aanbesteed|ingekocht|uitgevraagd|gegund)|\b(?:aparte|afzonderlijke|separate) aanbesteding\b"),
    ("SEP-FR", "SEPARATE", "fr", r"\bfer(?:a|ont) l'objet d'(?:un|une) (?:marché|consultation|procédure|lot) (?:séparé|distinct|ultérieur|spécifique)|\bconsultation ultérieure\b|\bmarché ultérieur\b"),
    ("SEP-PL", "SEPARATE", "pl", r"\bodrębn\w+ (?:postępowani|zamówieni)\w*|\bkolejne postępowanie\b|\bodrębnym przetargu\b"),
    ("SEP-IT", "SEPARATE", "it", r"\b(?:separata|successiva|distinta) (?:procedura|gara|affidamento) (?:di|per)\b|\bsarà oggetto di (?:separata|successiva|apposita|distinta)"),
    ("SEP-ES", "SEPARATE", "es", r"\b(?:licitación|contratación|procedimiento|contrato) (?:independiente|separad[oa]|posterior|aparte)\b|\bserá objeto de (?:otro|un|una) (?:contrato|procedimiento|licitación)"),
    ("SEP-ET", "SEPARATE", "et", r"\beraldi (?:hange|hankena|hankes|riigihankena)|\bhangitakse eraldi\b"),
    ("SEP-PT", "SEPARATE", "pt", r"\b(?:procedimento|concurso|contrato) (?:autónomo|separado|posterior)\b|\bserá objeto de (?:outro|novo) (?:procedimento|concurso)"),

    # ---------- PHASE: staged project ----------
    ("PHA-EN", "PHASE", "en", r"\b(?:second|next|subsequent|later|future) (?:phase|stage)\b[^.]{0,120}?\b(?:will|shall|is planned|to be)\b"),
    ("PHA-FI", "PHASE", "fi", r"\b(?:toinen|seuraava|myöhempi|II) (?:vaihe|rakennusvaihe|toteutusvaihe)\w*\b[^.]{0,120}?\b(?:kilpailut|hankit|toteutetaan|aloitetaan)"),
    ("PHA-SV", "PHASE", "sv", r"\b(?:andra|nästa|senare|kommande) (?:etapp|fas|skede)\w*\b[^.]{0,120}?\b(?:upphandl|planeras|genomförs)"),
    ("PHA-NO", "PHASE", "no", r"\b(?:neste|andre|senere|kommende) (?:fase|etappe|byggetrinn|trinn)\w*\b[^.]{0,120}?\b(?:anskaff|planlegg|lyses ut|konkurranse)"),
    ("PHA-DE", "PHASE", "de", r"\b(?:zweite|nächste|weitere|späteren?)n? (?:Bauabschnitt|Ausbaustufe|Phase|Stufe)\w*\b[^.]{0,120}?\b(?:ausgeschrieben|vergeben|geplant|beauftragt)"),
    ("PHA-NL", "PHASE", "nl", r"\b(?:tweede|volgende|latere) (?:fase|deelproject|tranche)\b[^.]{0,120}?\b(?:aanbested|uitgevraagd|gepland)"),
    ("PHA-FR", "PHASE", "fr", r"\b(?:deuxième|seconde|prochaine|future) (?:phase|tranche|étape)\b[^.]{0,120}?\b(?:consultation|marché|prévue)"),

    # ---------- INTENT: explicit plan to tender ----------
    ("ITN-NO", "INTENT", "no", r"\bny anskaffelse\b[^.]{0,80}?\b(?:planlegges|skal|vil|gjennomføres|igangsettes)|\b(?:planlegger|tar sikte på) (?:å )?(?:gjennomføre|lyse ut|starte) (?:en )?ny (?:anskaffelse|konkurranse)|\bnyanskaffelse\b"),
    ("ITN-SV", "INTENT", "sv", r"\bny upphandling\b[^.]{0,80}?\b(?:planeras|kommer|genomförs|ska|påbörjas)|\bplanerar (?:att )?(?:genomföra|påbörja|annonsera) (?:en )?(?:ny )?upphandling"),
    ("ITN-FI", "INTENT", "fi", r"\b(?:suunnittelee|aikoo) (?:kilpailuttaa|käynnistää)|\bhankinta on tarkoitus (?:käynnistää|kilpailuttaa)\b|\buusi kilpailutus\b[^.]{0,60}?\b(?:käynnistetään|aloitetaan|järjestetään)|\bkilpailutetaan uudelleen\b"),
    ("ITN-NL", "INTENT", "nl", r"\bis voornemens (?:om )?(?:een )?(?:nieuwe )?(?:europese )?(?:aanbesteding|raamovereenkomst|opdracht)|\bnieuwe aanbesteding\b[^.]{0,60}?\b(?:gepland|wordt gestart|zal)"),
    ("ITN-DE", "INTENT", "de", r"\b(?:beabsichtigt|plant)\b[^.]{0,60}?\b(?:auszuschreiben|Ausschreibung durchzuführen|neu zu vergeben)|\bNeuausschreibung\b"),
    ("ITN-EN", "INTENT", "en", r"\b(?:intends|plans|is planning|intention) to (?:re-?tender|re-?procure|launch a (?:new )?(?:tender|procurement)|go to market)|\bre-?procurement of\b"),
    ("ITN-FR", "INTENT", "fr", r"\b(?:envisage|prévoit|a l'intention) de (?:lancer|relancer) (?:un |une )?(?:nouve(?:au|lle) )?(?:consultation|marché|procédure|appel d'offres)"),
    ("ITN-DA", "INTENT", "da", r"\bnyt udbud\b[^.]{0,80}?\b(?:planlægges|forventes|gennemføres)|\bforventer at (?:udbyde|gennemføre et udbud)"),
]

# Explicit noise filters: boilerplate that looks like a trigger but is about THIS procedure.
# A clause is dropped when its quote matches the family's NOISE pattern. Each line is a documented exception.
NOISE = {
    "PHASE": re.compile(r"two.?stage|stage of the procedure|candidates|gegadigden|aanbestedingsprocedure|fase van de (?:aanbesteding|procedure)"
                        r"|tweede fase toetst|call-off|selection|inschrijv|tenderers? (?:will|shall) be|bidders?|at a later stage", re.I),
    "INTERIM": re.compile(r"Übergangslösung bereitzustellen|Bereitstellung der Übergangslösung|oikaisuvaatim|valitukse|markkinaoikeu"
                          r"|bezwaar|kort geding|appeal|review procedure", re.I),
    "EXPIRY": re.compile(r"varsle Leverandøren|opsjon ønskes|conflict of interest|shall notify|notice of termination|opsigelse", re.I),
    "SEPARATE": re.compile(r"ofert częściowych|może udzielić zamówienia w częściach|art\. ?\d+ ust|piattaforma telematica|sorteggio", re.I),
    "INTENT": re.compile(r"fremdriftsplan(?:en)? (?:for anskaffelsen|nedenfor)|i henhold til (?:følgende plan|fremdriftsplan)", re.I),
}

COMPILED = [(rid, fam, lang, re.compile(rx, re.I)) for rid, fam, lang, rx in RULES]

# One combined regex => a single pass over 1.5 GB of text.
COMBINED = re.compile("|".join(f"(?P<{rid.replace('-', '_')}>{rx})" for rid, _, _, rx in RULES), re.I)
RID = {rid.replace('-', '_'): (rid, fam, lang) for rid, fam, lang, _ in RULES}

# ---------------------------------------------------------------------------------------------
# What is being carved out?  Keyword -> category -> CPV prefixes. Explicit, editable dictionary.
# ---------------------------------------------------------------------------------------------
ITEMS = {
    "furniture":      (["furniture", "furnishing", "möbl", "kaluste", "kalustu", "möbel", "møbl", "mobilier", "meubil", "inventar", "mebl", "arredi", "mobiliario", "mööbel"], ["391"]),
    "audio-visual":   (["audiovis", "audio-vis", "av-utrust", "av-utstyr", "av-laitte", "av-tekn", "medientechnik", "projector", "projektor", "videowall", "näyttö", "screens"], ["322", "323", "386", "3234"]),
    "ICT equipment":  (["ict", "it-utrust", "it-utstyr", "tietotekni", "tietoverkko", "computers", "servers", "network equipment", "datanetz", "netwerk", "it equipment", "it-laitte", "arbeitsplatzrechner"], ["302", "324", "482", "722", "723"]),
    "lab equipment":  (["laborator", "laboratorio", "labor", "lab equipment", "fume hood", "vetokaap", "dragskåp"], ["384", "331", "3912"]),
    "kitchen":        (["kitchen", "keittiö", "kök", "kjøkken", "køkken", "küche", "großküche", "cuisine", "keuken", "cucina", "storkök"], ["3922", "3931", "4221"]),
    "medical equipment": (["medical equipment", "medicinteknisk", "lääkintälait", "medisinsk utstyr", "medizintechn", "medical device", "équipements médicaux", "medische apparat"], ["331", "3319"]),
    "security":       (["access control", "kulunvalvon", "adgangskontroll", "passerkontroll", "zutrittskontroll", "cctv", "video surveillance", "kameravalvon", "videoovervåk", "intrusion", "rikosilmoit", "inbrottslarm"], ["3512", "3162", "3123", "3233"]),
    "signage":        (["signage", "opaste", "skylt", "beschilder", "signalétique", "bewegwijzering", "wayfinding"], ["3492", "4423"]),
    "cleaning":       (["cleaning", "siivous", "städ", "renhold", "rengøring", "reinigung", "nettoyage", "schoonmaak"], ["909"]),
    "landscaping":    (["landscap", "viherrakent", "piharakent", "markarbet", "utomhusmiljö", "grøntanlegg", "außenanlage", "aménagements extérieurs", "groenvoorziening"], ["4511", "4523", "7731", "4526"]),
    "EV charging":    (["charging", "latausasem", "latauspist", "laddstolp", "laddinfrastruktur", "ladestasjon", "ladesäule", "ladeinfrastruktur", "borne de recharge", "laadpal"], ["3115", "3168", "4531"]),
    "solar / energy": (["solar", "aurinkopaneel", "aurinkosähkö", "solcell", "solceller", "photovolta", "solenergi", "zonnepane", "geotherm", "maalämpö", "bergvärme", "heat pump", "lämpöpump", "värmepump", "varmepumpe"], ["0933", "4533", "4253"]),
    "lifts":          (["lift", "elevator", "hissi", "hiss", "heis", "aufzug", "ascenseur"], ["4241", "4531", "5075"]),
    "artwork":        (["artwork", "taide", "konstnärlig", "kunstnerisk", "kunst am bau", "œuvre d'art", "1% artistique"], ["9231", "9233"]),
    "demolition":     (["demolition", "purku", "rivning", "riving", "abbruch", "rückbau", "démolition", "sloop"], ["4511"]),
    "design / consulting": (["design", "suunnittelu", "projektering", "prosjektering", "planung", "maîtrise d'œuvre", "ontwerp", "consult"], ["712", "713", "794"]),
    "vehicles":       (["vehicle", "ajoneuvo", "fordon", "kjøretøy", "fahrzeug", "véhicule", "voertuig", "bus", "ambulan"], ["341", "342", "3411", "3412"]),
    "sports surfaces": (["artificial turf", "tekonurmi", "konstgräs", "kunstgress", "kunstgræs", "kunstrasen", "gazon synthétique", "kunstgras", "sports field", "urheilukent", "liikuntapaik", "playground", "leikkipai", "lekplats", "lekeplass"], ["4523", "3753", "4521"]),
    "telephony":      (["telephone", "puhelin", "telefoni", "telefon", "téléphon", "telefonie", "switchboard", "vaihde"], ["3252", "3255", "6421"]),
    "software":       (["software", "ohjelmisto", "programvar", "mjukvar", "system licen", "logiciel", "licens", "lisenss"], ["48", "722"]),
}

# Short keywords that are whole words, not stems: plain substring matching would find "ict" in "conflict" and "bus" in
# "business". They must stand alone (plural / Nordic endings allowed). All other keywords are stems and match as prefixes.
WHOLE_WORD = {"ict": re.compile(r"\bict\b"), "labor": re.compile(r"\blabor(?:e|en|geräte|ausstattung|möbel|bau)?\b(?!\s+(?:rights|law|market|union|standards|conditions|force|costs?))"), "bus": re.compile(r"\bbus(?:es|s|ses|si|sit|sen|ser|sar|sen)?\b")}

def items_in(text: str) -> list[str]:
    t = text.lower()
    return [k for k, (kws, _) in ITEMS.items()
            if any(WHOLE_WORD[kw].search(t) if kw in WHOLE_WORD else kw in t for kw in kws)]

def item_cpv_prefixes(item: str) -> list[str]:
    return ITEMS[item][1]

# ---------------------------------------------------------------------------------------------
# Dates mentioned next to a trigger (the 'when').
# ---------------------------------------------------------------------------------------------
DATE_RX = [
    (re.compile(r"\b(\d{1,2})[./](\d{1,2})[./]\s?(20\d{2})\b"), "dmy"),
    (re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(20[2-3]\d)\b"), "y"),
]

def dates_in(text: str) -> list[tuple[str, str]]:
    """Return [(iso_date, precision)] found in text, most precise first."""
    out = []
    import datetime as dt
    for rx, kind in DATE_RX:
        for m in rx.finditer(text):
            try:
                if kind == "dmy":
                    d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                elif kind == "ymd":
                    d = dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                else:
                    d = dt.date(int(m.group(1)), 12, 31)
                if 2015 <= d.year <= 2040:
                    out.append((d.isoformat(), "day" if kind != "y" else "year"))
            except ValueError:
                pass
        if out and kind != "y":
            break
    return out
