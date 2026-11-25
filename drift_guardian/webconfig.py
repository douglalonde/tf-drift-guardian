"""Reading, checking and saving the project list in config.json for the setup page, and finding Terraform folders inside a repository.
Everything a person types is validated here: it ends up in git and gcloud command lines."""
import collections, json, os, re, shutil, subprocess, time
from . import config, terraform_local

PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
REPO_URL = re.compile(r"^(git@[A-Za-z0-9.-]+:[A-Za-z0-9._~/-]+|ssh://git@[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9._~/-]+|https://[A-Za-z0-9.-]+(:\d+)?/[A-Za-z0-9._~/-]+)$")
TF_DIR = re.compile(r"^[A-Za-z0-9._/-]*$")
BRANCH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
SKIP_DIRS = {"modules", ".terraform", "examples", "example", "test", "tests", "node_modules", ".git", "docs"}


def path():
    return os.path.join(config.home_dir(), "config.json")


def read():
    try:
        with open(path()) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def needs_setup(cfg=None):
    """True when no enabled project says where its Terraform lives."""
    cfg = read() if cfg is None else cfg
    return not any(p.get("enabled", True) is not False and (p.get("repo_url") or p.get("tf_path")) for p in cfg.get("projects", []))


def public_view(cfg=None):
    cfg = read() if cfg is None else cfg
    return [{"project": p.get("project", ""), "repo_url": p.get("repo_url", ""), "tf_dir": p.get("tf_dir", ""), "branch": p.get("branch", "master"),
             "scm": p.get("scm", "bitbucket"), "enabled": p.get("enabled", True) is not False, "stacks": len(p.get("stacks", [])),
             "legacy_path": p.get("tf_path", "") if not p.get("repo_url") else ""} for p in cfg.get("projects", [])]


def clean_project(p):
    out = {"project": str(p.get("project", "")).strip(), "repo_url": str(p.get("repo_url", "")).strip(), "tf_dir": str(p.get("tf_dir", "")).strip().strip("/"),
           "branch": str(p.get("branch", "master")).strip() or "master", "scm": str(p.get("scm", "bitbucket")).strip(), "enabled": bool(p.get("enabled", True))}
    if not PROJECT_ID.match(out["project"]): raise ValueError("%r is not a valid GCP project id (6-30 lowercase letters, digits, hyphens)" % out["project"])
    if not REPO_URL.match(out["repo_url"]): raise ValueError("%s: the repository must be an ssh (git@host:org/repo.git) or https URL without a password in it" % out["project"])
    if not TF_DIR.match(out["tf_dir"]) or ".." in out["tf_dir"].split("/"): raise ValueError("%s: the Terraform folder must be a relative path inside the repository" % out["project"])
    if not BRANCH.match(out["branch"]): raise ValueError("%s: invalid branch name" % out["project"])
    if out["scm"] not in ("bitbucket", "github"): raise ValueError("%s: scm must be bitbucket or github" % out["project"])
    return out


def resolve(projects, workdir, locate=terraform_local.locate_dir, guess=terraform_local.guess_project):
    """Fill what the person left blank: a missing Terraform folder is looked up by project name in the repository, a missing GCP project id is read from the folder."""
    out = []
    for p in projects:
        p = dict(p); url = str(p.get("repo_url", "")).strip(); proj = str(p.get("project", "")).strip(); d = str(p.get("tf_dir", "")).strip().strip("/")
        if url and REPO_URL.match(url) and (not proj or not d) and (proj or d):
            br = str(p.get("branch") or "master").strip() or "master"
            if not BRANCH.match(br): raise ValueError("invalid branch name")
            root, _ = terraform_local.source({"repo_url": url}, workdir)
            if not d:
                d = locate(root, br, proj)
                if not d: raise ValueError("%s: no Terraform folder for it was found in the repository (looked for a folder with that name and for project = \"%s\" in .tf files). Type the folder." % (proj, proj))
            if not proj:
                proj = guess(root, br, d)
                if not proj: raise ValueError("%s: could not tell which GCP project this folder deploys to. Type the GCP project id." % d)
            p["project"], p["tf_dir"] = proj, d
        out.append(p)
    return out


def save(projects):
    """Replace the project list. Settings the page does not edit (extra roots, credentials file, acknowledged store, terraform_bin...) stay as they were."""
    cleaned = [clean_project(p) for p in projects]
    if len({c["project"] for c in cleaned}) != len(cleaned): raise ValueError("a GCP project is listed twice")
    cfg = read(); old = {p.get("project"): p for p in cfg.get("projects", [])}
    out = []
    for c in cleaned:
        merged = dict(old.get(c["project"], {}), **c)
        merged.pop("tf_path", None)             # the repository is the source now: a stale local path must not win
        out.append(merged)
    cfg["projects"] = out
    p = path(); os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p): shutil.copy(p, p + ".bak-setup")
    mode = os.stat(p).st_mode & 0o777 if os.path.exists(p) else 0o600
    with open(p + ".tmp", "w") as f: json.dump(cfg, f, indent=2)
    os.chmod(p + ".tmp", mode); os.replace(p + ".tmp", p)
    return len(out)


