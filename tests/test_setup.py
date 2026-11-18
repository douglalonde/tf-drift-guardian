import json, os, stat, subprocess, tempfile, unittest
from unittest import mock
from drift_guardian import config, setup as su

def git(cwd, *a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout

class SetupTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.home = os.path.join(self.d, "home")
        self.tf = os.path.join(self.d, "repo", "tf"); os.makedirs(self.tf)
        git(self.d + "/repo", "init", "-q"); open(self.tf + "/main.tf", "w").write("# x\n")
        git(self.d + "/repo", "remote", "add", "origin", "git@bitbucket.org:thdca/x.git")
        self.tools = {"python3": "/usr/bin/python3", "git": "/usr/bin/git", "terraform": "/opt/h/bin/terraform", "gcloud": "/opt/g/bin/gcloud", "claude": None, "gh": None}

    def run_install(self, answers, secrets):
        a, s, out = iter(answers), iter(secrets), []
        with mock.patch.object(su, "ensure_venv", lambda o: "/venv/python"), mock.patch.object(su.sys, "platform", "linux"):
            rc = su.install(ask=lambda p: next(a), secret=lambda p: next(s), out=out.append, home=self.home, tools=self.tools)
        return rc, "\n".join(out)

    def test_env_file_is_private_merged_and_quoted(self):
        p = os.path.join(self.home, "env")
        su.write_env(p, {"SLACK_BOT_TOKEN": "xoxb-1", "JIRA_EMAIL": "a b@x"}); su.write_env(p, {"SLACK_APP_TOKEN": "xapp 2", "JIRA_EMAIL": ""})
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertEqual(config.read_env_file(p), {"SLACK_BOT_TOKEN": "xoxb-1", "JIRA_EMAIL": "a b@x", "SLACK_APP_TOKEN": "xapp 2"})    # blank keeps, new adds
        sh = subprocess.run(["sh", "-c", ". %s; echo \"$SLACK_APP_TOKEN\"" % p], capture_output=True, text=True).stdout.strip()
        self.assertEqual(sh, "xapp 2")                                                                                                   # same file works when sourced

    def test_load_env_never_overrides(self):
        p = os.path.join(self.d, "env"); su.write_env(p, {"ZZ_A": "file", "ZZ_B": "file"})
        with mock.patch.dict(os.environ, {"ZZ_A": "real"}):
            config.load_env(p); self.assertEqual(os.environ["ZZ_A"], "real"); self.assertEqual(os.environ["ZZ_B"], "file")
        os.environ.pop("ZZ_B", None)

    def test_full_guided_install_writes_config_and_secrets_in_one_folder(self):
        rc, out = self.run_install(["C123", "", "", "tfe@x.iam.gserviceaccount.com", "np-ca-finance", self.tf, "", "", "me@x.com", "me@x.com", "bbuser"],
                                   ["xoxb", "xapp", "jira-tok", "bb-tok"])
        self.assertEqual(rc, 0, out)
        cfg = json.load(open(self.home + "/config.json"))
        self.assertEqual(cfg["devops_channel"], "C123"); self.assertEqual(cfg["projects"][0]["scm"], "bitbucket"); self.assertEqual(cfg["projects"][0]["branch"], "master")
        self.assertNotIn("xoxb", json.dumps(cfg))                                                                                       # no secret in config.json
        env = config.read_env_file(self.home + "/env")
        self.assertEqual(env["SLACK_BOT_TOKEN"], "xoxb"); self.assertEqual(env["BITBUCKET_TOKEN"], "bb-tok"); self.assertEqual(env["JIRA_EMAIL"], "me@x.com")
        self.assertEqual(sorted(os.listdir(self.home))[:2], ["config.json", "env"]); self.assertIn("All good", out)

    def test_bad_terraform_folder_is_refused_and_asked_again(self):
        rc, out = self.run_install(["C1", "", "", "", "p", "/no/such", "p", self.tf, "", "", "", "", ""], ["a", "b", "c", "d"])
        self.assertIn("is not a folder", out); self.assertEqual(json.load(open(self.home + "/config.json"))["projects"][0]["tf_path"], self.tf)

    def test_missing_required_tool_stops_with_a_clear_message(self):
        self.tools["terraform"] = None
        rc, out = self.run_install([], [])
        self.assertEqual(rc, 1); self.assertIn("terraform not found", out); self.assertFalse(os.path.exists(self.home + "/config.json"))

    def test_doctor_names_every_gap(self):
        os.makedirs(self.home); json.dump({"devops_channel": "REPLACE_X", "projects": [{"project": "p", "tf_path": "/nope"}]}, open(self.home + "/config.json", "w"))
        bad = "\n".join(su.doctor_problems(self.home, self.tools))
        for want in ("/nope", "devops_channel", "REPLACE", "SLACK_BOT_TOKEN", "BITBUCKET_TOKEN"): self.assertIn(want, bad)

    def test_doctor_flags_a_world_readable_secrets_file(self):
        su.write_env(self.home + "/env", {"SLACK_BOT_TOKEN": "x"}); os.chmod(self.home + "/env", 0o644)
        json.dump({"devops_channel": "C1", "projects": []}, open(self.home + "/config.json", "w"))
        self.assertIn("readable by other users", "\n".join(su.doctor_problems(self.home, self.tools)))

    def test_launchd_files_have_no_personal_paths_and_a_usable_path(self):
        b = su.plist_bytes("l", ["/v/py", "-m", "drift_guardian.main", "scan"], "/r", su.launchd_path(self.tools), "/h/log", schedule=su.WEEKDAYS_7AM)
        import plistlib; d = plistlib.loads(b)
        self.assertIn("/opt/h/bin", d["EnvironmentVariables"]["PATH"]); self.assertEqual(len(d["StartCalendarInterval"]), 5); self.assertNotIn("DXL1TTE", b.decode())

    def test_repo_has_no_personal_paths(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for dp, dn, fn in os.walk(root):
            dn[:] = [x for x in dn if x not in (".git", ".venv", "__pycache__")]
            for f in fn:
                if f.endswith((".py", ".json", ".sh", ".md", ".plist")) and f != "test_setup.py":
                    with open(os.path.join(dp, f), errors="ignore") as fh: self.assertNotIn("DXL1TTE", fh.read(), f)

if __name__ == "__main__": unittest.main()
