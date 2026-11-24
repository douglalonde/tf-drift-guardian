"""Guided setup.  Standard library only, so it runs before anything is installed.

    python3 -m drift_guardian.setup             first-time setup: checks, questions, config, secrets, scheduled jobs
    python3 -m drift_guardian.setup --secrets   only (re)enter the secrets
    python3 -m drift_guardian.setup doctor      check everything again (add --online to also test the Slack token)
    python3 -m drift_guardian.setup --uninstall remove the scheduled jobs (your config and secrets are kept)

Everything that is yours lives in ONE folder, ~/.drift-guardian (override with DRIFT_HOME):
    config.json   which projects to scan, Slack channel, Jira project (no secrets)
    env           ALL the secrets, one file, readable only by you
    sa-key.json   optional service-account key (copied here, readable only by you)
    state.db, work/, logs/   what the app keeps
"""
import getpass, json, os, plistlib, shlex, shutil, subprocess, sys, urllib.request
from . import config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABEL_SCAN, LABEL_RESP = "com.homedepot.drift-guardian", "com.homedepot.drift-guardian.responder"
LABEL_REPORT = "com.homedepot.drift-guardian.report"

# name -> (what it is for, how to get it)
SECRETS = {
    "SLACK_BOT_TOKEN": ("Slack bot token (xoxb-...): posts the questions and summaries", "api.slack.com/apps > your app > OAuth & Permissions (scopes chat:write, users:read, users:read.email, im:write)"),
    "SLACK_APP_TOKEN": ("Slack app token (xapp-...): receives the Make permanent / Revert it buttons", "your app > Basic Information > App-Level Tokens, scope connections:write; turn on Socket Mode and Interactivity"),
    "JIRA_EMAIL": ("Your Atlassian email: the ticket is created as you", ""),
    "JIRA_API_TOKEN": ("Atlassian API token: creates the 'codify drift' ticket", "id.atlassian.com > Security > API tokens"),
    "BITBUCKET_USER": ("Bitbucket username (only if a project uses Bitbucket): opens the Terraform PR", "Bitbucket > Personal settings"),
    "BITBUCKET_TOKEN": ("Bitbucket app password or token with pull request write (same)", "Bitbucket > Personal settings > App passwords"),
}


# --------------------------------------------------------------------------- pure helpers (unit-tested)
def quote_env(values):
    return "".join("%s=%s\n" % (k, shlex.quote(v)) for k, v in values.items())


def write_env(path, updates):
    """Merge `updates` (blank values ignored) into the secrets file and keep it readable only by this user."""
    cur = config.read_env_file(path)
    cur.update({k: v for k, v in updates.items() if v})
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("# Drift guardian secrets: the only place they live. Never commit or share this file.\n" + quote_env(cur))
    os.chmod(path, 0o600)
    return cur


def plist_bytes(label, args, workdir, path, log, schedule=None, keep_alive=False, home=None):
    d = {"Label": label, "ProgramArguments": list(args), "WorkingDirectory": workdir,
         "EnvironmentVariables": {"PATH": path, **({"DRIFT_HOME": home} if home else {})},
         "StandardOutPath": log, "StandardErrorPath": log}
    if schedule:
        d["StartCalendarInterval"] = schedule
    if keep_alive:
        d["RunAtLoad"] = True; d["KeepAlive"] = True
    return plistlib.dumps(d)


WEEKDAYS_7AM = [{"Weekday": w, "Hour": 7, "Minute": 0} for w in range(1, 6)]
WEDNESDAY_8AM = {"Weekday": 3, "Hour": 8, "Minute": 0}


def launchd_path(tools):
    """PATH for a scheduled job (launchd gives it almost none): the folders of the tools we found, plus the basics."""
    dirs = []
    for p in tools.values():
        if p and os.path.dirname(p) not in dirs:
            dirs.append(os.path.dirname(p))
    for d in ("/usr/local/bin", "/usr/bin", "/bin"):
        if d not in dirs:
            dirs.append(d)
    return ":".join(dirs)


