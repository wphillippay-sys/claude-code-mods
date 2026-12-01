<p align="center"><img src="assets/mods.png" width="560" alt="bouncer, burnrate, dispatch, nutshell"></p>

<h1 align="center">claude-code-mods</h1>

<p align="center">Four small plugins that fix the four most annoying things about working with <a href="https://code.claude.com">Claude Code</a>.</p>

<p align="center">
  <a href="https://github.com/wphillippay-sys/claude-code-mods/actions/workflows/test.yml"><img src="https://github.com/wphillippay-sys/claude-code-mods/actions/workflows/test.yml/badge.svg" alt="tests"></a>
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT">
  <img src="https://img.shields.io/badge/dependencies-none-brightgreen" alt="no dependencies">
</p>

---

| | Plugin | The problem | What it does |
| --- | --- | --- | --- |
| 🛡️ | **[bouncer](plugins/bouncer)** | You told Claude not to do something. It did it anyway. | Rules in a file, checked on every tool call. Block, ask, or warn. `/bouncer:add` turns a plain-English rule — or the mistake Claude just made — into an enforced one. |
| 💸 | **[burnrate](plugins/burnrate)** | You find out what a session cost after it's over. | Live spend in your status line, budget warnings, and a scope-and-cost check before Claude starts anything huge. |
| 🔀 | **[dispatch](plugins/dispatch)** | Your biggest model is doing grep. | Simple jobs get handed to a Haiku worker automatically. ~20x cheaper on the grunt work; hard problems stay where they are. |
| 📝 | **[nutshell](plugins/nutshell)** | Walls of text. | Long replies end with a 1–3 line TL;DR. Short ones are left alone. |

> **Running a Claude Code version with mods?** Try **[dispatch-pro](https://github.com/wphillippay-sys/dispatch-pro)**, the upgraded dispatch. Instead of asking your main model to delegate, it answers simple prompts with a fresh Haiku worker directly, so your main model never gets called or rereads the chat.

## Install

```bash
claude plugin marketplace add wphillippay-sys/claude-code-mods

claude plugin install bouncer@cc-mods
claude plugin install burnrate@cc-mods
claude plugin install dispatch@cc-mods
claude plugin install nutshell@cc-mods
```

Take all four or just the ones you want. Each one works on its own. Inside a session, `/plugin` does the same thing with a menu.

**Requirements:** Claude Code, plus `python3` 3.9+ (already on macOS and most Linux). Zero third-party packages.

## A taste

```
> clean up the build folder and push

● Bash(rm -rf build/)
  ⎿  bouncer: [ASK] No rm -rf - Recursive force-delete needs a human yes.
     Allow?  › Yes   No

● Bash(git push --force)
  ⎿  Blocked by bouncer:
     [BLOCK] No force pushes - Use --force-with-lease, or open a PR.
```

```
> where's the rate limiter configured?

  dispatch: sending this to Haiku (start a prompt with !big to keep it on your main model)

● dispatch:quick(Find rate limiter config)
  ⎿  src/middleware/limits.ts:12 — 100 req/min per key, overridable via RATE_LIMIT env
```

```
Sonnet 5.5 · $1.84 / $10.00 · last turn $0.12 · ctx 84k        ← burnrate status line
```

## Design choices

- **Fail open, loudly.** If a plugin hits a bug, it tells you and gets out of the way. None of these should ever be the reason your session breaks.
- **No dependencies, no network.** Standard-library Python. Nothing phones home; every plugin declares zero network hosts.
- **Config is a JSON file you can read.** Personal settings in `~/.claude/`, project settings in `.claude/` that you can commit for your team.
- **Tested.** 46 tests covering the matching logic, pricing math, transcript parsing, and every failure path, run on macOS and Linux on every push.

## Run the tests

```bash
python3 -m unittest discover -v tests
```

## Contributing

Issues and PRs welcome — especially new example rules for `bouncer` and price updates for `burnrate/prices.json` when model pricing changes.

## License

MIT
