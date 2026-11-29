"""Build the Foresight presentation (Foresight_Viran_Challenge.pdf) at 0 tokens:

1. a fresh deck database (data/deck.db) gets every demo set (demo_docs/manifest.json), read by algorithm
2. the scanned page and the AI checks are filled ONLY from saved answers (data/ai_cache): no AI call is ever made here
3. the slides are drawn from that database + the Precursor evidence in docs/evidence/ + the measured costs in
   docs/demo_costs.json (written by demo_run.py)
"""
import json, os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ["FORESIGHT_DB"] = str(ROOT / "data" / "deck.db")  # never the working database

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import pandas as pd
from foresight import ai, cases as cases_mod, db, learn, pipeline, reader
from foresight.rules import PLAYBOOKS, ALL_RULES
from foresight.slidekit import Deck, C, W, H, M, HEX, trunc
from reportlab.lib.colors import HexColor

PRE = next((p for p in (ROOT / "docs" / "evidence", ROOT.parent / "outputs") if (p / "ai_eval.json").exists()), ROOT / "docs" / "evidence")
FIG = ROOT / "docs" / "fig"; FIG.mkdir(parents=True, exist_ok=True)
PDF = ROOT / "Foresight_Viran_Challenge.pdf"
MIN_CONF, TOP = 35, 50
N_CHECKS = len(PLAYBOOKS)

# ---- 1-2: the deck database, 0 tokens
db.DB.unlink(missing_ok=True)
demo_entries = pipeline.demo_manifest(ROOT)
pipeline.load_demo(ROOT, demo_entries)
pipeline.seed_demo_results(demo_entries)
for d_ in db.rows("SELECT id, name, sha256, read_by, pages_json FROM documents"):
    if "not read" in (d_["read_by"] or ""):
        data = (pipeline.FILES / f"{d_['sha256']}.pdf").read_bytes()
        scans = reader.scanned_pages(d_["name"], data, json.loads(d_["pages_json"]))
        if all(ai.ocr_is_cached(reader.page_png(data, i)) for i in scans[:5]):
            pipeline.read_scans_later(d_["id"])
t = pipeline.table()
cs, _ = pipeline.cases(t)
sel = cases_mod.select_for_ai(cs, MIN_CONF, TOP, skip_when_rules_know=True)
# every case whose strongest sentence has a saved answer gets it (0 tokens); nothing new is asked
pipeline.run_ai([int(i) for i in cs[cs.has_text].rep_id], cache_only=True)
t = pipeline.table()
cs, _ = pipeline.cases(t)
fresh_calls = int(db.rows("SELECT COUNT(*) n FROM ai_calls WHERE cached=0")[0]["n"])
assert fresh_calls == 0, "the deck build must not call the AI"

