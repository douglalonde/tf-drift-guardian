import json, os, shlex, shutil, sys

HOME_DIR = os.path.join(os.path.expanduser("~"), ".drift-guardian")      # everything that is yours and not in git lives here
ENV_FILE = "env"                                                          # ALL secrets, one file (mode 600)

def home_dir():
    return os.environ.get("DRIFT_HOME") or HOME_DIR

def read_env_file(path):
    """KEY='value' lines (shell-quoted, so the same file can be sourced by a shell). Comments and blanks ignored."""
    out = {}
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return out
    for ln in lines:
        ln = ln.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        if ln.startswith("export "):
            ln = ln[7:]
        try:
            parts = shlex.split(ln, comments=True)
        except ValueError:
            continue
        if parts and "=" in parts[0]:
            k, v = parts[0].split("=", 1)
            out[k.strip()] = v
    return out

def load_env(path=None):
    """Put the secrets file into os.environ (never overriding a value already set). Safe to call repeatedly."""
    for k, v in read_env_file(path or os.path.join(home_dir(), ENV_FILE)).items():
        os.environ.setdefault(k, v)

def load(path=None):
    load_env()
    path = path or os.environ.get("DRIFT_CONFIG") or os.path.join(home_dir(), "config.json")
    try:
        with open(path) as f:
            return json.load(f)
    except OSError:
        sys.exit("No config at %s. Run:  python3 -m drift_guardian.setup" % path)

def env(name, required=True):
    load_env()
    v = os.environ.get(name)
    if required and not v:
        sys.exit("missing %s: add it to %s (python3 -m drift_guardian.setup --secrets)" % (name, os.path.join(home_dir(), ENV_FILE)))
    return v

TOOL_DIRS = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/google-cloud-sdk/bin")
TOOLS = (("git", True, "fetches the Terraform repositories"), ("terraform", True, "plans the Terraform"), ("gcloud", True, "reads GCP and the audit log"),
         ("claude", False, "writes the Terraform edits (Add / Edit steps) and answers Ask Claude"))


_GB = {}


def global_bin(name):
    """`<name>_bin` from the top level of config.json (set on the Setup page); re-read when the file changes."""
    p = os.path.join(home_dir(), "config.json")
    try:
        m = os.stat(p).st_mtime
        if _GB.get("k") != (p, m):
            with open(p) as f: d = json.load(f)
            _GB.clear(); _GB.update(k=(p, m), d=d if isinstance(d, dict) else {})
        return _GB["d"].get(name + "_bin")
    except (OSError, ValueError):
        return None


def tool_where(cfg, name):
    """-> (path or None, how it was found: config | PATH | folder | not found)"""
    if (cfg or {}).get(name + "_bin"): return cfg[name + "_bin"], "config"
    if global_bin(name): return global_bin(name), "config"
    if shutil.which(name): return shutil.which(name), "PATH"
    for d in TOOL_DIRS:
        f = os.path.join(os.path.expanduser(d), name)
        if os.path.isfile(f) and os.access(f, os.X_OK): return f, "folder"
    return None, "not found"


EXTRA_DIRS = ("~/.tfenv/bin", "~/.asdf/shims", "~/bin", "~/.npm-global/bin", "~/.claude/local", "~/.nvm/versions/node/*/bin", "~/google-cloud-sdk/bin",
              "~/Downloads/google-cloud-sdk/bin", "/usr/local/google-cloud-sdk/bin", "/opt/google-cloud-sdk/bin", "/opt/homebrew/Cellar/%(n)s/*/bin", "/usr/local/Cellar/%(n)s/*/bin",
              "/opt/homebrew/opt/%(n)s/bin", "/usr/bin", "/snap/bin", "/usr/local/sbin")


def _runnable(p):
    return bool(p) and os.path.isabs(p) and os.path.isfile(p) and os.access(p, os.X_OK)


def discover(name, use_shell=True):
    """Look further than PATH for a tool nobody told us about: ask the person's own login shell (it reads .zshrc / .bash_profile, where nvm, tfenv, asdf and
    brew add their folders), then try the usual install folders of each tool. -> full path or None."""
    import glob, subprocess
    if name not in {t[0] for t in TOOLS}: return None
    if use_shell:
        try:
            r = subprocess.run([os.environ.get("SHELL") or "/bin/zsh", "-lic", "command -v " + name], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
            for line in reversed(r.stdout.splitlines()):
                if _runnable(line.strip()): return line.strip()
        except Exception:
            pass
    for pat in EXTRA_DIRS:
        for d in sorted(glob.glob(os.path.expanduser(pat % {"n": name})), reverse=True):
            f = os.path.join(d, name)
            if _runnable(f): return f
    return None


def tools_status(cfg=None):
    out = []
    for n, needed, why in TOOLS:
        p, how = tool_where(cfg, n)
        out.append({"name": n, "path": p, "how": how, "needed": needed, "why": why})
    return out


def ensure_path():
    """Make the usual install folders part of PATH for this process and everything it starts, so a bare `git` or `terraform` is found even from a minimal shell."""
    cur = os.environ.get("PATH", "").split(os.pathsep)
    add = [os.path.expanduser(d) for d in TOOL_DIRS if os.path.isdir(os.path.expanduser(d)) and os.path.expanduser(d) not in cur]
    for n, _, _ in TOOLS:       # a tool the person pointed us to: its folder too, so the commands we start find it by name
        b = global_bin(n)
        if b and os.path.isfile(b) and os.path.dirname(b) not in cur + add: add.append(os.path.dirname(b))
    if add: os.environ["PATH"] = os.pathsep.join(cur + add)


def tool(cfg, name):
    """Path of a command line tool: `<name>_bin` in the config, else found on PATH, else the bare name."""
    found = (cfg or {}).get(name + "_bin") or global_bin(name) or shutil.which(name)
    if found:
        return found
    for d in ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/google-cloud-sdk/bin"):   # not on PATH in launchd jobs and some shells
        f = os.path.join(os.path.expanduser(d), name)
        if os.path.isfile(f) and os.access(f, os.X_OK):
            return f
    return name

def gcp_env(cfg):
    """Env for every gcloud/terraform subprocess. With `gcp_credentials_file` (a service-account key) the app
    authenticates itself: no `gcloud auth login`, no expiring human session, global gcloud state untouched."""
    e = dict(os.environ)
    f = cfg.get("gcp_credentials_file")
    if f:
        f = os.path.expanduser(f)
        e["GOOGLE_APPLICATION_CREDENTIALS"] = f           # terraform provider + GCS backend
        e["CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"] = f   # gcloud CLI
    return e
