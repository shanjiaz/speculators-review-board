# Speculators review board

[Open the shared board](https://shanjiaz.github.io/speculators-review-board/) · [Source PRs](https://github.com/vllm-project/speculators/pulls)

This independent repository reads public GitHub data. No code runs from pull requests. The static site contains only public metadata. Assign yourself on the upstream PR to claim it. Human review and merging stay on GitHub.

## Readiness

The board lists non-draft PRs. A PR enters the review queue only with an explicit success on its current head SHA, from the verified SpeculatorsBot account, for that PR number. A silent bot, a comment, an old pass or a label cannot clear the gate. Until the bot runner reports results, the Waiting view lets maintainers inspect pending work.

The human checklist must be ticked. Conflicts, failed checks and changes requested hold a cleared PR back. The Checks column summarizes visible Buildkite, DCO, quality and link checks. Always check GitHub before merging.

## Review order

Explicit P0 through P3 labels win. Critical or release blockers are P0. Regressions, high-priority items, week-old entries and small green bug fixes are P1. Ordinary reviews are P2. New documentation starts at P3. Within each level, earlier passes come first.

The last matching rule in the base commit's [CODEOWNERS](https://github.com/vllm-project/speculators/blob/main/.github/CODEOWNERS) wins per file. The board combines owners across files and removes the author. When no one matches, the PR stays visible for team triage. A non-author assignee or current owner review marks a PR in review. Human approval takes precedence.

## Development

Use Python 3.11+, Git, and an authenticated GitHub CLI. Run the following from the repository root.

```sh
python3 -m unittest
python3 board.py
cp index.html board.css board.js site/
python3 -m http.server 8080 --bind 127.0.0.1 --directory site
```

Actions builds and publishes the site on main updates, manual runs and a 15-minute schedule. GitHub may delay scheduled builds. The timestamp reflects the most recent successful snapshot. Refreshing the page reads the published snapshot.
