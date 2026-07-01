import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path


def _load_dotenv():
    env_path = Path(__file__).resolve().with_name(".env")
    if not env_path.exists():
        return

    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()

PROVIDER = os.environ.get("LLM_PROVIDER", "auto").strip().lower()
MISTRAL_MODEL = os.environ.get("MISTRAL_MODEL", "mistral-small-latest")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "mistral:latest")
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
BOT_INFO_REPLY = "Hello Sammi, I am a model designed to help with information and tasks. How can I assist you today?"
BOT_INFO_PATTERNS = (
    re.compile(r"\b(who are you|what are you|tell me about yourself)\b", re.IGNORECASE),
    re.compile(r"\b(your name|bot name|assistant name)\b", re.IGNORECASE),
    re.compile(r"\b(bot|assistant)\s+(info|information|details|intro|introduction)\b", re.IGNORECASE),
)
NAME_PATTERNS = (
    re.compile(r"\bmy name is\s+([A-Za-z][A-Za-z .'-]{0,60})", re.IGNORECASE),
    re.compile(r"\bcall me\s+([A-Za-z][A-Za-z .'-]{0,60})", re.IGNORECASE),
    re.compile(r"\bi am\s+([A-Za-z][A-Za-z .'-]{0,60})", re.IGNORECASE),
    re.compile(r"\bi'm\s+([A-Za-z][A-Za-z .'-]{0,60})", re.IGNORECASE),
)
AGE_PATTERNS = (
    re.compile(r"\b(?:i am|i'm|my age is)\s+(\d{1,3})\b", re.IGNORECASE),
    re.compile(r"\b(\d{1,3})\s*(?:years?\s*old|yrs?\s*old|yo)\b", re.IGNORECASE),
)
BAD_FACT_PATTERNS = (
    re.compile(r"identified by handle", re.IGNORECASE),
    re.compile(r"\b(memory|chat)\s+(id|key)\b", re.IGNORECASE),
    re.compile(r"prompt label", re.IGNORECASE),
    re.compile(r"chat handle", re.IGNORECASE),
    re.compile(r"\bhandle\s+['\"]?", re.IGNORECASE),
)
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "i", "im", "is", "it", "me", "my", "of", "on", "or", "the", "to", "user",
    "users", "with", "you", "your",
}
MEMORY_KEY_PATTERNS = (
    ("identity:age", re.compile(r"\b(age|old|years?\s+old|\d{1,3}\s*(yo|yrs?|years?\s+old)?)\b", re.I)),
    ("identity:name", re.compile(r"\b(name|called|call\s+me|myself)\b", re.I)),
    ("identity:location", re.compile(r"\b(location|live|lives|living|from|city|country|hometown|based)\b", re.I)),
    ("identity:education", re.compile(r"\b(school|college|university|study|studies|studying|degree|education|class|grade)\b", re.I)),
    ("identity:work", re.compile(r"\b(work|job|company|office|profession|career|employed|employee|business)\b", re.I)),
)

EXTRACTION_PROMPT = """You extract durable facts about a user from a single chat message.

Rules:
- Only extract facts that would still be true/useful weeks from now: identity, preferences, ongoing projects, goals, constraints, relationships.
- Ignore small talk, questions directed at the assistant, and one-off requests.
- Do not infer the user's name from the chat handle, memory key, prompt label, or assistant text.
- Only extract a user's name if the message explicitly says something like "my name is ...", "I am ...", or "call me ...".
- Each fact must be a short, self-contained statement (no pronouns referring outside the fact, e.g. write "Works at Acme Corp" not "Works there").
- category must be exactly one of: identity, preference, goal, constraint, relationship, other.

Return ONLY a JSON array, nothing else - no prose, no markdown fences.
Example: [{"fact": "Works as a backend engineer at a fintech startup", "category": "identity"}]
If there is nothing durable to remember, return: []

Message:
"""


def _selected_provider():
    if PROVIDER in ("mistral", "ollama"):
        return PROVIDER
    return "ollama"


def provider_status():
    provider = _selected_provider()
    if provider == "mistral":
        return f"mistral cloud ({MISTRAL_MODEL})"
    if provider == "ollama":
        return f"ollama local ({OLLAMA_MODEL} at {OLLAMA_URL})"
    return provider


def _mistral_chat(messages, max_tokens):
    api_key = os.environ.get("MISTRAL_API_KEY")
    if not api_key:
        raise RuntimeError(
            "MISTRAL_API_KEY is not set. Copy .env.example to .env, set "
            "LLM_PROVIDER=mistral, and paste your own Mistral API key."
        )

    try:
        from mistralai import Mistral
    except ImportError:
        try:
            from mistralai.client import Mistral
        except ImportError as exc:
            raise RuntimeError(
                "Could not import the Mistral SDK. Run: python -m pip install -r requirements.txt"
            ) from exc

    client = Mistral(api_key=api_key)
    resp = client.chat.complete(
        model=MISTRAL_MODEL,
        max_tokens=max_tokens,
        messages=messages,
    )
    return resp.choices[0].message.content


