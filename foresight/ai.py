"""Step 4: the AI check. Runs only on the top X% of signals that passed the algorithm, never on everything.

One focused passage per call, compact JSON out, quote must appear word for word in the passage (else the
probability is capped at 50), answers cached by (model, prompt version, passage): a repeat costs 0 tokens.
A person can also check any single signal by hand, re-check it with a fresh AI call (skipping the saved answer),
or remove a check. Every replaced or removed answer is kept in ai_check_history.
"""
from __future__ import annotations
import hashlib, json, os, re, time
from pathlib import Path
from .db import connect, j, ROOT
from .rules import PLAYBOOKS

PROMPT_VERSION = "foresight-check-v1"
CACHE = ROOT / "data" / "ai_cache"
CACHE.mkdir(parents=True, exist_ok=True)

SYSTEM = """You double-check one signal found by a rule-based tool that predicts public tenders before they are published.
Read the passage from a public procurement document (any European language) and return ONLY one JSON object:
{"signal_real": true/false,   // does the passage really point to a FUTURE procurement by this buyer (or its relaunch/re-tender)?
                              // false for boilerplate about THIS procedure (lots, stages, options, ESPD, subcontracting),
                              // or a vague right to buy elsewhere with no plan
 "what": short English name of what will be bought, or null,
 "buyer": the organisation that will buy it, or null,
 "when": expected month of the future tender "YYYY-MM" if the text supports it, else null,
 "probability": 0-100, chance that a tender for this will really be published (false alarms < 25),
 "verdict": "strong" | "plausible" | "weak" | "false alarm",
 "quote": the decisive sentence copied CHARACTER-FOR-CHARACTER from the passage (max 40 words),
 "gloss": English translation of that sentence,
 "reason": one sentence why,
 "next_step": one sentence: what a supplier should do now}
Never invent facts."""

def _load_env():
    for p in (ROOT / ".env",):
        if p.exists():
            for line in p.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())

def model() -> str:
    _load_env()
    return os.environ.get("AI_MODEL", "anthropic/claude-haiku-5.5")

def has_key() -> bool:
    _load_env()
    return bool(os.environ.get("OPENROUTER_API_KEY"))

def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower().strip(" .\"'“”")

def verify_quote(quote, passage) -> bool:
    q = _norm(quote)
    return len(q) >= 8 and q in _norm(passage)

def _log(task, sid, cached, tin=0, tout=0, ms=0, error=None):
    with connect() as c:
        c.execute("INSERT INTO ai_calls (task, signal_id, model, cached, tokens_in, tokens_out, ms, error) VALUES (?,?,?,?,?,?,?,?)",
                  (task, sid, model(), cached, tin, tout, ms, error))

