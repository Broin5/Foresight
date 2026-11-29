# Roadmap: the learning loop (planned, not built yet)

Today Foresight scores every case with **fixed evidence**: each check's track record and timing window come from the
Precursor backtest on 12,850 real procedures. The final score is a **fixed 50 % algorithm + 50 % AI**.

What is already in place for learning: every outcome a person records on a signal card ("tender published on date Y" /
"no tender") is stored **together with the prediction made at the time**: algorithm score, AI probability, final score and
timing window (`outcomes` table). That is the training data the loop below will use. Collecting it now means learning can
start on real history the day it ships.

```
        ┌──────────── 2 · the checks ◀──────────────┐
Upload ─┤                                          │  completed cases (outcomes)
        └──────────── 5 · score + timing ◀──────────┘
```

## 1. Feeding back into step 2: which methods run

* **Track record per method:** each check, and each rule inside it, gets a live success rate. The starting belief comes
  from the backtest (Beta-binomial: start value plus tenders / cases).
* **Lifecycle:**
  * *proven*: even a pessimistic estimate beats the base rate (how often an ordinary tender is followed by a similar one anyway).
  * *on trial*: not enough evidence yet.
  * *retired*: even an optimistic estimate stays below the base rate, so the method stops running and costs nothing.
    A person can override this.
* **Company-added methods:** a Viran customer adds its own rule (a phrase, a table column, a buyer list). It starts
  *on trial* and is promoted or retired by its own record.
* **Rule-level scoring:** once a single rule has enough outcomes, it uses its own success rate instead of its check's,
  so scores get crisper.

## 2. Feeding back into step 5: score and timing

* **Learned weight instead of 50/50:** compare how well the algorithm score and the AI probability predicted recorded
  outcomes (Brier score), and move the weight towards the better one. While there are few outcomes, the weight is
  shrunk towards 50/50.
* **Tighter timing windows:** the 25th–75th percentile of real lead times per method, later per buyer type and country
  (a national framework body runs longer than a municipality).
* **Window hit rate:** report how often the real tender landed inside the predicted window.

## 3. AI learning (later)

* Few-shot examples taken from confirmed and rejected cases in the AI-check prompt.
* AI-suggested new rules from confirmed cases the 9 checks missed. A person approves them, and they start *on trial*.
* Calibrating the AI probability against outcomes.
* Measuring AI stability: re-checks already keep every replaced answer (`ai_check_history`). How much the probability
  moves between fresh calls shows which cases need a person's eye.

## 4. Automatic outcomes

Match open predictions against new notices on TED / Hilma / Doffin every night, so outcomes arrive without anyone typing
them in. A person confirms the ambiguous ones.

## How we will test it before trusting it

Replay history in date order with no peeking: predict with what was known on day X, and reveal outcomes only after they
happened. The Viran dataset has 65 historical document files and about 1,900 notices with known outcomes for this.
A method is only retired or promoted after it passes on the replay.
