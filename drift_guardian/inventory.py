"""What really exists in a GCP project (Cloud Asset Inventory) and what Terraform manages (`terraform show -json`).
Read-only: one `gcloud asset search-all-resources` and one `terraform show`. Nothing is created, changed or deleted."""
import json, re, shlex, subprocess
from . import trace

# asset type -> (Terraform resource types, gcloud command that deletes it, or None when there is no safe generic command)
# placeholders: {n} name, {p} project, {l} location, {c} parent cluster
TYPES = {
    "storage.googleapis.com/Bucket": (["google_storage_bucket"], "gcloud storage rm --recursive gs://{n}"),
    "pubsub.googleapis.com/Topic": (["google_pubsub_topic"], "gcloud pubsub topics delete {n} --project {p}"),
    "pubsub.googleapis.com/Subscription": (["google_pubsub_subscription"], "gcloud pubsub subscriptions delete {n} --project {p}"),
    "compute.googleapis.com/Firewall": (["google_compute_firewall"], "gcloud compute firewall-rules delete {n} --project {p}"),
    "compute.googleapis.com/Network": (["google_compute_network"], "gcloud compute networks delete {n} --project {p}"),
    "compute.googleapis.com/Subnetwork": (["google_compute_subnetwork"], "gcloud compute networks subnets delete {n} --region {l} --project {p}"),
    "compute.googleapis.com/Address": (["google_compute_address", "google_compute_global_address"], "gcloud compute addresses delete {n} --region {l} --project {p}"),   # global: see delete_command
    "compute.googleapis.com/Router": (["google_compute_router"], "gcloud compute routers delete {n} --region {l} --project {p}"),
    "compute.googleapis.com/Instance": (["google_compute_instance"], "gcloud compute instances delete {n} --zone {l} --project {p}"),
    "compute.googleapis.com/Disk": (["google_compute_disk"], "gcloud compute disks delete {n} --zone {l} --project {p}"),
    "sqladmin.googleapis.com/Instance": (["google_sql_database_instance"], "gcloud sql instances delete {n} --project {p}"),
    "container.googleapis.com/Cluster": (["google_container_cluster"], "gcloud container clusters delete {n} --location {l} --project {p}"),
    "container.googleapis.com/NodePool": (["google_container_node_pool"], "gcloud container node-pools delete {n} --cluster {c} --location {l} --project {p}"),
    "iam.googleapis.com/ServiceAccount": (["google_service_account"], "gcloud iam service-accounts delete {n} --project {p}"),
    "bigquery.googleapis.com/Dataset": (["google_bigquery_dataset"], "bq rm -r -d {p}:{n}"),
    "dns.googleapis.com/ManagedZone": (["google_dns_managed_zone"], "gcloud dns managed-zones delete {n} --project {p}"),
    "cloudkms.googleapis.com/KeyRing": (["google_kms_key_ring"], None),   # Cloud KMS key rings cannot be deleted
    "run.googleapis.com/Service": (["google_cloud_run_service", "google_cloud_run_v2_service"], "gcloud run services delete {n} --region {l} --project {p}"),
    "logging.googleapis.com/LogMetric": (["google_logging_metric"], "gcloud logging metrics delete {n} --project {p}"),
    "monitoring.googleapis.com/AlertPolicy": (["google_monitoring_alert_policy"], None),
    "artifactregistry.googleapis.com/Repository": (["google_artifact_registry_repository"], "gcloud artifacts repositories delete {n} --location {l} --project {p}"),
}
ASSET_TYPES = sorted(TYPES)
TF_TO_ASSET = {t: a for a, (tfs, _) in TYPES.items() for t in tfs}

# Created by Google or by GKE, not by a person: never "new infrastructure"
_AUTO = ("gke-", "k8s-", "k8s1-", "default-allow-", "default-route-", "goog-", "gcf-", "_default", "_required", "gae-", "cloud-run-")
_AUTO_BUCKET = re.compile(r"(_cloudbuild$|^artifacts\.|^gcf-(v2-)?sources-|\.appspot\.com$|^staging\.|^gcr\.io$|-gke-logs$)")