def check(sig: dict, doc: dict, fresh: bool = False, cache_only: bool = False, examples: list[dict] | None = None) -> dict | None:
    """AI second opinion on one signal. Saved in ai_checks; cached on disk by passage.

    fresh=True is a re-check: it ignores the saved answer, asks the AI again and replaces the saved answer.
    cache_only=True never calls the AI: it uses a saved answer if there is one, else returns None (0 tokens)."""
    name, trig, pred = PLAYBOOKS[sig["playbook"]]
    text = (f"Playbook: {name}: fires when {trig}; predicts {pred}.\nBuyer (if known): {doc.get('buyer') or 'unknown'}\n"
            f"Document: {doc.get('name')} dated {doc.get('doc_date')}\nRule that fired: {sig['rule']} on '{sig['match']}'\n"
            f"Passage:\n{sig['passage']}")
    if examples:  # a person's earlier decisions, as examples (only when switched on: it changes the prompt and the cache key)
        text += "\n\nEarlier decisions by a person on similar signals (learn from them):\n" + "\n".join(
            f"- {e['verdict'].upper()}: \"{e['quote']}\"" for e in examples)
    key = hashlib.sha1(f"{model()}|{PROMPT_VERSION}|{SYSTEM}|{text}".encode()).hexdigest()
    f = CACHE / f"{key}.json"
    task = "recheck" if fresh else "check"
    if f.exists() and not fresh:
        ans = json.loads(f.read_text(encoding="utf-8")); _log(task, sig["id"], 1)
    elif cache_only:
        return None
    else:
        from openai import OpenAI
        _load_env()
        if not os.environ.get("OPENROUTER_API_KEY"):
            raise RuntimeError("No OPENROUTER_API_KEY: copy .env.example to .env and paste the key.")
        client = OpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1", max_retries=1)
        t0 = time.time()
        try:
            r = client.chat.completions.create(model=model(), max_tokens=2000, temperature=0,
                                               response_format={"type": "json_object"},
                                               extra_body={"reasoning": {"effort": "low"}},
                                               messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}])
            if r.choices[0].finish_reason == "length":
                raise ValueError("answer cut off")
            raw = re.sub(r"^```(?:json)?|```$", "", (r.choices[0].message.content or "").strip(), flags=re.M)
            ans = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
        except Exception as e:
            _log(task, sig["id"], 0, ms=int((time.time() - t0) * 1000), error=str(e)[:300]); raise
        f.write_text(json.dumps(ans, ensure_ascii=False), encoding="utf-8")
        u = r.usage
        _log(task, sig["id"], 0, u.prompt_tokens if u else 0, u.completion_tokens if u else 0, int((time.time() - t0) * 1000))
    ans = dict(ans)
    ans["quote_verified"] = verify_quote(ans.get("quote"), sig["passage"])
    try:
        p = max(0, min(100, int(ans.get("probability") or 0)))
    except (TypeError, ValueError):
        p = 0
    ans["probability"] = p if ans["quote_verified"] else min(p, 50)
    with connect() as c:
        _archive(c, sig["id"])
        c.execute("INSERT OR REPLACE INTO ai_checks (signal_id, result_json, probability, verdict, quote_verified, model)"
                  " VALUES (?,?,?,?,?,?)", (sig["id"], j(ans), ans["probability"], ans.get("verdict"), int(ans["quote_verified"]), model()))
    return ans


def _archive(c, signal_id: int):
    """Keep the answer that is about to be replaced (or removed), so a re-check never loses history."""
    c.execute("INSERT INTO ai_check_history (signal_id, result_json, probability, verdict, quote_verified, model, checked_at)"
              " SELECT signal_id, result_json, probability, verdict, quote_verified, model, created_at FROM ai_checks WHERE signal_id=?",
              (signal_id,))

def remove(signal_id: int):
    """Undo an AI check: the signal goes back to its algorithm score. The answer is kept in the history."""
    with connect() as c:
        _archive(c, signal_id)
        c.execute("DELETE FROM ai_checks WHERE signal_id=?", (signal_id,))

OCR_SYSTEM = ("Transcribe all text on this scanned page of a public procurement document exactly as written, in its original "
              "language. Keep line breaks. Return only the text.")

def ocr_is_cached(png: bytes) -> bool:
    """True if this page image was read before (reading it again costs 0 tokens)."""
    return (CACHE / f"ocr_{hashlib.sha1(f'{model()}|ocr-v1|'.encode() + png).hexdigest()}.txt").exists()


def ocr_page(png: bytes, document_name: str = "") -> str:
    """AI vision reading of ONE scanned page (only used when the user switches it on). Cached by image hash."""
    import base64
    key = hashlib.sha1(f"{model()}|ocr-v1|".encode() + png).hexdigest()
    f = CACHE / f"ocr_{key}.txt"
    if f.exists():
        _log("ocr", None, 1)
        return f.read_text(encoding="utf-8")
    from openai import OpenAI
    _load_env()
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise RuntimeError("No OPENROUTER_API_KEY: copy .env.example to .env and paste the key.")
    client = OpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1", max_retries=1)
    t0 = time.time()
    try:
        r = client.chat.completions.create(model=model(), max_tokens=3000, temperature=0, messages=[
            {"role": "system", "content": OCR_SYSTEM},
            {"role": "user", "content": [{"type": "text", "text": f"Page from {document_name}"},
                                         {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}]}])
        text = r.choices[0].message.content or ""
    except Exception as e:
        _log("ocr", None, 0, ms=int((time.time() - t0) * 1000), error=str(e)[:300]); raise
    f.write_text(text, encoding="utf-8")
    u = r.usage
    _log("ocr", None, 0, u.prompt_tokens if u else 0, u.completion_tokens if u else 0, int((time.time() - t0) * 1000))
    return text


