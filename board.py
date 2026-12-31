"""Build the public board from GitHub. No pull request code is checked out."""
import json
import re
import subprocess
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = "vllm-project/speculators"
BOT = 306213487
WAIT = timedelta(hours=24)
ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
ATTEST = re.compile(r"(?i)[-*]\s*\[x\]\s*I \(a human\) have written or reviewed")
BUILD = ("buildkite/speculators", "quality-checks")
DOCS = "docs/readthedocs.org:vllm-speculators"
CI = (*BUILD, "DCO", "link-checks", DOCS)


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


def ci_state(rollup, docs_only):
    contexts = (rollup or {}).get("contexts", {})
    checks = [(c.get("name") or c.get("context") or "", c.get("conclusion") or c.get("state") or c.get("status"))
              for c in contexts.get("nodes", [])]
    checks = [(k, v) for k, v in checks if k.startswith(CI)]
    if any(x in {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"}
           for _, x in checks):
        return "Failing"
    if not checks or contexts.get("pageInfo", {}).get("hasNextPage"):
        return "Unknown"
    if any(x not in {"SUCCESS", "NEUTRAL", "SKIPPED"} for _, x in checks):
        return "Running"
    if any(v == "SUCCESS" and (k.startswith(BUILD) or (docs_only and k == DOCS)) for k, v in checks):
        return "Passing"
    return "Limited"


def rank(labels, wait, lines, ci):
    for level in range(4):
        if {f"p{level}", f"priority: p{level}"} & labels:
            return level, "Maintainer priority label"
    if {"release-blocker", "critical"} & labels:
        return 0, "Release blocker or critical fix"
    if {"regression", "high-priority", "priority: high"} & labels:
        return 1, "Regression or high priority"
    if "documentation" in labels:
        return (3, "Documentation") if wait < 3 else (2, "Documentation awaiting review")
    if wait >= 7:
        return 1, "Waiting at least one week"
    if "bug" in labels and ci == "Passing" and lines <= 200:
        return 1, "Small fix with green checks"
    return 2, "Standard review"


def evidence(pr, commit, ci, now):
    """Infer from public evidence only. Never equate silence with a clean run."""
    reviews = pr["reviews"]
    threads = pr["reviewThreads"]
    if any(c["pageInfo"]["hasNextPage"] for c in (reviews, threads)):
        return "held", "Partial review history", None
    bot = [r for r in reviews["nodes"] if (r["author"] or {}).get("databaseId") == BOT
           and r["state"] not in ("DISMISSED", "PENDING")]
    current = [r for r in bot if (r["commit"] or {}).get("oid") == pr["headRefOid"]]
    ids, unresolved = set(), 0
    for thread in threads["nodes"]:
        comments = thread["comments"]["nodes"]
        if not comments or (comments[0]["author"] or {}).get("databaseId") != BOT:
            continue
        ids.add((comments[0]["pullRequestReview"] or {}).get("databaseId"))
        if not thread["isResolved"]:
            unresolved += 1
    if unresolved:
        return "held", f"{unresolved} open bot thread" + ("s" if unresolved > 1 else ""), None
    for review in bot:
        body = re.sub(r"<sub>[^\n]*Review criteria: [^\n]*</sub>\s*$", "", review["body"]).strip()
        if body or review["state"] == "CHANGES_REQUESTED":
            return "waiting", "Review text to check" if review in current else "Earlier bot feedback", None
        if review["databaseId"] not in ids:
            return "waiting", "No linked bot thread", None
    if current:
        return "ready", "Bot threads resolved", max(r["submittedAt"] for r in current)
    if ci != "Passing":
        return "waiting", "Awaiting green CI", None
    if pr["mergeable"] != "MERGEABLE":
        return "waiting", "Checking mergeability", None
    # A fresh review window starts on a new head, a force-push or a draft becoming ready.
    dates = [pr["createdAt"], commit["committedDate"]]
    dates.extend(e["createdAt"] for e in pr["timelineItems"]["nodes"] if e.get("createdAt"))
    for check in commit["statusCheckRollup"]["contexts"]["nodes"]:
        if check.get("startedAt") and (check.get("name") or "").startswith(CI):
            dates.append(check["startedAt"])
    eligible = max(map(datetime.fromisoformat, dates)) + WAIT
    if now < eligible:
        return "waiting", "24h review window", None
    return "ready", "Inferred", eligible.isoformat(timespec="seconds")


def classify(pr, rules, now):
    author = (pr["author"] or {}).get("login", "ghost")
    paths = [f["path"] for f in pr["files"]["nodes"]]
    owners = sorted({u for path in paths for u in rules.get(path, [])
                     if u.lower() != author.lower()}, key=str.lower)
    head = pr["headRefOid"]
    commit = pr["commits"]["nodes"][-1]["commit"]
    if commit["oid"] != head:
        raise RuntimeError("Mismatched head")
    reviews = [r for r in pr["latestReviews"]["nodes"] if (r["commit"] or {}).get("oid") == head]
    labels = {label["name"].lower() for label in pr["labels"]["nodes"]}
    docs_only = bool(paths) and all(path.startswith("docs/") or path.endswith((".md", ".rst")) for path in paths)
    ci = ci_state(commit["statusCheckRollup"], docs_only)
    assigned = [a["login"] for a in pr["assignees"]["nodes"] if a["login"].lower() != author.lower()]
    reviewers = [r["author"]["login"] for r in reviews if (r["author"] or {}).get("login") in owners
                 and r["state"] in ("APPROVED", "COMMENTED", "CHANGES_REQUESTED")]
    stage, reason, eligible = evidence(pr, commit, ci, now)
    basis = reason if stage == "ready" else None
    priority = None
    if not ATTEST.search(re.sub(r"<!--.*?-->", "", pr["body"] or "", flags=re.S)):
        stage, reason = "held", "Human checkbox missing"
    elif len(paths) != pr["changedFiles"]:
        stage, reason = "held", "Incomplete file list"
    elif pr["mergeable"] == "CONFLICTING" or "needs-rebase" in labels:
        stage, reason = "held", "Needs rebase"
    elif ci == "Failing" or labels & {"quality-failed", "dco-failed"}:
        stage, reason = "held", "Checks failed"
    elif pr["reviewDecision"] == "CHANGES_REQUESTED" or any(r["state"] == "CHANGES_REQUESTED" for r in reviews):
        stage, reason = "held", "Changes requested"
    elif pr["reviewDecision"] == "APPROVED" or (
        pr["reviewDecision"] is None and any(r["state"] == "APPROVED" and (r["author"] or {}).get("login") in owners for r in reviews)
    ):
        stage, reason = "reviewed", "Approved"
    elif stage == "ready":
        wait = (now - datetime.fromisoformat(eligible)).days
        priority, reason = rank(labels, wait, pr["additions"] + pr["deletions"], ci)
        stage = "active" if assigned or reviewers else "ready"
    return dict(number=pr["number"], title=pr["title"], author=author, head=head,
                opened=pr["createdAt"], updated=pr["updatedAt"], owners=owners,
                claimed=sorted(set(assigned + reviewers)), files=pr["changedFiles"],
                adds=pr["additions"], deletes=pr["deletions"], ci=ci, stage=stage,
                priority=priority, reason=reason, basis=basis if priority is not None else None,
                eligible=eligible if priority is not None else None)


def build():
    prs = collect()
    rules = codeowners(prs)
    now = datetime.now(timezone.utc)
    rows = [classify(p, rules[p["baseRefOid"]], now) for p in prs]
    rows.sort(key=lambda r: (r["priority"] if r["priority"] is not None else 4,
                            r["eligible"] or "", -r["number"]))
    return {"generated": now.isoformat(timespec="seconds"), "rows": rows}


if __name__ == "__main__":
    data = build()
    SITE.mkdir(exist_ok=True)
    (SITE / "board.json").write_text(json.dumps(data, ensure_ascii=False))
    print(len(data["rows"]), "non-draft PRs")
