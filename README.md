# Speculators review board

[Open the shared board](https://shanjiaz.github.io/speculators-review-board/) · [Source PRs](https://github.com/vllm-project/speculators/pulls)

This independent repository reads public GitHub data. No code runs from pull requests. The static site contains only public metadata. Assign yourself on the upstream PR to claim it. Human review and merging stay on GitHub.

## Readiness

The board reads existing SpeculatorsBot reviews and threads on GitHub. No bot or upstream integration is required. Drafts stay off the board. Each queue entry explains the evidence behind it.

- **Bot threads resolved** means the bot left only inline findings on the current commit and all its threads are resolved. Open bot threads block the PR even on older commits. Top-level feedback without a resolution signal stays in Waiting for clarification.
- **Inferred** means the bot has no visible review on this commit, previous feedback is clear and the selected CI checks are green after a 24-hour review window. The timer starts at the latest of opening, head commit, force push, marking ready for review or a tracked check starting. A bot run may never have occurred. The badge makes no claim that the bot approved the code.

The contributor's human-review checkbox must be checked. Merge conflicts, requested changes, incomplete file lists and failing checks hold the PR back. Checks cover Buildkite, DCO, quality, docs and link checks. Green requires a successful quality or Buildkite job, or a successful docs build for documentation-only changes. Limited means the available evidence is insufficient, for example a passing DCO check alone. Always check GitHub before merging.

## Review order

Explicit P0 through P3 labels win. Critical or release blockers are P0. Regressions, high-priority items, week-old code changes and small green bug fixes are P1. Ordinary reviews are P2. Documentation starts at P3 and moves to P2 after three days. Within each level, earlier eligible entries come first.

The last matching rule in the base commit's [CODEOWNERS](https://github.com/vllm-project/speculators/blob/main/.github/CODEOWNERS) wins per file. The board combines owners across files and removes the author. When no one matches, the PR stays visible for team triage. A non-author assignee or current owner review marks a PR in review. Human approval takes precedence.

## Development

Use Python 3.11+, Git, and an authenticated GitHub CLI. Run the following from the repository root.

```sh
python3 -m unittest
python3 board.py
cp index.html board.css board.js site/
cp -R branding site/
python3 -m http.server 8080 --bind 127.0.0.1 --directory site
```

Actions builds and publishes the site on main updates, manual runs and a 15-minute schedule. GitHub may delay scheduled builds. The timestamp reflects the most recent successful snapshot. Refreshing the page reads the published snapshot.

## Optional urgent Slack alerts

A separate opt-in job can alert the maintainer channel on the next scheduled deployment when a P0 or P1 PR is newly ready. Private Slack configuration belongs in this repository's Actions settings only.

1. Set the Actions secret `URGENT_SLACK_WEBHOOK` to an incoming webhook for the approved maintainer channel.
2. Set `SLACK_IDS` as an Actions secret containing a JSON object mapping GitHub logins to verified Slack member IDs. Unmapped owners appear as plain text.
3. Set the repository variable `ENABLE_URGENT_SLACK` to `true` to enable delivery. Remove the variable to stop alerts.

The workflow only uses the published artifact and never reads upstream credentials. It excludes claimed work and deduplicates by PR and head commit using Actions cache. Eviction or delivery failures can cause repeated alerts. Only public PR identifiers and commit SHAs enter the cache. A daily digest can independently read `board.json` and filter for `stage == "ready"`.