est = learn.current()
ev = json.loads((PRE / "ai_eval.json").read_text(encoding="utf-8"))
audit = json.loads((PRE / "retro_audit_summary.json").read_text(encoding="utf-8-sig"))
costs = json.loads((ROOT / "docs" / "demo_costs.json").read_text(encoding="utf-8"))  # measured by demo_run.py
ck, oc = costs["first_run"].get("check", {}), costs["first_run"].get("ocr", {})
TOK_CHECK = (ck.get("tin", 0) + ck.get("tout", 0)) // max(ck.get("fresh", 1), 1)
TOK_OCR = oc.get("tin", 0) + oc.get("tout", 0)
passing_text = int(((t.algo >= MIN_CONF) & (t.source_kind != "table")).sum())
old_way = -(-passing_text * TOP // 100)
n_skip = int((cs.rules_know & (cs.algo >= MIN_CONF) & cs.has_text & ~cs.ai_checked).sum())
fun = pipeline.funnel(t, MIN_CONF, cs)
n_docs = fun["documents"]

# the named cases
sat = cs[cs.buyer.fillna("").str.contains("Utenriksdepartementet")].iloc[0]
WIN_TXT = f"{pd.Timestamp(sat.window_from):%b}–{pd.Timestamp(sat.window_to):%b %Y}"
dfo = cs[cs.buyer.fillna("").str.contains("DFØ")].iloc[0]

# ---- numbers for the slides
text_docs = db.rows("SELECT SUM(n_chars) c FROM documents WHERE kind='text'")[0]["c"] or 0
n_text_sig = int((t.source_kind != "table").sum())
TOK_FULL = int(text_docs / 4) + n_docs * 600          # AI reads every document in full (≈4 characters per token) + an answer each
TOK_EVERY = n_text_sig * TOK_CHECK                      # AI checks every sentence the rules found
TOK_OURS = len(sel) * TOK_CHECK                         # Foresight: top X % of cases, once each
RED_FULL = 1 - TOK_OURS / TOK_FULL
RED_EVERY = 1 - TOK_OURS / TOK_EVERY

# ---- likelihood colours (same as the website): purple verified, blue very likely, light blue likely, almost white uncertain
C.update(blue=HexColor("#1F5FAD"), blue_l=HexColor("#7FA7D9"), pale=HexColor("#D5E1F0"))
LAB_C = {"Verified": "plum", "Very likely": "blue", "Likely": "blue_l", "Uncertain": "pale"}
cs["label"] = [cases_mod.likelihood(r) for r in cs.to_dict("records")]

# ---- figures
past_files = {entry["file"] for entry in demo_entries if entry["set"] == "old"}
today = pd.Timestamp.today().normalize()
v = cs[(cs.algo >= MIN_CONF) & (cs.window_to >= today.date())
       & ~cs.documents.map(lambda names: bool(past_files.intersection(names)))].sort_values("final", ascending=False).head(16).copy()
v["name"] = (v.buyer.fillna("?").str.split("(").str[0].str.strip().map(lambda x: trunc(x, 19))
             + " · " + v["product"].fillna("?").map(lambda x: trunc(str(x), 23)))
v = v.sort_values("window_from").drop_duplicates(["name", "window_from"])
fig, ax = plt.subplots(figsize=(6.6, 3.7), dpi=200)
ax.set_facecolor("none")
start = min(pd.Timestamp(v.window_from.min()), today) - pd.Timedelta(days=33)
end = max(pd.Timestamp(v.window_to.max()), today) + pd.Timedelta(days=33)
labels = []
for i, r in enumerate(v.itertuples()):
    first, last = pd.Timestamp(r.window_from), pd.Timestamp(r.window_to)
    color = cases_mod.TIMELINE_COLORS[r.label]
    ax.barh(i, (last - first).days, left=first, height=0.71, color=color, edgecolor="#9C98A6", linewidth=0.3)
    status = "Upcoming" if first > today else "Current"
    labels.append((first, last, ax.text(first + (last - first) / 2, i, status, va="center", ha="center",
                                        fontsize=5.8, color=HEX["ink"], fontweight="bold")))
ax.set_yticks(range(len(v)), v.name, fontsize=6.2)
ax.tick_params(axis="y", length=0)
ax.axvline(today, color=HEX["amber"], linestyle="--", linewidth=1.1)
ax.text(today, 1.015, "Today", transform=ax.get_xaxis_transform(), color=HEX["amber"], fontsize=6.5, ha="center")
ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
ax.grid(axis="y", color="#C2BFC6", lw=0.55)
ax.set_axisbelow(True)
ax.tick_params(axis="x", labelsize=6.5, length=0)
ax.set_xlim(start, end)
for spine in ax.spines.values():
    spine.set_visible(False)
ax.invert_yaxis()
fig.tight_layout()
fig.canvas.draw()
renderer = fig.canvas.get_renderer()
for first, last, label in labels:
    width = ax.transData.transform((mdates.date2num(last), 0))[0] - ax.transData.transform((mdates.date2num(first), 0))[0]
    if width - 8 < label.get_window_extent(renderer).width and label.get_text() == "Upcoming":
        label.set_text("Next")
    label.set_visible(width - 8 >= label.get_window_extent(renderer).width)
fig.savefig(FIG / "timeline.png", facecolor="none")
plt.close(fig)

# Before and after scores from the same completed demo jobs used by the app.
learned_checks = [(PLAYBOOKS[key][0], e) for key, e in est.items() if e["right"] or e["wrong"]]
fig, ax = plt.subplots(figsize=(6.6, 2.9), dpi=200)
for i, (name, e) in enumerate(learned_checks):
    before, after = e["p_backtest"] * 100, e["p_follow"] * 100
    ax.plot([before, after], [i, i], color=HEX["faint"], lw=1.5, zorder=1)
    ax.scatter(before, i, s=24, color=HEX["amber"], label="Starting rate" if i == 0 else None, zorder=2)
    ax.scatter(after, i, s=32, color=HEX["teal"], marker="D", label="After completed jobs" if i == 0 else None, zorder=3)
ax.set_yticks(range(len(learned_checks)), [name for name, _ in learned_checks])
ax.invert_yaxis()
ax.set_xlabel("Estimated chance a tender follows (%)", fontsize=8)
ax.set_xlim(left=0)
ax.legend(fontsize=7, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.1), ncols=2)
ax.tick_params(labelsize=8)
ax.grid(axis="x", color="#E4E0DA", lw=0.6)
for edge in ("top", "right", "left"):
    ax.spines[edge].set_visible(False)
fig.tight_layout(); fig.savefig(FIG / "learning.png", transparent=True); plt.close(fig)

# ---- drawing helpers (the v2 look: coloured nodes, arrows, a gradient banner)
from reportlab.lib.colors import Color
from reportlab.pdfbase.pdfmetrics import stringWidth
d = Deck(PDF, footer="")
c = d.c
TXT_ON = {"plum": C["paper"], "teal": C["paper"], "amber": C["paper"], "faint": C["paper"]}


