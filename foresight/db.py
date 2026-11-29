"""SQLite storage: folders, documents, signals, AI checks (+ history of replaced ones), outcomes, AI call log."""
from __future__ import annotations
import json, os, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DATA.mkdir(exist_ok=True)
DB = Path(os.environ.get("FORESIGHT_DB", DATA / "foresight.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (id INTEGER PRIMARY KEY, name TEXT UNIQUE, kind TEXT DEFAULT 'normal', buyer TEXT,
  country TEXT, note TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS documents (id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE, name TEXT, source TEXT, buyer TEXT,
  country TEXT, doc_date TEXT, kind TEXT, pages_json TEXT, n_pages INTEGER, n_chars INTEGER, read_by TEXT,
  added_at TEXT DEFAULT CURRENT_TIMESTAMP, folder_id INTEGER, info_json TEXT, known_outcome_json TEXT);
CREATE TABLE IF NOT EXISTS signals (id INTEGER PRIMARY KEY, document_id INTEGER, playbook TEXT, family TEXT, rule TEXT, lang TEXT,
  page INTEGER, match TEXT, quote TEXT, passage TEXT, items_json TEXT, dates_json TEXT, item_in_quote INTEGER, strong INTEGER,
  source_kind TEXT DEFAULT 'text', signal_date TEXT, row_buyer TEXT, stated_date TEXT, row_ref TEXT,
  UNIQUE(document_id, rule, quote));
CREATE TABLE IF NOT EXISTS ai_checks (signal_id INTEGER PRIMARY KEY, result_json TEXT, probability INTEGER, verdict TEXT,
  quote_verified INTEGER, model TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS ai_check_history (id INTEGER PRIMARY KEY, signal_id INTEGER, result_json TEXT, probability INTEGER,
  verdict TEXT, quote_verified INTEGER, model TEXT, checked_at TEXT, replaced_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS outcomes (signal_id INTEGER PRIMARY KEY, playbook TEXT, rule TEXT, outcome TEXT, tender_date TEXT,
  lead_days INTEGER, note TEXT, algo_at INTEGER, ai_at INTEGER, final_at INTEGER, window_from TEXT, window_to TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY, case_key TEXT, signal_id INTEGER, verdict TEXT, note TEXT,
  rules_json TEXT, playbooks_json TEXT, quote TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS custom_rules (id INTEGER PRIMARY KEY, rule_id TEXT UNIQUE, family TEXT, lang TEXT, pattern TEXT,
  kind TEXT, note TEXT, status TEXT, author TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS taken (case_key TEXT PRIMARY KEY, signal_id INTEGER, label TEXT, taken_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS learning_rounds (id INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP, summary_json TEXT);
CREATE TABLE IF NOT EXISTS ai_calls (id INTEGER PRIMARY KEY, task TEXT, signal_id INTEGER, model TEXT, cached INTEGER,
  tokens_in INTEGER, tokens_out INTEGER, ms INTEGER, error TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
"""

# columns added after the first version: older databases get them on the next start
MIGRATIONS = {"documents": {"folder_id": "INTEGER", "info_json": "TEXT", "known_outcome_json": "TEXT"},
              "signals": {"row_ref": "TEXT"},
              "feedback": {"signal_date": "TEXT", "done_date": "TEXT", "source": "TEXT"}}

INBOX = "Inbox"
DEFAULT_FOLDERS = [(INBOX, "inbox", "Uploads that are not in a folder yet.")]
_READY = set()


def connect():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    if str(DB) not in _READY or not DB.exists():
        c.executescript(SCHEMA)
        for table, cols in MIGRATIONS.items():
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            for col, typ in cols.items():
                if col not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        for name, kind, note in DEFAULT_FOLDERS:
            c.execute("INSERT OR IGNORE INTO folders (name, kind, note) VALUES (?,?,?)", (name, kind, note))
        c.execute("UPDATE documents SET folder_id=(SELECT id FROM folders WHERE name=?) WHERE folder_id IS NULL", (INBOX,))
        c.commit()
        _READY.add(str(DB))
    return c


def rows(sql, args=()):
    with connect() as c:
        return [dict(r) for r in c.execute(sql, args)]


def folder_id(name: str) -> int:
    return rows("SELECT id FROM folders WHERE name=?", (name,))[0]["id"]


def j(x):
    return json.dumps(x, ensure_ascii=False, default=str)
