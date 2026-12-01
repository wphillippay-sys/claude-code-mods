#!/usr/bin/env python3
"""burnrate: know what a Claude Code session costs before it surprises you.

Reads the session transcript Claude Code already writes, prices every model
call, and:

  prompt      (UserPromptSubmit) warns at budget thresholds, can block over
              budget, and makes Claude scope big requests before starting
  statusline  one-line spend readout for Claude Code's status line
  report      full breakdown by model (used by /burnrate:report)

Prices are API list prices. On a Pro/Max plan you don't pay per token, so read
the numbers as "what this would cost on the API" - still the best gauge of how
hard you're leaning on your limits.

Standard library only. Python 3.8+.
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PRICES_FILE = os.path.join(os.path.dirname(HERE), "prices.json")

DEFAULTS = {
    "session_budget_usd": 10.0,
    "warn_at": [0.5, 0.8, 1.0],
    "block_over_budget": False,
    "big_request_patterns": [
        r"\b(entire|whole|full)\s+(code ?base|repo|project|app)\b",
        r"\b(all|every)\s+(the\s+)?(files?|modules?|components?|tests?|pages?)\b",
        r"\b(refactor|rewrite|migrate|port|overhaul|redesign)\b",
        r"\bfrom scratch\b",
    ],
    "quiet": False,
}


# ---------------------------------------------------------------- config

def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load_config(cwd):
    cfg = dict(DEFAULTS)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or cwd or os.getcwd()
    for path in (os.path.expanduser("~/.claude/burnrate.json"),
                 os.path.join(project, ".claude", "burnrate.json")):
        data = load_json(path)
        if isinstance(data, dict):
            cfg.update(data)
    return cfg


def load_prices():
    data = load_json(PRICES_FILE) or {}
    return data.get("models", {}), data.get("default", "sonnet-5-5")


def price_for(model, prices, default_key):
    """Longest key that appears in the model id wins (opus-4-1 beats opus-4)."""
    model = (model or "").lower()
    best = None
    for key in prices:
        if key in model and (best is None or len(key) > len(best)):
            best = key
    return (best or default_key), prices.get(best or default_key, {})


# ---------------------------------------------------------------- transcript

def transcript_files(transcript_path):
    files = [transcript_path] if transcript_path and os.path.isfile(transcript_path) else []
    if transcript_path:
        base = os.path.splitext(transcript_path)[0]
        files += sorted(glob.glob(os.path.join(base, "subagents", "*.jsonl")))
    return files


def read_entries(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except ValueError:
                    continue
    except OSError:
        return


def is_human_prompt(entry):
    if entry.get("type") != "user" or entry.get("isMeta") or entry.get("isSidechain"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    if isinstance(content, list):
        return not any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content)
    return False


def call_cost(usage, rate):
    """Cost in USD for one model call. Rates are per million tokens."""
    if not rate:
        return 0.0
    inp = usage.get("input_tokens", 0) or 0
    read = usage.get("cache_read_input_tokens", 0) or 0
    write_total = usage.get("cache_creation_input_tokens", 0) or 0
    split = usage.get("cache_creation") or {}
    w1h = split.get("ephemeral_1h_input_tokens", 0) or 0
    w5m = split.get("ephemeral_5m_input_tokens", write_total - w1h) or 0
    out = usage.get("output_tokens", 0) or 0

    prompt_tokens = inp + read + write_total
    if "over_100k" in rate and prompt_tokens > 100_000:
        rate = rate["over_100k"]

    return (inp * rate.get("input", 0) + w5m * rate.get("cache_write_5m", 0)
            + w1h * rate.get("cache_write_1h", 0) + read * rate.get("cache_read", 0)
            + out * rate.get("output", 0)) / 1_000_000


def analyze(transcript_path):
    prices, default_key = load_prices()
    calls = {}       # message id -> (model, usage, turn index); last write wins
    turn = 0
    turn_ids = []
    last_context = 0
    last_model = ""
    anon = 0
    for path in transcript_files(transcript_path):
        main = path == transcript_path
        for e in read_entries(path):
            if main and is_human_prompt(e):
                turn += 1
            msg = e.get("message") or {}
            usage = msg.get("usage")
            if e.get("type") != "assistant" or not isinstance(usage, dict):
                continue
            mid = msg.get("id")
            if not mid:
                anon += 1
                mid = "anon-%d" % anon
            calls[mid] = (msg.get("model", ""), usage, turn)
            if main:
                last_model = msg.get("model", "") or last_model
                last_context = ((usage.get("input_tokens") or 0)
                                + (usage.get("cache_read_input_tokens") or 0)
                                + (usage.get("cache_creation_input_tokens") or 0))

    by_model, by_turn, total = {}, {}, 0.0
    for model, usage, t in calls.values():
        key, rate = price_for(model, prices, default_key)
        c = call_cost(usage, rate)
        total += c
        m = by_model.setdefault(key, {"calls": 0, "cost": 0.0, "out": 0})
        m["calls"] += 1
        m["cost"] += c
        m["out"] += usage.get("output_tokens", 0) or 0
        by_turn[t] = by_turn.get(t, 0.0) + c
    return {
        "total": total,
        "by_model": by_model,
        "turns": turn,
        "by_turn": by_turn,
        "last_turn": by_turn.get(turn, 0.0) if turn else 0.0,
        "context_tokens": last_context,
        "calls": len(calls),
        "model": last_model,
    }


def money(x):
    return "$%.2f" % x if x >= 0.995 or x == 0 else "$%.3f" % x


def ktok(n):
    return "%dk" % round(n / 1000) if n >= 1000 else str(n)


# ---------------------------------------------------------------- hooks

def state_path(session_id):
    d = os.environ.get("CLAUDE_PLUGIN_DATA") or os.path.expanduser("~/.claude/burnrate-state")
    os.makedirs(d, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", session_id or "unknown")
    return os.path.join(d, safe + ".json")


def on_prompt(payload):
    cwd = payload.get("cwd") or os.getcwd()
    cfg = load_config(cwd)
    stats = analyze(payload.get("transcript_path"))
    prompt = payload.get("prompt") or ""
    budget = float(cfg.get("session_budget_usd") or 0)
    out, user_lines, ctx_lines = {}, [], []

    # Budget thresholds: tell the user once per threshold per session.
    if budget > 0:
        spath = state_path(payload.get("session_id"))
        state = load_json(spath) or {}
        warned = set(state.get("warned", []))
        frac = stats["total"] / budget
        crossed = [t for t in sorted(cfg.get("warn_at") or []) if frac >= t and str(t) not in warned]
        if crossed:
            user_lines.append("burnrate: this session is at %s of your %s budget (%d%%)."
                              % (money(stats["total"]), money(budget), round(frac * 100)))
            warned.update(str(t) for t in crossed)
            try:
                with open(spath, "w") as f:
                    json.dump({"warned": sorted(warned)}, f)
            except OSError:
                pass
        if frac >= 1.0 and cfg.get("block_over_budget"):
            emit({"decision": "block",
                  "reason": "burnrate: session spend %s is over your %s budget. "
                            "Raise session_budget_usd in burnrate.json or start a new session."
                            % (money(stats["total"]), money(budget))})
            return 0

    # Big request: make Claude scope it and check in before burning tokens.
    pats = cfg.get("big_request_patterns") or []
    if any(re.search(p, prompt, re.I) for p in pats):
        prices, default_key = load_prices()
        model = stats["model"] or os.environ.get("ANTHROPIC_MODEL") or ""
        key, rate = price_for(model, prices, default_key) if model else (None, None)
        per_step = ""
        if rate and stats["context_tokens"]:
            per_step = (" Each tool call re-reads the current ~%s-token context, roughly %s per step "
                        "before any output." % (ktok(stats["context_tokens"]),
                                                money(stats["context_tokens"] * rate.get("cache_read", 0) / 1e6)))
        ctx_lines.append(
            "burnrate: this request looks large. Session spend so far: %s across %d turns "
            "(last turn %s).%s Before starting, give the user a two-line scope check: roughly how many "
            "files/steps, and a low-high cost range based on the numbers above. Then ask whether to "
            "go ahead, or offer a cheaper smaller first pass. Skip this if the user already said to "
            "just do it." % (money(stats["total"]), stats["turns"], money(stats["last_turn"]), per_step))

    if user_lines and not cfg.get("quiet"):
        out["systemMessage"] = "\n".join(user_lines)
    if ctx_lines:
        out["hookSpecificOutput"] = {"hookEventName": "UserPromptSubmit",
                                     "additionalContext": "\n".join(ctx_lines)}
    if out:
        emit(out)
    return 0


def emit(obj):
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def on_statusline(payload):
    stats = analyze(payload.get("transcript_path"))
    cfg = load_config(payload.get("cwd") or os.getcwd())
    budget = float(cfg.get("session_budget_usd") or 0)
    model = ((payload.get("model") or {}).get("display_name")) or ""
    parts = []
    if model:
        parts.append(model)
    spend = money(stats["total"])
    if budget > 0:
        spend += " / " + money(budget)
    parts.append(spend)
    parts.append("last turn " + money(stats["last_turn"]))
    if stats["context_tokens"]:
        parts.append("ctx " + ktok(stats["context_tokens"]))
    print(" · ".join(parts))
    return 0


def transcript_cwd(path):
    for i, e in enumerate(read_entries(path)):
        if e.get("cwd"):
            return e["cwd"]
        if i > 20:
            break
    return None


def find_transcript(arg):
    if arg and os.path.isfile(arg):
        return arg
    # Newest transcript that was recorded in this project folder.
    project = os.path.abspath(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    cands = glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl"))
    for path in sorted(cands, key=os.path.getmtime, reverse=True)[:200]:
        if os.path.abspath(transcript_cwd(path) or "") == project:
            return path
    return None


def cmd_report(argv):
    path = find_transcript(argv[0] if argv else None)
    if not path:
        print("No transcript found for this project.")
        return 1
    s = analyze(path)
    print("Session:  %s" % os.path.basename(path))
    print("Total:    %s  (%d turns, %d model calls, context now %s tokens)"
          % (money(s["total"]), s["turns"], s["calls"], ktok(s["context_tokens"])))
    print()
    for key, m in sorted(s["by_model"].items(), key=lambda kv: -kv[1]["cost"]):
        print("  %-12s %8s   %4d calls   %s output tokens"
              % (key, money(m["cost"]), m["calls"], ktok(m["out"])))
    priciest = sorted(((c, t) for t, c in s["by_turn"].items() if t), reverse=True)[:3]
    if priciest:
        print()
        print("Priciest turns: " + ", ".join("#%d %s" % (t, money(c)) for c, t in priciest))
    print()
    print("API list prices. On Pro/Max you aren't billed per token; treat this as load.")
    return 0


def main(argv):
    mode = argv[1] if len(argv) > 1 else "prompt"
    if mode == "report":
        return cmd_report(argv[2:])
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    try:
        if mode == "statusline":
            return on_statusline(payload)
        return on_prompt(payload)
    except Exception as e:  # a cost meter must never break the session
        if mode == "statusline":
            print("burnrate error")
        else:
            emit({"systemMessage": "burnrate hit an error (%s: %s)" % (type(e).__name__, e)})
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
