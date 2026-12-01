# bouncer

**Rules Claude can't talk its way around.**

Telling Claude "never force push" in a prompt or a CLAUDE.md works until it doesn't. `bouncer` puts the rule in a file and checks it on every single tool call, before the call runs. A matching call is blocked, sent to you for approval, or flagged back to Claude — your pick, per rule.

```
> push the fix

● Bash(git push --force origin main)
  ⎿  Blocked by bouncer:
     [BLOCK] No force pushes - Use --force-with-lease, or open a PR.
```

## Install

```bash
claude plugin marketplace add wphillippay-sys/claude-code-mods
claude plugin install bouncer@wilder-mods
```

Needs `python3` (preinstalled on macOS and most Linux).

## Add a rule

The easy way, inside Claude Code:

```
/bouncer:add never touch anything in the infra folder
```

Claude writes the rule, tests it against a call that should be caught and one that shouldn't, and tells you it's live. Run `/bouncer:add` with nothing after it right after Claude screws something up, and it turns *that mistake* into a rule.

`/bouncer:list` shows everything that's enforced.

## The rules file

Project rules live in `.claude/bouncer.json` (commit it, your whole team gets them). Personal rules for every project live in `~/.claude/bouncer.json`. Both load together.

```json
{
  "rules": [
    {
      "name": "No force pushes",
      "tool": "Bash",
      "match": "git\\s+push\\b.*(--force\\b|\\s-f\\b)",
      "unless": "--force-with-lease",
      "action": "block",
      "message": "Use --force-with-lease, or open a PR."
    },
    {
      "name": "Hands off secrets",
      "path": ["**/.env", "**/.env.*", "**/*.pem"],
      "unless": "\\.env\\.example$",
      "action": "block"
    },
    {
      "name": "Migrations need sign-off",
      "tool": "Edit|Write|MultiEdit",
      "path": "**/migrations/**",
      "action": "ask"
    }
  ]
}
```

| Field | What it does |
| --- | --- |
| `name` | What you'll see when it fires |
| `tool` | Regex on the tool name: `Bash`, `Edit\|Write`, `Read`, `mcp__github__.*`. Leave out to match every tool |
| `match` | Regex on the command (Bash) or file path (file tools) |
| `path` | Glob or list of globs on the file being touched. `**/` = any depth. Also catches Bash commands that mention a matching file, so `cat .env` is caught too |
| `unless` | Regex escape hatch: if it matches, the rule stays quiet |
| `action` | `block` refuses the call · `ask` puts it in front of you · `warn` lets it run and tells Claude |
| `message` | What to do instead. Claude sees this |
| `enabled` | `false` to switch a rule off without deleting it |

Every rule needs a `match` or a `path`. When several rules hit, the strictest wins: block, then ask, then warn.

More examples: [`examples/bouncer.json`](examples/bouncer.json).

## Test a rule without running anything

```bash
python3 plugins/bouncer/scripts/bouncer.py check Bash 'git push -f origin main'
# decision: block
#   [BLOCK] No force pushes - Use --force-with-lease, or open a PR.
```

## How it works

Two [hooks](https://code.claude.com/docs/en/hooks):

- **PreToolUse** runs before every tool call and returns `deny`, `ask`, or extra context for Claude.
- **SessionStart** briefs Claude on your rules up front, so it plans around them instead of slamming into them.

A broken rule (bad JSON, bad regex) is skipped and reported to you; the rest keep working. If the script itself ever crashes, it tells you and lets the call through rather than wrecking your session.

## Limits, honestly

Regex rules catch what they're written to catch. A determined workaround (a script that force-pushes, say) won't match `git push`. Pair `bouncer` with Claude Code's own [permission rules](https://code.claude.com/docs/en/permissions) for anything that truly must never happen.
