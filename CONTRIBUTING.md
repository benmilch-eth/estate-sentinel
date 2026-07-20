# Contributing

Issues and PRs welcome. A few notes so we don't waste each other's time:

- **This is opinionated.** It optimizes for one operator, plain files, and safety over features.
  A PR that adds a database, a message broker, or a heavyweight dependency is unlikely to land.
- **Safety is non-negotiable.** Anything that could restart a database/node, delete non-log data,
  or move money/secrets is out of scope for auto-remediation.
- **Keep it stdlib-first.** New runtime deps need a real justification.
- Run `python dr/leak_scan.py .` before opening a PR. CI will too.
