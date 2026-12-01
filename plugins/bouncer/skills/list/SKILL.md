---
name: list
description: Show every hard rule currently enforced in this project and globally. Use when the user asks what rules are set or runs /bouncer:list.
---

Run:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bouncer.py" list
```

Show the user the result as a short list: what each rule stops and whether it blocks, asks or warns. If any line starts with ERROR, say which rule is broken and offer to fix it.