def find_tools(which=shutil.which):
    return {n: which(n) for n in ("python3", "git", "terraform", "gcloud", "claude", "gh")}


def tool_problems(tools, scm_set):
    """[(level, text)] where level is 'need' or 'note'."""
    out = []
    for n, why in (("git", "fetches the Terraform repo"), ("terraform", "plans the Terraform"), ("gcloud", "reads the audit log")):
        if not tools.get(n):
            out.append(("need", "%s not found: %s needs it. Install it and run setup again." % (n, why)))
    if not tools.get("claude"):
        out.append(("note", "claude CLI not found: scans work, but 'Make permanent' cannot write the Terraform PR."))
    if "github" in scm_set and not tools.get("gh"):
        out.append(("note", "gh not found: needed to open PRs for GitHub projects."))
    return out


def scm_of(remote_url):
    u = (remote_url or "").lower()
    return "bitbucket" if "bitbucket.org" in u else "github" if "github.com" in u else "bitbucket"


def git_info(tf_path):
    """(repo root, branch name of origin HEAD or 'master', scm) for a Terraform directory, or raise ValueError."""
    p = os.path.expanduser(tf_path)
    if not os.path.isdir(p):
        raise ValueError("%s is not a folder" % p)
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=p, capture_output=True, text=True)
    if r.returncode:
        raise ValueError("%s is not inside a git clone" % p)
    root = r.stdout.strip()
    url = subprocess.run(["git", "remote", "get-url", "origin"], cwd=root, capture_output=True, text=True).stdout.strip()
    if not any(f.endswith(".tf") for f in os.listdir(p)):
        raise ValueError("no .tf files in %s" % p)
    return root, scm_of(url)


