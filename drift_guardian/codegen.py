"""After a human approves 'permanent': a local headless Claude edits the .tf in the app's own clone on a
branch, then a PR is opened. NEVER applies - the normal TFE merge pipeline does that after review."""
import json, os, re, subprocess
from . import terraform_local

CHILDREN, STOPPED = [], [False]      # running child commands, so the Stop button can kill them (including the headless Claude)


def kill_children():
    STOPPED[0] = True
    for p in list(CHILDREN):
        try:
            if p.poll() is None: p.kill()
        except Exception: pass


def _sh(cmd, cwd, env=None):
    if STOPPED[0]: raise RuntimeError("stopped by the user")
    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env); CHILDREN.append(p)
    try: out, err = p.communicate(timeout=1800)
    except subprocess.TimeoutExpired:
        p.kill(); p.communicate(); raise
    finally:
        if p in CHILDREN: CHILDREN.remove(p)
    if STOPPED[0]: raise RuntimeError("stopped by the user")
    if p.returncode: raise RuntimeError("%s failed: %s" % (cmd[0], (err or out)[-400:]))
    return out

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
    _sh(["git", "add", "-A", "--", ".", ":(exclude,glob)**/drift-review.tfplan"], wt)
    _sh(["git", "commit", "-q", "-m", title + "\n\n🤖 Generated with Claude Code at The Home Depot\n\nCo-Authored-By: Claude <noreply@anthropic.com>"], wt)
    _sh(["git", "push", "-q", "-u", "origin", branch], wt)
    if cfg_proj.get("scm", "github") == "bitbucket":
        return _bitbucket_pr(wt, branch, base, title, body)
    return _sh([gh, "pr", "create", "--title", title, "--body", body], wt).strip()


# read-only gcloud, however many words the command group has: `gcloud storage buckets describe`, `gcloud logging metrics list` ...
GCLOUD_READ = ["Bash(gcloud %s%s *)" % ("* " * n, v) for n in range(1, 5) for v in ("describe", "list")]


IMPORT_FILE = "zz_drift_imports.tf"      # every import block the review writes goes here, and only here


def strip_imports(prep):
    """Delete the throwaway import file before anything is committed, and refuse to continue if an import block was added anywhere else.
    Import blocks only matter for the one apply that imports; once the resource is in the state they are dead weight in the repo."""
    wt, tfdir = prep["wt"], prep["tfdir"]
    p = os.path.join(tfdir, IMPORT_FILE)
    if os.path.exists(p): os.remove(p)
    pin = os.path.join(tfdir, terraform_local.PIN_FILE)      # the tool's own provider pin: never part of a commit
    if os.path.exists(pin): os.remove(pin)
    bad, cur = set(), None
    for l in _sh(["git", "diff", "HEAD", "-U0"], wt).splitlines():
        if l.startswith("+++ b/"): cur = l[6:]
        elif re.match(r"\+\s*import\s*\{", l): bad.add(cur)
    for l in _sh(["git", "status", "--porcelain"], wt).splitlines():
        if l.startswith("??") and l.endswith(".tf") and re.search(r"(?m)^\s*import\s*\{", open(os.path.join(wt, l[3:].strip())).read()): bad.add(l[3:].strip())
    if bad:
        raise RuntimeError("import blocks were added to %s. A review never commits import blocks: they belong only in %s, which is deleted before the commit" % (sorted(bad), IMPORT_FILE))


def parse_targets(text):
    """Terraform addresses Claude says it added or changed: the last line `TARGETS: ["a.b", ...]` of its reply, or [] if absent/unreadable."""
    for line in reversed((text or "").strip().splitlines()[-6:]):
        if line.strip().startswith("TARGETS:"):
            try:
                v = json.loads(line.split(":", 1)[1].strip())
                return [a for a in v if isinstance(a, str) and re.match(r"^[A-Za-z0-9_.\[\]\"'-]+$", a)] if isinstance(v, list) else []
            except ValueError:
                return []
    return []


