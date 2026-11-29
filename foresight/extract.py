"""Work info without AI: who buys, what, when, which reference, how much, where.

Plain rules read the labelled fields that public documents almost always carry ("Zamawiający:", "Hankintayksikkö",
"Oppdragsgiver", "nr referencyjny", "Tarjousten jättöaika", a CPV code, an address). Every value keeps its source
(which label, which page), so a person can check it in one look. Nothing here calls the AI and nothing is guessed:
a field that is not found stays empty.

The document date is never silently set to today. If no date label is found, the order is: the first date on page 1,
then the file name, then the PDF's own metadata (marked as weak: a creation date does not prove when the document
became public).
"""
from __future__ import annotations
import datetime as dt, re, unicodedata
from collections import Counter
from .lexicon import items_in, item_cpv_prefixes

FIRST_PAGES = 3  # labelled fields live on the first pages; the body is only used for products, CPV codes and addresses

LABELS = {
    "buyer": [r"zamawiający", r"hankintayksikkö", r"hankintayksikön (?:nimi|virallinen nimi)", r"organisaation virallinen nimi",
              r"tilaaja", r"oppdragsgiver", r"ordregiver", r"upphandlande (?:myndighet|organisation|enhet)", r"beställare",
              r"auftraggeber", r"öffentlicher auftraggeber", r"pouvoir adjudicateur", r"acheteur", r"stazione appaltante",
              r"amministrazione aggiudicatrice", r"contracting (?:authority|entity)", r"buyer", r"client", r"poder adjudicador",
              r"aanbestedende (?:dienst|instantie)", r"ordregivende myndighed", r"hankija"],
    "title": [r"przedmiot zamówienia", r"nazwa zamówienia", r"hankinnan (?:nimi|kohde)", r"kohteen nimi", r"anskaffelsens navn",
              r"navn på anskaffelsen", r"upphandlingens namn", r"upphandlingens föremål", r"bezeichnung des auftrags",
              r"objet du marché", r"oggetto(?: dell'appalto)?", r"title of (?:the )?(?:contract|procurement|tender)", r"subject",
              r"udbuddets navn", r"titel"],
    "ref": [r"nr referencyjny", r"numer referencyjny", r"znak sprawy", r"diaarinumero", r"dnro", r"dnr", r"diarienummer",
            r"ilmoituksen viite(?: / diaarinumero)?", r"saksnummer", r"saksnr", r"sak", r"referansenummer", r"vår ref",
            r"reference(?: number| no\.?)?", r"ref\.?", r"aktenzeichen", r"vergabenummer", r"référence", r"journalnummer", r"cig"],
    "deadline": [r"termin składania ofert", r"tarjousten (?:jättöaika|viimeinen jättöpäivä|määräaika)", r"tarjoukset on jätettävä",
                 r"tilbudsfrist", r"frist for (?:innlevering|levering) av tilbud", r"sista (?:dag|anbudsdag) för anbud", r"anbudstid",
                 r"tender deadline", r"deadline for (?:receipt of )?(?:tenders|bids|offers)", r"submission deadline",
                 r"time limit for receipt of tenders", r"angebotsfrist", r"date limite(?: de remise des offres)?", r"tilbudsfristen"],
    "date": [r"päiväys", r"päivämäärä", r"pvm", r"dato", r"datum", r"date", r"data sporządzenia", r"laadittu", r"laatinut"],
    "value": [r"arvioitu (?:kokonais)?arvo", r"ennakoitu arvo", r"hankinnan (?:arvioitu )?arvo", r"kustannusarvio",
              r"estimated (?:total )?value", r"anslått (?:verdi|kontraktsverdi)", r"beräknat (?:värde|kontraktsvärde)",
              r"szacunkowa wartość", r"wartość zamówienia", r"geschätzter (?:gesamt)?wert", r"valeur estimée", r"importo",
              r"budget", r"tavoitehinta", r"rakentamiskustannukset", r"hankkeen kustannukset"],
}
# a label counts only when it is a field label: followed by ':' / '–', by a wide gap (form layout), or alone on its line
_LABEL_RX = {k: re.compile(r"(?im)^[ \t]*(?:\d+(?:\.\d+)*\.?[ \t]+)?(" + "|".join(v) + r")\b(?:[ \t]*[:\–\-][ \t]*|[ \t]{2,}|[ \t]*(?=$))(.*)$")
             for k, v in LABELS.items()}
