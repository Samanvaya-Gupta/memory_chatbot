import hashlib
import re
import math

VOCAB_DIM = 512


def embed(text: str):
    """Hashed bag-of-words, L2-normalized. No external model, no API call.
    Good enough for short fact-sized strings; swap for real embeddings
    (sentence-transformers / an embeddings API) if you need deeper semantic match."""
    vec = [0.0] * VOCAB_DIM
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for tok in tokens:
        idx = int(hashlib.md5(tok.encode()).hexdigest(), 16) % VOCAB_DIM
        vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))
