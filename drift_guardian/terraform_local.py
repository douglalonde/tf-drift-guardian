"""Run checkout + init + plan locally in the app's OWN clone (never the user's working checkouts).
Read-only toward GCP/TFE: init + plan only. Never apply."""
import collections, json, os, re, shutil, subprocess
from . import config

def _run(cmd, cwd, env=None, timeout=1800):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)

def ensure_clone(repo_url, branch, dest):
    if os.path.isdir(os.path.join(dest, ".git")):
        for cmd in (["git", "fetch", "-q", "origin", branch], ["git", "checkout", "-q", branch],
                    ["git", "reset", "-q", "--hard", "origin/" + branch], ["git", "clean", "-qfd"]):
            r = _run(cmd, dest)
            if r.returncode: raise RuntimeError("git failed: %s" % r.stderr.strip()[:300])
    else:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        r = _run(["git", "clone", "-q", "--branch", branch, repo_url, dest], None)
        if r.returncode: raise RuntimeError("git clone failed: %s" % r.stderr.strip()[:300])
    return _run(["git", "rev-parse", "HEAD"], dest).stdout.strip()

PIN_FILE = "zz_drift_provider_override.tf"      # written into the tool's own checkout only; never committed
_PIN_NAME, _PIN_VER = re.compile(r"^[a-z0-9-]{1,40}$"), re.compile(r"^[~<>=! 0-9.,-]{1,40}$")


def apply_pins(cfg_proj, tfdir):
    """Make the tool's checkout use the provider versions in the project's `provider_pins` (config.json, e.g. {"google": "7.46.2"}) by writing an
    override file next to the .tf files. Needed when the repo does not pin a provider: a fresh `init` takes the newest release, which can fail to
    read state written by an older one. Returns True when the pins changed since the last init, so the caller must run `init -upgrade`."""
    pins = cfg_proj.get("provider_pins") or {}
    for k, v in pins.items():
        if not _PIN_NAME.match(str(k)) or not _PIN_VER.match(str(v)): raise ValueError("invalid provider pin %r: %r" % (k, v))
    p, marker = os.path.join(tfdir, PIN_FILE), os.path.join(tfdir, ".terraform", "drift-pins.json")
    if pins:
        body = "terraform {\n  required_providers {\n" + "".join('    %s = {\n      source  = "hashicorp/%s"\n      version = "%s"\n    }\n' % (k, k, v) for k, v in sorted(pins.items())) + "  }\n}\n"
        with open(p, "w") as f: f.write(body)
    elif os.path.exists(p):
        os.remove(p)
    want = json.dumps(pins, sort_keys=True)
    try:
        have = open(marker).read()
    except OSError:
        have = "{}"
    return want != have


def record_pins(cfg_proj, tfdir):
    marker = os.path.join(tfdir, ".terraform", "drift-pins.json")
    try:
        os.makedirs(os.path.dirname(marker), exist_ok=True)
        with open(marker, "w") as f: f.write(json.dumps(cfg_proj.get("provider_pins") or {}, sort_keys=True))
    except OSError:
        pass          # only a cache of what was last initialised: worst case the next run initialises again


def slug(url):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", url)


def _tf_dirs(root, branch):
    r = _run(["git", "fetch", "-q", "origin", branch], root)
    if r.returncode: raise RuntimeError("git fetch failed: " + r.stderr.strip()[:300])
    out = _run(["git", "ls-tree", "-r", "--name-only", "origin/" + branch], root).stdout.splitlines()
    return sorted({os.path.dirname(f) for f in out if f.endswith(".tf")})


def locate_dir(root, branch, project):
    """The Terraform folder of a GCP project inside a repository: a folder named after the project (anywhere, preferably under a 'terraform' folder, then the shallowest),
    else the folder whose .tf files set `project = "<id>"`. None if neither exists."""
    if not project: return None
    dirs = _tf_dirs(root, branch)
    rank = lambda d: ("terraform" not in d.lower().split("/"), d.count("/"), d)
    named = [d for d in dirs if os.path.basename(d) == project]
    if named: return min(named, key=rank)
    r = _run(["git", "grep", "-l", "-E", r'(project|project_id|gcp_project)[[:space:]]*=[[:space:]]*"%s"' % re.escape(project), "origin/" + branch, "--", "*.tf"], root)
    hits = {os.path.dirname(l.split(":", 1)[1]) for l in r.stdout.splitlines() if ":" in l}
    return min(hits, key=rank) if hits else None


