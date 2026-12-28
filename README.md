# OwnAgent Demo
**Python 3.11+ · SQLite · Telegram · optional LLM routing**

A personal Telegram notebook that survives a restart. I isolated three decisions from my work on [OwnAgent](https://ownagent.dev/): who can use a tool, what a model may request and how to handle a replayed update.

```mermaid
flowchart LR
 A[Private update] --> B{Owner?}
 B -->|Yes| C[Command or model planner]
 B -->|No| D[Ignore]
 C --> E[Constrained tool]
 E --> F[(SQLite + cursor)]
 F --> G[Reply]
```

### Try it locally
From this directory, no dependencies or accounts required:
```sh
python3 agent.py
python3 -m unittest -v
```
The in-memory tour adds a note, retrieves it, creates a task and closes it. Example:
```text
/note Launch on Tuesday => Saved note #1: Launch on Tuesday
/find launch => #1 Launch on Tuesday
/todo Review copy => Saved todo #2: Review copy
/tasks => #2 Review copy
```

### Connect a dedicated test bot
Use a new Telegram bot with no webhook, existing workload or second poller. Inject TELEGRAM_TOKEN and OWNER_ID (your positive numeric Telegram ID) through a local secret manager. Run one instance per directory.
```sh
python3 agent.py --telegram
```
Send /help in a private chat. /tasks shows the oldest five open items. /find matches a substring in the latest five matching notes. /done ID and /forget CONFIRM are explicit commands only. Stop with Ctrl+C.

For natural language requests also supply OPENAI_API_KEY and set MODEL_ID to a Chat Completions model supporting JSON mode:
```sh
python3 agent.py --telegram --model "${MODEL_ID:?Set MODEL_ID}"
```
Try “Remember my train leaves at noon” then “Find my train note”. Only non-command input goes to the model. Provider requests may cost money. Use synthetic data. A model can add an incorrect note or task. Inspect the returned action.

### Failure boundaries
SQLite stores notes in plain text in notes.db. Use a private directory. The update cursor and mutation commit together. A failed reply can be lost, while a repeated update ID is ignored. A persistent provider failure can block polling. This single-owner example omits multi-worker locking, backups, semantic retrieval and delivery retries. Never reuse the same database with another bot.

AI-assisted standalone reconstruction. No customer data or deployment code.
