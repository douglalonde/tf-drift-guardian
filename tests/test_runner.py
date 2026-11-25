import json, os, tempfile, threading, time, unittest
from unittest import mock
from drift_guardian import runner, codegen, terraform_local, acks, act


def doc():
    f = lambda i, **k: dict({"id": i, "project": "p1", "category": "new_in_gcp", "title": "T" + i, "name": i, "details": "", "tf_type": "google_storage_bucket",
                             "asset": {"assetType": "storage.googleapis.com/Bucket", "name": "//x/" + i}, "options": [{"key": "add"}, {"key": "remove"}, {"key": "leave"}, {"key": "gcp_to_tf"}, {"key": "apply"}],
                             "delete_cmd": "gcloud storage buckets delete gs://" + i, "address": "google_storage_bucket." + i}, **k)
    return {"run_id": "r1", "findings": [f("a"), f("b"), f("c")], "projects": [{"project": "p1", "tfdir": "/x"}]}


class FakeRun:
    def __init__(self, rc_plan=2): self.calls, self.rc_plan = [], rc_plan
    def __call__(self, job, cmd, cwd, env, timeout=0):
        self.calls.append(cmd)
        if "plan" in cmd:
            job.log("Plan: 1 to add, 0 to change, 1 to destroy."); return self.rc_plan, "x will be destroyed\nPlan: 1 to add, 0 to change, 1 to destroy.\n"
        return 0, "ok"


def wait(job, states):
    for _ in range(200):
        if job.state not in states: return
        time.sleep(0.02)
    raise AssertionError(job.state)


class T(unittest.TestCase):
    def setUp(self):
        runner.JOBS.clear()
        self.cfg = {"projects": [{"project": "p1", "tf_path": "/x", "terraform_bin": "tf"}], "workdir": tempfile.mkdtemp()}
        self.p = [mock.patch.object(terraform_local, "master_tree", return_value=("c", tempfile.mkdtemp())), mock.patch.object(acks, "add")]
        self.m = [x.start() for x in self.p]; self.addCleanup(lambda: [x.stop() for x in self.p])

    def test_plan_targets_then_apply_exactly_the_saved_plan(self):
        run = FakeRun()
        os.makedirs(os.path.join(self.m[0].return_value[1], ".terraform"))
        j = runner.start_plan(self.cfg, doc(), [{"id": "a", "option": "gcp_to_tf"}, {"id": "b", "option": "leave"}], [], "me", run)
        wait(j, ("planning",))
        self.assertEqual(j.state, "planned")
        plan = [c for c in run.calls if "plan" in c][0]
        self.assertIn("-target=google_storage_bucket.a", plan); self.assertNotIn("-target=google_storage_bucket.b", plan)
        self.assertTrue(j.view()["plans"][0]["warnings"])           # the destroy is surfaced
        runner.start_apply(j.id, self.cfg, False, run); wait(j, ("applying",))
        self.assertEqual(j.state, "applied")
        self.assertEqual([c for c in run.calls if "apply" in c][0][-1], runner.PLANFILE)
        with self.assertRaises(ValueError): runner.start_apply(j.id, self.cfg, False, run)

    def test_ignore_needs_name_and_nothing_selected_rejected(self):
        with self.assertRaises(ValueError): runner.start_plan(self.cfg, doc(), [], [], "me")
        with self.assertRaises(ValueError): runner.start_plan(self.cfg, doc(), [], [{"id": "a"}], "  ")
        self.assertTrue(runner._BUSY.acquire(blocking=False)); runner._BUSY.release()   # the failed requests did not leave it locked

    def test_remove_is_a_gcloud_delete_only_on_request(self):
        run = FakeRun()
        j = runner.start_plan(self.cfg, doc(), [{"id": "c", "option": "remove"}], [{"id": "a", "note": "n"}], "me", run); wait(j, ("planning",))
        self.assertEqual(j.state, "planned"); self.assertEqual(self.m[1].call_count, 1)
        self.assertFalse(any("plan" in c for c in run.calls))
        with self.assertRaises(ValueError): runner.start_apply(j.id, self.cfg, False, run)
        with mock.patch.object(runner.config, "tool", return_value="gcloud"):
            runner.start_delete(j.id, self.cfg, {"d0"}, run); wait(j, ("deleting",))
        self.assertEqual(run.calls[-1], ["gcloud", "storage", "buckets", "delete", "gs://c", "--quiet"]); self.assertEqual(j.deletes[0]["done"], "deleted")

    def test_direct_commit_after_apply_not_before(self):
        run = FakeRun(); os.makedirs(os.path.join(self.m[0].return_value[1], ".terraform"))
        prep = {"base": "master", "branch": "b", "wt": "/w", "title": "t", "body": "", "tfdir": "/x", "targets": []}
        with mock.patch.object(codegen, "prepare_batch", return_value=prep), mock.patch.object(codegen, "publish_direct", return_value="abc123") as pd:
            j = runner.start_plan(self.cfg, doc(), [{"id": "a", "option": "add"}], [], "me", run); wait(j, ("planning",))
            pd.assert_not_called()
            runner.start_apply(j.id, self.cfg, False, run, direct=True); wait(j, ("applying",))
            pd.assert_called_once_with(prep); self.assertEqual(j.state, "applied"); self.assertTrue(any("directly to master" in l for l in j.lines))

    def test_parse_targets(self):
        self.assertEqual(codegen.parse_targets('done\nTARGETS: ["google_storage_bucket.a", "x; rm -rf"]'), ["google_storage_bucket.a"][:1] if False else ["google_storage_bucket.a"])
        self.assertEqual(codegen.parse_targets("no line"), [])

    def test_groups_cover_every_option_with_a_task(self):
        self.assertEqual(act.GROUP["edit_add"], "add"); self.assertEqual(act.GROUP["remove_tf"], "remove"); self.assertEqual(act.GROUP["gcp_to_tf"], "edit")


