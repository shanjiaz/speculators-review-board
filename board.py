"""Build the public board from GitHub. No pull request code is checked out."""
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = "vllm-project/speculators"
BOT = 306213487
CONTEXT = "SpeculatorsBot / Review"
ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
ATTEST = re.compile(r"(?i)[-*]\s*\[x\]\s*I \(a human\) have written or reviewed")
CI = ("buildkite/speculators", "quality-checks", "DCO", "link-checks")


def gql(query, **fields):
    args = ["gh", "api", "graphql", "-f", "query=" + query]
    for k, v in fields.items():
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    for attempt in range(3):
        result = subprocess.run(args, capture_output=True, text=True, timeout=90)
        if result.returncode == 0:
            data = json.loads(result.stdout)
            if not data.get("errors"):
                return data["data"]["repository"]
        time.sleep(2 ** attempt)
    raise RuntimeError("GitHub query failed. " + result.stderr[:300])


MORE = """
query More($num:Int!, $cursor:String!) {
  repository(owner:"vllm-project", name:"speculators") {
    pullRequest(number:$num) {
      headRefOid files(first:100,after:$cursor) { nodes { path } pageInfo { hasNextPage endCursor } }
    }
  }
}
"""
OWNERS = """
query Owners($ref:String!) {
  repository(owner:"vllm-project", name:"speculators") {
    object(expression:$ref) { ... on Blob { text } }
  }
}
"""


def collect():
    prs, cursor = {}, {}
    query = (ROOT / "pulls.graphql").read_text()
    while True:
        repo = gql(query, **cursor)
        if repo["isPrivate"] is not False:
            raise RuntimeError("Source must be public")
        page = repo["pullRequests"]
        for pr in page["nodes"]:
            if pr["isDraft"]:
                continue
            info = pr["files"]["pageInfo"]
            while info["hasNextPage"]:
                more = gql(MORE, num=pr["number"], cursor=info["endCursor"])["pullRequest"]
                if more["headRefOid"] != pr["headRefOid"]:
                    raise RuntimeError("Head changed during sync")
                pr["files"]["nodes"].extend(more["files"]["nodes"])
                info = more["files"]["pageInfo"]
            prs[pr["number"]] = pr
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor["cursor"] = page["pageInfo"]["endCursor"]
    return list(prs.values())


def resolve(text, paths):
    """Match the anchored paths, *, ** and ? patterns in Speculators' CODEOWNERS."""
    matches = {}
    for line in text.splitlines():
        tokens = line.partition("#")[0].split()
        if not tokens or tokens[0].startswith("!") or "[" in tokens[0]:
            continue
        pattern = tokens[0]
        start = "^" if "/" in pattern.rstrip("/") else r"(?:^|/)"
        glob = pattern.strip("/")
        parts = re.split(r"(\*\*/|\*\*|\*|\?)", glob)
        wild = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}
        expr = start + "".join(wild.get(x, re.escape(x)) for x in parts)
        rule = re.compile(expr + ("/" if pattern.endswith("/") else "(?:/|$)"))
        for path in paths:
            if rule.search(path):
                matches[path] = [u[1:] for u in tokens[1:] if u.startswith("@")]
    return matches


def codeowners(prs):
    result = {}
    for sha in {p["baseRefOid"] for p in prs}:
        blob = gql(OWNERS, ref=sha + ":.github/CODEOWNERS")["object"]
        paths = {f["path"] for p in prs if p["baseRefOid"] == sha for f in p["files"]["nodes"]}
        result[sha] = resolve((blob or {}).get("text") or "", paths)
    return result


