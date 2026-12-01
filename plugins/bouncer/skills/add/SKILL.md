---
name: add
description: Turn a plain-English rule into an enforced bouncer entry. Use when the user says "add a rule", "never do X again", "always block Y", or runs /bouncer:add. With no argument, make a rule from the mistake just made in this session.
argument-hint: "[the rule in plain English, e.g. 'never edit anything in /infra']"
---

# Add a hard rule

The user wants this enforced, not just remembered: $ARGUMENTS

If that is empty, the rule is "don't repeat the mistake that just happened". Look back over this session, name the mistake in one line, and confirm with the user that this is the rule they mean before writing it.

## 1. Pick the file

- Project rule (default): `$CLAUDE_PROJECT_DIR/.claude/bouncer.json`
- Personal rule for every project: `~/.claude/bouncer.json` — only if the user says "everywhere", "all projects", "always", or similar.

Create the file as `{"rules": []}` if it doesn't exist. Never drop existing rules when you rewrite it.

## 2. Write the rule

```json
{
  "name": "No edits to infra",
  "tool": "Edit|Write|MultiEdit",
  "path": "**/infra/**",
  "action": "block",
  "message": "Infra changes go through the ops team."
}
```

Fields (no comments allowed in the real file — it's strict JSON):

- `name`: short human name
- `tool`: optional regex on the tool name (`Bash`, `Edit|Write`, `Read`, `mcp__.*`)
- `match`: optional regex run on the command (Bash) or the file path (file tools)
- `path`: optional glob, or list of globs, on the file being touched; `**/` means any folder depth
- `unless`: optional regex; if it matches, the rule doesn't fire
- `action`: `block`, `ask` or `warn`
- `message`: what to do instead

Needs at least one of `match` or `path`. Pick the action from the user's wording:

- "never", "don't ever", "block" → `block` (call is refused)
- "check with me", "ask first", "needs approval" → `ask` (user gets a prompt)
- "prefer", "remind", "try to" → `warn` (call goes through, Claude gets told)

Regexes live inside JSON, so double every backslash. Make patterns tight enough to avoid false hits: anchor commands with `\b` or `^`, and prefer `path` globs over regexes for files.

## 3. Prove it works

Run the checker against one call that should hit and one that shouldn't:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bouncer.py" check Bash 'the command that should be caught'
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bouncer.py" check Edit path/that/should/pass.txt
```

If either result is wrong, fix the pattern and check again. Then tell the user in one line what's now enforced. The rule is live immediately; no restart needed.
