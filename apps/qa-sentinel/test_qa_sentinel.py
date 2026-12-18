import unittest
from qa_sentinel import Issue, classify, severity, fingerprint, triage, report, OpenMinionRunner
class T(unittest.TestCase):
    def test_security_first(self): self.assertEqual(classify(Issue("token leak in log")),"security")
    def test_bug(self): self.assertEqual(classify(Issue("app crash on save")),"bug")
    def test_feature_capped(self): self.assertLessEqual(severity(Issue("add feature crash panel")),35)
    def test_blocker(self): self.assertGreaterEqual(severity(Issue("Crash corrupt data","panic",["blocker"])),70)
    def test_fingerprint_order(self):
        self.assertEqual(fingerprint(Issue("Crash on startup")),fingerprint(Issue("startup crash")))
    def test_duplicate_detected(self):
        rows=triage([Issue("Crash on startup"),Issue("Crash on startup")])
        self.assertTrue(any(r["duplicate_of"] for r in rows) or len({r["fingerprint"] for r in rows})==1)
    def test_report_verdict(self):
        self.assertIn("DO NOT SHIP",report(triage([Issue("Crash corrupt","panic data",["blocker"])])))
        self.assertIn("No release blockers",report(triage([Issue("Add dark mode")])))
    def test_openminion_adapter_injected(self):
        r=OpenMinionRunner(run_fn=lambda prompt:"explained:"+str("blocker" in prompt.lower() or "QA" in prompt))
        self.assertTrue(r.explain(triage([Issue("Crash")])).startswith("explained:"))
    def test_sorted_by_severity(self):
        rows=triage([Issue("Add dark mode"),Issue("Token leak auth secret")])
        self.assertGreaterEqual(rows[0]["severity"],rows[1]["severity"])
if __name__=="__main__": unittest.main()