SUB_LABELS = re.compile(r"(?i)^\s*(?:nimi|name|navn|namn|nazwa|bezeichnung|nom|nome|titel|title)\s*:?\s*$")
PHONE_LINE = re.compile(r"(?im)^.*\b(?:puh(?:elin)?|tel(?:efon|ephone|\.)?|phone|vaihde|sentralbord|växel|mobil)\b(?:\s*$|[\s.:]*[+(\d]).*$")
ALL_LABELS = re.compile(r"(?i)^\s*(?:" + "|".join(x for v in LABELS.values() for x in v) + r")\b\s*[:\-–]?\s*$")

DATE_RX = [(re.compile(r"\b(\d{1,2})\s?[./]\s?(\d{1,2})\s?[./]\s?(20\d{2})\b"), "dmy"),
           (re.compile(r"\b(20\d{2})-(\d{2})-(\d{2})\b"), "ymd")]
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
          "januar": 1, "februar": 2, "mars": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9,
          "oktober": 10, "november": 11, "desember": 12, "december": 12, "styczeń": 1, "luty": 2, "marzec": 3, "kwiecień": 4,
          "maj": 5, "czerwiec": 6, "lipiec": 7, "sierpień": 8, "wrzesień": 9, "październik": 10, "listopad": 11, "grudzień": 12}
MONTH_RX = re.compile(r"(?i)\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\w*\.?\s+(20\d{2})\b")

CPV_RX = re.compile(r"\b(\d{8})-\d\b")
TED_RX = re.compile(r"\b(\d{5,6}-20\d{2})\b")
HILMA_RX = re.compile(r"hankintailmoitukset\.fi/\S*?procedure/(\d+)")
DOFFIN_RX = re.compile(r"\b(20\d{2}-\d{6})\b")
URL_RX = re.compile(r"https?://[^\s<>\"')]+")
EMAIL_RX = re.compile(r"\b[\w.+-]+@([\w-]+(?:\.[\w-]+)+)\b")
AMOUNT_RX = re.compile(r"(?i)(\d{1,3}(?:[ . ]\d{3})+|\d+)(?:,\d+)?[ \t]{0,2}(milj\.?|miljoonaa|million|mln|mnok|msek|m)?[ \t]{0,2}"
                       r"(€|eur(?:oa|o)?|nok|sek|dkk|pln|zł|kr\b)")
ADDRESS_RX = re.compile(r"\b([A-ZÅÄÖÆØ][a-zåäöæøüé\-]+(?:katu|tie|kuja|polku|väylä|vägen|gatan|gata|veien|vei|gate|gade|vej|"
                        r"straße|strasse|weg|laan|straat|plads|torget|torg)\s\d{1,4}[a-zA-Z]?)\b")
POSTCODE_RX = re.compile(r"\b(\d{2}-?\d{3}|\d{4,5})\s([A-ZÅÄÖÆØ][a-zåäöæøü]{2,})\b")
BUILDING_RX = re.compile(r"(?i)\b([A-ZÅÄÖ][\wåäö-]+n (?:koulu|päiväkoti|lukio|kirjasto|sairaala|terveysasema|uimahalli|koulurakennus|"
                         r"kampus|monitoimitalo|kirkko)|[A-ZÆØÅ][\wæøå-]+ (?:skole|skule|barnehage|sykehus|bibliotek)|"
                         r"[A-ZÅÄÖ][\wåäö-]+(?:skolan| skola| förskola)|[A-Z][\w-]+ (?:school|hospital|library|campus))\b")

