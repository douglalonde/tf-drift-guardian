"""After a human approves 'permanent': a local headless Claude edits the .tf in the app's own clone on a
branch, then a PR is opened. NEVER applies - the normal TFE merge pipeline does that after review."""
import os, subprocess

def _sh(cmd, cwd):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
    if r.returncode: raise RuntimeError("%s failed: %s" % (cmd[0], (r.stderr or r.stdout)[-400:]))
    return r.stdout

def _bitbucket_pr(repo, branch, base, title, body):
    import base64, json, re, urllib.request
    url = _sh(["git", "remote", "get-url", "origin"], repo).strip()
    m = re.search(r"bitbucket\.org[:/]([^/]+)/([^/.]+)", url)
    if not m: raise RuntimeError("origin is not a Bitbucket remote: " + url)
    auth = base64.b64encode(("%s:%s" % (os.environ["BITBUCKET_USER"], os.environ["BITBUCKET_TOKEN"])).encode()).decode()
    req = urllib.request.Request("https://api.bitbucket.org/2.0/repositories/%s/%s/pullrequests" % m.groups(),
        data=json.dumps({"title": title, "description": body, "source": {"branch": {"name": branch}},
                         "destination": {"branch": {"name": base}}}).encode(),
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))["links"]["html"]["href"]

def open_pr(cfg_proj, workdir_root, f, jira_key, claude="claude", gh="gh"):
    """Works in a throwaway git WORKTREE so the user's own (possibly dirty) checkout is never touched."""
    src = os.path.expanduser(cfg_proj.get("tf_path") or os.path.join(workdir_root, cfg_proj["project"], cfg_proj.get("tf_dir", "core")))
    root = _sh(["git", "rev-parse", "--show-toplevel"], src).strip()
    rel = os.path.relpath(src, root)
    base = cfg_proj.get("branch", "master")
    branch = "%s-drift-codify-%s" % (jira_key, f["id"])
    wt = os.path.join(workdir_root, "worktrees", branch)
    _sh(["git", "fetch", "-q", "origin", base], root)
    _sh(["git", "worktree", "add", "-q", "-B", branch, wt, "origin/" + base], root)
    tfdir = os.path.join(wt, rel)
    prompt = ("Terraform drift in GCP project %s: %s. The author confirmed the console change is PERMANENT. "
              "Edit the .tf files so Terraform matches what is deployed (declare it, or add an import block if unmanaged). "
              "Follow the existing layout/naming. Verify with terraform fmt/validate/plan. NEVER run terraform apply, import or state "
              "commands. Do not touch Secret Manager resources.\nDrift diff:\n%s") % (cfg_proj["project"], f["address"], f["diff"])
    _sh([claude, "-p", prompt, "--allowedTools", "Read", "Edit", "Write", "Bash(terraform fmt:*)", "Bash(terraform validate:*)",
         "Bash(terraform init:*)", "Bash(terraform plan:*)", "Bash(gcloud * describe:*)", "Bash(gcloud * list:*)"], tfdir)
    if not _sh(["git", "status", "--porcelain"], wt).strip():
        raise RuntimeError("codegen produced no changes")
    title = "%s: codify drift on %s" % (jira_key, f["address"])
    body = "Console change confirmed permanent by its author. Review the plan before merging.\n\n🤖 Generated with Claude Code at The Home Depot"
    _sh(["git", "add", "-A"], wt)
    _sh(["git", "commit", "-q", "-m", title + "\n\n🤖 Generated with Claude Code at The Home Depot\n\nCo-Authored-By: Claude <noreply@anthropic.com>"], wt)
    _sh(["git", "push", "-q", "-u", "origin", branch], wt)
    if cfg_proj.get("scm", "github") == "bitbucket":
        return _bitbucket_pr(wt, branch, base, title, body)
    return _sh([gh, "pr", "create", "--title", title, "--body", body], wt).strip()
