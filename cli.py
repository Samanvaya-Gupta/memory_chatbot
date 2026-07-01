import db
import memory_engine
import llm_client


def print_help(user_id):
    print("Commands:")
    print("  /exit              quit")
    print(f"  /reset             clear memory and chat history for '{user_id}'")
    print("  /reset <id>        clear memory and chat history for a specific memory id")
    print("  /reset-all         clear memory and chat history for everyone")
    print("  /reset all         same as /reset-all")
    print("  /help              show this help\n")


def main():
    db.init_db()
    try:
        user_id = input("Enter memory id: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nExiting.")
        print("No input received. Run this in a terminal with: python3 cli.py")
        return

    if not user_id:
        print("memory id required.")
        return
    print(f"LLM: {llm_client.provider_status()}")
    print(f"-- chatting with memory id '{user_id}'. Type /help for commands. --\n")

    while True:
        try:
            msg = input(f"[{user_id}] You: ").strip()
        except EOFError:
            print("\nNo more input. Exiting.")
            break
        except KeyboardInterrupt:
            print("\nExiting.")
            break

        if msg in ("/exit", "/quit"):
            break
        if msg == "/help":
            print_help(user_id)
            continue
        if msg == "/reset":
            db.clear_user(user_id)
            print(f"Cleared memory and chat history for '{user_id}'.\n")
            continue
        if msg in ("/reset-all", "/reset all"):
            confirm = input("Type RESET ALL to clear memory for everyone: ").strip()
            if confirm == "RESET ALL":
                db.clear_all()
                print("Cleared memory and chat history for everyone.\n")
            else:
                print("Reset all cancelled.\n")
            continue
        if msg.startswith("/reset "):
            target_id = msg.removeprefix("/reset ").strip()
            if not target_id:
                print("Usage: /reset <memory id>\n")
                continue
            db.clear_user(target_id)
            print(f"Cleared memory and chat history for '{target_id}'.\n")
            continue
        if not msg:
            continue

        db.log_turn(user_id, "user", msg)

        # 1. retrieve relevant memory for this user, scoped to this query
        facts = memory_engine.retrieve(user_id, msg)

        # 2. recent raw conversation for short-term context (excludes the turn we just logged)
        history_rows = db.recent_turns(user_id, limit=10)[:-1]
        history = [{"role": r["role"], "content": r["content"]} for r in history_rows]

        # 3. respond
        try:
            reply = llm_client.generate_reply(user_id, facts, history, msg)
        except RuntimeError as exc:
            print(f"LLM error: {exc}")
            print("If you are using local Mistral, open Ollama first or run: ollama serve")
            continue

        print(f"Bot: {reply}\n")
        db.log_turn(user_id, "assistant", reply)

        # 4. extract + persist any new durable facts from what the user just said
        try:
            extracted = llm_client.extract_facts(msg)
        except RuntimeError as exc:
            print(f"Memory extraction skipped: {exc}")
            continue

        for item in extracted:
            fact, category = item.get("fact"), item.get("category", "other")
            if fact:
                status, _ = memory_engine.remember(user_id, fact, category, item.get("memory_key"))
                if status in ("new", "updated"):
                    print(f"  [memory {status}: {fact}]")


if __name__ == "__main__":
    main()
