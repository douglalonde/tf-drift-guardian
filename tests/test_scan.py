import os, unittest
from drift_guardian import plan_parser, auditlog
F = os.path.join(os.path.dirname(__file__), "fixtures")

class T(unittest.TestCase):
    def setUp(self):
        import json
        self.p = plan_parser.parse(open(F + "/plan.txt").read()); self.ev = json.load(open(F + "/events.json"))
    def test_parse(self):
        self.assertEqual([d["address"] for d in self.p["drift"]], ["google_project_iam_member.sa_pricing_sql", "google_compute_firewall.allow_x"])
        self.assertEqual([d["address"] for d in self.p["pending"]], ["google_kms_key_ring.new"])  # not drift
    def test_attribution(self):
        who, conf, _ = auditlog.attribute(self.p["drift"][0], self.ev, set())
        self.assertEqual((who, conf), ("jane.doe@homedepot.com", "matched"))
    def test_automation_principal_ignored(self):
        who, conf, _ = auditlog.attribute(self.p["drift"][1], self.ev, {"tfe-runner@np-ca-merch.iam.gserviceaccount.com"})
        self.assertIsNone(who)
if __name__ == "__main__": unittest.main()

class R(unittest.TestCase):
    def test_report_rows_and_notes_column(self):
        import json
        from drift_guardian import report
        p = plan_parser.parse(open(F + "/plan.txt").read()); ev = json.load(open(F + "/events.json"))
        for f in p["drift"]:
            f["actors"] = auditlog.attribute_all(f, ev, set()); f["when"] = max((a["time"] for a in f["actors"]), default=None); f["jira"] = []
        md = report.canvas_markdown([{"project": "x", "rows": p["drift"], "pending": 1, "skipped": [], "error": None, "lookback": 30}], [], report.datetime.datetime.now(report.ET))
        self.assertIn("| Notes |", md); self.assertIn("jane.doe@homedepot.com", md); self.assertIn("Nov 16, 2026 10:02 AM ET", md)
    def test_notifications_off_by_default(self):
        from drift_guardian import main
        self.assertFalse(main.notify_on({}, "devops")); self.assertTrue(main.notify_on({"notify": {"devops": True}}, "devops"))