TLD2C = {"fi": "FI", "no": "NO", "se": "SE", "dk": "DK", "de": "DE", "pl": "PL", "nl": "NL", "fr": "FR", "it": "IT", "es": "ES",
         "ee": "EE", "ie": "IE", "at": "AT", "be": "BE", "pt": "PT", "lt": "LT", "lv": "LV", "cz": "CZ", "uk": "GB"}
CUR2C = {"nok": "NO", "sek": "SE", "dkk": "DK", "pln": "PL", "zł": "PL"}
LANG_WORDS = {"fi": "ja on ei että tai sekä kanssa joka myös tämä hankinnan", "no": "og er ikke det som til for med av skal",
              "sv": "och är inte det som till för med av ska", "da": "og er ikke det som til for med af skal",
              "en": "the and of to is for with that will be", "de": "und der die das ist nicht mit für wird",
              "pl": "i w nie się na jest oraz do przez zamawiający", "fr": "le la les et des est pour avec une",
              "nl": "de het een en van is niet voor met", "it": "il la di che e per non con una", "es": "el la de que y los con para una"}
LANG2C = {"fi": "FI", "no": "NO", "sv": "SE", "da": "DK", "pl": "PL", "de": "DE", "fr": "FR", "nl": "NL", "it": "IT", "es": "ES"}
LEGAL = {"oy", "oyj", "ab", "as", "asa", "kf", "iks", "gmbh", "ag", "bv", "nv", "sa", "spa", "srl", "ltd", "plc", "ry", "the", "v", "vd"}


def _field(value, source, page=None, weak=False):
    return {"value": value, "source": source + (f" p.{page}" if page else ""), "weak": weak}


def _iso(d: dt.date | None) -> str | None:
    return d.isoformat() if d else None


def dates(text: str) -> list[dt.date]:
    out = []
    for rx, kind in DATE_RX:
        for m in rx.finditer(text):
            try:
                a, b, c = (int(x) for x in m.groups())
                out.append(dt.date(c, b, a) if kind == "dmy" else dt.date(a, b, c))
            except ValueError:
                pass
    for m in MONTH_RX.finditer(text):
        out.append(dt.date(int(m.group(2)), MONTHS[m.group(1).lower()], 1))
    return [d for d in out if 2000 <= d.year <= 2045]


def _clean_value(v: str) -> str:
    v = re.sub(r"\.{4,}.*$", "", v)                 # table-of-contents dots
    v = re.sub(r"\s{2,}", " ", v).strip(" :;-–\t")
    return v[:140]


def _labelled(pages: list[str], key: str) -> tuple[str, str, int] | None:
    """The value written next to (or on the line under) a label, from the first pages."""
    for pno, text in enumerate(pages[:FIRST_PAGES], 1):
        for m in _LABEL_RX[key].finditer(text or ""):
            val = _clean_value(m.group(2))
            if len(val) < 3 or ALL_LABELS.match(val):
                rest = [ln for ln in text[m.end():].lstrip("\n").splitlines()[:4] if ln.strip()]
                rest = [ln for ln in rest if not SUB_LABELS.match(ln)]
                val = _clean_value(rest[0]) if rest else ""
            if len(re.findall(r"[^\W\d_]", val)) >= 3 and not ALL_LABELS.match(val) and not val[:1] in ",.;(":
                return val, m.group(1), pno
    return None


def norm_buyer(name: str | None) -> str:
    """Comparable buyer name: lower case, no accents, no legal form, no punctuation."""
    if not name:
        return ""
    s = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))
    s = re.sub(r"\(.*?\)|[^a-z0-9 ]+", " ", s)
    return " ".join(t for t in s.split() if t not in LEGAL)


def norm_key(s: str | None) -> str:
    return re.sub(r"\s+", " ", norm_buyer(s)).strip()


def language(text: str) -> str | None:
    words = Counter(re.findall(r"[a-zåäöæøąęłńśźżüé]+", text[:60000].lower()))
    score = {lang: sum(words[w] for w in ws.split()) for lang, ws in LANG_WORDS.items()}
    best = max(score, key=score.get)
    return best if score[best] >= 15 else None


