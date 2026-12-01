---
name: report
description: Show what this Claude Code session has cost so far, broken down by model and by turn. Use when the user asks how much a session cost, where the tokens went, or runs /burnrate:report.
---

Run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/burnrate.py" report
```

It finds the newest session recorded in this project folder, which is this one.

Give the user the total first, then one line on what drove it (the priciest model or turns). Keep it to three or four lines. Mention once that these are API list prices, so on a Pro or Max plan they show load on their limits rather than a bill.
