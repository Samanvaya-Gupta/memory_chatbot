import sqlite3
import json
import datetime
import os
from pathlib import Path


DB_PATH = os.environ.get("MEMORY_DB_PATH") or str(Path(__file__).resolve().with_name("memory.db"))


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            fact TEXT NOT NULL,
            category TEXT,
            memory_key TEXT,
            embedding TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_accessed_at TEXT,
            access_count INTEGER DEFAULT 0,
            superseded_by INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_mem_user ON memories(user_id);

        CREATE TABLE IF NOT EXISTS turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_turns_user ON turns(user_id);
        """
    )
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(memories)").fetchall()}
    if "memory_key" not in columns:
        conn.execute("ALTER TABLE memories ADD COLUMN memory_key TEXT")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_user_key ON memories(user_id, memory_key)")
    conn.commit()
    conn.close()


def insert_memory(user_id, fact, category, embedding, memory_key=None):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO memories (user_id, fact, category, memory_key, embedding, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, fact, category, memory_key, json.dumps(embedding), datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    mem_id = cur.lastrowid
    conn.close()
    return mem_id


def active_memories(user_id):
    """All non-superseded facts for this user. Hard-filtered by user_id -> isolation."""
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT * FROM memories
        WHERE user_id = ? AND superseded_by IS NULL
        ORDER BY COALESCE(last_accessed_at, created_at) DESC, id DESC
        """,
        (user_id,),
    ).fetchall()
    conn.close()
    return rows


def active_memories_by_key(user_id, memory_key):
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT * FROM memories
        WHERE user_id = ? AND memory_key = ? AND superseded_by IS NULL
        ORDER BY COALESCE(last_accessed_at, created_at) DESC, id DESC
        """,
        (user_id, memory_key),
    ).fetchall()
    conn.close()
    return rows


def supersede(old_id, new_id):
    conn = get_conn()
    conn.execute("UPDATE memories SET superseded_by = ? WHERE id = ?", (new_id, old_id))
    conn.commit()
    conn.close()


def touch_memory(mem_id):
    conn = get_conn()
    conn.execute(
        "UPDATE memories SET last_accessed_at = ?, access_count = access_count + 1 WHERE id = ?",
        (datetime.datetime.utcnow().isoformat(), mem_id),
    )
    conn.commit()
    conn.close()


def log_turn(user_id, role, content):
    conn = get_conn()
    conn.execute(
        "INSERT INTO turns (user_id, role, content, created_at) VALUES (?, ?, ?, ?)",
        (user_id, role, content, datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def recent_turns(user_id, limit=10):
    conn = get_conn()
    rows = conn.execute(
        "SELECT role, content FROM turns WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    conn.close()
    return list(reversed(rows))


def clear_user(user_id):
    conn = get_conn()
    conn.execute("DELETE FROM turns WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM memories WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()


def clear_all():
    conn = get_conn()
    conn.execute("DELETE FROM turns")
    conn.execute("DELETE FROM memories")
    conn.commit()
    conn.close()
