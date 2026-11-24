"""'Don't ask again': findings a person has acknowledged. Kept per project in a shared Cloud Storage object (for example the project's Terraform state bucket) or, if none is configured, in
~/.drift-guardian/acknowledged.json; each record says who asked, when and why.
Acknowledged findings are left out of later reports unless 'Show previously acknowledged' is ticked. This never changes GCP or Terraform."""
import datetime, hashlib, json, os, re, subprocess, threading, time, urllib.error, urllib.parse, urllib.request
from . import config

_LOCK = threading.Lock()
CONFIG_KEY = "acknowledged_store"      # config.json, global or per project: "gs://{project}-terraform-state/drift-guardian/acknowledged.json" ({project} is filled in); absent = a local file


class Conflict(Exception):
    """Someone else saved the shared file first."""


def path():
    return os.path.join(config.home_dir(), "acknowledged.json")


def store_uri(project=None):
    """Where acknowledgements of `project` live: DRIFT_ACK_STORE, else the project's `acknowledged_store` in config.json, else the global one,
    else None (a local file). `{project}` in the value is replaced by the project id."""
    v = os.environ.get("DRIFT_ACK_STORE")
    if not v:
        try:
            with open(os.path.join(config.home_dir(), "config.json")) as f:
                cfg = json.load(f)
            v = next((p.get(CONFIG_KEY) for p in cfg.get("projects", []) if p.get("project") == project and p.get(CONFIG_KEY)), None) or cfg.get(CONFIG_KEY)
        except (OSError, ValueError):
            v = None
    return v.replace("{project}", project or "") if v else None


def own_login_env():
    """gcloud/terraform env that uses the PERSON's login: the scan's read-only service-account key can read the project but must not write here."""
    e = dict(os.environ)
    for k in ("GOOGLE_APPLICATION_CREDENTIALS", "CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE"):
        e.pop(k, None)
    return e


_TOK = {"v": None, "at": 0}


def _gcloud(*args):
    r = subprocess.run([config.tool({}, "gcloud")] + list(args), capture_output=True, text=True, timeout=60, env=own_login_env())
    if r.returncode:
        raise RuntimeError("gcloud %s failed (reauthenticate: gcloud auth login): %s" % (args[0], r.stderr.strip()[-200:]))
    return r.stdout.strip()


def token():
    if not _TOK["v"] or time.time() - _TOK["at"] > 1800:
        _TOK["v"], _TOK["at"] = _gcloud("auth", "print-access-token"), time.time()
    return _TOK["v"]


def account():
    """The signed-in Google account, recorded next to the typed name so a shared list says who really saved it. Best effort."""
    try:
        return _gcloud("config", "get-value", "account")
    except Exception:
        return ""


class Local:
    where = property(lambda self: path())
    def read(self):
        try:
            f = open(path())
        except FileNotFoundError:
            return {}, None
        with f:
            return _checked(json.load(f)), None
    def write(self, d, gen):
        p = path(); os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(d, fh, indent=1, sort_keys=True)
        os.replace(tmp, p)