SUGGEST_SYSTEM = """A rule-based tool finds early signs of future public tenders with plain regular expressions. A person
confirmed that the passage below points to a future purchase. Propose ONE new rule that would catch similar wording in other
documents. Return ONLY JSON: {"family": one of EXPIRY, SEPARATE, INTERIM, PHASE, INTENT, DIALOGUE, CANCEL, MODIFY, CLOCK, FACILITY,
"lang": two-letter language code, "phrase": 2-6 words copied from the passage that carry the meaning (no names, no numbers),
"why": one sentence}. Keep the phrase general enough to work for other buyers."""


def suggest_rule(quote: str, passage: str, check_name: str, signal_id: int | None = None) -> dict:
    """The AI drafts a rule from a confirmed case. It only becomes a rule when a person tests and approves it."""
    from openai import OpenAI
    text = f"Check that fired: {check_name}\nDecisive sentence: {quote}\nPassage:\n{passage[:1500]}"
    key = hashlib.sha1(f"{model()}|suggest-v1|{SUGGEST_SYSTEM}|{text}".encode()).hexdigest()
    f = CACHE / f"suggest_{key}.json"
    if f.exists():
        _log("suggest", signal_id, 1)
        return json.loads(f.read_text(encoding="utf-8"))
    _load_env()
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise RuntimeError("No OPENROUTER_API_KEY: copy .env.example to .env and paste the key.")
    client = OpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1", max_retries=1)
    t0 = time.time()
    try:
        r = client.chat.completions.create(model=model(), max_tokens=600, temperature=0, response_format={"type": "json_object"},
                                           messages=[{"role": "system", "content": SUGGEST_SYSTEM}, {"role": "user", "content": text}])
        raw = (r.choices[0].message.content or "").strip()
        ans = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception as e:
        _log("suggest", signal_id, 0, ms=int((time.time() - t0) * 1000), error=str(e)[:300]); raise
    f.write_text(json.dumps(ans, ensure_ascii=False), encoding="utf-8")
    u = r.usage
    _log("suggest", signal_id, 0, u.prompt_tokens if u else 0, u.completion_tokens if u else 0, int((time.time() - t0) * 1000))
    return ans


SUGGEST3_SYSTEM = """A rule-based tool finds early signs of future public tenders with plain phrases. Below are sentences from
projects that really led to a tender (completed, successful). Propose THREE new rules that would catch similar wording in other
documents. Return ONLY JSON: {"rules": [{"family": one of EXPIRY, SEPARATE, INTERIM, PHASE, INTENT, DIALOGUE, CANCEL, MODIFY,
CLOCK, FACILITY, "lang": two-letter language code, "phrase": 2-6 words that carry the meaning, copied from a sentence (no names,
no numbers), "why": one sentence}]}. Prefer wording the sentences share; keep each phrase general enough for other buyers."""


def suggest_rules(sentences: list[str]) -> list[dict]:
    """The AI drafts the top 3 rules from completed projects. They only run after a person tests and approves them."""
    from openai import OpenAI
    text = "\n".join(f"- {s[:300]}" for s in sentences[:10])
    key = hashlib.sha1(f"{model()}|suggest3-v1|{SUGGEST3_SYSTEM}|{text}".encode()).hexdigest()
    f = CACHE / f"suggest3_{key}.json"
    if f.exists():
        _log("suggest", None, 1)
        return json.loads(f.read_text(encoding="utf-8")).get("rules", [])[:3]
    _load_env()
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise RuntimeError("No OPENROUTER_API_KEY: copy .env.example to .env and paste the key.")
    client = OpenAI(api_key=os.environ["OPENROUTER_API_KEY"], base_url="https://openrouter.ai/api/v1", max_retries=1)
    t0 = time.time()
    try:
        r = client.chat.completions.create(model=model(), max_tokens=900, temperature=0, response_format={"type": "json_object"},
                                           messages=[{"role": "system", "content": SUGGEST3_SYSTEM}, {"role": "user", "content": text}])
        raw = (r.choices[0].message.content or "").strip()
        ans = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception as e:
        _log("suggest", None, 0, ms=int((time.time() - t0) * 1000), error=str(e)[:300]); raise
    f.write_text(json.dumps(ans, ensure_ascii=False), encoding="utf-8")
    u = r.usage
    _log("suggest", None, 0, u.prompt_tokens if u else 0, u.completion_tokens if u else 0, int((time.time() - t0) * 1000))
    return ans.get("rules", [])[:3]
