# burnrate

**Know what a session costs before it surprises you.**

Claude Code already records every model call in your session transcript. `burnrate` prices them and does three things with it:

1. **Budget warnings.** Set a per-session budget and get told at 50%, 80% and 100%. Optionally block new prompts once you're over.
2. **Scope check on big requests.** "Refactor the entire codebase" makes Claude stop and give you a two-line estimate — how many files, a low-to-high cost range from your real context size — and ask before it starts.
3. **Live spend in your status line.** `Sonnet 5.5 · $1.84 / $10.00 · last turn $0.12 · ctx 84k`

```
> migrate every component to the new design system

  burnrate: this session is at $5.10 of your $10.00 budget (51%).

● Before I start: this touches ~40 components, roughly 60-90 steps.
  At your current context that's about $3-6. Want me to go ahead,
  or do one component first so you can check the pattern?
```

## Install

```bash
claude plugin marketplace add wphillippay-sys/claude-code-mods
claude plugin install burnrate@wilder-mods
```

Needs `python3`.

## See where the money went

```
/burnrate:report
```

```
Total:    $3.42  (18 turns, 214 model calls, context now 91k tokens)

  sonnet-5-5      $3.07    188 calls   41k output tokens
  haiku-5-5       $0.35     26 calls   12k output tokens

Priciest turns: #11 $0.88, #4 $0.61, #15 $0.40
```

## Status line

Add to `~/.claude/settings.json` (point it at wherever the plugin is installed, or a clone of this repo):

```json
{
  "statusLine": {
    "type": "command",
    "command": "python3 /path/to/claude-code-mods/plugins/burnrate/scripts/burnrate.py statusline"
  }
}
```

## Settings

`~/.claude/burnrate.json` for everywhere, `.claude/burnrate.json` per project. All optional:

```json
{
  "session_budget_usd": 10,
  "warn_at": [0.5, 0.8, 1.0],
  "block_over_budget": false,
  "big_request_patterns": ["\\brefactor\\b", "\\bentire (codebase|repo)\\b"],
  "quiet": false
}
```

Set `session_budget_usd` to `0` to turn budgets off.

## About the numbers

Prices are API list prices per model (cache reads, cache writes and output all priced separately, subagent calls included), kept in [`prices.json`](prices.json). On a Pro or Max plan you aren't billed per token — read the dollars as how hard you're leaning on your usage limits. Estimates for *future* work are Claude's own judgment, fed with real numbers; treat them as a range, not a quote.