def ci_state(rollup):
    contexts = (rollup or {}).get("contexts", {})
    states = [c.get("conclusion") or c.get("state") or c.get("status")
              for c in contexts.get("nodes", []) if (c.get("name") or c.get("context") or "").startswith(CI)]
    if any(x in {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED"} for x in states):
        return "Failing"
    if not states or contexts.get("pageInfo", {}).get("hasNextPage"):
        return "Unknown"
    if any(x not in {"SUCCESS", "NEUTRAL", "SKIPPED"} for x in states):
        return "Running"
    return "Passing" if "SUCCESS" in states else "Unknown"


def rank(labels, wait, lines, ci):
    for level in range(4):
        if {f"p{level}", f"priority: p{level}"} & labels:
            return level, "Maintainer priority label"
    if {"release-blocker", "critical"} & labels:
        return 0, "Release blocker or critical fix"
    if {"regression", "high-priority", "priority: high"} & labels:
        return 1, "Regression or high priority"
    if wait >= 7:
        return 1, "Waiting at least one week"
    if "documentation" in labels and wait < 3:
        return 3, "Documentation"
    if "bug" in labels and ci == "Passing" and lines <= 200:
        return 1, "Small fix with green checks"
    return 2, "Standard review"


def classify(pr, rules, now):
    author = (pr["author"] or {}).get("login", "ghost")
    paths = [f["path"] for f in pr["files"]["nodes"]]
    owners = sorted({u for path in paths for u in rules.get(path, [])
                     if u.lower() != author.lower()}, key=str.lower)
    head = pr["headRefOid"]
    commit = pr["commits"]["nodes"][-1]["commit"]
    if commit["oid"] != head:
        raise RuntimeError("Mismatched head")
    gate = (commit.get("status") or {}).get("gate") or {}
    trusted = ((gate.get("creator") or {}).get("databaseId") == BOT
               and gate.get("context") == CONTEXT
               and (gate.get("description") or "").startswith(f"PR #{pr['number']} "))
    reviews = [r for r in pr["latestReviews"]["nodes"] if (r["commit"] or {}).get("oid") == head]
    bot = [r for r in reviews if (r["author"] or {}).get("databaseId") == BOT]
    labels = {label["name"].lower() for label in pr["labels"]["nodes"]}
    ci = ci_state(commit["statusCheckRollup"])
    assigned = [a["login"] for a in pr["assignees"]["nodes"] if a["login"].lower() != author.lower()]
    reviewers = [r["author"]["login"] for r in reviews if (r["author"] or {}).get("login") in owners
                 and r["state"] in ("APPROVED", "COMMENTED", "CHANGES_REQUESTED")]
    stage, reason = "waiting", "Awaiting bot pass"
    priority = passed = None
    if not ATTEST.search(re.sub(r"<!--.*?-->", "", pr["body"] or "", flags=re.S)):
        stage, reason = "held", "Human checkbox missing"
    elif trusted and gate["state"] in ("FAILURE", "ERROR"):
        stage, reason = "held", "Bot reported issues" if gate["state"] == "FAILURE" else "Bot run failed"
    elif not trusted or gate["state"] != "SUCCESS":
        if trusted and gate["state"] == "PENDING":
            reason = "Bot running"
        elif bot:
            reason = "Bot commented"
    elif any(r["submittedAt"] >= gate["createdAt"] for r in bot):
        reason = "Newer bot feedback"
    elif len(paths) != pr["changedFiles"]:
        stage, reason = "held", "Incomplete file list"
    elif pr["mergeable"] == "CONFLICTING" or "needs-rebase" in labels:
        stage, reason = "held", "Needs rebase"
    elif ci == "Failing" or labels & {"quality-failed", "dco-failed"}:
        stage, reason = "held", "Checks failed"
    elif pr["reviewDecision"] == "CHANGES_REQUESTED":
        stage, reason = "held", "Changes requested"
    elif pr["reviewDecision"] == "APPROVED":
        stage, reason = "reviewed", "Approved"
    else:
        passed = gate["createdAt"]
        wait = (now - datetime.fromisoformat(passed)).days
        priority, reason = rank(labels, wait, pr["additions"] + pr["deletions"], ci)
        stage = "active" if assigned or reviewers else "ready"
    return dict(number=pr["number"], title=pr["title"], author=author, head=head,
                opened=pr["createdAt"], updated=pr["updatedAt"], owners=owners,
                claimed=sorted(set(assigned + reviewers)), files=pr["changedFiles"],
                adds=pr["additions"], deletes=pr["deletions"], ci=ci, stage=stage,
                priority=priority, reason=reason, passed=passed)


def build():
    prs = collect()
    rules = codeowners(prs)
    now = datetime.now(timezone.utc)
    rows = [classify(p, rules[p["baseRefOid"]], now) for p in prs]
    rows.sort(key=lambda r: (r["priority"] if r["priority"] is not None else 4,
                            r["passed"] or "", -r["number"]))
    return {"generated": now.isoformat(timespec="seconds"), "rows": rows}


if __name__ == "__main__":
    data = build()
    SITE.mkdir(exist_ok=True)
    (SITE / "board.json").write_text(json.dumps(data, ensure_ascii=False))
    print(len(data["rows"]), "non-draft PRs")