def node(x, y, w, h, title, sub="", fill="plum", outline=False, tsize=11, ssize=8, color=None):
    """A rounded box, top-left at (x, y). Filled (white text) or outlined (coloured text)."""
    if outline:
        d.box(x, y, w, h, fill="card", stroke=fill, r=9, lw=1.2)
        tc, sc = C[fill], C[fill]
    else:
        d.box(x, y, w, h, fill=fill, stroke=None, r=9)
        tc, sc = TXT_ON.get(fill, C["ink"]), TXT_ON.get(fill, C["ink"])
    tc = color or tc
    lines = len(str(title).split("\n"))
    block = lines * tsize * 1.2 + ((ssize * 1.25 * min(2, len(sub) // 30 + 1) + 3) if sub else 0)
    yy = y - (h - block) / 2
    yy = d.text(title, x + 6, yy, w - 12, font="SB", size=tsize, color=tc, align="center", leading=tsize * 1.2)
    if sub:
        d.text(sub, x + 6, yy - 2, w - 12, size=ssize, color=sc, align="center", leading=ssize * 1.25)


def arrow(x1, y1, x2, y2, color="faint", lw=1.2, dash=None, head=6):
    import math
    c.setStrokeColor(C[color]); c.setLineWidth(lw)
    c.setDash(*dash) if dash else c.setDash()
    c.line(x1, y1, x2, y2); c.setDash()
    a = math.atan2(y2 - y1, x2 - x1)
    p = c.beginPath(); p.moveTo(x2, y2)
    p.lineTo(x2 - head * math.cos(a - 0.45), y2 - head * math.sin(a - 0.45))
    p.lineTo(x2 - head * math.cos(a + 0.45), y2 - head * math.sin(a + 0.45)); p.close()
    c.setFillColor(C[color]); c.drawPath(p, stroke=0, fill=1)


def curve(x1, y1, cx1, cy1, cx2, cy2, x2, y2, color="plum", lw=1.3, dash=(4, 3), head=7):
    import math
    c.setStrokeColor(C[color]); c.setLineWidth(lw); c.setDash(*dash) if dash else c.setDash()
    p = c.beginPath(); p.moveTo(x1, y1); p.curveTo(cx1, cy1, cx2, cy2, x2, y2); c.drawPath(p, stroke=1, fill=0); c.setDash()
    a = math.atan2(y2 - cy2, x2 - cx2)
    p = c.beginPath(); p.moveTo(x2, y2)
    p.lineTo(x2 - head * math.cos(a - 0.45), y2 - head * math.sin(a - 0.45))
    p.lineTo(x2 - head * math.cos(a + 0.45), y2 - head * math.sin(a + 0.45)); p.close()
    c.setFillColor(C[color]); c.drawPath(p, stroke=0, fill=1)


def banner(y, left, right, h=32):
    """The gradient arrow: light plum → plum, with text at both ends."""
    x0, x1 = M, W - M - 16
    a, b = C["plum_l"], C["plum"]
    n = 120
    for i in range(n):
        f = i / (n - 1)
        c.setFillColor(Color(a.red + (b.red - a.red) * f, a.green + (b.green - a.green) * f, a.blue + (b.blue - a.blue) * f))
        c.rect(x0 + (x1 - x0) * i / n, y - h, (x1 - x0) / n + 0.6, h, stroke=0, fill=1)
    p = c.beginPath(); p.moveTo(x1, y + 6); p.lineTo(x1 + 16, y - h / 2); p.lineTo(x1, y - h - 6); p.close()
    c.setFillColor(b); c.drawPath(p, stroke=0, fill=1)
    d.text(left, x0 + 14, y - h / 2 + 7, 400, font="SB", size=10.5, color=C["plum"])
    d.text(right, x1 - 410, y - h / 2 + 7, 400, font="SB", size=10.5, color=C["paper"], align="right")


def card(x, y, w, h, title, body, bar="plum", tsize=13, bsize=10, leading=13.5):
    d.box(x, y, w, h, fill="card")
    c.setFillColor(C[bar]); c.rect(x, y - 4, w, 4, stroke=0, fill=1)
    yy = d.text(title, x + 16, y - 16, w - 32, font="SB", size=tsize)
    return d.text(body, x + 16, yy - 6, w - 32, size=bsize, color=C["muted"], leading=leading)


# 1 ── title
d.page(dark=True)
c.setFillColor(HexColor("#2D2536")); c.circle(W - 150, H - 120, 220, stroke=0, fill=1)
c.setFillColor(HexColor("#3D2442")); c.circle(W - 60, 70, 150, stroke=0, fill=1)
d.text("Foresight", M, H - 190, 600, font="SB", size=64, color=C["paper"], leading=70)
d.text("Find tomorrow's tenders in today's documents.", M, H - 262, 600, font="L", size=21, color=HexColor("#E4E0DA"), leading=28)
c.setFillColor(C["amber"]); c.rect(M, H - 320, 60, 4, stroke=0, fill=1)

# 2 ── problem and opportunity
y = d.page(title="By the time the tender appears, the buyer has made key choices",
           sub="Suppliers need to know what is being planned while the scope, budget and timetable can still change.")
cw = (W - 2 * M - 40) / 3
for i, (heading, color, body) in enumerate([
        ("Clues are public", "plum", "A condition report identifies work the building needs. A project plan names what will be bought. Council decisions can establish funding or a schedule."),
        ("Finding them is manual", "teal", "Relevant passages are scattered across buyers’ websites, long reports and attachments. The same project can appear under different titles or in multiple languages."),
        ("There is time to act", "amber", f"A retrospective check found a previous notice or prior information notice for {audit['any_found']} of {audit['sample']} sampled 2026 tenders. That check used TED records alone.")]):
    card(M + i * (cw + 20), y - 25, cw, 181, heading, body, bar=color, tsize=15, bsize=11, leading=16)
d.text("Foresight brings the purchase, expected window and quoted evidence into one case so a supplier can decide where to follow up.",
       M, y - 232, W - 2 * M, font="SB", size=13, color=C["plum"], leading=18)

# 3 ── a tender is years in the making
y = d.page(title="A tender is months, even years, in the making.",
           sub="We mapped every step a buying decision passes through before the tender appears.")
steps = [("Problem noticed", "condition report", "years before", "plum", True), ("Long-term plan", "investment programme", "1–3 years", "plum", False),
         ("Needs\nassessment", "committee decision", "6–24 months", "plum", True), ("Project approved", "plan, budget, schedule", "1–14 months", "teal", False),
         ("Procurement\nprepared", "market dialogue, RFI", "46–158 days", "teal", True), ("Tender published", "where everyone starts", "day 0", "amber", False),
         ("Award +\nfollow-ups", "furniture, ICT, transport", "after", "faint", True)]
xs = [M + 60 + i * ((W - 2 * M - 120) / 6) for i in range(7)]
ly = 300
d.line(xs[0], ly, xs[-1], ly, color="plum_l", lw=3)
for i, (t_, s_, when, col, up) in enumerate(steps):
    x = xs[i]
    c.setFillColor(C[col]); c.circle(x, ly, 11, stroke=0, fill=1)
    d.text(str(i + 1), x - 10, ly + 6, 20, font="SB", size=9, color=C["paper"], align="center")
    bw, bh = 116, 50
    if up:
        d.line(x, ly + 11, x, ly + 40, color=col, lw=1.2)
        node(x - bw / 2, ly + 40 + bh, bw, bh, t_, s_, fill=col, tsize=10, ssize=7.5)
        d.text(when, x - 60, ly + 40 + bh + 22, 120, font="SB", size=10, color=C[col], align="center")
    else:
        d.line(x, ly - 11, x, ly - 40, color=col, lw=1.2)
        node(x - bw / 2, ly - 40, bw, bh, t_, s_, fill=col, tsize=10, ssize=7.5)
        d.text(when, x - 60, ly - 96, 120, font="SB", size=10, color=C[col], align="center")
d.box(xs[2] - 30, 190, xs[4] - xs[2] + 60, 22, fill="teal", stroke=None, r=5)
d.text("By steps 3–4 we are already months ahead of the competition", xs[2] - 30, 186, xs[4] - xs[2] + 60, font="SB", size=9, color=C["paper"], align="center")
d.box(xs[5] - 70, 190, 140, 22, fill="amber", stroke=None, r=5)
d.text("Competitors start here", xs[5] - 70, 186, 140, font="SB", size=9, color=C["paper"], align="center")
banner(140, "Certainty grows at every step", "People's decisions and AI learning move it higher, earlier")

# 4 ── how it works: two lanes, numbered, with a sentence under every step
y = d.page(title="How it works: the algorithm finds, the AI double-checks, a person decides, and the rules learn.")
d.text("FINDING  ·  automatic", M, y - 4, 300, font="SB", size=9, color=C["plum"])
d.text("DECIDING + LEARNING  ·  people", M, 272, 300, font="SB", size=9, color=C["teal"])
bw, bh, gx = 152, 54, (W - 2 * M - 5 * 152) / 4
top_y = y - 22
steps = [("1  Read", "documents, tables, links", "plum", "Plain code reads the text and the work info. Scans: the AI reads them, then the rules run on its text."),
         ("2  Rule checks", "many rules, each a clue", "plum", "Contract ends, market dialogue, bought separately, building project… Every hit keeps its sentence."),
         ("3  Score + cases", "every point explained", "plum", "Sentences about one purchase become one case, scored 0–100."),
         ("4  AI check, top only", "once per case", "amber", "Only the strongest cases. The AI pastes its source (file, page, quote) so a person can check it."),
         ("5  Likely tenders", "what, who, when", "teal", "Each case gets a label and a window: verified · very likely · likely · uncertain.")]
xs4 = []
for i, (t_, s_, col, expl) in enumerate(steps):
    x = M + i * (bw + gx)
    xs4.append(x)
    node(x, top_y, bw, bh, t_, s_, fill=col, tsize=10.5, ssize=7.6)
    d.text(expl, x, top_y - bh - 8, bw, size=8.2, color=C["muted"], leading=10.8)
    if i:
        arrow(x - gx + 2, top_y - bh / 2, x - 3, top_y - bh / 2)
low = [("6  Take the job", "it is pinned on top", "teal", "A person picks the cases to go for."),
       ("7  Successful or failed?", "when the job is over", "teal", "One click says how it went. Both answers teach the rules."),
       ("8  Process decisions", "optional AI examples", "plum", "Save a learning round and use completed results in future AI checks.")]
ly_ = 240
lx0 = xs4[4]
for i, (t_, s_, col, expl) in enumerate(low):
    x = lx0 - i * (bw + gx)
    node(x, ly_, bw, bh, t_, s_, fill=col, outline=True, tsize=10.5, ssize=7.6)
    d.text(expl, x, ly_ - bh - 8, bw, size=8.2, color=C["muted"], leading=10.8)
    if i:
        arrow(x + bw + gx - 2, ly_ - bh / 2, x + bw + 3, ly_ - bh / 2, color="teal")
arrow(xs4[4] + bw / 2, top_y - bh - 36, xs4[4] + bw / 2, ly_ + 2, color="teal")
# the loop: from 8 back up to 2
x8 = lx0 - 2 * (bw + gx)
curve(x8, ly_ - bh / 2, xs4[1] + 40, ly_ - bh / 2, xs4[1] + bw / 2, ly_ - 10, xs4[1] + bw / 2, top_y - bh - 38, color="plum", lw=1.6)
d.text("the loop: better rules next time", xs4[1] + bw / 2 + 6, ly_ + 14, 170, font="SB", size=8.6, color=C["plum"])
banner(110, "Completed jobs update the track record", "Both Yes and No results influence future scores")

# 5 ── reading
y = d.page(title="Step 1 · Reading: plain code first, AI only when it has to.")
half = (W - 2 * M - 24) / 2
for j, (head, tag, col, items) in enumerate([
        ("Algorithm", "0 tokens", "teal", [("Text PDFs, Word, web pages", "exact text, with page numbers"),
                                            ("Tables: CSV, Excel", "notice feeds, contract registers"),
                                            ("Work info", "buyer, title, reference, dates, value, building: from labelled fields"),
                                            ("The rule checks and the cases", "run on everything, for free")]),
        ("AI", "costs tokens", "amber", [("Scanned pages (no text layer)", "high token use, so it is opt-in, capped and read once"),
                                          ("The AI check on top cases", "medium token use, once per purchase, top cases only"),
                                          ("A rule drafted from a confirmed case", "one call, only when a person asks"),
                                          ("Same file or passage again", "0 tokens: read once, saved")])]):
    x = M + j * (half + 24)
    d.box(x, y - 30, half, 270, fill="card")
    c.setFillColor(C[col]); c.rect(x, y - 34, half, 4, stroke=0, fill=1)
    d.text(head, x + 22, y - 48, 200, font="SB", size=20, color=C[col])
    d.text(tag, x + half - 222, y - 52, 200, font="SB", size=13, color=C[col], align="right")
    yy = y - 92
    for a_, b_ in items:
        yy = d.text(a_, x + 22, yy, half - 44, font="SB", size=12)
        yy = d.text(b_, x + 22, yy - 1, half - 44, size=9.8, color=C["muted"]) - 12
d.text("The real cost depends on the model and the document; the cost log in the app records every call.", M, 110, 800, font="I", size=9.5, color=C["faint"])

# 6 ── sources beyond tender databases
y = d.page(title="Public reports reveal purchases before tender databases do",
           sub="Foresight can read public files and links from buyers’ own sites. Each document type can answer a different question about an upcoming purchase.")
for i, (heading, body, color) in enumerate([
        ("Condition and inspection reports", "What needs replacing? Kaukajärvi’s school reports describe work on drainage, ventilation and electrical systems.", "plum"),
        ("Budgets and investment programmes", "When is work funded? Multi-year plans can put a year and an amount against a project before detailed procurement starts.", "teal"),
        ("Council minutes and project plans", "What has been approved, and what will be bought separately? Mankala’s school plans identify furniture and ICT alongside the renovation.", "plum"),
        ("Market dialogues and contract registers", "Which purchases are being prepared? Dialogues show what buyers ask suppliers about, and registers can reveal when a contract ends.", "teal")]):
    card(M + (i % 2) * (half + 24), y - 7 - (i // 2) * 117, half, 102,
         heading, body, bar=color, tsize=13, bsize=10.8, leading=15)
card(M, y - 241, W - 2 * M, 89, "Where AI helps", "Use it to read an image-only page or check an ambiguous passage. In a Senaatti scan, AI recovered the sentence about a separate telephone system purchase so the rules could flag it. Each AI check shows the source passage.",
     bar="amber", tsize=13, bsize=10.8, leading=15)

# 7 ── the rule checks
y = d.page(title="Step 2 · Simple rules, each looking for a different clue.")
hub_x, hub_y = 300, 300
node(hub_x - 70, hub_y + 32, 140, 64, "Rule checks", f"{len(ALL_RULES)} rules in 11 languages, no AI", fill="plum", tsize=13, ssize=8)
clues = [("Contract ends", "“current agreement expires in 2028”", 150, 420), ("Cancelled tender", "no valid bids: it comes back", 450, 420),
         ("Market dialogue", "the buyer asks suppliers first", 125, 300), ("New purchase planned", "“a new procurement must start”", 480, 300),
         ("Bought separately", "“furniture is procured separately”", 150, 180), ("Next phase", "“phase 2 will be tendered”", 450, 180),
         ("Building project", "new: renovation → fit-out items", 300, 120)]
for t_, s_, x, yy in clues:
    bx = x - 75
    d.line(hub_x, hub_y, x, yy, color="rule", lw=1.2)
    node(bx, yy + 24, 150, 48, t_, s_, fill="plum", outline=True, tsize=9.8, ssize=7.4)
node(hub_x - 70, hub_y + 32, 140, 64, "Rule checks", f"{len(ALL_RULES)} rules in 11 languages, no AI", fill="plum", tsize=13, ssize=8)
lx, lw_ = 640, 270
loop = [("Record a result", "answer Yes or No on the taken job", "teal", 430),
        ("Update the track record", "the checks that found the job get the new result", "amber", 350),
        ("Review an AI draft", "review a suggested rule before it starts running", "teal", 270),
        ("Score the next case", "use the updated track record and approved rules", "plum", 190)]
for i, (t_, s_, col, yy) in enumerate(loop):
    node(lx, yy, lw_, 52, t_, s_, fill=col, tsize=10, ssize=7.6)
    if i:
        arrow(lx + lw_ / 2, yy + 28 + 52 - 52 + 0, lx + lw_ / 2, yy + 2)
curve(lx - 2, 190 - 26, lx - 50, 190 - 26, lx - 50, 430 - 26, lx - 3, 430 - 26, color="plum")
d.text("repeat", lx - 74, 306, 40, font="I", size=8.5, color=C["plum"])
d.text("Every clue keeps its exact sentence and page, so a person can follow why a case was flagged.", M, 72, 800, font="SB", size=10.5, color=C["plum"])

# 8 ── one real case
y = d.page(title=f"One real case: tender expected {WIN_TXT}.")
d.box(M, y - 4, W - 2 * M, 92, fill="card")
d.text(f"Norwegian Ministry of Foreign Affairs · market-dialogue invitation dated {sat.first_seen} · {sat.n_signals} signals → 1 case "
       f"({' + '.join(sat.checks)})", M + 18, y - 14, W - 2 * M - 36, font="SB", size=9.5, color=C["plum"])
d.text(f"“{trunc(sat.rep_quote, 210)}”", M + 18, y - 32, W - 2 * M - 36, font="I", size=9.5, color=C["muted"], leading=12.5)
d.text(f"EN: {sat.ai.get('gloss')}", M + 18, y - 62, W - 2 * M - 36, font="I", size=10.5, leading=13.5)
y -= 112
cw3 = (W - 2 * M - 40) / 3
blocks = [("Algorithm", "plum", f"{sat.algo}", list(sat.algo_reasons)),
          ("AI check", "amber", f"{int(sat.ai_probability)} %", [f"verdict: {sat.ai.get('verdict')}", f"what: {sat.ai.get('what')}",
                                                                   "quote verified word for word in the document",
                                                                   f"source: page {next(e['page'] for e in sat.evidence if e['signal_id'] == sat.ai_signal_id)} of the invitation",
                                                                   f"next step: {sat.ai.get('next_step')}"]),
          ("Final score + window", "teal", f"{sat.final}", [f"= 50 % × {sat.algo} + 50 % × {int(sat.ai_probability)}",
                                                           f"tender expected {pd.Timestamp(sat.window_from):%b %Y} – {pd.Timestamp(sat.window_to):%b %Y}",
                                                           sat.window_basis, "stated contract end in the text: 2028",
                                                           "supplier move: answer the dialogue now, be ready 3 months before"])]
for i, (h_, col, big, lines) in enumerate(blocks):
    x = M + i * (cw3 + 20)
    d.box(x, y, cw3, 290, fill="card")
    d.text(h_, x + 18, y - 16, cw3 - 36, font="SB", size=12.5, color=C[col])
    d.text(big, x + 18, y - 36, cw3 - 36, font="SB", size=40, color=C[col])
    yy = y - 96
    for ln in lines:
        yy = d.text(f"• {trunc(str(ln), 140)}", x + 18, yy, cw3 - 36, size=8.6, color=C["ink"], leading=11.4) - 4
    if i < 2:
        c.setFillColor(C["card"]); c.setStrokeColor(C["rule"]); c.circle(x + cw3 + 10, y - 145, 13, stroke=1, fill=1)
        d.text("+" if i == 0 else "=", x + cw3, y - 136, 20, font="SB", size=13, color=C["faint"], align="center")

# 9 ── what comes with every case: a real card + what each part means
y = d.page(title="What comes with every case.",
           sub="A real card from the demo (left), and what each part is for (right). The DFØ case: its tender is already known.")
kx, kw = M, 430
d.box(kx, y - 4, kw, 318, fill="card")
c.setFillColor(C["teal"]); c.rect(kx, y - 8, kw, 4, stroke=0, fill=1)
yy = d.text(f"{trunc(dfo.buyer, 60)} · NO · {' + '.join(dfo.checks)}", kx + 16, y - 18, kw - 32, font="SB", size=9, color=C["plum"])
yy = d.text(f"Product: {dfo.ai.get('what') or dfo['product']}", kx + 16, yy - 4, kw - 32, font="SB", size=12)
yy = d.text(f"“{trunc(dfo.rep_quote, 150)}”", kx + 16, yy - 4, kw - 32, font="I", size=9, color=C["muted"], leading=12)
yy = d.text(f"{dfo.n_signals} sentences in {dfo.n_docs} document → 1 case · source p.{dfo.evidence[0]['page']}", kx + 16, yy - 4, kw - 32, size=8.6, color=C["muted"])
sx = kx + 16
for lab, val, col in [("Algorithm", dfo.algo, "plum"), ("AI", f"{int(dfo.ai_probability)}%", "amber"), ("Final", dfo.final, "teal")]:
    d.text(lab, sx, yy - 10, 120, size=8.5, color=C["muted"]); d.text(str(val), sx, yy - 22, 120, font="SB", size=24, color=C[col]); sx += 130
yy -= 66
yy = d.text("Why the algorithm scored it:", kx + 16, yy, kw - 32, font="SB", size=9)
for w_ in dfo.algo_reasons[:4]:
    yy = d.text(f"• {trunc(w_, 95)}", kx + 16, yy, kw - 32, size=8.2, color=C["muted"], leading=10.5)
yy = d.text(f"AI: {dfo.ai.get('verdict')} · quote verified · “{trunc(dfo.ai.get('reason'), 120)}”", kx + 16, yy - 6, kw - 32, size=8.4, leading=11)
yy = d.text(f"Expected tender: {pd.Timestamp(dfo.window_from):%b %Y} – {pd.Timestamp(dfo.window_to):%b %Y} · real tender: "
            f"{dfo.known_outcome['tender_date']} ({int(dfo.proof_lead_days)} days later, "
            f"{'inside' if dfo.proof_in_window else 'outside'} the window)", kx + 16, yy - 6, kw - 32,
            font="SB", size=8.6, color=C["teal"], leading=11)
bx_ = kx + 16
dfo_label = cases_mod.likelihood(dfo)
for lab, col in [(dfo_label, LAB_C[dfo_label]), ("Take this job", "amber")]:
    bx_ = d.pill(lab, bx_, yy - 10, fill=col, color="paper", size=8.5)
rx = kx + kw + 26; rw = W - M - rx
parts = [("Product + the exact sentence", "what will be bought, from the AI, a table title, or the rules (‘furniture for Mankala school’), with the "
                                          "file and page, one click away"),
         ("Explained score", "every confidence point: track record, specifics (item, date, future wording), context, agreeing documents"),
         ("Evidence + links", "all sentences from all documents that point to this purchase, and why they were linked (same reference, "
                              "same building, same folder, same buyer)"),
         ("AI check + its source", "verdict, probability, the decisive quote, verified word for word in the passage, and the page it came from"),
         ("Window", "when the tender should appear and why, plus the published date when available"),
         ("Label", "verified · very likely · likely · uncertain, the same colours as the timeline"),
         ("Take this job", "pins the case. When the job ends, answer Yes or No to record the result and update the rules."),
         ("Cost log", "every AI call and token, cached or fresh")]
yy = y - 4
for h_, b_ in parts:
    c.setFillColor(C["plum"]); c.circle(rx + 4, yy - 7, 3, stroke=0, fill=1)
    yy = d.text(h_, rx + 14, yy, rw - 14, font="SB", size=10.5)
    yy = d.text(b_, rx + 14, yy, rw - 14, size=8.8, color=C["muted"], leading=11.5) - 7

# 10 ── timeline
y = d.page(title="The Timeline shows when tenders are expected",
           sub="Each bar shows a case’s predicted tender dates. Its colour shows likelihood. The orange line marks today.")
d.image(FIG / "timeline.png", M - 6, y - 6, w=600)
for i, (heading, body, color) in enumerate([
        ("Current", "Today falls inside the predicted window.", "blue"),
        ("Upcoming", "The predicted window starts after today.", "blue_l"),
        ("Show past windows", "Turn on the switch to include windows that have ended.", "plum"),
        ("Show completed jobs", "Turn on the option to include jobs with a Yes or No result.", "amber")]):
    yy = y - 22 - i * 72
    c.setFillColor(C[color]); c.rect(680, yy - 48, 4, 48, stroke=0, fill=1)
    d.text(heading, 696, yy - 4, 216, font="SB", size=13)
    d.text(body, 696, yy - 24, 216, size=10.5, color=C["muted"], leading=14)
lx_ = M
for label, color in cases_mod.TIMELINE_COLORS.items():
    fill = f"timeline_{LAB_C[label]}"
    C[fill] = HexColor(color)
    lx_ = d.pill(label, lx_, 84, fill=fill, color="ink", size=8.5)

# 11 ── rules beat chance
y = d.page(title="Market dialogue and cancellation rules beat the baseline",
           sub="The backtest compared later tender matches against ordinary tender notices across 12,850 procedures.")
p6, p7, ctl = ev["P6_MARKET_DIALOGUE"], ev["P7_SECOND_CHANCE"], ev["CONTROL"]
for i, (title, metrics, detail, color) in enumerate([
        ("Market dialogue", p6, "The buyer is asking suppliers about a purchase it is preparing.", "teal"),
        ("Cancelled tender", p7, "A cancellation can leave an unmet need, especially when no bid was valid.", "teal"),
        ("Ordinary tender", ctl, "The comparison group also gets follow-up matches, for example recurring purchases.", "plum")]):
    x, top = M + i * (cw + 20), y - 12
    d.box(x, top, cw, 176, fill="card")
    c.setFillColor(C[color]); c.rect(x, top - 4, cw, 4, stroke=0, fill=1)
    d.text(title, x + 16, top - 15, cw - 32, font="SB", size=13)
    d.text(f"{metrics['ai_verified_rate']:.0%}", x + 16, top - 39, cw - 32, font="SB", size=35, color=C[color], leading=41)
    d.text(detail, x + 16, top - 88, cw - 32, size=10.5, color=C["muted"], leading=14)
    d.text(f"{metrics['hit_rate']:.0%} raw matches × {metrics['precision']:.0%} relevant", x + 16, top - 147, cw - 32,
           font="SB", size=10, color=C[color])
card(M, y - 203, W - 2 * M, 106, "How to read the rates",
     f"Rules matched each clue to later notices. AI reviewed {p6['sampled']} proposed matches per group to estimate how often they referred to the same purchase. Applying that estimate to the raw match rates gives about {p6['lift_after']:.1f}× the baseline for dialogues and {p7['lift_after']:.1f}× for cancellations. Individual cases still need review.",
     bar="amber", tsize=13, bsize=10.5, leading=15)

# 12 ── public files ahead of a notice
y = d.page(title="Mankala school shows what a tender database misses",
           sub="Three public documents point to one renovation. The project plans also name separate furniture and ICT purchases.")
for i, (heading, body, color) in enumerate([
        ("Public information session", "In March 2025, slides introduced the renovation to staff, residents and guardians. That gave suppliers a named building and an upcoming project to follow.", "plum"),
        ("Two project plans", "The phase 1 plan and the combined phase 1 and 2 plan add scope. The plans call out furniture and ICT separately, which gives Foresight distinct cases to track.", "teal"),
        ("Renovation tender", "In May 2026, Järvenpää published the renovation tender. It confirms the main construction case. The fit-out cases can be tracked as their own purchases.", "amber")]):
    card(M + i * (cw + 20), y - 25, cw, 183, heading, body, bar=color, tsize=14, bsize=11, leading=16)
d.text("Foresight links the documents by building and keeps the page and sentence that support each case.",
       M, y - 232, W - 2 * M, font="SB", size=13, color=C["plum"], leading=18)

# 13 ── implemented learning
y = d.page(title="Only completed jobs update the rules",
           sub="This chart uses the live track records calculated by the app from its completed demo jobs.")
d.image(FIG / "learning.png", M - 6, y - 6, w=600)
for i, (heading, body, color) in enumerate([
        ("Yes or No", "Updates the checks that found the job as soon as you finish it.", "teal"),
        ("Process decisions", "Saves a learning round and makes completed results available to future AI checks.", "plum"),
        ("Suggest rules", "Drafts rules from successful completed jobs. You can preview and approve each draft.", "amber")]):
    card(675, y - 8 - 105 * i, 237, 89, heading, body, bar=color, tsize=12, bsize=9.5, leading=12.5)
d.text("Open cases stay out of the live track record.", M, 90, W - 2 * M, size=10, color=C["muted"])

# 14 ── cost
y = d.page(title="The AI only checks the top. No tokens wasted on unlikely cases.",
           sub="A lot of procurement data is noise or luck. The free algorithm filters it first, and groups what is left into cases.")
fw = 480
for i, (big, lab, col) in enumerate([(fun["signals"], "signals found by the rules", "plum"), (fun["cases"], "cases (one per future purchase)", "plum"),
                                     (fun["passed"], "pass the confidence filter", "plum"), (len(sel), "sent to the AI check, once each", "amber")]):
    w_ = fw - i * 70
    x = M + (fw - w_) / 2
    yy = y - 20 - i * 64
    node(x, yy, w_, 52, str(big), lab, fill=col, tsize=17, ssize=8.5)
rx = M + fw + 50
yy = y - 20
for big, lab, col in [("Very high", f"token use if the AI read all {n_docs} files in full", "red"),
                      ("High", f"token use if the AI checked every one of the {n_text_sig} sentences", "amber"),
                      ("Low", f"token use with Foresight: {len(sel)} cases, once each", "teal")]:
    yy = d.stat(rx, yy, big, lab, color=col, w=330, big_size=26) - 12
d.box(rx, yy - 2, W - M - rx, 62, fill="teal_l", stroke=None)
d.text(f"{RED_FULL:.0%} less than reading everything", rx + 14, yy - 12, W - M - rx - 28, font="SB", size=15, color=C["teal"])
d.text(f"{RED_EVERY:.0%} less than checking every sentence", rx + 14, yy - 34, W - M - rx - 28, font="SB", size=12, color=C["teal"])
d.text("Reductions estimated on the demo files, with the average size of a measured AI check.", M, 84, W - 2 * M, font="I", size=9, color=C["faint"])

# 15 ── limits and future implementation
y = d.page(title="What still needs work, and how we would build it",
           sub="Today the app learns from completed Yes or No results. The next work is better source coverage, matching and calibration.")
for j, (heading, color, entries) in enumerate([
        ("Current limits", "plum", [
            ("Coverage varies by buyer", "Some buyers publish detailed plans. Others put the key facts in scattered attachments or scanned pages."),
            ("One project can have several purchases", "A buyer and building can match across documents even when the scopes differ. Review the linked evidence."),
            ("Timing depends on the buyer", "A national framework and a local refurbishment can have very different lead times. Broad windows reflect that uncertainty.")]),
        ("Future implementation", "teal", [
            ("Connect more public sources", "Collect council minutes, investment plans and technical reports from buyer sites and keep their original page references."),
            ("Match later notices for review", "Compare notices with open cases using buyer, site, scope and reference. Ask for confirmation before ambiguous matches become results."),
            ("Calibrate on completed outcomes", "Test score weights and lead times by buyer and purchase type against cases replayed in date order.")])]):
    x = M + j * (half + 24)
    d.text(heading, x, y - 9, half, font="SB", size=16, color=C[color])
    for i, (title, body) in enumerate(entries):
        card(x, y - 37 - i * 91, half, 79, title, body, bar=color, tsize=12, bsize=10.2, leading=14)

# 17 ── thank you
d.page(dark=True)
c.setFillColor(HexColor("#2D2536")); c.circle(W - 150, H - 120, 220, stroke=0, fill=1)
c.setFillColor(HexColor("#3D2442")); c.circle(W - 60, 70, 150, stroke=0, fill=1)
d.text("Thank you", M, H - 200, 600, font="SB", size=54, color=C["paper"], leading=60)
d.text("Read the paperwork. Know the tender before it drops.", M, H - 276, 640, font="L", size=19, color=HexColor("#E4E0DA"))
c.setFillColor(C["amber"]); c.rect(M, H - 322, 60, 4, stroke=0, fill=1)
d.save()
print("wrote", PDF, d.n, "pages ·", fun, "· AI calls made: 0 · tokens full/every/ours", TOK_FULL, TOK_EVERY, TOK_OURS)
