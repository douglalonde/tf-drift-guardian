"""Findings whose chosen action has been carried out from the confirm page (applied with Terraform, or deleted in GCP), kept per report in
~/.drift-guardian/reports/done-<run_id>.json. The page hides them and drops their saved choice, so the confirm list only ever holds work still to do.
A fresh scan stops reporting them anyway; this just keeps the current report honest."""
import datetime, json, os, threading
from . import config

_LOCK = threading.Lock()


def path(run_id):
    return os.path.join(config.home_dir(), "reports", "done-%s.json" % run_id)


def load(run_id):
    try:
        with open(path(run_id)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mark(run_id, ids, what, who=""):
    ids = [i for i in ids if i]
    if not ids:
        return
    with _LOCK:
        d = load(run_id)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for i in ids:
            d[i] = {"what": what, "when": now, "who": who}
        p = path(run_id); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w") as f:
            json.dump(d, f, indent=1, sort_keys=True)
        os.replace(p + ".tmp", p)


def annotate(doc):
    from .report import fmt_et
    d = load(doc.get("run_id"))
    for f in doc["findings"]:
        f.pop("done", None)
        r = d.get(f["id"])
        if r:
            try: when = fmt_et(r["when"])
            except Exception: when = r.get("when", "")
            f["done"] = {"what": r.get("what", "done"), "when_et": when}
    return doc
