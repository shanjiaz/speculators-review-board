"""Optional urgent Slack alerts. Run on the default branch after deployment."""
import json
import os
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from board import REPO

URL = "https://shanjiaz.github.io/speculators-review-board/"
RECEIPTS = Path(".receipts/alerts.json")


def key(row):
    return f"{row['number']}-{row['head']}"


def select(rows, receipts):
    return [p for p in rows if p["stage"] == "ready" and p["priority"] in (0, 1)
            and p["eligible"] and not p["claimed"] and key(p) not in receipts][:10]


def message(rows, mapping):
    blocks = [{"type":"header","text":{"type":"plain_text","text":"Speculators · High priority reviews"}}]
    mentioned = set()
    for row in rows:
        owners = []
        for login in row["owners"]:
            member = mapping.get(login.lower(), "")
            if re.fullmatch(r"[UW][A-Z0-9]{8,}", member) and member not in mentioned:
                owners.append(f"<@{member}>")
                mentioned.add(member)
            elif re.fullmatch(r"[A-Za-z0-9-]+", login):
                owners.append(login)
        pr = int(row["number"])
        text = f"*P{int(row['priority'])}* · {row['basis']}  <https://github.com/{REPO}/pull/{pr}|#{pr}>  " + (", ".join(owners) or "Team triage")
        blocks.append({"type":"section", "text":{"type":"mrkdwn","text":text,"verbatim":True}})
        # Never interpolate contributor-provided PR titles into Slack markup.
        blocks.append({"type":"section", "text":{"type":"plain_text","text":row["title"][:200]}})
    blocks.append({"type":"section","text":{"type":"mrkdwn","text":f"<{URL}|Open the review board>"}})
    return {"text":"High priority Speculators reviews", "blocks":blocks, "unfurl_links":False, "unfurl_media":False}


def main():
    webhook = os.environ.get("URGENT_SLACK_WEBHOOK")
    if not webhook:
        return
    if not re.fullmatch(r"https://hooks\.slack\.com/services/[A-Za-z0-9_/-]+", webhook):
        raise SystemExit("Invalid Slack hook")
    mapping = {k.lower():v for k,v in json.loads(os.environ.get("SLACK_IDS") or "{}").items()}
    snapshot = json.loads(Path("site/board.json").read_text())
    if datetime.now(timezone.utc) - datetime.fromisoformat(snapshot["generated"]) > timedelta(minutes=30):
        raise SystemExit("Stale snapshot")
    sent = json.loads(RECEIPTS.read_text()) if RECEIPTS.exists() else []
    rows = select(snapshot["rows"], sent)
    if not rows:
        return
    data = json.dumps(message(rows, mapping)).encode()
    req = urllib.request.Request(webhook, data=data, headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            if response.read().strip() != b"ok":
                raise ValueError()
    except Exception:
        raise SystemExit("Slack did not confirm delivery. Check the channel before retrying.") from None
    RECEIPTS.parent.mkdir(exist_ok=True)
    RECEIPTS.write_text(json.dumps((sent + [key(row) for row in rows])[-2000:]))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("sent=true", file=out)


if __name__ == "__main__":
    main()