class GCS:
    """One JSON object in a Cloud Storage bucket, shared by everyone. Saves use ifGenerationMatch, so two people saving at the same time
    never overwrite each other: the second one re-reads and retries. Plain REST with the person's own gcloud token (no extra libraries)."""
    def __init__(self, uri, token_fn=None, api=None):
        m = re.match(r"^gs://([^/]+)/(.+)$", uri or "")
        if not m:
            raise ValueError("acknowledged_store must look like gs://bucket/path/acknowledged.json, got %r" % uri)
        self.bucket, self.obj, self.uri = m.group(1), m.group(2), uri
        self.token_fn, self.api = token_fn or token, (api or os.environ.get("DRIFT_STORAGE_API") or "https://storage.googleapis.com").rstrip("/")
    where = property(lambda self: self.uri)
    def _req(self, method, url, data=None):
        for attempt in (0, 1):
            req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + self.token_fn(), "Content-Type": "application/json"})
            try:
                return urllib.request.urlopen(req, timeout=30)
            except urllib.error.HTTPError as e:
                if e.code != 401 or attempt:
                    raise
                _TOK["v"] = None      # the cached token went stale (re-login, revoked, expired early): fetch a fresh one once
    def read(self):
        try:
            r = self._req("GET", "%s/storage/v1/b/%s/o/%s?alt=media" % (self.api, self.bucket, urllib.parse.quote(self.obj, safe="")))
            return _checked(json.loads(r.read())), int(r.headers.get("x-goog-generation", "0"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}, 0
            raise RuntimeError("could not read %s: HTTP %d %s" % (self.uri, e.code, e.read()[:200].decode("utf-8", "replace")))
    def write(self, d, gen):
        url = "%s/upload/storage/v1/b/%s/o?uploadType=media&name=%s&ifGenerationMatch=%d" % (self.api, self.bucket, urllib.parse.quote(self.obj, safe=""), gen or 0)
        try:
            self._req("POST", url, json.dumps(d, indent=1, sort_keys=True).encode())
        except urllib.error.HTTPError as e:
            if e.code == 412:
                raise Conflict()
            raise RuntimeError("could not save %s: HTTP %d %s" % (self.uri, e.code, e.read()[:200].decode("utf-8", "replace")))


def _checked(d):
    if not isinstance(d, dict):
        raise ValueError("the acknowledged list is not a JSON object")
    return d


def backend(project=None):
    u = store_uri(project)
    return GCS(u) if u else Local()


def where(project=None):
    return backend(project).where


def load(project=None):
    """{finding id: record} for one project. A store that exists but cannot be read RAISES: it is never treated as 'nothing acknowledged'."""
    return backend(project).read()[0]


def _mutate(project, fn):
    b = backend(project)
    with _LOCK:
        for _ in range(6):
            d, gen = b.read()
            fn(d)
            try:
                return b.write(d, gen)
            except Conflict:
                continue
    raise RuntimeError("could not save to %s: it kept changing under us, try again" % b.where)


def clean(s, n):
    return re.sub(r"[\x00-\x1f\x7f]+", " ", str(s or "")).strip()[:n]


def dhash(f):
    return hashlib.sha1((f.get("details") or "").encode()).hexdigest()[:10]


def add(item, who, note, now=None):
    """item: {id, project, category, title, dhash}. Raises if there is no name: an acknowledgement must say who made it."""
    who = clean(who, 80)
    if not who:
        raise ValueError("a name is required to acknowledge a finding")
    rec = {"id": clean(item["id"], 40), "project": clean(item.get("project"), 80), "category": clean(item.get("category"), 40),
           "title": clean(item.get("title"), 200), "who": who, "note": clean(note, 500), "dhash": clean(item.get("dhash"), 20),
           "when": (now or datetime.datetime.now(datetime.timezone.utc)).isoformat()}
    if store_uri(rec["project"]):
        rec["account"] = clean(account(), 120)
    _mutate(rec["project"], lambda d: d.__setitem__(rec["id"], rec))


def remove(fid, project=None):
    fid = clean(fid, 40)
    _mutate(project, lambda d: d.pop(fid, None))


def annotate(doc):
    """Mark each finding in the report doc with its acknowledgement (f['ack']) and set doc['acknowledged'] = how many are acknowledged.
    If the store cannot be read, nothing is hidden and doc['ack_error'] says why."""
    from .report import fmt_et
    doc.pop("ack_error", None)
    store, errs = {}, []
    for proj in sorted({f["project"] for f in doc["findings"]}):
        try:
            store.update(load(proj))
        except Exception as e:
            errs.append("%s (%s): %s" % (proj, where(proj), str(e)[:160]))
    if errs:
        doc["ack_error"] = "The acknowledged list could not be read for %s, so nothing from it is hidden for those projects." % "; ".join(errs)
    n = 0
    for f in doc["findings"]:
        f["dhash"] = dhash(f); f.pop("ack", None)
        a = store.get(f["id"])
        if a:
            n += 1
            try: when = fmt_et(a["when"])
            except Exception: when = a.get("when", "")
            f["ack"] = {"who": a.get("who", ""), "note": a.get("note", ""), "account": a.get("account", ""), "when_et": when, "changed": bool(a.get("dhash")) and a["dhash"] != f["dhash"]}
    doc["acknowledged"] = n
    return doc


def apply(decisions, doc=None):
    """Record the acknowledge / unacknowledge lists of a decisions.json. unacknowledge entries are {id, project} (or a bare id, resolved
    through the report `doc`). Returns (added, removed, places the lists were saved)."""
    who = decisions.get("reviewer")
    add_n = rm_n = 0; places = set()
    byid = {f["id"]: f["project"] for f in (doc or {}).get("findings", [])}
    for it in decisions.get("acknowledge", []):
        add(it, who, it.get("note")); add_n += 1; places.add(where(it.get("project")))
    for it in decisions.get("unacknowledge", []):
        fid, proj = (it.get("id"), it.get("project")) if isinstance(it, dict) else (it, byid.get(it))
        remove(fid, proj); rm_n += 1; places.add(where(proj))
    return add_n, rm_n, sorted(places)
