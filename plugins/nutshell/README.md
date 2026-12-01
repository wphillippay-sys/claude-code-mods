# nutshell

**No more scrolling through walls of text.**

When Claude finishes a long reply with no summary, `nutshell` nudges it once to add one: a 1–3 line TL;DR at the bottom with the outcome and anything you need to do. Short replies, and ones that already end with a summary, are left alone.

```
● ...(400 words on the migration)...

  TL;DR: Migration is done and tests pass. You need to run
  `pnpm db:migrate` on staging before deploying.
```

## Install

```bash
claude plugin marketplace add wphillippay-sys/claude-code-mods
claude plugin install nutshell@wilder-mods
```

Needs `python3`.

## Settings

`~/.claude/nutshell.json` or `.claude/nutshell.json`:

```json
{ "enabled": true, "min_words": 250, "max_lines": 3 }
```

Code blocks don't count toward `min_words`, so a reply that's mostly a code snippet won't get nagged.

## How it works

A `Stop` [hook](https://code.claude.com/docs/en/hooks) reads Claude's final reply. Over the word limit with no TL;DR, it hands Claude one short instruction to append one. It never fires twice in a row, so it can't loop. Costs one small extra response, only on long replies.
