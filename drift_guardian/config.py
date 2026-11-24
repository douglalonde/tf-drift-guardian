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

def tool(cfg, name):
    """Path of a command line tool: `<name>_bin` in the config, else found on PATH, else the bare name."""
    found = (cfg or {}).get(name + "_bin") or shutil.which(name)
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
