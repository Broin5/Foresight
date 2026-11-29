"""The person in the loop: confirmations, live track records, and rules that people (or the AI, with a person's approval)
add or retire.

* A person reads a top case and says **right** or **wrong**. That decision is stored with the checks and rules that fired.
* Every check's track record is then updated (learn.current): the backtest is the starting belief, each decision moves it.
  So a confirmed case raises the points the same check earns next time; a wrong one lowers them.
* Every rule gets its own live record. A rule whose record falls below ordinary tenders is suggested for retirement;
  a person decides.
* A person can add a rule in a separate window (a phrase or a regex, tested on the loaded documents first, 0 tokens).
  The AI can also suggest a rule from a case; it waits as a draft until a person tests and approves it.
* Confirmed and rejected cases can be given to the AI check as examples (optional: it changes the prompt).
"""
from __future__ import annotations
import json, re
from .db import connect, rows, j

PSEUDO = 20  # how many past cases the backtest belief is worth when it meets new decisions

# Older databases stored human decisions with no source. A result must belong to the current take.
JOB_RESULT = ("f.verdict IN ('right', 'wrong') AND COALESCE(f.source, 'person') IN ('person', 'sample')"
              " AND f.created_at >= t.taken_at")


def _insert_result(c, case_key, signal_id, verdict, rules_, playbooks, quote, note, signal_date, done_date, source):
    c.execute("INSERT INTO feedback (case_key, signal_id, verdict, note, rules_json, playbooks_json, quote, signal_date, done_date,"
              " source) VALUES (?,?,?,?,?,?,?,?,?,?)",
              (case_key, int(signal_id), verdict, note, j(sorted(set(rules_))), j(sorted(set(playbooks))), (quote or "")[:600],
               signal_date, done_date, source))


def record(case_key: str, signal_id: int, verdict: str, rules_: list[str], playbooks: list[str], quote: str, note: str = "",
           signal_date: str | None = None, done_date: str | None = None) -> bool:
    """Record a person's Yes or No on a taken job. The latest result per job counts."""
    import datetime as dt
    if verdict not in ("right", "wrong"):
        raise ValueError("The job result must be Yes or No.")
    with connect() as c:
        c.execute("DELETE FROM feedback WHERE case_key=? AND EXISTS (SELECT 1 FROM taken WHERE case_key=?)",
                  (case_key, case_key))
        if not c.execute("SELECT 1 FROM taken WHERE case_key=?", (case_key,)).fetchone():
            return False
        _insert_result(c, case_key, signal_id, verdict, rules_, playbooks, quote, note, signal_date,
                       done_date or str(dt.date.today()), "person")
    return True


def seed_sample_results(samples):
    """Write the demo results once, skipping any case with an existing take or decision."""
    if not samples:
        return
    with connect() as c:
        if not c.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('sample_results_loaded', '1')").rowcount:
            return
        for case, verdict, done_date in samples:
            case_id, signal_id = case["case_id"], case["rep_id"]
            inserted = c.execute(
                "INSERT OR IGNORE INTO taken (case_key, signal_id, label, taken_at)"
                " SELECT ?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM feedback WHERE case_key=?)",
                (case_id, signal_id, str(case["product"] or ""), case["first_seen"], case_id))
            if inserted.rowcount:
                _insert_result(c, case_id, signal_id, verdict, [e["rule"] for e in case["evidence"]],
                               case["playbooks"], case["rep_quote"], "", case["first_seen"], done_date, "sample")


def undo(case_key: str):
    with connect() as c:
        c.execute("DELETE FROM feedback WHERE case_key=?", (case_key,))


def decisions() -> list[dict]:
    out = []
    for r in rows("SELECT f.* FROM feedback f JOIN taken t ON t.case_key=f.case_key"
                  f" WHERE {JOB_RESULT} ORDER BY f.id"):
        r["rules"], r["playbooks"] = json.loads(r["rules_json"] or "[]"), json.loads(r["playbooks_json"] or "[]")
        out.append(r)
    return out