def needed_secrets(projects):
    need = ["SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "JIRA_EMAIL", "JIRA_API_TOKEN"]
    if any(p.get("scm", "bitbucket") == "bitbucket" for p in projects):
        need += ["BITBUCKET_USER", "BITBUCKET_TOKEN"]
    return need


def doctor_problems(home, tools=None, online=None):
    """Everything wrong with this setup, as plain sentences. Empty list = ready."""
    tools = find_tools() if tools is None else tools
    bad, cpath = [], os.path.join(home, "config.json")
    try:
        cfg = json.load(open(cpath))
    except (OSError, ValueError) as e:
        return ["config.json is missing or unreadable (%s). Run: python3 -m drift_guardian.setup" % (e.strerror if isinstance(e, OSError) else e)]
    projects = [p for p in cfg.get("projects", []) if p.get("enabled", True) is not False]
    if not projects:
        bad.append("no enabled project in config.json")
    for p in projects:
        if p.get("repo_url"): continue      # the app clones it itself: nothing needs to exist locally
        try:
            git_info(p.get("tf_path", ""))
        except ValueError as e:
            bad.append("project %s: %s" % (p.get("project"), e))
    for k in ("devops_channel",):
        if not cfg.get(k) or "REPLACE" in str(cfg.get(k)):
            bad.append("config.json: set %s" % k)
    if "REPLACE" in json.dumps(cfg):
        bad.append("config.json still has REPLACE_... placeholders")
    envf = os.path.join(home, config.ENV_FILE)
    have = config.read_env_file(envf)
    for k in needed_secrets(projects):
        if not have.get(k):
            bad.append("secret %s is missing from %s" % (k, envf))
    if os.path.exists(envf) and os.stat(envf).st_mode & 0o077:
        bad.append("%s is readable by other users: run chmod 600 on it" % envf)
    key = cfg.get("gcp_credentials_file")
    if key and not os.path.exists(os.path.expanduser(key)):
        bad.append("service-account key %s not found" % key)
    bad += [t for lv, t in tool_problems(tools, {p.get("scm") for p in projects}) if lv == "need"]
    if online and have.get("SLACK_BOT_TOKEN"):
        err = online(have["SLACK_BOT_TOKEN"])
        if err:
            bad.append("Slack token rejected: %s" % err)
    return bad


def slack_check(token):
    try:
        req = urllib.request.Request("https://slack.com/api/auth.test", data=b"", headers={"Authorization": "Bearer " + token})
        r = json.load(urllib.request.urlopen(req, timeout=20))
        return "" if r.get("ok") else r.get("error", "unknown")
    except Exception as e:
        return "could not reach Slack (%s)" % e


# --------------------------------------------------------------------------- the guided flow
def venv_python():
    return os.path.join(ROOT, ".venv", "bin", "python")


def ensure_venv(out):
    py = venv_python()
    if not os.path.exists(py):
        out("Creating a private Python environment (.venv) ...")
        subprocess.run([sys.executable, "-m", "venv", os.path.join(ROOT, ".venv")], check=True)
    r = subprocess.run([py, "-m", "pip", "install", "-q", "-r", os.path.join(ROOT, "requirements.txt")], capture_output=True, text=True)
    if r.returncode:
        out("  Could not install requirements (%s). Slack buttons need slack_bolt; try again when online." % r.stderr.strip()[-200:])
    return py


def ask_secrets(home, projects, ask, secret, out):
    envf = os.path.join(home, config.ENV_FILE); have = config.read_env_file(envf); new = {}
    out("\nSecrets. They go in ONE file, %s (only you can read it). Press Enter to keep what is set / skip." % envf)
    for k in needed_secrets(projects):
        what, how = SECRETS[k]
        out("\n%s: %s%s" % (k, what, ("\n   get it: " + how) if how else ""))
        v = ask("%s%s: " % (k, " (set, Enter keeps it)" if have.get(k) else "")) if k in ("JIRA_EMAIL", "BITBUCKET_USER") else secret("%s%s: " % (k, " (set, Enter keeps it)" if have.get(k) else ""))
        if v.strip():
            new[k] = v.strip()
    write_env(envf, new)
    out("Saved to %s (mode 600)." % envf)


def install(ask=input, secret=getpass.getpass, out=print, home=None, tools=None, online=None):
    home = home or config.home_dir(); tools = tools or find_tools()
    out("Terraform drift guardian setup. Everything is kept in %s.\n" % home)
    for lv, t in tool_problems(tools, set()):
        out(("  MISSING: " if lv == "need" else "  note: ") + t)
    if any(lv == "need" for lv, _ in tool_problems(tools, set())):
        return 1
    os.makedirs(home, mode=0o700, exist_ok=True)
    cpath = os.path.join(home, "config.json")
    cfg = {}
    try: cfg = json.load(open(cpath))
    except (OSError, ValueError): pass
    if cfg.get("projects") and ask("config.json exists with %d project(s). Keep it? [Y/n] " % len(cfg["projects"])).strip().lower() != "n":
        out("Keeping your config.")
    else:
        cfg = {"plan_source": "local", "lookback_days": 7}
        cfg["devops_channel"] = ask("Slack channel ID for the DevOps summaries (Slack: right-click the channel > Copy link; the ID starts with C): ").strip()
        cfg["jira"] = {"base_url": ask("Jira base URL [https://thdca.atlassian.net]: ").strip() or "https://thdca.atlassian.net", "project_key": ask("Jira project key for the tickets [MDP]: ").strip() or "MDP"}
        cfg["automation_principals"] = [x.strip() for x in ask("Automation service accounts whose changes are NOT drift, comma separated (e.g. the TFE runner), or Enter: ").split(",") if x.strip()]
        cfg["projects"] = []
        while True:
            pid = ask("\nGCP project to scan (e.g. np-ca-finance), or Enter when done: ").strip()
            if not pid: break
            tfp = ask("  Folder of its Terraform in your clone (the .tf files, e.g. ~/repos/x/np-ca-finance): ").strip()
            try:
                root, scm = git_info(tfp)
            except ValueError as e:
                out("  %s. Try again." % e); continue
            cfg["projects"].append({"project": pid, "scm": scm, "branch": ask("  Main branch [master]: ").strip() or "master", "tf_path": tfp})
            out("  Added %s (repo %s, %s)." % (pid, os.path.basename(root), scm))
        key = ask("\nService-account key file for read-only GCP access (Enter = use your own `gcloud auth application-default login`): ").strip()
        if key:
            src = os.path.expanduser(key)
            if os.path.exists(src):
                dst = os.path.join(home, "sa-key.json"); shutil.copyfile(src, dst); os.chmod(dst, 0o600); cfg["gcp_credentials_file"] = dst
                out("  Copied to %s (mode 600)." % dst)
            else:
                out("  %s not found; skipped." % src)
        json.dump(cfg, open(cpath, "w"), indent=2); open(cpath, "a").write("\n")
        out("Wrote %s" % cpath)
    ask_secrets(home, cfg.get("projects", []), ask, secret, out)
    if not cfg.get("gcp_credentials_file"):
        out("\nGCP: run `gcloud auth application-default login` once (or give a service-account key next time).")
    py = ensure_venv(out)
    out("\nChecking ...")
    bad = doctor_problems(home, tools, online)
    for b in bad: out("  - " + b)
    out("All good." if not bad else "\nFix the items above and run: python3 -m drift_guardian.setup doctor")
    if sys.platform == "darwin" and not bad and ask("\nPost the drift report on Wednesdays at 08:00 and keep the Slack button listener running, using macOS launchd? [y/N] ").strip().lower() == "y":
        out(schedule(py, home, tools))
    else:
        out("\nTry it now (no Slack messages):  %s -m drift_guardian.main scan --dry-run\nButtons listener:                 %s -m drift_guardian.responder" % (py, py))
    return 0 if not bad else 2


def _agents():
    return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")


def schedule(py, home, tools, run=subprocess.run):
    os.makedirs(_agents(), exist_ok=True); os.makedirs(os.path.join(home, "logs"), exist_ok=True)
    path = launchd_path(tools); msgs = []
    jobs = ((LABEL_REPORT, [py, "-m", "drift_guardian.report"], dict(schedule=WEDNESDAY_8AM), "report.log"),
            (LABEL_RESP, [py, "-m", "drift_guardian.responder"], dict(keep_alive=True), "responder.log"))
    for label, args, kw, log in jobs:
        f = os.path.join(_agents(), label + ".plist")
        open(f, "wb").write(plist_bytes(label, args, ROOT, path, os.path.join(home, "logs", log), home=home if home != config.HOME_DIR else None, **kw))
        run(["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), label)], capture_output=True)
        r = run(["launchctl", "bootstrap", "gui/%d" % os.getuid(), f], capture_output=True, text=True)
        msgs.append("%s: %s" % (label, "loaded" if r.returncode == 0 else "NOT loaded (%s)" % (r.stderr or "").strip()[:120]))
    return "\n".join(msgs) + "\nLogs: %s/logs. Remove with: python3 -m drift_guardian.setup --uninstall" % home


def uninstall(run=subprocess.run):
    for label in (LABEL_SCAN, LABEL_REPORT, LABEL_RESP, "com.homedepot.drift-guardian.review"):
        run(["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), label)], capture_output=True)
        f = os.path.join(_agents(), label + ".plist")
        if os.path.exists(f): os.remove(f)
    return "Scheduled jobs removed. Your config and secrets in %s are kept." % config.home_dir()


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if "--uninstall" in a:
        print(uninstall()); return 0
    home = config.home_dir()
    if a and a[0] == "doctor":
        bad = doctor_problems(home, online=slack_check if "--online" in a else None)
        for b in bad: print("  - " + b)
        print("Ready." if not bad else "%d problem(s)." % len(bad)); return 0 if not bad else 2
    if "--secrets" in a:
        try: projects = json.load(open(os.path.join(home, "config.json"))).get("projects", [])
        except (OSError, ValueError): projects = []
        ask_secrets(home, projects, input, getpass.getpass, print); return 0
    return install(online=slack_check)


if __name__ == "__main__":
    sys.exit(main())
