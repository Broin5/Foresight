# Foresight: find tomorrow's tenders in today's documents

Built by [@Broin5](https://github.com/Broin5) and [@evuray](https://github.com/evuray) as equal contributors.

> **Judges, start here (nothing to install):** [the write-up](WRITEUP.md) · [the slide deck](Foresight_Viran_Challenge.pdf)
>
> To try the app, see [Run it](#run-it).

Put public procurement documents, tables or **building documents** (condition reports, project plans) in folders. Plain
rules read the **work info** (buyer, title, reference, dates, value, building). **Ten algorithm checks** (no AI) find early
signals, and signals about the same future purchase become **one case**, also across documents. Low scores are filtered
out. **Each bulk check takes the top X % of eligible unchecked cases, once per case**. Selecting a folder also allows checks on cases with a buyer, product and date. The
final score is **50 % algorithm + 50 % AI**. Every case shows the **product**, the **evidence** and an **expected tender
window**. **Completed** lists jobs with a recorded **Yes** or **No**, including labeled demo results.

```
Files in folders ─▶ Read: text & tables by algorithm, scanned pages by AI (opt-in) ─▶ work info by rules
   ─▶ 10 algorithm checks ─▶ confidence 0–100 ─▶ CASES (grouped in a document, linked across documents) ─▶ filter
   ─▶ AI check on the top X % of cases, once each (skip what the rules know) ─▶ final = 50 % algo + 50 % AI
   ─▶ product + timing window ─▶ take the job ─▶ answer Yes or No ─▶ Completed
```

## Run it

You need [Python](https://www.python.org/downloads/) installed (tested with 3.14). Download this repository
(**Code → Download ZIP**) and unzip it.

- **Windows:** double-click `start.bat`.
- **macOS / Linux:** in a terminal, inside the folder, run `sh start.command`.

The first start installs the packages and takes a few minutes. The app then opens in your browser
(usually http://localhost:8501).

**No API key is needed to look around.** The demo documents load by themselves and the rules run without AI. On the
**2 · Cases** tab, the **AI check** button uses the saved answers in `data/ai_cache/` and skips cases that have none. For
new AI calls, copy `.env.example` to `.env` and paste an OpenRouter key.

An older database is upgraded on the next start: its documents go to the Inbox, saved AI answers are kept, and the work
info and the new check run on the stored text (0 tokens).

## Using the app

| Part | What you see and do |
|---|---|
| **Sidebar** | **Filter** (minimum confidence, default 35), **top X %** of cases sent to the AI (default 50), and the **folders** to show in Cases and Timeline. |
| **Top numbers** | documents → signals → **cases** → pass the filter → AI-checked cases → strong cases (final ≥ 60) |
| **Filters** | Cases and Timeline have **Window status** and date filters. In Timeline, the **Show past windows** switch includes windows that have ended. |
| **Demo files** | The app loads the demo files and samples up to nine Yes and nine No results once per database. Remaining demo cases stay open. |
| **1 · Files** | Browse the Inbox and your folders, upload files or load demo documents. |
| **2 · Cases** | **📌 Take this job** pins a case. When the job is over, answer **✅ Yes** or **❌ No** to *Was the project successful?* Both answers update the rules. Cases marked Yes get the purple **Verified** label. Each case also shows its evidence, scores, expected window and known tender date where available. |
| **3 · Timeline** | Each bar is a case's expected tender window. Use **Show completed jobs** and **Show past windows** to control which rows appear. |
| **4 · Completed** | Completed jobs, with the first clue, known tender date, lead time and whether the tender fell inside the predicted window. |
| **5 · Rules** | Inspect the rules and track records, process completed results, review AI drafts and retire rules. Built-in rule definitions live in `foresight/rules.py`. |
| **6 · Learning** | The app's accuracy chart uses completed jobs with dates. Each prediction uses the results available before its first clue. The tab shows live track records and saved learning rounds. |
| **7 · Cost log** | Every AI call, cached or fresh, tokens. |
| **How it works** | The full guide. |

## What is new in this version

1. **Folders.** Group documents by building, buyer or procedure. The **Inbox** holds uploads without a folder.
   A folder's default buyer and country fill documents that don't name them.
2. **Work info without AI** (`foresight/extract.py`). Labelled fields in 11 languages: buyer (*Zamawiający*, *Hankintayksikkö*,
   *Oppdragsgiver*, *Tilaaja* …), title, reference numbers (procedure no., Hilma, TED), document date, tender deadline,
   value / budget, CPV codes, products, street address and building name, country. Each value shows its source; weak ones
   (first date in the text, PDF metadata) are marked. **The date is never silently set to today** any more: an unknown
   date earns no "recent document" points and the window says it was counted from today.
3. **Cases** (`foresight/cases.py`). One future purchase = one case. Inside a document: table rows are separate, "X procured
   separately" makes one case per item X, a building project makes one case per fit-out item, and everything else is the
   document's own subject. Across documents, a case links by **the same reference**, **the same building** (address or
   name), **the same folder**, or **the same buyer and product**. Every link is written on the card. In the demo the
   Norwegian SAT dialogue was 5 cards and is now 1 case; Mankala school's slides and two project plans are one case.
   **Fixed:** two rules firing on the same sentence no longer count as "agreement".
4. **P10 Facility project**, a new check for documents that are not procurement documents: condition reports, project plans,
   investment decisions (`FAC-*` rules in 9 languages). One building project predicts the construction tender **and one
   fit-out purchase per item the document names** (furniture, AV, ICT, kitchen, lab, security, lifts, solar …), with the
   best sentence for each (one that mentions buying or a budget wins). On trial: one proven chain so far.
5. **Less AI.** One call per case instead of one per sentence, and cases where the rules already found the product, the buyer
   and a stated date skip the AI. Demo: the old way would send 21 sentences; now it is **11 calls** (low token use: 85 % less than checking every sentence, 96 % less than letting the AI read every file).
6. **Demo picker** and **three demo sets** (`demo_docs/`, built by `make_demo_sets.py`): 2026 procurement documents,
   building projects for Finnish schools, and past demo documents.
7. **Completed tab.** Completed jobs with a known tender date show a timing comparison.
8. **The person in the loop** (`foresight/feedback.py`). Take a job, then answer **✅ Yes** or **❌ No**. The decision updates the track
   record of every check and rule that fired (backtest × 20 pseudo-cases + people's decisions), so scores change at once.
   Developers maintain built-in rules in `foresight/rules.py`. A person can review AI drafts or retire a rule from the app.
   **Process decisions** makes completed results available as examples for future AI checks. Check answers show the source
   file and page. Scanned pages can be checked against their recovered text.

## Where the product comes from

1. **the AI check**: the AI's reading of the passage
2. **a table's title / subject column** (CSV / Excel)
3. **a fit-out item and its building**: "furniture for Mankalan koulu"
4. **the item dictionary**: 20 categories in 11 languages, each with CPV prefixes
5. **the document's title**, found by the work-info rules

## The demo sets

| Set | Folder | What | Later tender known? |
|---|---|---|---|
| 2026 procurement documents | Inbox | SAT market dialogue (NO), two Polish SWZ, Ikaalinen school extension, Veikkaus licences, Senaatti alarm system + a scanned page, a 15-row notice table | no (open cases) |
| Building projects | Inbox | condition reports, options comparison, repair-needs summary | no (open cases) |
| Past demo documents | Inbox | DFØ air travel dialogue, Seinäjoki furniture RFI, Mankala school slides and project plans, Keski-Uusimaa project agreement, Terneuzen interim contract and historical notices | where available |

Known outcomes live in `demo_docs/manifest.json`, never in the text, so they cannot leak into the analysis. Only matches
that hold up are used: Precursor's AI check judged most document-based matches false alarms, and those are left out.

## Files

| File | What it does |
|---|---|
| `app.py` | The website. Run it directly to start Streamlit. |
| `foresight/reader.py` | Reads PDF, Word, text, HTML, links and CSV/Excel; flags scanned pages; fingerprints files |
| `foresight/extract.py` | **Work info without AI**: buyer, title, references, dates, deadline, value, CPV, products, address, building, country |
| `foresight/rules.py` | **The 10 checks**: multilingual regex rules, the P10 facility check with fit-out cases, and table checks |
| `foresight/lexicon.py` | The tested multilingual rules, noise filters and item dictionary (from Precursor) |
| `foresight/scoring.py` | **Algorithm confidence** (every point explained), **timing window**, **50/50 final score** |
| `foresight/cases.py` | **Cases**: grouping inside a document, linking across documents, one score / AI check / window per case, proof |
| `foresight/replay.py` | The no-peeking learning replay on `docs/evidence/replay_signals.csv` (2,037 signals with known outcomes) |
| `foresight/feedback.py` | **The person in the loop**: right / wrong decisions, live track records, rules added, drafted by the AI, approved or retired |
| `foresight/ai.py` | **The AI check** (quote verified word for word, cached), re-check, remove, history; AI reading of scanned pages |
| `foresight/pipeline.py` | The flow end to end, folders, documents and demo sets |
| `foresight/learn.py`, `priors.json` | The fixed evidence behind the scores (Precursor backtest) + outcome collection |
| `foresight/db.py` | SQLite: folders, documents, signals, AI checks + history, outcomes, AI call log (upgrades old databases) |
| `make_demo_sets.py` | Builds `demo_docs/` (three sets and `manifest.json`) from the Viran dataset, Precursor and the facility pack |
| `demo_run.py` | Reproduces the demo and measures its AI cost → `docs/demo_costs.json`. `--dry-run`: no AI, prints the calls it would make |
| `make_deck.py` | Builds `Foresight_Viran_Challenge.pdf` (16 slides) at 0 tokens: its own `data/deck.db` from the demo sets, AI answers only from the cache |
| `docs/ROADMAP.md` | The planned learning loop |

The database in `data/` is local and git-ignored. Delete `data/foresight.db` to start fresh; keep `data/ai_cache/`
(saved AI answers, included in the repository) to reuse AI answers for free.
