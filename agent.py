"""One private Telegram chat, one durable workspace. No arbitrary code execution."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import urllib.request
from urllib.error import URLError
import time

HELP = "/note text · /find words · /todo text · /tasks · /done ID · /forget · /help"
PROMPT = """You plan actions for a personal notebook. Return a JSON object with
exactly two fields: action and value (string). Use note to remember a fact,
find to look up words, todo to add work, tasks to list open work, or help
if unsure. For find choose a single useful substring. Never invent results.
Example: {"action":"find","value":"train"}"""


def post(url, data, key=None):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    request = urllib.request.Request(url, json.dumps(data).encode(), headers)
    with urllib.request.urlopen(request, timeout=40) as response:
        return json.load(response)


def plan(text, model=None):
    if text.startswith("/"):
        command, _, value = text.partition(" ")
        return command[1:], value.strip()
    if not model:
        return "help", ""
    data = post("https://api.openai.com/v1/chat/completions", {
        "model": model, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": PROMPT},
                     {"role": "user", "content": text}]
    }, os.environ["OPENAI_API_KEY"])
    obj = json.loads(data["choices"][0]["message"]["content"])
    allowed = ("note", "find", "todo", "tasks", "help")
    if (not isinstance(obj, dict) or set(obj) != {"action", "value"}
            or obj["action"] not in allowed or not isinstance(obj["value"], str)):
        return "help", ""
    return obj["action"], obj["value"].strip()


def connect(filename):
    db = sqlite3.connect(filename)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS items(
            id INTEGER PRIMARY KEY, owner INTEGER, kind TEXT, body TEXT, done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS cursor_state(id INTEGER PRIMARY KEY, next_id INTEGER);
    """)
    return db


def execute(db, owner, action, value):
    if len(value) > 400:
        return "Please use at most 400 characters."
    if action in ("note", "todo") and value:
        row = db.execute("INSERT INTO items(owner,kind,body) VALUES(?,?,?)",
                         (owner, action, value))
        return f"Saved {action} #{row.lastrowid}: {value}"
    if action == "find" and value:
        rows = db.execute("SELECT id,body FROM items WHERE owner=? AND kind='note' ORDER BY id DESC",
                          (owner,))
        matches = [(i, s) for i, s in rows if value.casefold() in s.casefold()]
        return listing(matches[:5])
    if action == "tasks":
        return listing(db.execute("SELECT id,body FROM items WHERE owner=? AND kind='todo' "
                                  "AND done=0 ORDER BY id LIMIT 5", (owner,)))
    if action == "done" and value.isascii() and value.isdigit() and len(value) <= 18:
        changed = db.execute("UPDATE items SET done=1 WHERE id=? AND owner=? "
                             "AND kind='todo' AND done=0", (int(value), owner))
        return "Done." if changed.rowcount else "No matching open task."
    if action == "forget":
        if value != "CONFIRM":
            return "To delete your notes and tasks, type /forget CONFIRM"
        db.execute("DELETE FROM items WHERE owner=?", (owner,))
        return "Cleared."
    return HELP


def listing(rows):
    return "\n".join(f"#{i} {body}" for i, body in rows) or "No matches."


def offset(db):
    row = db.execute("SELECT next_id FROM cursor_state WHERE id=1").fetchone()
    return row[0] if row else 0


def process(db, update, owner, model=None):
    """Persist the cursor with the mutation, before delivering the reply."""
    uid = update["update_id"]
    if uid < offset(db):
        return None
    msg = update.get("message", {})
    chat = msg.get("chat", {})
    permitted = (chat.get("type") == "private" and chat.get("id") == owner
                 and msg.get("from", {}).get("id") == owner)
    text = msg.get("text", "").strip()
    action = plan(text, model) if permitted and text else None
    with db:
        reply = execute(db, owner, *action) if action else None
        db.execute("INSERT OR REPLACE INTO cursor_state VALUES(1,?)", (uid + 1,))
    return reply


def telegram(db, owner, token, model):
    def call(method, **params):
        payload = post(f"https://api.telegram.org/bot{token}/{method}", params)
        if not payload["ok"]:
            raise ValueError("Telegram rejected request")
        return payload["result"]

    while True:
        try:
            for update in call("getUpdates", offset=offset(db), timeout=20,
                               allowed_updates=["message"]):
                reply = process(db, update, owner, model)
                if reply:
                    call("sendMessage", chat_id=owner, text=reply)
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, IndexError):
            print("Network or provider error. Check configuration. Retrying in 10s.")
            time.sleep(10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--telegram", action="store_true")
    parser.add_argument("--model", help="Enable natural language routing for Telegram")
    args = parser.parse_args()
    if not args.telegram:
        db = connect(":memory:")
        for command in ["/note Launch on Tuesday", "/find launch", "/todo Review copy",
                        "/tasks", "/done 2", "/tasks"]:
            print(command, "=>", execute(db, 1, *plan(command)))
        return
    if args.model and not os.getenv("OPENAI_API_KEY"):
        parser.error("Set OPENAI_API_KEY for model routing")
    os.umask(0o077)
    owner = int(os.environ["OWNER_ID"])
    if owner <= 0:
        parser.error("OWNER_ID must be positive")
    telegram(connect(Path("notes.db")), owner, os.environ["TELEGRAM_TOKEN"], args.model)


if __name__ == "__main__":
    main()
