#!/usr/bin/env python3
"""bouncer: rules Claude Code can't talk its way around.

Reads rules from ~/.claude/bouncer.json (yours, every project) and
<project>/.claude/bouncer.json (this project), then:

  pretooluse    -> checks every tool call; blocks, asks, or warns
  sessionstart  -> tells Claude the rules up front so it doesn't try
  list          -> prints the active rules (used by /bouncer:list)
  check         -> dry-run a fake tool call from argv (for testing rules)

Standard library only. Python 3.9+.
"""
import json
import os
import re
import sys

ACTIONS = ("block", "ask", "warn")
FILE_TOOLS = ("Edit", "Write", "Read", "MultiEdit", "NotebookEdit")


# ---------------------------------------------------------------- loading

def rule_files(cwd):
    home = os.path.expanduser("~")
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    files = [("user", os.path.join(home, ".claude", "bouncer.json"))]
    proj_file = os.path.join(project, ".claude", "bouncer.json")
    if os.path.abspath(proj_file) != os.path.abspath(files[0][1]):
        files.append(("project", proj_file))
    return files


def load_rules(cwd):
    """Returns (rules, errors). Each rule gets a 'scope' key."""
    rules, errors = [], []
    for scope, path in rule_files(cwd):
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            errors.append("%s: can't read (%s)" % (path, e))
            continue
        items = data.get("rules") if isinstance(data, dict) else data
        if not isinstance(items, list):
            errors.append("%s: expected {\"rules\": [...]}" % path)
            continue
        for i, r in enumerate(items):
            problem = validate_rule(r)
            if problem:
                errors.append("%s rule #%d: %s" % (path, i + 1, problem))
                continue
            r = dict(r)
            r["scope"] = scope
            r.setdefault("action", "block")
            r.setdefault("name", "rule #%d" % (i + 1))
            rules.append(r)
    return rules, errors


def validate_rule(r):
    if not isinstance(r, dict):
        return "must be an object"
    if r.get("enabled") is False:
        return None
    action = r.get("action", "block")
    if action not in ACTIONS:
        return "action must be one of %s" % ", ".join(ACTIONS)
    if not any(k in r for k in ("match", "path")):
        return "needs a 'match' (regex) or 'path' (glob)"
    for key in ("tool", "match", "unless"):
        if key in r:
            try:
                re.compile(r[key])
            except re.error as e:
                return "bad regex in '%s': %s" % (key, e)
    return None


# ---------------------------------------------------------------- matching

def glob_to_regex(pattern):
    """Glob with ** support. '**/x' matches x at any depth, including root."""
    out, i, n = [], 0, len(pattern)
    while i < n:
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def subject_for(tool_name, tool_input):
    """The string a rule's 'match' regex runs against."""
    if not isinstance(tool_input, dict):
        return str(tool_input)
    if tool_name == "Bash" or "command" in tool_input:
        return str(tool_input.get("command", ""))
    for key in ("file_path", "notebook_path", "path", "url", "pattern"):
        if key in tool_input:
            return str(tool_input[key])
    return json.dumps(tool_input, sort_keys=True)


def file_path_for(tool_input):
    if isinstance(tool_input, dict):
        for key in ("file_path", "notebook_path", "path"):
            if tool_input.get(key):
                return str(tool_input[key])
    return None


def path_candidates(path, cwd):
    """Absolute path, path relative to the project, and basename."""
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    absolute = os.path.normpath(os.path.join(cwd or project, path))
    cands = [absolute.replace(os.sep, "/")]
    try:
        rel = os.path.relpath(absolute, project)
        if not rel.startswith(".."):
            cands.append(rel.replace(os.sep, "/"))
    except ValueError:
        pass
    cands.append(os.path.basename(absolute))
    return cands


def rule_hits(rule, tool_name, tool_input, cwd):
    if rule.get("enabled") is False:
        return False
    tool_pat = rule.get("tool")
    if tool_pat and not re.fullmatch(tool_pat, tool_name or ""):
        return False

    subject = subject_for(tool_name, tool_input)

    if "match" in rule and not re.search(rule["match"], subject):
        return False

    if "path" in rule:
        fp = file_path_for(tool_input)
        globs = rule["path"] if isinstance(rule["path"], list) else [rule["path"]]
        if fp is None:
            # Bash etc: does the command mention a matching file?
            words = re.findall(r"[^\s'\"<>|;&]+", subject)
            cands = []
            for w in words:
                cands.extend(path_candidates(w, cwd))
        else:
            cands = path_candidates(fp, cwd)
        if not any(glob_to_regex(g).match(c) for g in globs for c in cands):
            return False

    if "unless" in rule and re.search(rule["unless"], subject):
        return False
    return True