def by_check() -> dict[str, dict]:
    tally: dict[str, dict] = {}
    for d in decisions():
        for pb in d["playbooks"]:
            t = tally.setdefault(pb, {"right": 0, "wrong": 0})
            t[d["verdict"]] = t.get(d["verdict"], 0) + 1
    return tally


def by_rule() -> dict[str, dict]:
    tally: dict[str, dict] = {}
    for d in decisions():
        for r in d["rules"]:
            t = tally.setdefault(r, {"right": 0, "wrong": 0, "playbooks": set()})
            t[d["verdict"]] = t.get(d["verdict"], 0) + 1
            t["playbooks"] |= set(d["playbooks"])
    return tally


def live_rate(prior: float, right: int, wrong: int, pseudo: int = PSEUDO) -> float:
    """Backtest belief + people's decisions (Beta-binomial): prior × pseudo-cases, plus each right / wrong."""
    return (prior * pseudo + right) / (pseudo + right + wrong)


# ------------------------------------------------------------------ rules added by people (or drafted by the AI)
def phrase_to_regex(phrase: str) -> str:
    words = [re.escape(w) for w in phrase.strip().split()]
    return r"\b" + r"\s+".join(words) + r"\w*"


def custom_rules(status: tuple[str, ...] | None = None) -> list[dict]:
    q = "SELECT * FROM custom_rules" + (f" WHERE status IN ({','.join('?' * len(status))})" if status else "") + " ORDER BY id"
    return rows(q, status or ())


def add_rule(family: str, lang: str, text: str, kind: str, note: str, author: str = "person", status: str = "trial") -> str:
    pattern = phrase_to_regex(text) if kind == "phrase" else text
    re.compile(pattern)  # raises if the regex is broken
    with connect() as c:
        n = c.execute("SELECT COUNT(*) FROM custom_rules WHERE rule_id LIKE 'USR%' OR rule_id LIKE 'AIS%'").fetchone()[0] + 1
        rid = f"{'USR' if author == 'person' else 'AIS'}-{n}"
        c.execute("INSERT INTO custom_rules (rule_id, family, lang, pattern, kind, note, status, author) VALUES (?,?,?,?,?,?,?,?)",
                  (rid, family, lang or "any", pattern, kind, note, status, author))
    return rid


def set_status(rule_id: str, status: str, family: str = "", note: str = ""):
    """'trial' (approved, runs), 'retired' (stops running), 'draft' (waits for a person), 'rejected'.
    Built-in rules can be retired too: they get a row here that overrides them."""
    with connect() as c:
        if c.execute("SELECT 1 FROM custom_rules WHERE rule_id=?", (rule_id,)).fetchone():
            c.execute("UPDATE custom_rules SET status=? WHERE rule_id=?", (status, rule_id))
        else:
            c.execute("INSERT INTO custom_rules (rule_id, family, lang, pattern, kind, note, status, author) VALUES (?,?,?,?,?,?,?,?)",
                      (rule_id, family, "", "", "builtin", note, status, "person"))


def retired_ids() -> set[str]:
    return {r["rule_id"] for r in rows("SELECT rule_id FROM custom_rules WHERE status='retired'")}


def active_custom() -> list[tuple]:
    """(rule_id, family, lang, regex) of the rules people approved, in the same shape as the built-in ones."""
    return [(r["rule_id"], r["family"], r["lang"] or "any", r["pattern"])
            for r in rows("SELECT * FROM custom_rules WHERE status IN ('trial','active') AND kind != 'builtin'")]


def test_rule(pattern: str, pages_by_doc: list[tuple[str, list[str]]], limit: int = 12) -> list[dict]:
    """Where would this rule fire in the documents already loaded? Plain regex, 0 tokens."""
    from .rules import sentence_around
    rx = re.compile(pattern, re.I)
    out = []
    for name, pages in pages_by_doc:
        for pno, text in enumerate(pages, 1):
            for m in rx.finditer(text or ""):
                out.append({"document": name, "page": pno, "match": m.group(0), "sentence": sentence_around(text, m.start(), m.end())[:300]})
                if len(out) >= limit:
                    return out
    return out


