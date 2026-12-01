#!/usr/bin/env python3
"""nutshell: no more scrolling through walls of text.

Runs when Claude finishes a reply (Stop hook). If the final reply is long and
has no TL;DR, nudges Claude once to add a 1-3 line TL;DR at the bottom.
Short replies, and replies that already have one, are left alone.

Config: ~/.claude/nutshell.json or .claude/nutshell.json
  {"min_words": 250, "max_lines": 3, "enabled": true}

Standard library only. Python 3.9+.
"""
import json
import os
import re
import sys

DEFAULTS = {"enabled": True, "min_words": 250, "max_lines": 3}
HAS_TLDR = re.compile(r"(?im)^\W*(tl;?\s?dr|bottom line|short version|in a nutshell)\b")
CODE_BLOCK = re.compile(r"```.*?```", re.S)


def load_config(cwd):
    cfg = dict(DEFAULTS)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    for path in (os.path.expanduser("~/.claude/nutshell.json"),
                 os.path.join(project, ".claude", "nutshell.json")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except (OSError, ValueError):
            pass
    return cfg


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content
                         if isinstance(c, dict) and c.get("type") == "text")
    return ""


def last_reply(transcript_path):
    """Text Claude wrote after its last tool call in the current turn."""
    entries = []
    try:
        with open(transcript_path, "r", encoding="utf-8") as f:
            for line in f:
                try:
                    entries.append(json.loads(line))
                except ValueError:
                    continue
    except (OSError, TypeError):
        return ""
    parts = []
    for e in reversed(entries):
        if e.get("isSidechain"):
            continue
        msg = e.get("message") or {}
        if e.get("type") == "assistant":
            content = msg.get("content")
            if isinstance(content, list) and any(
                    isinstance(c, dict) and c.get("type") == "tool_use" for c in content):
                break  # stop at the last tool call: what follows it is the final reply
            parts.append(text_of(content))
        elif e.get("type") == "user":
            break
    return "\n".join(reversed([p for p in parts if p]))


def word_count(text):
    return len(re.findall(r"\b\w+\b", CODE_BLOCK.sub(" ", text)))


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    try:
        if payload.get("stop_hook_active"):
            return 0  # we already sent Claude back once; never loop
        cfg = load_config(payload.get("cwd"))
        if not cfg.get("enabled", True):
            return 0
        reply = payload.get("last_assistant_message")
        if not isinstance(reply, str) or not reply:
            reply = last_reply(payload.get("transcript_path"))
        words = word_count(reply)
        if words < int(cfg.get("min_words", 250)) or HAS_TLDR.search(reply):
            return 0
    except Exception:
        return 0
    n = int(cfg.get("max_lines", 3))
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "Stop",
        "additionalContext": ("nutshell: your reply was %d words. Add only a TL;DR now: a line starting "
                   "'**TL;DR:**' followed by at most %d short lines with the outcome and anything "
                   "the user must do. Don't repeat or rewrite the reply." % (words, n)),
    }}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
