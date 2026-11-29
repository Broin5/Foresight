# Foresight: find tomorrow's tenders in today's documents

**Viran challenge · PromptHack 05 · "Win before the tender drops"**

Deck: `Foresight_Viran_Challenge.pdf` (16 slides) · App: double-click `start.bat` (Windows) or run `sh start.command` (Mac), see the README ·
Roadmap: `docs/ROADMAP.md` · Evidence base: Precursor (`docs/evidence/`, `foresight/priors.json`)

## The problem

A public tender is the last public step of a buying decision. The earlier steps are public too: a market dialogue, a
contract that "expires in 2028", a responsibility list that says "procured separately", a cancelled procedure. They are
scattered over thousands of documents and notice feeds in many languages, and nobody reads them all. By the time the
tender is published, the specification is written.

## What we built

A working tool for a Viran analyst. Upload documents or tables and get a ranked list of future tenders: **what product**
will be bought, **by whom**, **how sure we are**, and **when** the tender should appear. Every part of the website
explains itself in an ℹ️ box, and a **How it works** tab holds the full guide.

1. **Reading, cost first.**
   - Text PDFs, Word, HTML and links are read by plain code.
   - Tables (CSV / Excel, e.g. notice feeds and contract registers) are read by plain code, row by row.
   - Only scanned pages with no text layer need AI, and only when the user switches it on (capped, cached).
2. **Nine algorithm checks, no AI.** 82 multilingual rules covering:
   - an expiring contract
   - carved-out scope ("procured separately")
   - an interim contract
   - a next phase
   - a declared plan
   - a market dialogue / RFI
   - a cancellation
   - a contract modification
   - a stated contract period

   In tables, the notice-type and end-date columns fire the same checks. Every hit keeps its exact sentence or row.
3. **Algorithm confidence (0–100), every point explained:**
   - **track record:** how often this check was followed by a real tender in 12,850 past procedures
   - **specifics:** the item is named, a future date is stated, the wording is in the future tense
   - **context:** the document is recent, the buyer is known, other checks fire in the same document
4. **Filter.** Low-confidence signals never reach the AI.
5. **AI check on the top X % only.** Is it real? What, who, when? A probability 0–100 and a supplier next step.
   The AI must quote the document word for word, or its probability is capped at 50. Answers are cached.
   Table rows skip this step: they are exact records.
   **By hand:**
   - **AI check** any single case, even one below the filter or a table row.
   - **Re-check** a case with a fresh call. The old answer is kept, and the change in probability is shown.
   - **Remove** a check.

   Every call is in the cost log.
6. **Final score = 50 % algorithm + 50 % AI**, plus the **product** and a **timing window**.
   - **Product:** from the AI's reading, otherwise from a table's title column, otherwise from the item dictionary
     (20 categories in 11 languages, with CPV prefixes for matching to what a company sells).
   - **Timing window:**
     - a stated date wins (contracts are re-tendered about 11 months before they end);
     - otherwise the window is the 25th–75th percentile of lead times seen for that check;
     - an AI-read month narrows the window.
7. **A person decides.** They can record what happened. That outcome is stored with the prediction made at the time, as
   training data for the planned learning loop.

## New: cases, folders, building projects and proof

- **One purchase = one case.** Sentences about the same future purchase are grouped, in a document and across documents.
  A link is made only by an explicit rule (the same reference, the same building, the same folder, or the same buyer and
  product), and the reason is written on the case. The Norwegian SAT dialogue was 5 cards and is now 1 case. Mankala
  school's info slides and two project plans are one case, linked by the school's name and address.
- **Work info without AI.** Labelled fields in 11 languages give the buyer, title, reference, document date, deadline,
  value, CPV codes, address and building, each with its source. A missing date stays missing instead of becoming "today".
- **A new angle: P10 Facility project.** Condition reports and project plans are not procurement documents, but they
  predict purchases. One building project gives the construction case **plus one case per fit-out item it names**. Example:
  the Mankala plan says *"Irtokalusteet/ICT (eriytetty rakentamisen budjetista)"* (loose furniture and ICT, budgeted
  separately from construction), and that becomes a furniture case and an ICT case. This is the brief's "new building →
  furniture, lab, AV" idea, found automatically.
- **Less AI.** One AI call per case, and none when the rules already know what, who and when. Demo: 11 calls, low token use:
  85 % less than checking every sentence, 96 % less than letting the AI read every file.
