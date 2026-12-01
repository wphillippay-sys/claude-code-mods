#!/usr/bin/env python3
"""dispatch: send grunt work to Haiku, keep hard work on the main model.

Runs on every prompt (UserPromptSubmit). Scores the prompt; when it's clearly
simple, tells Claude to hand it to the `dispatch:quick` subagent, which
runs on Haiku. Hard or ambiguous prompts pass through untouched.

Override per prompt: start it with "!big" to force the main model, or "!quick"
to force Haiku. Config: ~/.claude/dispatch.json or .claude/dispatch.json

Standard library only. Python 3.9+.
"""
import json
import os
import re
import sys

DEFAULTS = {
    "enabled": True,
    "threshold": 2,          # score >= threshold routes to Haiku
    "max_chars": 400,        # long prompts are rarely grunt work
    "show_user": True,       # print a one-line notice when routing
}

SIMPLE = [
    (r"^\s*(where|which file|what file)\b", 2),
    (r"\b(find|locate|search for|grep|look up|list)\b", 2),
    (r"\b(run|rerun)\s+(the\s+)?(tests?|build|lint|linter|formatter|typecheck)\b", 3),
    (r"\b(typo|spelling|rename|reformat|format|bump (the )?version|add a comment|remove (the )?comment)\b", 2),
    (r"\b(summari[sz]e|tl;?dr|what does|what's in|show me|read)\b", 1),
    (r"\b(one|single|this) (line|file|function)\b", 1),
    (r"\b(quick|small|tiny|simple|just)\b", 1),
]

HARD = [
    (r"\b(design|architect|architecture|plan|strategy|approach|trade-?offs?)\b", 3),
    (r"\b(refactor|rewrite|migrate|overhaul|redesign|from scratch)\b", 3),
    (r"\b(debug|why (is|does|did|isn't|doesn't)|root cause|figure out|investigate|race condition|deadlock|leak)\b", 3),
    (r"\b(implement|build|create|add)\b.*\b(feature|system|service|api|endpoint|auth|integration)\b", 3),
    (r"\b(security|vulnerab|performance|optimi[sz]e|scal(e|ing))\b", 2),
    (r"\b(all|every|entire|whole|across)\b", 2),
    (r"\b(review|critique|improve|best way|should (i|we))\b", 2),
    (r"\b(it|that|this|the same|again|like before|what we)\b.{0,20}$", 1),  # leans on chat history
]


def load_config(cwd):
    cfg = dict(DEFAULTS)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    for path in (os.path.expanduser("~/.claude/dispatch.json"),
                 os.path.join(project, ".claude", "dispatch.json")):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg.update(data)
        except (OSError, ValueError):
            pass
    return cfg


def score(prompt):
    """Positive = simple, negative = hard. Returns (score, reasons)."""
    text = prompt.lower()
    s, why = 0, []
    for pat, w in SIMPLE:
        if re.search(pat, text):
            s += w
            why.append("+%d %s" % (w, pat))
    for pat, w in HARD:
        if re.search(pat, text):
            s -= w
            why.append("-%d %s" % (w, pat))
    return s, why


def route(prompt, cfg):
    """Returns 'quick', 'main', or None (no opinion)."""
    stripped = prompt.strip()
    if stripped.startswith("!big"):
        return "main"
    if stripped.startswith("!quick"):
        return "quick"
    if not cfg.get("enabled", True):
        return None
    if not stripped or stripped.startswith("/"):
        return None  # slash commands and empty prompts are not ours
    if len(stripped) > int(cfg.get("max_chars", 400)):
        return None
    s, _ = score(stripped)
    return "quick" if s >= int(cfg.get("threshold", 2)) else None


QUICK_CONTEXT = (
    "dispatch: this request looks like simple, well-scoped work. Hand it to the "
    "`dispatch:quick` subagent (it runs on Haiku, far cheaper) with a precise one-paragraph "
    "brief, then relay its result in a line or two. Do it yourself instead only if the job "
    "clearly needs this conversation's history or real design judgment."
)
MAIN_CONTEXT = "dispatch: the user asked for the main model on this one (\"!big\"). Do it yourself; don't delegate to dispatch:quick."


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    try:
        cfg = load_config(payload.get("cwd"))
        decision = route(payload.get("prompt") or "", cfg)
    except Exception:
        return 0  # a router bug must never block a prompt
    if decision is None:
        return 0
    out = {"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": QUICK_CONTEXT if decision == "quick" else MAIN_CONTEXT,
    }}
    if decision == "quick" and cfg.get("show_user", True):
        out["systemMessage"] = "dispatch: sending this to Haiku (start a prompt with !big to keep it on your main model)"
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