class StaleToken(unittest.TestCase):
    def test_401_gets_one_fresh_token_then_succeeds(self):
        import io, urllib.error, urllib.request
        toks = iter(["old", "new"]); seen = []
        def fake_open(req, timeout=0):
            seen.append(req.get_header("Authorization"))
            if len(seen) == 1:
                raise urllib.error.HTTPError(req.full_url, 401, "Invalid", {}, io.BytesIO(b"x"))
            class R: headers = {"x-generation": "1"}
            return R()
        g = acks.GCS("gs://b/o.json", token_fn=lambda: (acks._TOK.update(v=None), next(toks))[1])
        with mock.patch.object(urllib.request, "urlopen", fake_open):
            g._req("GET", "http://x")
        self.assertEqual(seen, ["Bearer old", "Bearer new"])


class AuthT(unittest.TestCase):
    def test_check_and_reauth_only_broken_logins(self):
        from drift_guardian import auth
        calls = []
        class R:
            def __init__(s, rc, out=""): s.returncode, s.stdout, s.stderr = rc, out, ""
        def run(cmd, **k):
            calls.append(cmd[1:]); return R(1) if cmd[1:3] == ["auth", "application-default"] and "print-access-token" in cmd else R(0, "tok")
        with mock.patch.object(acks, "account", return_value="me@x"):
            st = auth.check(run)
        self.assertEqual((st["gcloud"], st["adc"]), (True, False))
        calls.clear(); auth.STATE["running"] = False
        def run2(cmd, **k): calls.append(cmd[1:]); return None
        auth.start_reauth(run2, now=st, login=lambda g, a, e: run2([g] + a) and (0, 'ok'))
        for _ in range(100):
            if not auth.STATE["running"]: break
            time.sleep(0.02)
        self.assertEqual(calls, [["auth", "application-default", "login"]])
        self.assertTrue(auth.is_auth_error("HTTP 401 Invalid Credentials")); self.assertFalse(auth.is_auth_error("plan failed: quota"))