- **Learning from job results.** Take a job and answer **Yes** or **No** when it ends. Both answers update the rules.
  The app's accuracy chart uses completed results available before each job's first clue, including labeled demo results.
- **Rule maintenance.** Built-in rules live in `foresight/rules.py`. The app can suggest AI drafts from completed jobs for review.
- **The person in the loop.** A person takes a job (pinned on top) and marks the project successful or not; that moves the track record of every check and rule
  that fired. The AI drafts rules from confirmed cases for a person to approve, and weak
  rules are retired by a person. The AI's answer always shows its source page; pages the AI read from scans can be compared
  with the page image. Why scan at all: in Viran's own dataset, 35,424 of 55,393 documents (64 %) have pages left unread
  because they needed OCR.
- **Completed jobs and tender timing.** The Completed tab lists jobs with a Yes or No result and shows the predicted window and the tender date when available. In the past demo documents, Mankala's public
  renovation information session on 4 March 2025 preceded the tender on 10 May 2026 by 432 days.

## Demo on real Viran data (measured by `demo_run.py`)

**Inputs:** 8 documents (Norway, Finland, Poland, one of them only boilerplate), a 15-row table of recent notices, and an
image-only scan of a real page.
- **Pipeline:** 10 inputs → 30 signals → 29 pass the filter → 7 AI-checked → 13 cases with a final score ≥ 60.
- The boilerplate-only Polish document scored 27 and never reached the AI.
- The AI read the scanned page (2,732 tokens). The algorithm then found "the telephone system is Senaatti's separate
  procurement".
- **Whole demo:** 8 AI calls, 7,832 input and 4,729 output tokens. **Second run: 0 tokens**, since everything is cached.

**One case.** The Norwegian Ministry of Foreign Affairs writes: *"the current SAT agreement expires in 2028; a new
procurement must be started"*.
- **Algorithm:** 65
- **AI:** 85 %, strong
- **Final:** 75
- **What:** satellite internet for Norway's foreign missions
- **Expected tender:** mid-2027, from the AI's reading of the text

## Why trust the scores (evidence from Precursor, 12,850 procedures)

- **Market dialogue:** a tender follows 51 % of the time, against 15 % for ordinary tenders (×3.3, AI-verified).
- **Second chance:** cancelled tenders are relaunched 48 % of the time (×3.1).
- **AI check:** it confirms 85 % of the algorithm's matches for these checks, but only 55 % for ordinary tenders.
  It also caught false matches that we confirmed in the source (antenna cabling vs a furniture framework; household vs
  green waste; GitLab vs Adobe licences).
- **Early visibility:** 51 % of 300 random 2026 tenders had a public precursor on TED alone.

## Future implementation

- **Public sources.** Collect council minutes, investment programmes and technical reports from buyer sites with page references.
- **Later notices.** Match new notices against open cases using buyer, building, scope and reference. Send ambiguous matches for review.
- **Score and timing.** Use completed cases to test whether different algorithm and AI weights or buyer-specific windows improve predictions. Validate them in date order.

**Why it matters:** DFØ's air-travel market dialogue (May 2025) got a Jun–Oct 2025 window, but the tender came in
Feb 2026. Big national frameworks run longer, which is exactly what a per-buyer-type loop would learn.
Details: `docs/ROADMAP.md`.

## Honest limits

- **Exclusion list:** "procured separately" signals are real but unproven, since most of those tenders fall after the
  data ends.
- **Weak checks:** contract modification and contract clock did not beat the baseline. They still run, but score low.
- **Fixed scoring:** scores rest on fixed backtest evidence today, and the 50/50 weight is a design choice.
- **AI answers vary:** fresh AI answers can differ between runs (the SAT window moved between two fresh runs).
  Caching freezes them, and the word-for-word quote check guards the facts. **Re-check** makes this visible: the
  card shows the new probability next to the old one.
- **Product without AI is a category:** before an AI check, the product is a dictionary category such as "telephony",
  or a table title. The AI names the exact product.
- **Scanned pages cost tokens:** AI reading of scans is opt-in for that reason.

## Inside Viran

Viran already collects documents and matches tenders to what a company sells. Foresight runs on the same documents and
feeds: the 9 checks on everything, the AI on the top cases, and Viran's existing company matching on the result. Each
case shows the source sentence one click away, its score and the expected tender window.
