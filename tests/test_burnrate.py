import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "plugins", "burnrate", "scripts", "burnrate.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import burnrate  # noqa: E402


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def tool_result():
    return {"type": "user", "message": {"role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}


def assistant(mid, model="claude-sonnet-5-5", inp=0, read=0, write=0, out=0):
    return {"type": "assistant", "message": {"id": mid, "model": model, "usage": {
        "input_tokens": inp, "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write, "output_tokens": out}}}


class CostcheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.home = os.path.join(self.dir, "home")
        self.proj = os.path.join(self.dir, "proj")
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.proj, ".claude"))
        self.transcript = os.path.join(self.dir, "session.jsonl")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write_transcript(self, entries):
        with open(self.transcript, "w") as f:
            for e in entries:
                f.write(json.dumps(e) + "\n")

    def config(self, **kw):
        with open(os.path.join(self.proj, ".claude", "burnrate.json"), "w") as f:
            json.dump(kw, f)

    def hook(self, prompt, mode="prompt", session="s1"):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=self.proj,
                   CLAUDE_PLUGIN_DATA=os.path.join(self.dir, "data"))
        payload = {"session_id": session, "transcript_path": self.transcript,
                   "cwd": self.proj, "prompt": prompt, "model": {"display_name": "Sonnet 5.5"}}
        p = subprocess.run([sys.executable, SCRIPT, mode], input=json.dumps(payload),
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        if mode == "statusline":
            return p.stdout.strip()
        return json.loads(p.stdout) if p.stdout.strip() else {}

    # --- pricing math
    def test_sonnet_call_cost(self):
        rate = burnrate.load_prices()[0]["sonnet-5-5"]
        usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
        self.assertAlmostEqual(burnrate.call_cost(usage, rate), 12.0)

    def test_cache_read_is_cheap(self):
        rate = burnrate.load_prices()[0]["sonnet-5-5"]
        self.assertAlmostEqual(burnrate.call_cost({"cache_read_input_tokens": 1_000_000}, rate), 0.10)

    def test_haiku_long_prompt_tier(self):
        rate = burnrate.load_prices()[0]["haiku-5-5"]
        short = burnrate.call_cost({"input_tokens": 100_000}, rate)
        long_ = burnrate.call_cost({"input_tokens": 200_000}, rate)
        self.assertAlmostEqual(short, 0.01)
        self.assertAlmostEqual(long_, 0.10)

    def test_longest_model_key_wins(self):
        prices, d = burnrate.load_prices()
        self.assertEqual(burnrate.price_for("claude-opus-4-1-20250805", prices, d)[0], "opus-4-1")
        self.assertEqual(burnrate.price_for("claude-opus-4-20250514", prices, d)[0], "opus-4")
        self.assertEqual(burnrate.price_for("claude-fable-5-2", prices, d)[0], "fable-5-2")
        self.assertEqual(burnrate.price_for("mystery-model", prices, d)[0], "sonnet-5-5")

    # --- transcript parsing
    def test_streamed_duplicates_counted_once_and_turns_counted(self):
        self.write_transcript([
            user("hi"),
            assistant("m1", out=10), assistant("m1", out=1000),  # same message, streamed
            tool_result(),
            assistant("m2", out=1000),
            user("again"),
            assistant("m3", out=1000),
        ])
        s = burnrate.analyze(self.transcript)
        self.assertEqual(s["calls"], 3)
        self.assertEqual(s["turns"], 2)
        self.assertAlmostEqual(s["total"], 0.03)
        self.assertAlmostEqual(s["last_turn"], 0.01)

    def test_subagent_transcripts_included(self):
        self.write_transcript([user("go"), assistant("m1", out=1000)])
        sub = os.path.join(self.dir, "session", "subagents")
        os.makedirs(sub)
        with open(os.path.join(sub, "agent-1.jsonl"), "w") as f:
            f.write(json.dumps(assistant("s1", model="claude-haiku-5-5", out=1_000_000)) + "\n")
        s = burnrate.analyze(self.transcript)
        self.assertAlmostEqual(s["total"], 0.01 + 0.50)
        self.assertIn("haiku-5-5", s["by_model"])

    def test_missing_transcript_is_zero(self):
        self.assertEqual(burnrate.analyze("/nope.jsonl")["total"], 0)

    # --- hook behaviour
    def test_quiet_when_cheap_and_small(self):
        self.write_transcript([user("hi"), assistant("m1", out=100)])
        self.assertEqual(self.hook("fix the typo in the header"), {})

    def test_budget_warning_fires_once(self):
        self.config(session_budget_usd=1.0)
        self.write_transcript([user("hi"), assistant("m1", out=60_000)])  # $0.60
        out = self.hook("next thing")
        self.assertIn("60%", out["systemMessage"])
        self.assertEqual(self.hook("and another"), {})  # already warned at 50%

    def test_block_over_budget(self):
        self.config(session_budget_usd=0.5, block_over_budget=True)
        self.write_transcript([user("hi"), assistant("m1", out=60_000)])
        out = self.hook("keep going")
        self.assertEqual(out["decision"], "block")

    def test_over_budget_not_blocked_by_default(self):
        self.config(session_budget_usd=0.5)
        self.write_transcript([user("hi"), assistant("m1", out=60_000)])
        self.assertNotIn("decision", self.hook("keep going"))

    def test_big_request_gets_scope_check(self):
        self.write_transcript([user("hi"), assistant("m1", read=80_000, out=500)])
        out = self.hook("refactor the entire codebase to typescript")
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("scope check", ctx)
        self.assertIn("80k", ctx)

    def test_statusline(self):
        self.config(session_budget_usd=5)
        self.write_transcript([user("hi"), assistant("m1", read=40_000, out=1000)])
        line = self.hook("", mode="statusline")
        self.assertIn("Sonnet 5.5", line)
        self.assertIn("/ $5.00", line)
        self.assertIn("ctx 40k", line)


if __name__ == "__main__":
    unittest.main()
