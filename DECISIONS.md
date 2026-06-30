# Decisions

## What Counts As Memory

I treat memory as durable user facts that are likely to matter across future conversations: identity, preferences, goals, constraints, relationships, location, education, work, and ongoing projects. I ignore greetings, one-off questions, temporary requests, assistant-directed instructions, and anything inferred only from the memory id or chat handle. The rule is: store it only if it is about the user and would still be useful weeks later.

## Extraction Timing And Cost

For each user message, the bot first generates the reply, then runs extraction on the user's message and stores any durable facts it finds. That means the common user-visible answer path is one LLM call, and memory extraction is a second LLM call after the reply. Deterministic facts like name and age are also extracted locally with regex, which costs basically nothing and makes common identity memory more reliable.

## Step 5: Job Change Storage

When the user says they changed jobs, extraction should produce a work identity fact with the `identity:work` memory key. `remember()` embeds the new fact, finds active memories for the same user, and checks whether any active fact has the same memory key. If an older active work fact exists, the new row is inserted and the old row is marked `superseded_by` the new row, so the old job remains in the database for audit but is excluded from future retrieval.

## Retrieval

For a new message, retrieval first checks whether the query maps to a stable memory slot such as `identity:name`, `identity:age`, `identity:location`, `identity:education`, or `identity:work`. If it does, the matching active slot is returned directly instead of relying on word overlap. Otherwise, the query is embedded with the same small hashed bag-of-words embedding as stored facts, cosine similarity is computed across that user's active memories, and the top matches above a threshold are returned; at this scale, a simple per-user SQLite scan is easy to inspect and fast enough.

## Scaling To 100k Users

The first thing to break would be quality and cost around extraction plus brute-force retrieval as memory counts grow. SQLite scans are fine for a small demo, but 100k users over a year needs a real vector/indexed store, background extraction jobs, stricter schemas for high-value slots, better conflict handling, observability for bad memories, and probably summarization or aging policies so each user does not accumulate endless low-value facts. I would keep the slot-key idea for facts like age/name/work, but move embeddings to a production model and retrieval to something like pgvector or a dedicated vector database.
