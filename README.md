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

## Bot runner integration

The board is read-only. The **trusted bot runner** must separately report a commit status named `SpeculatorsBot / Review` using the SpeculatorsBot account (GitHub user ID 306213487). Include the prefix `PR #<number> ` in the status description. This ties success to the PR as well as the head SHA. The account needs permission to write commit statuses on Speculators. Never give those credentials to Pages or a PR checkout.

The operator can copy the reviewed `report.py` and `board.py` from a pinned revision into the trusted runner. With the bot's GitHub CLI session, call the helper before a review and again for its final result, passing the SHA captured at the beginning of the run.

```sh
python3 report.py "$PR_NUMBER" "$REVIEWED_SHA" started
# After a completed review, set RESULT to clean, findings or error.
python3 report.py "$PR_NUMBER" "$REVIEWED_SHA" "$RESULT"
```

Serialize runs per PR. Only report `clean` after a completed review that explicitly clears the change and confirms previous blocking feedback is addressed. Use `findings` for needed changes and `error` for failures. Never infer clearance from silence, skipped reviews or a run with no new findings. The existing [review format](https://github.com/vllm-project/speculators/blob/main/.claude/skills/pr-review/references/output.md) can legitimately produce no GitHub comment. This integration does not approve or merge PRs.

## Optional urgent Slack alerts

A separate opt-in job can alert the maintainer channel on the next scheduled deployment when a P0 or P1 PR is newly ready. Private Slack configuration belongs in this repository's Actions settings only.

1. Set the Actions secret `URGENT_SLACK_WEBHOOK` to an incoming webhook for the approved maintainer channel.
2. Set `SLACK_IDS` as an Actions secret containing a JSON object mapping GitHub logins to verified Slack member IDs. Unmapped owners appear as plain text.
3. Set the repository variable `ENABLE_URGENT_SLACK` to `true` to enable delivery. Remove the variable to stop alerts.

The workflow only uses the published artifact and never reads upstream credentials. It excludes claimed work and deduplicates by PR and head commit using Actions cache. Eviction or delivery failures can cause repeated alerts. Only public PR identifiers and commit SHAs enter the cache. A daily digest can independently read `board.json` and filter for `stage == "ready"`.