def retire_suggestions(base_rate: float, prior_of: dict[str, float], min_n: int = 5) -> list[dict]:
    """Rules whose live record, after enough decisions, is below how often an ordinary tender follows anyway."""
    out = []
    retired = retired_ids()
    for rid, t in by_rule().items():
        n = t["right"] + t["wrong"]
        if n < min_n or rid in retired:
            continue
        prior = min((prior_of.get(pb, 0.15) for pb in t["playbooks"]), default=0.15)
        rate = live_rate(prior, t["right"], t["wrong"], pseudo=5)
        if rate < base_rate:
            out.append({"rule": rid, "right": t["right"], "wrong": t["wrong"], "live_rate": rate})
    return out


def examples(limit: int = 4) -> list[dict]:
    """The latest decisions, as examples for the AI check (only when the person switches that on)."""
    return [{"verdict": d["verdict"], "quote": d["quote"][:220]} for d in rows(
        "SELECT f.verdict, f.quote FROM feedback f JOIN taken t ON t.case_key=f.case_key"
        f" WHERE {JOB_RESULT} AND f.quote != '' ORDER BY f.id DESC LIMIT ?", (limit,))]


# ------------------------------------------------------------------ jobs a person takes (pinned on top of the case list)
def take(case_key: str, signal_id: int, label: str = ""):
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO taken (case_key, signal_id, label) VALUES (?,?,?)",
                  (case_key, int(signal_id), label))


def release(case_key: str):
    with connect() as c:
        c.execute("DELETE FROM taken AS t WHERE case_key=? AND NOT EXISTS"
                  f" (SELECT 1 FROM feedback f WHERE f.case_key=t.case_key AND {JOB_RESULT})", (case_key,))


def taken() -> dict[str, dict]:
    return {r["case_key"]: r for r in rows("SELECT * FROM taken")}


# ------------------------------------------------------------------ settings + learning rounds
def setting(key: str, default: str = "") -> str:
    r = rows("SELECT value FROM settings WHERE key=?", (key,))
    return r[0]["value"] if r else default


def set_setting(key: str, value: str):
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, value))


def teaching() -> bool:
    return setting("teach", "0") == "1"


def process(track: dict) -> dict:
    """'Process decisions': take stock of everything people decided, switch on teaching the AI with those decisions,
    and store the round so the Learning tab can show how the system changes over time."""
    ds = decisions()
    cr = rows("SELECT author, status, kind FROM custom_rules")
    summary = {"decisions": len(ds), "successful": sum(d["verdict"] == "right" for d in ds),
               "not_successful": sum(d["verdict"] == "wrong" for d in ds), "jobs_taken": len(taken()),
               "rules_by_people": sum(r["author"] == "person" and r["kind"] != "builtin" and r["status"] in ("trial", "active") for r in cr),
               "rules_by_ai": sum(r["author"] == "ai" and r["status"] in ("trial", "active") for r in cr),
               "ai_drafts": sum(r["status"] == "draft" for r in cr), "rules_retired": sum(r["status"] == "retired" for r in cr),
               "track": {k: {"backtest": v["p_backtest"], "now": v["p_follow"], "right": v["right"], "wrong": v["wrong"]}
                         for k, v in track.items()}}
    set_setting("teach", "1" if ds else "0")
    with connect() as c:
        c.execute("INSERT INTO learning_rounds (summary_json) VALUES (?)", (j(summary),))
    return summary


def rounds() -> list[dict]:
    return [{"id": r["id"], "at": r["at"], **json.loads(r["summary_json"])} for r in rows("SELECT * FROM learning_rounds ORDER BY id")]


def successful_quotes(limit: int = 8) -> list[str]:
    return [r["quote"] for r in rows(
        "SELECT f.quote FROM feedback f JOIN taken t ON t.case_key=f.case_key"
        f" WHERE {JOB_RESULT} AND f.verdict='right' AND f.quote != '' ORDER BY f.id DESC LIMIT ?", (limit,))]
