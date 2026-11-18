import os, subprocess, tempfile, unittest
from drift_guardian import terraform_local as tl

def git(cwd, *a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

class MasterTree(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); d = self.d
        git(d, "init", "-q", "--bare", "-b", "master", "origin.git")
        git(d, "clone", "-q", "origin.git", "me"); self.me = os.path.join(d, "me")
        os.makedirs(os.path.join(self.me, "gcp/proj")); self.f = os.path.join(self.me, "gcp/proj/main.tf")
        open(self.f, "w").write("# v1\n"); git(self.me, "add", "-A"); git(self.me, "commit", "-qm", "v1"); git(self.me, "push", "-q", "origin", "HEAD:master")
        self.proj = {"project": "p", "tf_path": os.path.join(self.me, "gcp/proj"), "branch": "master"}; self.work = os.path.join(d, "work")

    def test_plans_origin_master_not_the_local_checkout(self):
        other = os.path.join(self.d, "other"); git(self.d, "clone", "-q", "origin.git", "other")     # someone else pushes v2 to master
        open(os.path.join(other, "gcp/proj/main.tf"), "w").write("# v2\n"); git(other, "commit", "-qam", "v2"); git(other, "push", "-q", "origin", "HEAD:master")
        git(self.me, "checkout", "-q", "-b", "feature"); open(self.f, "w").write("# my uncommitted edit\n")     # behind master, on a branch, dirty
        commit, tfdir = tl.master_tree(self.proj, self.work)
        self.assertEqual(open(os.path.join(tfdir, "main.tf")).read(), "# v2\n")
        self.assertEqual(commit, git(other, "rev-parse", "HEAD")); self.assertTrue(tfdir.startswith(self.work))
        self.assertEqual(open(self.f).read(), "# my uncommitted edit\n"); self.assertEqual(git(self.me, "branch", "--show-current"), "feature")   # untouched

    def test_second_run_picks_up_new_commits_and_keeps_terraform_dir(self):
        _, tfdir = tl.master_tree(self.proj, self.work); os.makedirs(os.path.join(tfdir, ".terraform"))
        open(self.f, "w").write("# v3\n"); git(self.me, "commit", "-qam", "v3"); git(self.me, "push", "-q", "origin", "HEAD:master")
        _, tfdir2 = tl.master_tree(self.proj, self.work)
        self.assertEqual(open(os.path.join(tfdir2, "main.tf")).read(), "# v3\n")

    def test_fetch_failure_is_an_error_not_a_stale_scan(self):
        git(self.me, "remote", "set-url", "origin", os.path.join(self.d, "nowhere.git"))
        with self.assertRaises(RuntimeError): tl.master_tree(self.proj, self.work)

if __name__ == "__main__": unittest.main()
