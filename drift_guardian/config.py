import json, os, sys

def load(path=None):
    path = path or os.environ.get("DRIFT_CONFIG", os.path.join(os.path.dirname(__file__), "..", "config.json"))
    with open(path) as f:
        return json.load(f)

def env(name, required=True):
    v = os.environ.get(name)
    if required and not v:
        sys.exit("missing env var %s" % name)
    return v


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