def guess_project(root, branch, tf_dir):
    """The GCP project id of a Terraform folder when the person left it blank: the folder name if it looks like a project id, else the project set in its .tf files."""
    pid = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
    if pid.match(os.path.basename(tf_dir)): return os.path.basename(tf_dir)
    r = _run(["git", "grep", "-h", "-E", r'^[[:space:]]*(project|project_id|gcp_project)[[:space:]]*=[[:space:]]*"[a-z][a-z0-9-]{4,28}[a-z0-9]"', "origin/" + branch, "--", tf_dir.rstrip("/") + "/*.tf"], root)
    votes = collections.Counter(re.findall(r'"([a-z][a-z0-9-]{4,28}[a-z0-9])"', r.stdout))
    return votes.most_common(1)[0][0] if votes else None


def source(cfg_proj, workdir_root):
    """-> (git repository root, Terraform folder relative to it). With `repo_url` (+ `tf_dir`, the folder inside the repo) the app keeps its OWN clone
    under <workdir>/repos/, so nothing needs to be checked out on this machine. `tf_path` (a folder in a local checkout) still works as the fallback."""
    url = cfg_proj.get("repo_url")
    if url:
        dest = os.path.join(os.path.expanduser(workdir_root), "repos", slug(url))
        if not os.path.isdir(os.path.join(dest, ".git")):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            r = _run(["git", "clone", "-q", "--no-checkout", url, dest], None)
            if r.returncode: raise RuntimeError("git clone %s failed: %s" % (url, r.stderr.strip()[:300]))
        d = cfg_proj.get("tf_dir")
        if not d:       # not specified: find the folder for this project in the repository
            d = locate_dir(dest, cfg_proj.get("branch", "master"), cfg_proj.get("project", ""))
            if not d: raise RuntimeError("no Terraform folder for %s found in %s: enter the folder in Setup" % (cfg_proj.get("project"), url))
        return dest, d
    src = os.path.expanduser(cfg_proj["tf_path"])
    root = _run(["git", "rev-parse", "--show-toplevel"], src)
    if root.returncode: raise RuntimeError("tf_path is not inside a git repository: %s" % src)
    root = root.stdout.strip()
    return root, os.path.relpath(os.path.realpath(src), os.path.realpath(root))


def master_tree(cfg_proj, workdir_root):
    """tf_path mode: a clean, detached checkout of origin/<branch> (default master) in the app's OWN work folder, as a git worktree of
    the repo that holds tf_path. The scan therefore always reads the current Terraform in master, whatever the person has checked out,
    and their working copy (branch, uncommitted edits) is never touched. Returns (commit, directory of the Terraform inside it)."""
    root, rel = source(cfg_proj, workdir_root)
    branch = cfg_proj.get("branch", "master")
    r = _run(["git", "fetch", "-q", "origin", branch], root)
    if r.returncode: raise RuntimeError("git fetch origin %s failed (cannot confirm master is current): %s" % (branch, r.stderr.strip()[:300]))
    wt = os.path.join(os.path.expanduser(workdir_root), "master-" + cfg_proj["project"])
    ref = "origin/" + branch
    if os.path.isdir(wt):
        for cmd in (["git", "checkout", "-q", "--detach", ref], ["git", "reset", "-q", "--hard", ref], ["git", "clean", "-qfd"]):   # keeps ignored .terraform/
            r = _run(cmd, wt)
            if r.returncode: raise RuntimeError("git failed in %s: %s" % (wt, r.stderr.strip()[:300]))
    else:
        os.makedirs(os.path.dirname(wt), exist_ok=True)
        r = _run(["git", "worktree", "add", "-q", "--detach", wt, ref], root)
        if r.returncode: raise RuntimeError("git worktree add failed: %s" % r.stderr.strip()[:300])
    commit = _run(["git", "rev-parse", "HEAD"], wt).stdout.strip()
    tfdir = os.path.join(wt, rel)
    if not os.path.isdir(tfdir): raise RuntimeError("%s does not exist in %s" % (rel, ref))
    return commit, tfdir


