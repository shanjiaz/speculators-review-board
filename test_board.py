import unittest
from datetime import datetime, timezone
from board import BOT, classify, resolve, rank

NOW = datetime(2026, 5, 1, tzinfo=timezone.utc)


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.review = dict(databaseId=8,author={"databaseId":BOT},state="COMMENTED",commit={"oid":"head"},
                           submittedAt="2026-04-30T00:00:00Z",body="<sub>Automated review · Review criteria: skill</sub>")
        self.thread = dict(isResolved=True, comments={"nodes":[{"author":{"databaseId":BOT},"pullRequestReview":{"databaseId":8}}]})
        self.checks = [dict(name="quality-checks (3.11)",conclusion="SUCCESS")]
        self.commit = dict(oid="head",committedDate="2026-04-29T00:00:00Z",
                           statusCheckRollup={"contexts":{"nodes":self.checks}})
        self.pr = dict(number=3, author={"login":"alice"}, title="Fix",
                       createdAt="2026-04-29T00:00:00Z", updatedAt="2026-04-30T00:00:00Z",
                       headRefOid="head", body="- [x] I (a human) have written or reviewed this",
                       additions=9, deletions=3, changedFiles=1, files={"nodes":[{"path":"src/a"}]},
                       mergeable="MERGEABLE", reviewDecision=None, labels={"nodes":[]},
                       reviews={"nodes":[self.review],"pageInfo":{"hasNextPage":False}},
                       reviewThreads={"nodes":[self.thread],"pageInfo":{"hasNextPage":False}},
                       timelineItems={"nodes":[]},
                       assignees={"nodes":[]}, latestReviews={"nodes":[]}, commits={"nodes":[{"commit":self.commit}]})

    def row(self):
        return classify(self.pr, {"src/a":["alice","bob"]}, NOW)

    def test_ready(self):
        r = self.row()
        self.assertEqual((r["stage"], r["owners"], r["priority"]), ("ready",["bob"],2))
        self.assertNotIn("body",r)

    def quiet(self):
        self.pr["reviews"]["nodes"]=[]
        self.pr["reviewThreads"]["nodes"]=[]

    def test_inference(self):
        self.quiet()
        self.assertEqual(self.row()["basis"],"Inferred")
        self.commit["committedDate"]="2026-04-30T00:00:01Z"
        self.assertEqual(self.row()["stage"],"waiting")
        self.commit["committedDate"]="2026-04-30T00:00:00Z"
        self.assertEqual(self.row()["stage"],"ready")
        self.pr["timelineItems"]["nodes"]=[{"createdAt":"2026-04-30T06:00:00Z"}]
        self.assertEqual(self.row()["stage"],"waiting")

    def test_new_check(self):
        self.quiet()
        self.checks[0]["startedAt"]="2026-04-30T06:00:00Z"
        self.assertIsNone(self.row()["basis"])

    def test_checks_required(self):
        self.quiet()
        self.checks[0]["name"]="DCO"
        self.assertEqual(self.row()["ci"],"Limited")
        self.assertIsNone(self.row()["priority"])
        self.checks.append({"context":"docs/readthedocs.org:vllm-speculators","state":"SUCCESS"})
        self.assertEqual(self.row()["stage"],"waiting")
        self.pr["files"]["nodes"][0]["path"]="docs/guide.md"
        self.assertEqual(self.row()["basis"],"Inferred")

    def test_open_thread_blocks_old_and_current(self):
        self.thread["isResolved"]=False
        self.assertEqual(self.row()["stage"],"held")
        self.review["commit"]["oid"]="old"
        self.assertEqual(self.row()["stage"],"held")
        self.thread["isResolved"]=True
        self.assertEqual(self.row()["basis"],"Inferred")

    def test_no_forged_feedback(self):
        self.review["author"]["databaseId"]=43
        self.thread["comments"]["nodes"][0]["author"]["databaseId"]=43
        self.assertEqual(self.row()["basis"],"Inferred")

    def test_unresolved_review_text(self):
        self.review["body"]="Please add tests."
        self.assertEqual(self.row()["stage"],"waiting")
        self.review["commit"]["oid"]="old"
        self.assertEqual(self.row()["stage"],"waiting")

    def test_partial_history(self):
        self.pr["reviewThreads"]["pageInfo"]["hasNextPage"]=True
        self.assertEqual(self.row()["stage"],"held")

    def test_race(self):
        self.commit["oid"]="previous"
        with self.assertRaises(RuntimeError):
            self.row()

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
        self.assertEqual(rank({"documentation"},8,20,"Passing")[0],2)

    def test_slack(self):
        import notify
        r = self.row()
        self.assertEqual(notify.select([r],[]),[])
        r.update(priority=0, title="<!channel> <@U12345678>")
        self.assertEqual(notify.select([r],[]),[r])
        self.assertEqual(notify.select([r],[notify.key(r)]),[])
        blocks = notify.message([r,r],{"bob":"U12345678"})["blocks"]
        formatted = "".join(b["text"]["text"] for b in blocks if b["text"]["type"]=="mrkdwn")
        self.assertIn(r["basis"],formatted)
        self.assertNotIn("<!channel>",formatted)
        self.assertEqual(formatted.count("<@U12345678>"),1)
        r["stage"]="active"
        self.assertFalse(notify.select([r],[]))
