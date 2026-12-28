import tempfile
import unittest
from unittest.mock import patch
import agent


def event(text, uid=1, sender=7, kind="private"):
    return {"update_id": uid, "message": {"chat": {"type": kind, "id": 7},
            "from": {"id": sender}, "text": text}}


class Tests(unittest.TestCase):
    def setUp(self):
        self.db = agent.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_isolation(self):
        agent.execute(self.db, 1, "note", "Привет")
        self.assertIn("Привет", agent.execute(self.db, 1, "find", "ПРИВЕТ"))
        self.assertEqual(agent.execute(self.db, 2, "find", "Привет"), "No matches.")

    def test_restart_and_replay(self):
        with tempfile.TemporaryDirectory() as root:
            db = agent.connect(root+"/test.db")
            agent.process(db, event("/todo call"), 7)
            db.close()
            db = agent.connect(root+"/test.db")
            self.assertIsNone(agent.process(db, event("/todo call"), 7))
            self.assertEqual(agent.process(db, event("/tasks", 2), 7), "#1 call")
            db.close()

    @patch("agent.post")
    def test_exclude_before_model(self, post):
        agent.process(self.db, event("test", sender=8), 7, "demo")
        agent.process(self.db, event("test", 2, kind="group"), 7, "demo")
        post.assert_not_called()

    def test_confirm(self):
        agent.execute(self.db, 7, "todo", "review")
        agent.execute(self.db, 7, "forget", "")
        self.assertIn("review", agent.execute(self.db, 7, "tasks", ""))
        agent.execute(self.db, 7, "forget", "CONFIRM")
        self.assertEqual(agent.execute(self.db, 7, "tasks", ""), "No matches.")

    @patch.dict("os.environ", OPENAI_API_KEY="fixture")
    @patch("agent.post")
    def test_planner(self, post):
        for action, expected in [("forget", "help"), ("todo", "todo"), ("done", "help")]:
            obj = agent.json.dumps(dict(action=action, value="CONFIRM"))
            post.return_value = {"choices": [{"message": {"content": obj}}]}
            self.assertEqual(agent.plan("example", "demo")[0], expected)
        self.assertEqual(agent.plan("/tasks", "demo")[0], "tasks")
        self.assertEqual(post.call_count, 3)

    def test_done(self):
        agent.execute(self.db, 7, "todo", "work")
        for user, expected in [(8, False), (7, True), (7, False)]:
            self.assertEqual(agent.execute(self.db, user, "done", "1") == "Done.", expected)