def _write(cfg):
    p = path(); os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p): shutil.copy(p, p + ".bak-setup")
    mode = os.stat(p).st_mode & 0o777 if os.path.exists(p) else 0o600
    with open(p + ".tmp", "w") as f: json.dump(cfg, f, indent=2)
    os.chmod(p + ".tmp", mode); os.replace(p + ".tmp", p)


def set_tool(name, tool_path, run=subprocess.run):
    """Remember where a tool is (top-level `<name>_bin` in config.json); an empty path forgets it. The path must be an executable file that answers --version.
    -> {"name", "path", "version"}"""
    if name not in {t[0] for t in config.TOOLS}: raise ValueError("unknown tool")
    tool_path = os.path.expanduser(str(tool_path or "").strip()); cfg = read(); key = name + "_bin"; version = ""
    if tool_path:
        if not os.path.isabs(tool_path) or not os.path.isfile(tool_path) or not os.access(tool_path, os.X_OK):
            raise ValueError("%s is not an executable file (give the full path, for example /opt/homebrew/bin/%s)" % (tool_path, name))
        try: r = run([tool_path, "--version"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
        except Exception as e: raise ValueError("could not run %s --version: %s" % (tool_path, e))
        if r.returncode: raise ValueError("%s --version failed: %s" % (tool_path, (r.stderr or r.stdout).strip()[:150]))
        version = ((r.stdout or r.stderr).strip().splitlines() or [""])[0][:100]
        cfg[key] = tool_path
    else:
        cfg.pop(key, None)
    _write(cfg); config.ensure_path()
    return {"name": name, "path": tool_path, "version": version}


_AUTO = {"done": False}


def autodetect(force=False, discover=config.discover):
    """First run: for every tool the usual lookup cannot find, search further and remember what is found (saved as `<name>_bin` after checking it runs).
    -> {name: path} of what was found and saved. Tools already known are left alone."""
    if _AUTO["done"] and not force: return {}
    found = {}
    for n, _, _ in config.TOOLS:
        if config.tool_where(read(), n)[0]: continue
        p = discover(n)
        if not p: continue
        try: set_tool(n, p); found[n] = p
        except ValueError: pass
    _AUTO["done"] = True
    return found


def gcp_projects(gcloud, env, run=subprocess.run):
    r = run([gcloud, "projects", "list", "--format=json", "--limit=1000"], capture_output=True, text=True, timeout=90, env=env, stdin=subprocess.DEVNULL)
    if r.returncode: raise RuntimeError("gcloud projects list failed (sign in again?): " + (r.stderr or r.stdout).strip()[-200:])
    return sorted(({"id": x["projectId"], "name": x.get("name", "")} for x in json.loads(r.stdout or "[]")), key=lambda x: x["id"])


def _git(args, cwd, timeout=900):
    r = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if r.returncode: raise RuntimeError("git %s failed: %s" % (args[0], r.stderr.strip()[:300]))
    return r.stdout


def find_roots(repo_url, branch, workdir, log=lambda s: None, git=_git):
    """Terraform folders of a repository (cloned into the app's own work folder) and the GCP project each seems to deploy to, read from `project = "..."` in the .tf files."""
    if not REPO_URL.match(repo_url): raise ValueError("not an acceptable repository URL")
    if not BRANCH.match(branch): raise ValueError("invalid branch name")
    log("Cloning or updating %s (the first time can take a minute or two)..." % repo_url)
    root, _ = terraform_local.source({"repo_url": repo_url}, workdir)
    git(["fetch", "-q", "origin", branch], root)
    files = [f for f in git(["ls-tree", "-r", "--name-only", "origin/" + branch], root).splitlines() if f.endswith(".tf")]
    dirs = collections.defaultdict(list)
    for f in files:
        d = os.path.dirname(f)
        if not any(part in SKIP_DIRS for part in d.split("/")): dirs[d].append(f)
    log("%d folders with .tf files; reading them..." % len(dirs))
    out = []
    for d, fs in sorted(dirs.items())[:400]:
        votes, has_res = collections.Counter(), False
        for f in fs[:25]:
            try: txt = git(["show", "origin/%s:%s" % (branch, f)], root, 60)[:200000]
            except RuntimeError: continue
            has_res = has_res or bool(re.search(r'(?m)^\s*(resource|module|import)\s', txt))
            votes.update(re.findall(r'(?m)^\s*(?:project|project_id|gcp_project)\s*=\s*"([a-z][a-z0-9-]{4,28}[a-z0-9])"', txt))
        if has_res:
            out.append({"tf_dir": d, "gcp_project": votes.most_common(1)[0][0] if votes else "", "files": len(fs)})
    out.sort(key=lambda x: (not x["gcp_project"], x["tf_dir"]))
    return out[:200]
