# Per-User Memory Chatbot

A small CLI chatbot that remembers durable facts per user. It stores memories in SQLite, retrieves only memories for the active memory id, and uses either a local Ollama model or the Mistral API for generation.

The project is intentionally lightweight: no vector database, no framework, and no external embedding dependency. It is meant to show the full memory loop clearly.

## Important: API Key Safety

Do not commit your Mistral API key to GitHub. This CLI runs on the user's machine, so any key shipped with the code can be read by anyone who downloads the repo.

For public GitHub use, choose one of these options:

- Recommended: use local Ollama. No API key is needed.
- Let each user provide their own `MISTRAL_API_KEY` in `.env`.
- If you want users to use your paid API key, host a small backend/proxy that keeps the key on your server, then make this CLI call that server. Do not put your key in this repo.

## Features

- Per-user memory isolation with a `memory id`
- Local-first LLM support through Ollama (`mistral:latest` by default)
- Optional cloud Mistral API support
- Durable fact extraction after each user message
- Structured memory slots for common identity facts such as name, age, location, education, and work
- Superseding logic for changed facts, so newer age/work/name values replace older active ones
- SQLite persistence in `memory.db`
- Short, direct chatbot replies
- Fixed bot-info response for questions like "who are you?"
- Reset commands for one memory id or all stored memories

## Quick Start

Install and run Ollama, then make sure the local Mistral model is available:

```bash
unset LLM_PROVIDER
ollama pull mistral
ollama list
```

Run the chatbot:

```bash
python3 cli.py
```

Example session:

```text
Enter memory id: demo
LLM: ollama local (mistral:latest at http://localhost:11434)
-- chatting with memory id 'demo'. Type /help for commands. --

[demo] You: my name is Saanch and I am 19 years old
Bot: Nice to meet you, Saanch.

[demo] You: what is my age?
Bot: You are 19 years old.
```

Use `/exit` to quit and `/help` to see commands.

## Chat Commands

| Command | Description |
| --- | --- |
| `/help` | Show available commands. |
| `/exit` or `/quit` | Quit the chatbot. |
| `/reset` | Clear memory and chat history for the current memory id. |
| `/reset <memory id>` | Clear memory and chat history for a specific person/memory id. |
| `/reset-all` or `/reset all` | Clear memory and chat history for everyone. Requires typing `RESET ALL` to confirm. |

## Cloud Mistral Mode

Local Ollama is the default. To use the Mistral API instead, each user should provide their own API key.

Install the dependency:

```bash
pip install -r requirements.txt
```

Create a private `.env` file:

```bash
cp .env.example .env
```

Edit `.env` and set:

```env
LLM_PROVIDER=mistral
MISTRAL_API_KEY=paste_your_mistral_api_key_here
MISTRAL_MODEL=mistral-small-latest
```

Then run:

```bash
python3 cli.py
```

You can also set the same values directly in the terminal instead of `.env`:

```bash
export MISTRAL_API_KEY=paste_your_mistral_api_key_here
export LLM_PROVIDER=mistral
python3 cli.py
```

Keep your real `.env` private; it is ignored by git.

Do not commit this:

```env
LLM_PROVIDER=mistral
MISTRAL_API_KEY=do_not_commit_your_real_key
```

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `auto` | Use `ollama` locally. Set to `mistral` for cloud Mistral. |
| `OLLAMA_MODEL` | `mistral:latest` | Local Ollama chat model. |
| `OLLAMA_URL` | `http://localhost:11434` | Ollama server URL. |
| `MISTRAL_MODEL` | `mistral-small-latest` | Cloud Mistral model. |
| `MISTRAL_API_KEY` | unset | Required only for cloud Mistral mode. |
| `MEMORY_DB_PATH` | `memory.db` beside the code | Optional custom SQLite path. |

## How It Works

```text
user message
  -> log raw user turn
  -> retrieve relevant active memories for this memory id
  -> generate a short reply with retrieved facts
  -> log assistant reply
  -> extract durable facts from the user message
  -> deduplicate, supersede, or insert memories
```

The memory id is only a storage key. It is not treated as the user's name.

## Memory Rules

The bot stores facts that are likely to remain useful across future conversations: identity, preferences, goals, constraints, relationships, location, education, work, and ongoing projects. It ignores greetings, one-off requests, temporary context, and facts inferred only from the memory id or chat handle.

Common identity memories get stable slot keys:

- `identity:name`
- `identity:age`
- `identity:location`
- `identity:education`
- `identity:work`

When a new fact has the same slot key as an existing active fact, the old fact is marked as superseded and excluded from future retrieval. This keeps updates like `Age: 19` to `Age: 20` clean.

## Bot Information Reply

For bot-information questions such as "who are you?" or "what is your name?", the chatbot returns exactly:

```text
Hello Sammi, I am a model designed to help with information and tasks. How can I assist you today?
```

## Retrieval

Retrieval first checks slot keys. For example, `what is my age?` directly retrieves `identity:age` instead of relying on word overlap.

If there is no direct slot match, the system falls back to a simple hashed bag-of-words embedding and cosine similarity over that memory id's active facts. This is good enough for a small demo and easy to inspect.

## Project Structure

```text
cli.py             CLI chat loop
llm_client.py      Ollama/Mistral client, prompts, fact extraction, .env loading
memory_engine.py   memory deduplication, superseding, slot retrieval, cosine retrieval
db.py              SQLite schema and persistence helpers
embedding.py       small deterministic hashed bag-of-words embeddings
DECISIONS.md       design decision notes
requirements.txt   optional cloud Mistral dependency
```

## Troubleshooting

If `ollama serve` says `address already in use`, Ollama is already running. Start the chatbot with:

```bash
python3 cli.py
```

If the bot accidentally uses cloud Mistral, unset the provider:

```bash
unset LLM_PROVIDER
python3 cli.py
```

If memory looks wrong for a test user, clear that memory id inside the chat:

```text
/reset
```

## Design Notes

See [DECISIONS.md](DECISIONS.md) for the short rationale behind memory selection, extraction timing, job-change handling, retrieval, and scaling limits.
