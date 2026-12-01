"""Run: python3 -m unittest discover tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "plugins", "bouncer", "scripts", "bouncer.py")
EXAMPLE = os.path.join(ROOT, "plugins", "bouncer", "examples", "bouncer.json")


def read_json(path):
    with open(path) as f:
        return json.load(f)


def write_json(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


class HardrulesTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.proj = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.proj, ".claude"))
        shutil.copy(EXAMPLE, os.path.join(self.proj, ".claude", "bouncer.json"))

    def tearDown(self):
        shutil.rmtree(self.home)
        shutil.rmtree(self.proj)

    def run_hook(self, payload, mode="pretooluse"):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=self.proj)
        payload.setdefault("cwd", self.proj)
        p = subprocess.run([sys.executable, SCRIPT, mode], input=json.dumps(payload),
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def decision(self, tool, **tool_input):
        out = self.run_hook({"tool_name": tool, "tool_input": tool_input})
        hso = out.get("hookSpecificOutput", {})
        if "permissionDecision" in hso:
            return hso["permissionDecision"]
        return "warn" if "additionalContext" in hso else None

    # --- commands
    def test_force_push_blocked(self):
        self.assertEqual(self.decision("Bash", command="git push --force origin main"), "deny")
        self.assertEqual(self.decision("Bash", command="git push -f"), "deny")

    def test_force_with_lease_allowed(self):
        self.assertIsNone(self.decision("Bash", command="git push --force-with-lease"))

    def test_normal_push_allowed(self):
        self.assertIsNone(self.decision("Bash", command="git push origin feature"))

    def test_npm_warns(self):
        self.assertEqual(self.decision("Bash", command="npm install left-pad"), "warn")
        self.assertIsNone(self.decision("Bash", command="pnpm install"))

    def test_rm_rf_asks(self):
        self.assertEqual(self.decision("Bash", command="rm -rf build"), "ask")
        self.assertEqual(self.decision("Bash", command="rm -fr build"), "ask")
        self.assertIsNone(self.decision("Bash", command="rm build/old.txt"))

    # --- files
    def test_env_blocked_at_any_depth(self):
        self.assertEqual(self.decision("Read", file_path=os.path.join(self.proj, ".env")), "deny")
        self.assertEqual(self.decision("Edit", file_path="apps/web/.env.local"), "deny")

    def test_env_example_allowed(self):
        self.assertIsNone(self.decision("Edit", file_path=".env.example"))

    def test_env_via_bash_blocked(self):
        self.assertEqual(self.decision("Bash", command="cat .env"), "deny")

    def test_migrations_ask(self):
        self.assertEqual(self.decision("Write", file_path="db/migrations/001_init.sql"), "ask")
        self.assertIsNone(self.decision("Read", file_path="db/migrations/001_init.sql"))

    def test_block_beats_ask(self):
        self.assertEqual(self.decision("Write", file_path="db/migrations/.env"), "deny")

    # --- config handling
    def test_no_rules_is_silent(self):
        os.remove(os.path.join(self.proj, ".claude", "bouncer.json"))
        self.assertEqual(self.run_hook({"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}}), {})

    def test_broken_json_surfaces_but_doesnt_crash(self):
        with open(os.path.join(self.proj, ".claude", "bouncer.json"), "w") as f:
            f.write("{ nope")
        out = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "ls"}})
        self.assertIn("skipped", out["systemMessage"])

    def test_bad_rule_skipped_good_rules_still_enforced(self):
        path = os.path.join(self.proj, ".claude", "bouncer.json")
        data = read_json(path)
        data["rules"].insert(0, {"name": "broken", "match": "([", "action": "block"})
        write_json(path, data)
        out = self.run_hook({"tool_name": "Bash", "tool_input": {"command": "git push --force"}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("bad regex", out["systemMessage"])

    def test_user_rules_merge_with_project(self):
        os.makedirs(os.path.join(self.home, ".claude"))
        with open(os.path.join(self.home, ".claude", "bouncer.json"), "w") as f:
            json.dump({"rules": [{"name": "No curl", "tool": "Bash", "match": "\\bcurl\\b"}]}, f)
        self.assertEqual(self.decision("Bash", command="curl example.com"), "deny")
        self.assertEqual(self.decision("Bash", command="git push --force"), "deny")

    def test_disabled_rule_ignored(self):
        path = os.path.join(self.proj, ".claude", "bouncer.json")
        data = read_json(path)
        data["rules"][0]["enabled"] = False
        write_json(path, data)
        self.assertIsNone(self.decision("Bash", command="git push --force"))

    def test_sessionstart_briefs_claude(self):
        out = self.run_hook({}, mode="sessionstart")
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("No force pushes", ctx)

    def test_garbage_stdin_doesnt_crash(self):
        env = dict(os.environ, HOME=self.home, CLAUDE_PROJECT_DIR=self.proj)
        p = subprocess.run([sys.executable, SCRIPT, "pretooluse"], input="not json",
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