def _ollama_chat(messages, max_tokens):
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"num_predict": max_tokens},
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not reach Ollama at {OLLAMA_URL}. "
            "Start it with the Ollama app or run: ollama serve"
        ) from exc

    if "error" in body:
        raise RuntimeError(f"Ollama error: {body['error']}")
    return body.get("message", {}).get("content", "")


def _chat(messages, max_tokens):
    provider = _selected_provider()
    if provider == "mistral":
        return _mistral_chat(messages, max_tokens)
    if provider == "ollama":
        return _ollama_chat(messages, max_tokens)
    raise RuntimeError(f"Unsupported LLM_PROVIDER: {PROVIDER}")


def _json_array_from_text(text):
    text = text.strip().strip("`")
    if text.startswith("json"):
        text = text[4:].strip()

    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end != -1 and end >= start:
        text = text[start : end + 1]

    try:
        facts = json.loads(text)
        return facts if isinstance(facts, list) else []
    except json.JSONDecodeError:
        return []


def _clean_facts(items):
    allowed_categories = {"identity", "preference", "goal", "constraint", "relationship", "other"}
    cleaned = []
    for item in items:
        if not isinstance(item, dict):
            continue
        fact = str(item.get("fact", "")).strip()
        category = str(item.get("category", "other")).strip()
        memory_key = str(item.get("memory_key", "")).strip() or None
        if not fact:
            continue
        if category not in allowed_categories:
            category = "other"
        cleaned.append({"fact": fact, "category": category, "memory_key": memory_key})
    return cleaned


def _infer_memory_key(fact, category=None):
    text = f"{category or ''} {fact}"
    for memory_key, pattern in MEMORY_KEY_PATTERNS:
        if pattern.search(text):
            return memory_key
    return None


def _tokens(text):
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.lower())
        if len(token) > 1 and token not in STOP_WORDS
    }


def _has_message_evidence(fact, message):
    fact_tokens = _tokens(fact)
    if not fact_tokens:
        return False
    message_tokens = _tokens(message)
    return bool(fact_tokens & message_tokens)


def _valid_extracted_fact(item, message):
    fact = item["fact"]
    if any(pattern.search(fact) for pattern in BAD_FACT_PATTERNS):
        return False
    return _has_message_evidence(fact, message)


def _deterministic_facts(message):
    facts = []
    for pattern in AGE_PATTERNS:
        match = pattern.search(message)
        if not match:
            continue
        age = int(match.group(1))
        if 0 < age < 130:
            facts.append({"fact": f"User is {age} years old", "category": "identity", "memory_key": "identity:age"})
            break

    for pattern in NAME_PATTERNS:
        match = pattern.search(message)
        if not match:
            continue
        name = re.split(r"[.!?,;\n]", match.group(1).strip(), maxsplit=1)[0].strip()
        name = re.split(r"\s+(?:and|but|because|so)\s+", name, maxsplit=1, flags=re.IGNORECASE)[0].strip()
        name = re.sub(r"\s+", " ", name)
        if name:
            facts.append({"fact": f"User's name is {name}", "category": "identity", "memory_key": "identity:name"})
            break
    return facts


def extract_facts(message: str):
    deterministic = _deterministic_facts(message)
    text = _chat(
        [{"role": "user", "content": EXTRACTION_PROMPT + message}],
        max_tokens=400,
    )
    llm_facts = []
    for item in _clean_facts(_json_array_from_text(text)):
        item["memory_key"] = item["memory_key"] or _infer_memory_key(item["fact"], item["category"])
        if _valid_extracted_fact(item, message):
            llm_facts.append(item)

    seen = set()
    merged = []
    for item in deterministic + llm_facts:
        key = ("memory_key", item["memory_key"]) if item.get("memory_key") else ("fact", item["fact"].lower(), item["category"])
        if key in seen:
            continue
        seen.add(key)
        merged.append(item)
    return merged


def _is_bot_info_question(message):
    return any(pattern.search(message) for pattern in BOT_INFO_PATTERNS)


def generate_reply(user_id, known_facts, history, user_message):
    if _is_bot_info_question(user_message):
        return BOT_INFO_REPLY

    system = (
        "Answer only what the user asked. Keep replies short: 1-2 sentences unless asked for detail. "
        "Do not give recommendations, tips, or extra follow-up unless asked. "
        "A private memory id exists but is not the user's name; never mention it. "
        "Do not claim a name for yourself. "
        "For personal questions, use only known facts; if unknown, say you don't know."
    )
    if known_facts:
        system += "\nKnown facts:\n" + "\n".join(f"- {f}" for f in known_facts)

    messages = [{"role": "system", "content": system}]
    messages += [{"role": t["role"], "content": t["content"]} for t in history]
    messages.append({"role": "user", "content": user_message})

    return _chat(messages, max_tokens=180)