def short(name):
    return (name or "").rstrip("/").split("/")[-1]


def asset_short(a):
    s = short(a.get("name"))
    return s.split("@")[0] if "@" in s else s


def asset_label(a):
    """The name a person knows it by: the last path segment, except for types whose id is a number (alert policies) where it is the display name."""
    d = a.get("displayName") or ""
    if a.get("assetType") == "monitoring.googleapis.com/AlertPolicy" and d:
        return d
    return asset_short(a)


def fetch_assets(project, gcloud="gcloud", env=None):
    """Raises on any failure: an inventory that could not be read is never read as 'nothing exists'."""
    cmd = [gcloud, "asset", "search-all-resources", "--scope=projects/%s" % project, "--asset-types=" + ",".join(ASSET_TYPES),
           "--page-size=500", "--format=json"]
    r = trace.run(cmd, capture_output=True, text=True, timeout=600, env=env)
    if r.returncode:
        raise RuntimeError("gcloud asset search-all-resources failed (Cloud Asset API off, no cloudasset.assets.searchAllResources "
                           "permission, or expired login): " + r.stderr.strip()[-300:])
    return json.loads(r.stdout or "[]")


def automatic(a, project, extra_patterns=()):
    """True for assets nobody needs to codify: GKE/Google generated objects, default networks, Google-managed service accounts."""
    s, t = asset_short(a).lower(), a.get("assetType", "")
    if s.startswith(_AUTO) or s == "default":
        return True
    if t.endswith("/Bucket") and _AUTO_BUCKET.search(s):
        return True
    if t.endswith("/ServiceAccount"):
        email = short(a.get("name")).lower()
        mail = ((a.get("additionalAttributes") or {}).get("email") or email).lower()
        if "@" in mail and not mail.endswith("@%s.iam.gserviceaccount.com" % project.lower()):
            return True
        if mail.startswith(("service-", "firebase-")) or "-compute@" in mail:
            return True
    return any(re.search(p, "%s %s" % (t, s)) for p in extra_patterns)


def _walk(mod, out):
    for r in mod.get("resources", []):
        if r.get("mode") == "managed":
            out.append(r)
    for c in mod.get("child_modules", []):
        _walk(c, out)


def _from_state(doc):
    """Resources from a raw state file (`terraform state pull`, format v4). Needs no provider schema, so it still works when the state
    was written by a newer provider than the one initialised locally."""
    out = []
    for r in doc.get("resources", []):
        if r.get("mode") != "managed":
            continue
        for inst in r.get("instances", []):
            idx = inst.get("index_key")
            addr = (r["module"] + "." if r.get("module") else "") + "%s.%s" % (r["type"], r["name"]) + ("" if idx is None else "[%s]" % (json.dumps(idx) if isinstance(idx, str) else idx))
            sens = {}
            for path in inst.get("sensitive_attributes") or []:
                if path and path[0].get("type") == "get_attr":
                    sens[path[0]["value"]] = True
            out.append({"address": addr, "mode": "managed", "type": r["type"], "name": r["name"], "values": inst.get("attributes") or {}, "sensitive_values": sens})
    return out


def tf_resources(tfdir, terraform="terraform", env=None, show_file=None):
    """Resources in the Terraform state: address, type, name, values, sensitive_values. Read-only (`terraform state pull`)."""
    if show_file:
        doc = json.load(open(show_file))
        if "resources" in doc:
            return _from_state(doc)
    else:
        r = trace.run([terraform, "state", "pull"], cwd=tfdir, capture_output=True, text=True, timeout=600, env=env)
        if r.returncode:
            from . import terraform_local as tl      # a stale provider cache or backend setting from an earlier run: start the folder over once
            if tl.needs_reinit(r.stdout + r.stderr):
                tl.reinit(terraform, tfdir, env)
                r = subprocess.run([terraform, "state", "pull"], cwd=tfdir, capture_output=True, text=True, timeout=600, env=env)
        if r.returncode:
            raise RuntimeError("terraform state pull failed: " + r.stderr.strip()[-300:])
        return _from_state(json.loads(r.stdout))
    out = []
    _walk((doc.get("values") or {}).get("root_module") or {}, out)
    return out


