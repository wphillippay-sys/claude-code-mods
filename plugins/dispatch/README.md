# dispatch

**Stop paying top-model prices for grunt work.**

"Where's the login handler?" doesn't need the biggest model you have. `dispatch` reads each prompt, and when it's clearly simple — find a file, run the tests, fix a typo, rename a function — it hands the job to a Haiku worker. Anything that needs judgment stays on your main model.

```
> run the tests and tell me what fails

  dispatch: sending this to Haiku (start a prompt with !big to keep it on your main model)

● dispatch:quick(Run test suite, report failures)
  ⎿  2 failing: test_auth.py::test_expired_token, test_api.py::test_rate_limit

● Two failures: expired-token handling in auth, and the rate limiter test.
```

Haiku 5.5 is $0.10/$0.50 per million tokens against Sonnet 5.5's $2/$10 — routine lookups and test runs get ~20x cheaper.

## Install

```bash
claude plugin marketplace add wphillippay-sys/claude-code-mods
claude plugin install dispatch@cc-mods
```

Needs `python3`.

### If Claude says it won't spawn subagents

Some Claude Code setups tell Claude not to start subagents unless you ask. dispatch only suggests; it can't grant that permission for you. Give it yourself once by adding a line to `~/.claude/CLAUDE.md`:

```
When dispatch suggests the dispatch:quick subagent, go ahead and use it.
```

## Overrides

- Start a prompt with `!big` to keep it on your main model.
- Start with `!quick` to force Haiku.
- Or ask for it directly: "use the quick agent to …"

## What counts as simple

dispatch scores each prompt. Signals like *find, where is, run the tests, typo, rename, summarize* push toward Haiku. Signals like *design, refactor, debug, why does, implement a feature, security, every/entire* push toward the main model, and win ties. Long prompts (400+ characters), slash commands, and anything that leans on earlier conversation ("do that again") stay put. When in doubt, it does nothing.

## Settings

`~/.claude/dispatch.json` or `.claude/dispatch.json`:

```json
{ "enabled": true, "threshold": 2, "max_chars": 400, "show_user": true }
```

Raise `threshold` to route less, lower it to route more.

## How it works

- A `UserPromptSubmit` [hook](https://code.claude.com/docs/en/hooks) scores the prompt and, for simple ones, tells Claude to delegate.
- The plugin ships a [subagent](https://code.claude.com/docs/en/sub-agents), `dispatch:quick`, pinned to `model: haiku` with low effort, a tight tool set, and orders to stop and report if a job turns out to be bigger than it looked.

Your main model still makes the final call on delegating: if a "simple" prompt actually needs the conversation's history, it does the work itself.