class SetupT(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(); p = mock.patch.dict(os.environ, {"DRIFT_HOME": self.home}); p.start(); self.addCleanup(p.stop)

    def test_first_launch_save_validate_and_keep_other_settings(self):
        from drift_guardian import webconfig as w
        self.assertTrue(w.needs_setup())
        good = {"project": "np-ca-finance", "repo_url": "git@bitbucket.org:thdca/merchdevops.git", "tf_dir": "a/b", "branch": "master", "scm": "bitbucket", "enabled": True}
        for bad in ({"repo_url": "-oProxyCommand=x"}, {"repo_url": "https://u:pw@host/x.git"}, {"tf_dir": "../x"}, {"project": "Bad_ID"}, {"branch": "--force"}, {"scm": "svn"}):
            with self.assertRaises(ValueError): w.save([dict(good, **bad)])
        self.assertEqual(w.save([good]), 1); self.assertFalse(w.needs_setup())
        c = w.read(); c["projects"][0]["stacks"] = [{"name": "s"}]; c["projects"][0]["tf_path"] = "/old"; c["acknowledged_store"] = "gs://x/y"; json.dump(c, open(w.path(), "w"))
        w.save([dict(good, tf_dir="c/d")]); c = w.read()
        self.assertEqual((c["projects"][0]["tf_dir"], c["projects"][0]["stacks"], c["acknowledged_store"]), ("c/d", [{"name": "s"}], "gs://x/y"))
        self.assertNotIn("tf_path", c["projects"][0]); self.assertTrue(os.path.exists(w.path() + ".bak-setup"))

    def test_find_roots_guesses_project_and_skips_modules(self):
        from drift_guardian import webconfig as w, terraform_local as t
        files = {"env/prod/main.tf": 'provider "google" {\n project = "pr-ca-demo"\n}\nresource "x" "y" {}\n', "modules/m/main.tf": 'resource "a" "b" {}\n', "docs/readme.tf": "x"}
        def git(args, cwd, timeout=0):
            if args[0] == "ls-tree": return "\n".join(files) + "\n"
            if args[0] == "show": return files[args[1].split(":", 1)[1]]
            return ""
        with mock.patch.object(t, "source", return_value=("/r", "x")):
            r = w.find_roots("git@h:o/r.git", "master", self.home, git=git)
        self.assertEqual(r, [{"tf_dir": "env/prod", "gcp_project": "pr-ca-demo", "files": 1}])


class PlanErrorsT(T):
    def test_plan_with_errors_is_never_applied(self):
        class Run(FakeRun):
            def __call__(s, job, cmd, cwd, env, timeout=0):
                s.calls.append(cmd)
                if "plan" in cmd:
                    return 2, 'Warning: Failed to decode resource from state\n\nError decoding "google_container_cluster.x" from prior state:\nunsupported attribute "host_maintenance_policy"\n  # google_container_cluster.x will be updated in-place\nPlan: 0 to add, 4 to change, 0 to destroy.\n'
                return 0, "ok"
        run = Run(); os.makedirs(os.path.join(self.m[0].return_value[1], ".terraform"))
        j = runner.start_plan(self.cfg, doc(), [{"id": "a", "option": "gcp_to_tf"}], [], "me", run); wait(j, ("planning",))
        v = j.view()["plans"][0]
        self.assertTrue(v["changes"]); self.assertTrue(v["errors"])
        with self.assertRaises(ValueError): runner.start_apply(j.id, self.cfg, False, run)
        self.assertFalse(any("apply" in c for c in run.calls))


class ImportsT(unittest.TestCase):
    def _repo(self):
        import subprocess
        d = tempfile.mkdtemp(); sh = lambda *a: subprocess.run(a, cwd=d, check=True, capture_output=True)
        sh("git", "init", "-q"); sh("git", "config", "user.email", "a@b"); sh("git", "config", "user.name", "t")
        open(d + "/main.tf", "w").write('resource "a" "b" {}\n'); sh("git", "add", "-A"); sh("git", "commit", "-qm", "x")
        return d, {"wt": d, "tfdir": d}

    def test_import_file_removed_and_other_import_blocks_refused(self):
        d, prep = self._repo()
        open(d + "/" + codegen.IMPORT_FILE, "w").write('import {\n to = a.b\n id = "x"\n}\n')
        open(d + "/main.tf", "a").write('resource "a" "c" {}\n')
        codegen.strip_imports(prep)
        self.assertFalse(os.path.exists(d + "/" + codegen.IMPORT_FILE))
        open(d + "/main.tf", "a").write('import {\n to = a.c\n id = "y"\n}\n')
        with self.assertRaises(RuntimeError): codegen.strip_imports(prep)
        open(d + "/main.tf", "w").write('resource "a" "b" {}\n'); open(d + "/new.tf", "w").write('import {\n to = a.c\n id = "y"\n}\n')
        with self.assertRaises(RuntimeError): codegen.strip_imports(prep)


class PinsT(unittest.TestCase):
    def test_pins_written_detected_and_removed(self):
        from drift_guardian import terraform_local as t
        d = tempfile.mkdtemp(); cp = {"provider_pins": {"google": "7.46.2"}}
        self.assertTrue(t.apply_pins(cp, d)); self.assertIn('version = "7.46.2"', open(d + "/" + t.PIN_FILE).read())
        t.record_pins(cp, d); self.assertFalse(t.apply_pins(cp, d))                      # unchanged since the last init
        self.assertTrue(t.apply_pins({"provider_pins": {"google": "7.50.0"}}, d))        # changed: init -upgrade needed
        self.assertTrue(t.apply_pins({}, d)); self.assertFalse(os.path.exists(d + "/" + t.PIN_FILE))
        with self.assertRaises(ValueError): t.apply_pins({"provider_pins": {"google": "1.0\"\n}"}}, d)


class JudgeT(unittest.TestCase):
    OUT = ('Warning: Failed to decode resource from state\n\nError decoding\n"google_container_node_pool.p1" from prior state: unsupported attribute "x"\n'
           '  # google_storage_bucket.b1 will be imported\n')

    def test_decode_warning_for_unrelated_resource_is_a_note_only(self):
        errs, note = runner.judge(self.OUT, ["google_storage_bucket.b1"])
        self.assertEqual(errs, []); self.assertIn("NOT part of this plan", note)

    def test_decode_warning_for_a_resource_in_the_plan_blocks(self):
        out = self.OUT + "  # google_container_node_pool.p1 will be updated in-place\n"
        errs, note = runner.judge(out, [])
        self.assertTrue(errs); self.assertIsNone(note)

    def test_real_errors_always_block(self):
        errs, _ = runner.judge("Error: Invalid reference\n", [])
        self.assertEqual(errs, ["Error: Invalid reference"])


class LocateDirTest(unittest.TestCase):
    def setUp(self):
        import subprocess, tempfile
        self.t = tempfile.mkdtemp(); o = os.path.join(self.t, "origin"); self.c = os.path.join(self.t, "clone")
        g = lambda args, cwd: subprocess.run(["git"] + args, cwd=cwd, check=True, capture_output=True)
        for d, body in (("infra/terraform/pr-a-merch", 'resource "x" "y" {}\n'), ("zz/pr-a-merch", 'resource "x" "y" {}\n'), ("other/stack", 'project = "np-b-fin"\nresource "x" "y" {}\n'),
                        ("misc/thing/np-c-xyz", 'resource "x" "y" {}\n')):
            os.makedirs(os.path.join(o, d)); open(os.path.join(o, d, "main.tf"), "w").write(body)
        g(["init", "-q", "-b", "master"], self.t) if False else None
        os.makedirs(o, exist_ok=True); g(["init", "-q", "-b", "master"], o); g(["add", "-A"], o)
        g(["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"], o); g(["clone", "-q", o, self.c], self.t)

    def test_by_name_prefers_terraform_folder(self):
        from drift_guardian import terraform_local as tl
        self.assertEqual(tl.locate_dir(self.c, "master", "pr-a-merch"), "infra/terraform/pr-a-merch")
        self.assertEqual(tl.locate_dir(self.c, "master", "np-c-xyz"), "misc/thing/np-c-xyz")   # not under a terraform folder: still found

    def test_by_project_setting_and_none(self):
        from drift_guardian import terraform_local as tl
        self.assertEqual(tl.locate_dir(self.c, "master", "np-b-fin"), "other/stack")
        self.assertIsNone(tl.locate_dir(self.c, "master", "no-such-project"))

    def test_guess_project(self):
        from drift_guardian import terraform_local as tl
        self.assertEqual(tl.guess_project(self.c, "master", "infra/terraform/pr-a-merch"), "pr-a-merch")
        self.assertEqual(tl.guess_project(self.c, "master", "other/stack"), "np-b-fin")

    def test_resolve_leaves_complete_rows_alone(self):
        from drift_guardian import webconfig
        rows = [{"project": "pr-a-merch", "repo_url": "git@x.org:o/r.git", "tf_dir": "a/b"}]
        self.assertEqual(webconfig.resolve(rows, self.t), rows)

    def test_terraform_found_without_path(self):
        from drift_guardian import config
        self.assertTrue(config.tool({}, "terraform").endswith("terraform"))
