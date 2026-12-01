import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTER = os.path.join(ROOT, "plugins", "dispatch", "scripts", "dispatch.py")
TLDR = os.path.join(ROOT, "plugins", "nutshell", "scripts", "nutshell.py")


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.home = os.path.join(self.dir, "home")
        self.proj = os.path.join(self.dir, "proj")
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.proj, ".claude"))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_script(self, script, payload):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=self.proj)
        payload.setdefault("cwd", self.proj)
        p = subprocess.run([sys.executable, script], input=json.dumps(payload),
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def config(self, name, **kw):
        with open(os.path.join(self.proj, ".claude", name), "w") as f:
            json.dump(kw, f)


class RouterTest(Base):
    def routes(self, prompt):
        out = self.run_script(ROUTER, {"prompt": prompt})
        ctx = out.get("hookSpecificOutput", {}).get("additionalContext", "")
        if "Hand it to" in ctx:
            return "quick"
        if "main model" in ctx:
            return "main"
        return None

    def test_simple_prompts_go_to_haiku(self):
        for p in ["where is the login handler defined?",
                  "run the tests and tell me what fails",
                  "fix the typo in README",
                  "rename getUser to fetchUser in api.ts"]:
            with self.subTest(p=p):
                self.assertEqual(self.routes(p), "quick")

    def test_hard_prompts_stay(self):
        for p in ["design a caching layer for the API",
                  "refactor the auth module to use sessions",
                  "why does the build fail on CI but not locally?",
                  "implement a feature for exporting reports to PDF",
                  "review this PR for security issues"]:
            with self.subTest(p=p):
                self.assertIsNone(self.routes(p))

    def test_mixed_signals_stay_on_main(self):
        self.assertIsNone(self.routes("find and fix the race condition in the worker"))

    def test_long_prompt_never_routed(self):
        self.assertIsNone(self.routes("find the file " + "x " * 300))

    def test_overrides(self):
        self.assertEqual(self.routes("!big where is the config"), "main")
        self.assertEqual(self.routes("!quick design the whole thing"), "quick")

    def test_slash_commands_ignored(self):
        self.assertIsNone(self.routes("/run tests"))

    def test_disabled(self):
        self.config("dispatch.json", enabled=False)
        self.assertIsNone(self.routes("run the tests"))
        self.assertEqual(self.routes("!quick run the tests"), "quick")

    def test_user_notice_and_quiet(self):
        out = self.run_script(ROUTER, {"prompt": "run the tests"})
        self.assertIn("Haiku", out["systemMessage"])
        self.config("dispatch.json", show_user=False)
        out = self.run_script(ROUTER, {"prompt": "run the tests"})
        self.assertNotIn("systemMessage", out)

    def test_haiku_agent_exists(self):
        with open(os.path.join(ROOT, "plugins", "dispatch", "agents", "quick.md")) as f:
            agent = f.read()
        self.assertIn("model: haiku", agent)


class TldrTest(Base):
    def nudge(self, text, **extra):
        payload = {"last_assistant_message": text, "stop_hook_active": False}
        payload.update(extra)
        out = self.run_script(TLDR, payload)
        return out.get("hookSpecificOutput", {}).get("additionalContext")

    def test_long_reply_gets_nudged(self):
        ctx = self.nudge("word " * 400)
        self.assertIn("TL;DR", ctx)
        self.assertIn("400 words", ctx)

    def test_short_reply_left_alone(self):
        self.assertIsNone(self.nudge("Done. Tests pass."))

    def test_existing_tldr_left_alone(self):
        self.assertIsNone(self.nudge("word " * 400 + "\n\n**TL;DR:** it works"))
        self.assertIsNone(self.nudge("TLDR: fine\n" + "word " * 400))

    def test_never_loops(self):
        self.assertIsNone(self.nudge("word " * 400, stop_hook_active=True))

    def test_code_blocks_dont_count(self):
        reply = "Here you go:\n```python\n" + "x = 1\n" * 500 + "```\nDone."
        self.assertIsNone(self.nudge(reply))

    def test_threshold_config(self):
        self.config("nutshell.json", min_words=20)
        self.assertIsNotNone(self.nudge("word " * 30))

    def test_falls_back_to_transcript(self):
        t = os.path.join(self.dir, "t.jsonl")
        with open(t, "w") as f:
            f.write(json.dumps({"type": "user", "message": {"content": "go"}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": {}}]}}) + "\n")
            f.write(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "content": "ok"}]}}) + "\n")
            f.write(json.dumps({"type": "assistant", "message": {"content": [
                {"type": "text", "text": "word " * 300}]}}) + "\n")
        out = self.run_script(TLDR, {"transcript_path": t})
        self.assertIn("300 words", out["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main()
