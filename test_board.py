import unittest
from datetime import datetime, timezone
from board import BOT, CONTEXT, classify, resolve, rank

NOW = datetime(2026, 5, 1, tzinfo=timezone.utc)


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.gate = dict(context=CONTEXT, state="SUCCESS", creator={"databaseId":BOT},
                         createdAt="2026-04-30T00:00:00Z", description="PR #3 clean")
        self.commit = dict(oid="head", status={"gate":self.gate}, statusCheckRollup=None)
        self.pr = dict(number=3, author={"login":"alice"}, title="Fix",
                       createdAt="2026-04-29T00:00:00Z", updatedAt="2026-04-30T00:00:00Z",
                       headRefOid="head", body="- [x] I (a human) have written or reviewed this",
                       additions=9, deletions=3, changedFiles=1, files={"nodes":[{"path":"src/a"}]},
                       mergeable="MERGEABLE", reviewDecision=None, labels={"nodes":[]},
                       assignees={"nodes":[]}, latestReviews={"nodes":[]}, commits={"nodes":[{"commit":self.commit}]})

    def row(self):
        return classify(self.pr, {"src/a":["alice","bob"]}, NOW)

    def test_ready(self):
        r = self.row()
        self.assertEqual((r["stage"], r["owners"], r["priority"]), ("ready",["bob"],2))
        self.assertNotIn("body",r)

    def test_missing(self):
        self.commit["status"]=None
        self.assertEqual(self.row()["stage"],"waiting")
        self.assertIsNone(self.row()["priority"])

    def test_wrong_identity_or_pr(self):
        self.gate["creator"]={"databaseId": 42}
        self.assertEqual(self.row()["stage"],"waiting")
        self.gate["creator"]={"databaseId": BOT}
        self.gate["description"]="PR #30 clean"
        self.assertEqual(self.row()["stage"],"waiting")

    def test_race(self):
        self.commit["oid"]="previous"
        with self.assertRaises(RuntimeError):
            self.row()

    def test_newer_feedback(self):
        self.pr["latestReviews"]["nodes"]=[dict(commit={"oid":"head"},state="COMMENTED",
            author={"databaseId":BOT,"login":"speculatorsbot"},submittedAt="2026-04-30T07:00:00Z")]
        self.assertEqual(self.row()["stage"],"waiting")

    def test_fail_closed(self):
        for state in ["PENDING","ERROR","FAILURE"]:
            self.gate["state"]=state
            self.assertIsNone(self.row()["priority"])

    def test_hold(self):
        self.pr["body"]="<!-- "+self.pr["body"]+" -->"
        self.assertEqual(self.row()["stage"],"held")

    def test_ci(self):
        self.commit["statusCheckRollup"]={"contexts":{"nodes":[{"name":"quality-checks (3.11)","conclusion":"FAILURE"}]}}
        self.assertEqual(self.row()["stage"],"held")

    def test_claim(self):
        self.pr["assignees"]["nodes"]=[{"login":"bob"}]
        self.assertEqual(self.row()["stage"],"active")
        self.pr["reviewDecision"]="APPROVED"
        self.assertEqual(self.row()["stage"],"reviewed")

    def test_rules(self):
        text="/src/ @all\n/src/eagle/ @bob\n/tests/**/*loss_head* @ann @bob\n"
        self.assertEqual(resolve(text,["src/eagle/a","src/b","tests/unit/abc_loss_head.py","docs/no"]),
            {"src/eagle/a":["bob"],"src/b":["all"],"tests/unit/abc_loss_head.py":["ann","bob"]})

    def test_rank(self):
        self.assertEqual(rank({"p0"},0,20,"Passing")[0],0)
        self.assertEqual(rank({"documentation"},8,20,"Passing")[0],1)

    def test_runner_contract(self):
        import report
        for result, stage in [("started","waiting"), ("findings","held"), ("error","held"), ("clean","ready")]:
            status = report.payload(3, "a"*40, result)
            self.assertEqual(status["state"], {"started":"pending","findings":"failure","error":"error","clean":"success"}[result])
            self.gate.update(status)
            self.gate["state"] = status["state"].upper()  # GraphQL enum
            self.assertEqual(self.row()["stage"],stage)
        with self.assertRaises(ValueError):
            report.payload(3,"short","clean")

    def test_slack(self):
        import notify
        r = self.row()
        self.assertEqual(notify.select([r],[]),[])
        r.update(priority=0, title="<!channel> <@U12345678>")
        self.assertEqual(notify.select([r],[]),[r])
        self.assertEqual(notify.select([r],[notify.key(r)]),[])
        blocks = notify.message([r,r],{"bob":"U12345678"})["blocks"]
        formatted = "".join(b["text"]["text"] for b in blocks if b["text"]["type"]=="mrkdwn")
        self.assertNotIn("<!channel>",formatted)
        self.assertEqual(formatted.count("<@U12345678>"),1)
        r["stage"]="active"
        self.assertFalse(notify.select([r],[]))
