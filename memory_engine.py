import json
import re

import db
from embedding import embed, cosine

DUPLICATE_THRESHOLD = 0.93   # near-identical fact -> just refresh it, don't duplicate
UPDATE_THRESHOLD = 0.80      # similar + same category -> treat as an update, supersede old one
RETRIEVAL_TOP_K = 6
RETRIEVAL_MIN_SCORE = 0.12   # below this, a "match" is just noise -> don't inject it
FALLBACK_RECENT_N = 3        # if similarity search finds ~nothing, fall back to most recent facts

MEMORY_KEY_PATTERNS = (
    ("identity:age", re.compile(r"\b(age|old|years?\s+old|\d{1,3}\s*(yo|yrs?|years?\s+old)?)\b", re.I)),
    ("identity:name", re.compile(r"\b(name|called|call\s+me|myself)\b", re.I)),
    ("identity:location", re.compile(r"\b(location|live|lives|living|from|city|country|hometown|based)\b", re.I)),
    ("identity:education", re.compile(r"\b(school|college|university|study|studies|studying|degree|education|class|grade)\b", re.I)),
    ("identity:work", re.compile(r"\b(work|job|company|office|profession|career|employed|employee|business)\b", re.I)),
)


def infer_memory_key(fact, category=None):
    text = f"{category or ''} {fact}"
    for memory_key, pattern in MEMORY_KEY_PATTERNS:
        if pattern.search(text):
            return memory_key
    return None


def query_memory_keys(query):
    keys = []
    for memory_key, pattern in MEMORY_KEY_PATTERNS:
        if pattern.search(query):
            keys.append(memory_key)
    return keys


def remember(user_id, fact, category, memory_key=None):
    """Insert a new fact for user_id, deduping/superseding against what's already stored.

    Three outcomes:
      - "duplicate": near-identical fact already exists -> just bump its recency, no insert
      - "updated":   a contradicting/refining fact in the same category exists -> old one
                     is marked superseded, new one becomes the active fact
      - "new":       genuinely new fact -> inserted
    """
    memory_key = memory_key or infer_memory_key(fact, category)
    new_vec = embed(fact)
    existing = db.active_memories(user_id)

    if memory_key:
        same_key = [
            row
            for row in existing
            if (row["memory_key"] or infer_memory_key(row["fact"], row["category"])) == memory_key
        ]
        for row in same_key:
            if row["fact"].strip().lower() == fact.strip().lower():
                db.touch_memory(row["id"])
                return ("duplicate", row["id"])

        if same_key:
            new_id = db.insert_memory(user_id, fact, category, new_vec, memory_key)
            for row in same_key:
                db.supersede(row["id"], new_id)
            return ("updated", new_id)

    best_match, best_score = None, 0.0
    for row in existing:
        vec = json.loads(row["embedding"])
        score = cosine(new_vec, vec)
        if score > best_score:
            best_match, best_score = row, score

    if best_match and best_score >= DUPLICATE_THRESHOLD:
        db.touch_memory(best_match["id"])
        return ("duplicate", best_match["id"])

    if best_match and best_score >= UPDATE_THRESHOLD and best_match["category"] == category:
        new_id = db.insert_memory(user_id, fact, category, new_vec, memory_key)
        db.supersede(best_match["id"], new_id)
        return ("updated", new_id)

    new_id = db.insert_memory(user_id, fact, category, new_vec, memory_key)
    return ("new", new_id)


def retrieve(user_id, query, top_k=RETRIEVAL_TOP_K):
    """Most relevant active facts for this user given the current query.
    Always scoped to user_id -> one user can never see another's memory."""
    query_vec = embed(query)
    rows = db.active_memories(user_id)
    keyed_rows = []
    seen_ids = set()

    for memory_key in query_memory_keys(query):
        matching_rows = [
            row
            for row in rows
            if (row["memory_key"] or infer_memory_key(row["fact"], row["category"])) == memory_key
        ]
        for row in matching_rows:
            if row["id"] in seen_ids:
                continue
            keyed_rows.append(row)
            seen_ids.add(row["id"])

    if keyed_rows:
        for row in keyed_rows[:top_k]:
            db.touch_memory(row["id"])
        return [row["fact"] for row in keyed_rows[:top_k]]

    scored = []
    for row in rows:
        vec = json.loads(row["embedding"])
        score = cosine(query_vec, vec)
        scored.append((score, row))
    scored.sort(key=lambda x: x[0], reverse=True)

    top = [(s, r) for s, r in scored if s >= RETRIEVAL_MIN_SCORE][:top_k]

    # Generic queries ("what do you know about me?") share little vocab with stored
    # facts, so similarity search can come back empty even though memory exists.
    # Fall back to most-recently-touched facts rather than returning nothing.
    if not top and rows:
        top = [(0.0, r) for r in rows[:FALLBACK_RECENT_N]]

    for _, row in top:
        db.touch_memory(row["id"])
    return [row["fact"] for _, row in top]