def evaluate(rules, tool_name, tool_input, cwd):
    """Returns (decision, hits). decision is block > ask > warn > None."""
    hits = [r for r in rules if rule_hits(r, tool_name, tool_input, cwd)]
    for level in ACTIONS:
        if any(r["action"] == level for r in hits):
            return level, hits
    return None, hits


def describe(rule):
    msg = rule.get("message") or ""
    return "[%s] %s%s" % (rule["action"].upper(), rule["name"],
                          (" - " + msg) if msg else "")


# ---------------------------------------------------------------- hooks

def emit(obj):
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def on_pretooluse(payload):
    cwd = payload.get("cwd") or os.getcwd()
    rules, errors = load_rules(cwd)
    tool_name = payload.get("tool_name", "")
    tool_input = payload.get("tool_input", {})
    decision, hits = evaluate(rules, tool_name, tool_input, cwd)

    out = {}
    if errors:
        out["systemMessage"] = "bouncer: some rules were skipped:\n" + "\n".join(errors)

    if decision is None:
        if out:
            emit(out)
        return 0

    lines = [describe(r) for r in hits]
    reason = "Blocked by bouncer:\n" + "\n".join(lines) if decision == "block" \
        else "bouncer:\n" + "\n".join(lines)

    hso = {"hookEventName": "PreToolUse"}
    if decision == "block":
        hso["permissionDecision"] = "deny"
        hso["permissionDecisionReason"] = reason + (
            "\nDo not retry this or work around it with a different command. "
            "Tell the user what you were trying to do and ask how to proceed.")
    elif decision == "ask":
        hso["permissionDecision"] = "ask"
        hso["permissionDecisionReason"] = reason
    else:  # warn: let the normal flow decide, but put the rule in front of Claude
        hso["additionalContext"] = reason + "\nThe call went through. Fix course if this was a mistake."
    out["hookSpecificOutput"] = hso
    emit(out)
    return 0


def summary_text(rules):
    if not rules:
        return ""
    lines = ["The user has set these hard rules (enforced by the bouncer plugin; "
             "blocked calls will fail, so don't attempt them):"]
    for r in rules:
        if r.get("enabled") is False:
            continue
        lines.append("- " + describe(r))
    return "\n".join(lines)


def on_sessionstart(payload):
    cwd = payload.get("cwd") or os.getcwd()
    rules, errors = load_rules(cwd)
    out = {}
    text = summary_text(rules)
    if text:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart",
                                     "additionalContext": text}
    if errors:
        out["systemMessage"] = "bouncer: some rules were skipped:\n" + "\n".join(errors)
    if out:
        emit(out)
    return 0


def cmd_list(cwd):
    rules, errors = load_rules(cwd)
    for scope, path in rule_files(cwd):
        print("%-8s %s%s" % (scope, path, "" if os.path.isfile(path) else "  (none yet)"))
    print()
    if not rules:
        print("No active rules.")
    for r in rules:
        print("%-8s %s" % (r["scope"], describe(r)))
    for e in errors:
        print("ERROR    " + e)
    return 1 if errors else 0


def cmd_check(argv, cwd):
    """bouncer.py check Bash 'git push --force'   |   check Edit .env"""
    if len(argv) < 2:
        print("usage: bouncer.py check <Tool> <command-or-path>")
        return 2
    tool, arg = argv[0], " ".join(argv[1:])
    tool_input = {"command": arg} if tool == "Bash" else {"file_path": arg}
    rules, errors = load_rules(cwd)
    decision, hits = evaluate(rules, tool, tool_input, cwd)
    print("decision: %s" % (decision or "allowed (no rule hit)"))
    for r in hits:
        print("  " + describe(r))
    for e in errors:
        print("ERROR " + e)
    return 0


def main(argv):
    mode = argv[1] if len(argv) > 1 else "pretooluse"
    if mode in ("list", "check"):
        cwd = os.getcwd()
        return cmd_list(cwd) if mode == "list" else cmd_check(argv[2:], cwd)
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    try:
        if mode == "sessionstart":
            return on_sessionstart(payload)
        return on_pretooluse(payload)
    except Exception as e:  # never break the user's session over a bug in here
        emit({"systemMessage": "bouncer crashed (%s: %s); rule not enforced for this call"
                               % (type(e).__name__, e)})
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