def plan(cfg_proj, workdir_root, base_env=None, log_dir=None):
    """Returns (commit, plan_text). Raises on terraform error (exit 1) so a broken plan is never read as 'no drift'.
    Two modes: `tf_path` = plan the current origin/master of the repo that holds that directory (own worktree, GCS/any backend, monorepo ok);
    `repo_url` = plan in the app's own clone. Read-only: init (only if missing) + plan -lock=false. Never apply."""
    tf = cfg_proj.get("terraform_bin") or config.tool({}, "terraform")
    if cfg_proj.get("tf_path") or cfg_proj.get("repo_url"):
        commit, tfdir = master_tree(cfg_proj, workdir_root)
        repinned = apply_pins(cfg_proj, tfdir)
        need_init = repinned or not os.path.isdir(os.path.join(tfdir, ".terraform"))
    else:
        dest = os.path.join(workdir_root, cfg_proj["project"])
        commit = ensure_clone(cfg_proj["repo_url"], cfg_proj.get("branch", "master"), dest)
        tfdir = os.path.join(dest, cfg_proj.get("tf_dir", "core")); need_init = True
    env = dict(base_env or os.environ, TF_IN_AUTOMATION="1")
    if need_init:
        r = _run([tf, "init", "-input=false", "-no-color"] + (["-upgrade"] if cfg_proj.get("provider_pins") else []), tfdir, env)
        if not r.returncode: record_pins(cfg_proj, tfdir)
        if r.returncode:
            raise RuntimeError("terraform init failed (expired gcloud ADC? `gcloud auth application-default login`; "
                               "TFE? `terraform login`): " + r.stdout[-400:] + r.stderr[-400:])
    # -lock=false: a scheduled read must not block (or be blocked by) a human apply on the same state
    args = [tf, "plan", "-input=false", "-no-color", "-detailed-exitcode", "-lock=false"]
    r = _run(args, tfdir, env)
    skipped = []
    if r.returncode == 1:
        out = r.stdout + r.stderr
        bad = unreadable(out)
        if bad is not None:   # every error was a tolerated per-resource refresh failure -> retry without those
            st = _run([tf, "state", "list"], tfdir, env)
            if st.returncode == 0:
                keep = [a for a in st.stdout.split() if not any(a == b or a.startswith(b + "[") for b in bad)]
                skipped = sorted(bad)
                r = _run(args + ["-target=" + a for a in keep], tfdir, env)
                out = r.stdout + r.stderr
        if r.returncode == 1:
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
                open(os.path.join(log_dir, "last-failed-plan-%s.txt" % cfg_proj["project"]), "w").write(out)
            raise RuntimeError("terraform plan failed: " + out[-600:])
    return commit, r.stdout, skipped   # rc 0 = clean, 2 = changes/drift

TOLERATED = ("instance is not running", "notAuthorized")

def unreadable(out):
    """Addresses whose refresh failed, but ONLY if every error in the output is a tolerated per-resource read failure.
    Returns None if any other kind of error is present (then the scan must fail, not skip)."""
    blocks = re.split(r"(?m)^[^\n]*Error: ", out)[1:]
    if not blocks:
        return None
    addrs = []
    for b in blocks:
        if not any(t in b.split("\n\n")[0] for t in TOLERATED):
            return None
        m = re.search(r"\bwith (\S+),", b)
        if not m:
            return None
        addrs.append(m.group(1))
    return set(addrs)


def known_blob(cfg_proj, base_env=None, workdir_root=None):
    """Lowercased text of the Terraform state plus all .tf files in the directory, to tell whether a resource name is
    already managed. Only works in tf_path mode. Raises if state cannot be read (never guess 'unmanaged')."""
    tf = cfg_proj.get("terraform_bin") or config.tool({}, "terraform")
    _, tfdir = master_tree(cfg_proj, workdir_root or os.path.join(os.environ.get("DRIFT_HOME") or os.path.expanduser("~/.drift-guardian"), "work"))      # the .tf files in master, matching the plan
    r = _run([tf, "state", "pull"], tfdir, dict(base_env or os.environ, TF_IN_AUTOMATION="1"))
    if r.returncode:
        raise RuntimeError("terraform state pull failed: " + r.stderr[-300:])
    txt = [r.stdout]
    for f in os.listdir(tfdir):
        if f.endswith(".tf"):
            txt.append(open(os.path.join(tfdir, f), errors="ignore").read())
    return "\n".join(txt).lower()