_KEYS = ("name", "id", "self_link", "account_id", "dataset_id", "display_name", "email", "bucket", "topic")


def tf_names(res):
    """Every short name by which GCP could know this Terraform resource (lower case)."""
    v = res.get("values") or {}
    out = set()
    for k in _KEYS:
        x = v.get(k)
        if isinstance(x, str) and x:
            out.add(short(x).split("@")[0].lower())
    return out


def tf_primary(res):
    v = res.get("values") or {}
    for k in ("name", "account_id", "dataset_id", "display_name", "id"):
        if isinstance(v.get(k), str) and v[k]:
            return short(v[k]).split("@")[0]
    return res.get("name", "")


def asset_names(a):
    out = {asset_short(a).lower()}
    if a.get("displayName"):
        out.add(a["displayName"].lower())
    return out


def match(assets, resources):
    """Split into (matched [(asset, tf)], assets_only, tf_only). An asset matches a Terraform resource of a mapped type when they share a name."""
    idx = {}
    for r in resources:
        for n in tf_names(r):
            idx.setdefault((r["type"], n), r)
    matched, only_gcp, used = [], [], set()
    for a in assets:
        hit = next((idx[(t, n)] for t in TYPES.get(a.get("assetType"), ([], None))[0] for n in asset_names(a) if (t, n) in idx), None)
        if hit is not None:
            matched.append((a, hit)); used.add(hit["address"])
        else:
            only_gcp.append(a)
    only_tf = [r for r in resources if r["type"] in TF_TO_ASSET and r["address"] not in used]
    return matched, only_gcp, only_tf


def delete_command(a, project):
    """The gcloud command that deletes this asset as an argv-safe string, or None when no safe generic command exists."""
    tmpl = TYPES.get(a.get("assetType"), (None, None))[1]
    if not tmpl:
        return None
    n = asset_short(a)
    if a.get("assetType", "").endswith("/Address") and (a.get("location") or "").lower() == "global":
        tmpl = "gcloud compute addresses delete {n} --global --project {p}"
    if a.get("assetType", "").endswith("ServiceAccount"):
        n = short(a.get("name")) if "@" in short(a.get("name")) else ((a.get("additionalAttributes") or {}).get("email") or n)
    m = re.search(r"/clusters/([^/]+)/", a.get("name", ""))
    return tmpl.format(n=shlex.quote(n), p=shlex.quote(project), l=shlex.quote(a.get("location") or ""), c=shlex.quote(m.group(1) if m else ""))


def stopped_sql(project, gcloud="gcloud", env=None, run=trace.run):
    """Cloud SQL instances that are stopped (activation policy NEVER). Raises when they cannot be listed: that is named as a gap, never read as 'none stopped'."""
    r = run([gcloud, "sql", "instances", "list", "--project=" + project, "--format=json"], capture_output=True, text=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
    if r.returncode: raise RuntimeError("gcloud sql instances list failed: " + (r.stderr or r.stdout).strip()[-200:])
    out = []
    for d in json.loads(r.stdout or "[]"):
        s = d.get("settings") or {}
        if s.get("activationPolicy") == "NEVER":
            out.append({"name": d.get("name"), "version": d.get("databaseVersion"), "tier": s.get("tier"), "region": d.get("region"), "state": d.get("state"),
                        "disk_gb": s.get("dataDiskSizeGb"), "protected": bool(s.get("deletionProtectionEnabled"))})
    return out
