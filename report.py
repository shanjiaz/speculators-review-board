"""For the trusted SpeculatorsBot runner only. Never run from a PR checkout."""
import argparse
import json
import re
import subprocess

from board import BOT, CONTEXT, REPO

RESULTS = {
    "started": ("pending", "review in progress"),
    "clean": ("success", "ready for maintainers"),
    "findings": ("failure", "changes needed"),
    "error": ("error", "review could not finish"),
}


def payload(number, sha, result):
    if number < 1 or not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Expected a PR number and a full commit SHA")
    state, detail = RESULTS[result]
    return dict(context=CONTEXT, state=state, description=f"PR #{number} {detail}",
                target_url=f"https://github.com/{REPO}/pull/{number}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("number", type=int)
    parser.add_argument("sha")
    parser.add_argument("result", choices=RESULTS)
    args = parser.parse_args()
    status = payload(args.number, args.sha, args.result)
    actor = subprocess.check_output(["gh", "api", "user", "--jq", ".id"], text=True)
    if actor.strip() != str(BOT):
        raise SystemExit("Expected the SpeculatorsBot identity")
    current = json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/pulls/{args.number}"]))
    if current["head"]["sha"] != args.sha or current["draft"] or current["state"] != "open":
        raise SystemExit("Review is no longer current")
    subprocess.run(["gh", "api", "--silent", "-X", "POST", f"repos/{REPO}/statuses/{args.sha}",
                    "--input", "-"], text=True, input=json.dumps(status), check=True)


if __name__ == "__main__":
    main()