def prepare_batch(cfg_proj, workdir_root, run_id, instructions, jira_key=None, claude="claude", branch=None, env=None):
    """Steps 1 of 2: a throwaway worktree off origin/<branch> where headless Claude makes the chosen Terraform edits. Nothing is pushed or applied.
    Returns {wt, tfdir, branch, base, root, targets, instructions, title, body}."""
    root, rel = terraform_local.source(cfg_proj, workdir_root)
    base = cfg_proj.get("branch", "master")
    branch = branch or "%sdrift-review-%s-%s" % (jira_key + "-" if jira_key else "", run_id, cfg_proj["project"])
    wt = os.path.join(os.path.expanduser(workdir_root), "worktrees", branch)
    _sh(["git", "fetch", "-q", "origin", base], root)
    _sh(["git", "worktree", "add", "-q", "-B", branch, wt, "origin/" + base], root)
    tfdir = os.path.join(wt, rel)
    prompt = ("Terraform changes for GCP project %s, chosen by a person after a drift review. Make exactly these changes in the .tf files, "
              "following the existing layout, naming and module conventions. Run terraform fmt on the files you change, but do NOT run terraform init, validate or plan: "
              "the review runs the plan itself straight afterwards and shows any error. NEVER run terraform apply, import or any state command. Do not touch Secret Manager resources. Do not add anything that is not listed.\n\n" % cfg_proj.get("gcp_project", cfg_proj["project"])
              + "\n\n".join("%d. %s" % (i, t) for i, t in enumerate(instructions, 1))
              + "\n\nIMPORTANT: put every `import` block in ONE NEW file named %s in the Terraform folder, and nowhere else (not in imports.tf or any existing file). "
                "That file is used for the import during apply and then deleted: import blocks must never end up in the repository." % IMPORT_FILE
              + "\n\nFinish your reply with one last line in exactly this form, listing the Terraform addresses you added or changed: TARGETS: [\"google_storage_bucket.example\"]")
    out = _sh([claude, "-p", prompt, "--allowedTools", "Read", "Edit", "Write", "Bash(terraform fmt:*)"] + GCLOUD_READ, tfdir, env)
    if not _sh(["git", "status", "--porcelain"], wt).strip():
        raise RuntimeError("Claude made no changes to the Terraform files. What it said: " + (out or "(nothing)").strip()[-700:])
    title = "%sDrift review %s: %d Terraform change(s) for %s" % (jira_key + ": " if jira_key else "", run_id, len(instructions), cfg_proj["project"])
    body = "Chosen in the drift review of %s:\n\n%s\n\nReview the plan before merging. Nothing has been applied.\n\n🤖 Generated with Claude Code at The Home Depot" % (
        run_id, "\n".join("- " + t.split("\n")[0] for t in instructions))
    return {"wt": wt, "tfdir": tfdir, "branch": branch, "base": base, "root": root, "targets": parse_targets(out), "instructions": instructions, "title": title, "body": body}


def publish(cfg_proj, prep, gh="gh", keep_imports=False):
    """Step 2 of 2: commit the worktree, push the branch and open the PR. Returns the PR url. The import file is deleted first, because the
    resources are already imported by the apply that came before. keep_imports=True is only for a PR that is merged and applied BEFORE any import."""
    if not keep_imports: strip_imports(prep)
    wt, branch, base, title, body = prep["wt"], prep["branch"], prep["base"], prep["title"], prep["body"]
    _sh(["git", "add", "-A", "--", ".", ":(exclude,glob)**/drift-review.tfplan"], wt)
    _sh(["git", "commit", "-q", "-m", title + "\n\n🤖 Generated with Claude Code at The Home Depot\n\nCo-Authored-By: Claude <noreply@anthropic.com>"], wt)
    _sh(["git", "push", "-q", "-u", "origin", branch], wt)
    return _bitbucket_pr(wt, branch, base, title, body) if cfg_proj.get("scm", "github") == "bitbucket" else _sh([gh, "pr", "create", "--title", title, "--body", body], wt).strip()


def publish_direct(prep):
    """Commit the worktree and push it straight to the base branch (master), with no PR. If master has moved on, the commit is rebased onto it first;
    a rebase conflict or a branch-protection rejection is raised (nothing is forced). Returns the pushed commit id."""
    wt, base = prep["wt"], prep["base"]
    strip_imports(prep)
    _sh(["git", "add", "-A", "--", ".", ":(exclude,glob)**/drift-review.tfplan"], wt)
    _sh(["git", "commit", "-q", "-m", prep["title"] + "\n\n🤖 Generated with Claude Code at The Home Depot\n\nCo-Authored-By: Claude <noreply@anthropic.com>"], wt)
    _sh(["git", "fetch", "-q", "origin", base], wt)
    try:
        _sh(["git", "rebase", "-q", "origin/" + base], wt)
    except RuntimeError:
        subprocess.run(["git", "rebase", "--abort"], cwd=wt, capture_output=True)
        raise RuntimeError("%s has moved on and the change does not rebase cleanly onto it; nothing was pushed (branch %s still has the commit)" % (base, prep["branch"]))
    _sh(["git", "push", "-q", "origin", "HEAD:" + base], wt)
    return _sh(["git", "rev-parse", "--short", "HEAD"], wt).strip()


def open_batch_pr(cfg_proj, workdir_root, run_id, instructions, jira_key=None, claude="claude", gh="gh"):
    """One branch and one PR for every Terraform change chosen in a review. `instructions` = list of plain-English tasks.
    Works in a throwaway worktree off origin/<branch>; never applies. Returns (pr_url, terraform_dir_of_the_branch)."""
    prep = prepare_batch(cfg_proj, workdir_root, run_id, instructions, jira_key, claude)
    return publish(cfg_proj, prep, gh, keep_imports=True), prep["tfdir"]      # this PR is merged and applied by the pipeline, so the import has to travel with it
