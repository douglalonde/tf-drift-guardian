import subprocess, threading, time, unittest
from types import SimpleNamespace as NS
from unittest import mock
from drift_guardian import auth, acks


def reset():
    auth.STATE.update(running=False, msg="", url=""); auth.LAST.update(at=0, v=None); auth.LAST.pop("full", None)


class Check(unittest.TestCase):
    def setUp(self):
        reset(); self.p = [mock.patch.object(acks, "account", return_value="me"), mock.patch.object(auth, "_log")]
        [x.start() for x in self.p]; self.addCleanup(lambda: [x.stop() for x in self.p])

    def test_a_timeout_is_not_a_broken_login(self):
        def run(cmd, **k): raise subprocess.TimeoutExpired(cmd, 20)
        r = auth.check(run)
        self.assertTrue(r["gcloud"] and r["adc"]); self.assertEqual(sorted(r["unsure"]), ["adc", "gcloud"])          # no sign-in popup

    def test_a_gone_login_is_reported(self):
        def run(cmd, **k): return NS(returncode=1, stdout="", stderr="ERROR: (gcloud.auth.print-access-token) You do not currently have an active account selected.")
        r = auth.check(run)
        self.assertFalse(r["gcloud"]); self.assertFalse(r["adc"]); self.assertEqual(r["unsure"], [])

    def test_a_good_login(self):
        r = auth.check(lambda cmd, **k: NS(returncode=0, stdout="tok\n", stderr=""))
        self.assertTrue(r["gcloud"] and r["adc"]); self.assertEqual(r["unsure"], [])

    def test_no_retry_when_the_login_is_gone(self):
        calls = []
        def run(cmd, **k): calls.append(cmd); return NS(returncode=1, stdout="", stderr="Reauthentication failed. Please run: gcloud auth login")
        auth.check(run); self.assertEqual(len(calls), 2)          # one try each for gcloud and adc, no second attempt


class Reauth(unittest.TestCase):
    def setUp(self):
        reset(); self.p = [mock.patch.object(acks, "own_login_env", return_value={}), mock.patch.object(auth.config, "tool", return_value="gcloud")]
        [x.start() for x in self.p]; self.addCleanup(lambda: [x.stop() for x in self.p])

    def wait(self):
        for _ in range(200):
            if not auth.STATE["running"]: return
            time.sleep(0.02)
        raise AssertionError("still running")

    def test_the_tab_is_opened_before_gcloud_starts_and_gcloud_does_not_open_another(self):
        order = []
        def opener(cmd, **k): order.append(("open", cmd[1])); return NS(returncode=0)
        def login(g, args, env, open_real): order.append(("login", open_real)); return 0, ""
        auth.start_reauth(login=login, force=True, holding="http://127.0.0.1:1/signin?t=x", opener=opener); self.wait()
        self.assertEqual(order[0], ("open", "http://127.0.0.1:1/signin?t=x")); self.assertEqual(order.count(("login", False)), 2)      # gcloud login, then application-default login
        self.assertEqual([o for o in order if o[0] == "open"].__len__(), 2)

    def test_without_a_holding_page_the_link_is_opened_as_before(self):
        seen = []
        auth.start_reauth(login=lambda g, a, e, open_real: (seen.append(open_real), (0, ""))[1], force=True); self.wait()
        self.assertEqual(seen, [True, True])
        seen.clear()
        auth.start_reauth(login=lambda g, a, e, open_real: (seen.append(open_real), (0, ""))[1], force=True, holding="u", opener=lambda *a, **k: NS(returncode=1)); self.wait()
        self.assertEqual(seen, [True, True])          # the tab could not be opened: fall back

    def test_status_does_not_run_gcloud_while_signing_in(self):
        auth.STATE.update(running=True, url="https://accounts.google.com/x")
        with mock.patch.object(auth, "check", side_effect=AssertionError("must not check")):
            r = auth.status()
        self.assertTrue(r["running"]); self.assertEqual(r["url"], "https://accounts.google.com/x")


if __name__ == "__main__":
    unittest.main()