def extract(name: str, pages: list[str], data: bytes | None = None, kind: str = "text") -> dict:
    """All work info that plain rules can find, each with its source. Empty fields are simply missing."""
    info: dict = {}
    head = "\n".join(pages[:FIRST_PAGES])
    body = "\n".join(pages)
    if kind == "table":
        info["note"] = _field("a table: every row keeps its own buyer, date and title", "table")
        return info

    # who
    hit = _labelled(pages, "buyer")
    if hit:
        info["buyer"] = _field(hit[0], f"label '{hit[1]}'", hit[2])
    # what
    hit = _labelled(pages, "title")
    if hit:
        info["title"] = _field(hit[0], f"label '{hit[1]}'", hit[2])
    else:
        for pno, text in enumerate(pages[:2], 1):
            lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
            title = []
            for ln in lines:
                if ln.startswith(("#", "---")) or re.fullmatch(r"[\d\s./:()\-–]+", ln) or len(ln) < 4:
                    if title:
                        break
                    continue
                title.append(ln)
                if len(" ".join(title)) > 60 or len(title) >= 4:
                    break
            if title:
                info["title"] = _field(_clean_value(" ".join(title)), "first lines of the document", pno, weak=True)
                break
    # which reference
    refs = []
    hit = _labelled(pages, "ref")
    if hit and re.search(r"\d", hit[0]):
        refs.append({"value": hit[0].split()[0] if len(hit[0].split()[0]) >= 4 else hit[0][:40], "source": f"label '{hit[1]}' p.{hit[2]}"})
    for rx, what in ((HILMA_RX, "Hilma procedure"), (TED_RX, "TED notice number")):
        for m in rx.finditer(body):
            refs.append({"value": f"{what} {m.group(1)}", "source": "link or number in the text"})
    seen, uniq = set(), []
    for r in refs:
        if r["value"] not in seen:
            seen.add(r["value"]); uniq.append(r)
    if uniq:
        info["refs"] = {"value": [r["value"] for r in uniq[:6]], "source": "; ".join(sorted({r["source"] for r in uniq[:6]})), "weak": False}
    # when: document date, tender deadline
    hit = _labelled(pages, "date")
    ds = dates(hit[0]) if hit else []
    if ds:
        info["doc_date"] = _field(_iso(ds[0]), f"label '{hit[1]}'", hit[2])
    else:
        for pno, text in enumerate(pages[:2], 1):
            ds = [d for d in dates(text or "") if d <= dt.date.today() + dt.timedelta(days=60)]
            if ds:
                info["doc_date"] = _field(_iso(ds[0]), "first date in the document", pno, weak=True)
                break
    if "doc_date" not in info:
        m = re.search(r"(20\d{2})[-_]?(\d{2})[-_]?(\d{2})", name)
        try:
            if m:
                info["doc_date"] = _field(_iso(dt.date(*map(int, m.groups()))), "file name", weak=True)
        except ValueError:
            pass
    if "doc_date" not in info and data and data[:4] == b"%PDF":
        try:
            import pymupdf
            with pymupdf.open(stream=data, filetype="pdf") as d:
                cd = (d.metadata or {}).get("creationDate") or ""
            m = re.search(r"(20\d{2})(\d{2})(\d{2})", cd)
            if m:
                info["doc_date"] = _field(_iso(dt.date(*map(int, m.groups()))), "PDF metadata (creation date: not proof of publication)", weak=True)
        except Exception:
            pass
    hit = _labelled(pages, "deadline")
    ds = dates(hit[0]) if hit else []
    if not ds and hit:
        pno = hit[2]
        ds = dates(pages[pno - 1][pages[pno - 1].lower().find(hit[1].lower()):][:300])
    if ds:
        info["deadline"] = _field(_iso(ds[0]), f"label '{hit[1]}'", hit[2])
    # how much
    hit = _labelled(pages, "value")
    am = AMOUNT_RX.search(hit[0]) if hit else None
    if am:
        info["value"] = _field(am.group(0).strip(), f"label '{hit[1]}'", hit[2])
    else:
        big = [m for m in AMOUNT_RX.finditer(body) if m.group(2)]  # '8,5 milj. €': a project budget
        if big:
            pno = next((i for i, p in enumerate(pages, 1) if big[0].group(0) in p), None)
            info["value"] = _field(big[0].group(0).strip(), "first amount in millions", pno, weak=True)
    # product codes and categories
    cpv = sorted({m.group(1) for m in CPV_RX.finditer(body)})
    if cpv:
        info["cpv"] = {"value": cpv[:12], "source": "CPV codes written in the text", "weak": False}
    counts = Counter()
    for p in pages:
        counts.update(items_in(PHONE_LINE.sub(" ", p or "")))  # 'Puhelin / Telefon' in contact blocks is not a product
    if counts:
        top = [k for k, _ in counts.most_common(6)]
        info["products"] = {"value": top, "source": "item dictionary, by number of pages that mention it", "weak": True,
                            "cpv_prefixes": sorted({c for k in top for c in item_cpv_prefixes(k)})}
    # where: facility (building name / street address), country, language
    addr = ADDRESS_RX.search(head) or ADDRESS_RX.search(body[:20000])
    if addr:
        pc = POSTCODE_RX.search(body[addr.end(): addr.end() + 80])
        info["address"] = _field(addr.group(1) + (f", {pc.group(0)}" if pc else ""), "street address in the text",
                                 next((i for i, p in enumerate(pages, 1) if addr.group(1) in p), None))
    bld = Counter(m.group(1) for m in BUILDING_RX.finditer(body[:200000]))
    if bld:
        name = bld.most_common(1)[0][0]
        info["facility"] = _field(name.capitalize() if name.isupper() else name, "building name, most often mentioned")
    lang = language(body)
    if lang:
        info["language"] = _field(lang, "most frequent common words")
    country, why = None, None
    for m in EMAIL_RX.finditer(head):
        tld = m.group(1).rsplit(".", 1)[-1].lower()
        if tld in TLD2C:
            country, why = TLD2C[tld], f"e-mail domain .{tld}"
            break
    if not country:
        for m in URL_RX.finditer(head):
            tld = re.sub(r"[:/].*$", "", m.group(0).split("//", 1)[1]).rsplit(".", 1)[-1].lower()
            if tld in TLD2C:
                country, why = TLD2C[tld], f"web address .{tld}"
                break
    if not country:
        cur = [m.group(3).lower() for m in AMOUNT_RX.finditer(body[:50000])]
        cur = [CUR2C[c] for c in cur if c in CUR2C]
        if cur:
            country, why = Counter(cur).most_common(1)[0][0], "currency"
    if not country and lang in LANG2C:
        country, why = LANG2C[lang], "language of the text"
    if country:
        info["country"] = _field(country, why, weak=why == "language of the text")
    mails = sorted({m.group(1).lower() for m in EMAIL_RX.finditer(head)})
    if mails:
        info["contact_domains"] = {"value": mails[:4], "source": "e-mail addresses on the first pages", "weak": True}
    return info


def facility_key(info: dict) -> str | None:
    """One building = one key, so condition reports, plans and tenders about it can be linked."""
    for k in ("address", "facility"):
        v = (info.get(k) or {}).get("value")
        if v:
            return norm_key(re.split(r",", v)[0])
    return None


def facility_keys(info: dict) -> list[str]:
    """Every way this document names its building (street address AND building name), so a slide deck that only says
    'Mankalan koulu' links to a plan that gives 'Kytötie 73' and names the school too."""
    out = []
    for k in ("address", "facility"):
        v = (info.get(k) or {}).get("value")
        if v:
            out.append(norm_key(re.split(r",", v)[0]))
    return out


def value(info: dict, key: str):
    return (info.get(key) or {}).get("value")
