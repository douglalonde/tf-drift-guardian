"""What a GCP resource actually is: name, metric, settings, labels ... read from the service's own API (read-only GET requests) and shown
under 'What was found'. Secrets are never shown: push-endpoint URLs lose their query string, and nothing from env vars or credentials is read."""
import concurrent.futures, datetime, json, re, urllib.error, urllib.parse, urllib.request
from . import inventory

BASES = {"monitoring": "https://monitoring.googleapis.com/v3/", "logging": "https://logging.googleapis.com/v2/", "pubsub": "https://pubsub.googleapis.com/v1/",
         "bigquery": "https://bigquery.googleapis.com/bigquery/v2/", "container": "https://container.googleapis.com/v1/", "compute": "https://compute.googleapis.com/compute/v1/",
         "iam": "https://iam.googleapis.com/v1/", "dns": "https://dns.googleapis.com/dns/v1/", "sqladmin": "https://sqladmin.googleapis.com/v1/",
         "artifactregistry": "https://artifactregistry.googleapis.com/v1/"}


def url_for(asset):
    m = re.match(r"^//([a-z]+)\.googleapis\.com/(.+)$", asset.get("name", ""))
    if not m:
        return None
    svc, path = m.groups()
    if svc == "storage":
        b = re.search(r"/buckets/([^/]+)$", path)
        return "https://storage.googleapis.com/storage/v1/b/" + b.group(1) if b else None
    return BASES[svc] + path if svc in BASES else None


def g(d, path, default=None):
    for k in path.split("."):
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def tail(x):
    return str(x or "").rstrip("/").split("/")[-1]


def when(ts):
    """RFC3339 or epoch milliseconds -> 'Nov 9, 2026 12:16 PM ET'."""
    from .report import fmt_et
    try:
        if str(ts).isdigit():
            ts = datetime.datetime.fromtimestamp(int(ts) / 1000, datetime.timezone.utc).isoformat()
        return fmt_et(ts)
    except Exception:
        return str(ts)


def yn(v):
    return "yes" if v else "no"


def labels(d):
    return ", ".join("%s=%s" % kv for kv in sorted((d or {}).items())) or None


def host_only(u):
    p = urllib.parse.urlparse(u or "")
    return "%s://%s%s" % (p.scheme, p.netloc, p.path) if p.netloc else None


def duration(s):
    return str(s or "").replace("s", " s") if s else None


# ---------------------------------------------------------------- per type: JSON -> ([(label, value)], one-line summary)
def alert_policy(d, get):
    F, conds, metrics = [], [], []
    F.append(("Name", d.get("displayName")))
    F.append(("Enabled", yn(d.get("enabled", True))))
    if d.get("severity"): F.append(("Severity", d["severity"]))
    F.append(("Conditions combined with", d.get("combiner")))
    for i, c in enumerate(d.get("conditions", []), 1):
        for kind in ("conditionThreshold", "conditionAbsent", "conditionMatchedLog", "conditionMonitoringQueryLanguage", "conditionPrometheusQueryLanguage", "conditionSql"):
            b = c.get(kind)
            if not b: continue
            flt = b.get("filter") or b.get("query") or ""
            mt = re.findall(r'(?:metric\.type|metric)\s*=\s*"([^"]+)"', flt)
            metrics += mt
            ag = "; ".join("%s every %s%s" % (a.get("perSeriesAligner", "").replace("ALIGN_", "").lower() or "aligned", a.get("alignmentPeriod", "?"),
                           (", then %s by %s" % (a["crossSeriesReducer"].replace("REDUCE_", "").lower(), ", ".join(a.get("groupByFields", [])) or "all") if a.get("crossSeriesReducer") else "")) for a in b.get("aggregations", []))
            rule = {"conditionThreshold": "%s %s for %s" % ((b.get("comparison") or "").replace("COMPARISON_", "").replace("GT", ">").replace("LT", "<").replace("GE", ">=").replace("LE", "<="), b.get("thresholdValue", "?"), b.get("duration", "0s")),
                    "conditionAbsent": "no data for %s" % b.get("duration", "?"), "conditionMatchedLog": "a log entry matches"}.get(kind, kind)
            conds.append("%s: %s" % (c.get("displayName", "condition %d" % i), rule))
            F.append(("Condition %d" % i, "%s  (%s)" % (c.get("displayName", ""), kind.replace("condition", "").lower())))
            if mt: F.append(("↳ Metric", ", ".join(dict.fromkeys(mt))))
            F.append(("↳ Fires when", rule))
            if ag: F.append(("↳ Aggregation", ag))
            if flt: F.append(("↳ Filter", re.sub(r"\s+", " ", flt)[:500]))
    chans = []
    for n in d.get("notificationChannels", []):
        try:
            ch = get("https://monitoring.googleapis.com/v3/" + n)
            chans.append("%s (%s)" % (ch.get("displayName") or tail(n), ch.get("type", "?")))
        except Exception:
            chans.append(tail(n) + " (could not read)")
    F.append(("Notifies", "; ".join(chans) or "nobody (no notification channels)"))
    if g(d, "documentation.content"): F.append(("Documentation", re.sub(r"\s+", " ", d["documentation"]["content"])[:400]))
    if d.get("userLabels"): F.append(("Labels", labels(d["userLabels"])))
    if g(d, "creationRecord.mutateTime"): F.append(("Created", "%s by %s" % (when(d["creationRecord"]["mutateTime"]), g(d, "creationRecord.mutatedBy", "unknown"))))
    if g(d, "mutationRecord.mutateTime"): F.append(("Last changed", "%s by %s" % (when(d["mutationRecord"]["mutateTime"]), g(d, "mutationRecord.mutatedBy", "unknown"))))
    return F, "metric %s | %s" % (", ".join(dict.fromkeys(metrics)) or "n/a", "; ".join(conds)[:160])


def log_metric(d, get):
    F = [("Description", d.get("description")), ("Filter", re.sub(r"\s+", " ", d.get("filter", ""))[:500]), ("Disabled", yn(d.get("disabled"))),
         ("Kind / type", "%s %s" % (g(d, "metricDescriptor.metricKind", ""), g(d, "metricDescriptor.valueType", ""))),
         ("Labels", ", ".join(l.get("key", "") for l in g(d, "metricDescriptor.labels", [])) or None), ("Label extractors", ", ".join(sorted(d.get("labelExtractors", {}))) or None),
         ("Created", when(d["createTime"]) if d.get("createTime") else None), ("Updated", when(d["updateTime"]) if d.get("updateTime") else None)]
    return F, re.sub(r"\s+", " ", d.get("filter", ""))[:140]


def bucket(d, get):
    F = [("Location", "%s (%s)" % (d.get("location"), d.get("locationType", "")) ), ("Storage class", d.get("storageClass")), ("Versioning", yn(g(d, "versioning.enabled"))),
         ("Uniform access", yn(g(d, "iamConfiguration.uniformBucketLevelAccess.enabled"))), ("Public access prevention", g(d, "iamConfiguration.publicAccessPrevention")),
         ("Lifecycle rules", str(len(g(d, "lifecycle.rule", []))) if g(d, "lifecycle.rule") else "none"), ("Retention policy", duration(g(d, "retentionPolicy.retentionPeriod"))),
         ("Labels", labels(d.get("labels"))), ("Created", when(d["timeCreated"]) if d.get("timeCreated") else None)]
    return F, "%s, %s" % (d.get("location"), d.get("storageClass"))


def topic(d, get):
    F = [("Labels", labels(d.get("labels"))), ("Message retention", d.get("messageRetentionDuration")), ("Schema", g(d, "schemaSettings.schema")), ("Encryption key", tail(d.get("kmsKeyName")) or None)]
    return F, labels(d.get("labels")) or ""


def subscription(d, get):
    push = host_only(g(d, "pushConfig.pushEndpoint"))
    F = [("Topic", tail(d.get("topic"))), ("Delivery", "push to " + push if push else "pull"), ("Ack deadline", "%s s" % d.get("ackDeadlineSeconds")), ("Retention", d.get("messageRetentionDuration")),
         ("Dead-letter topic", tail(g(d, "deadLetterPolicy.deadLetterTopic")) or None), ("Max delivery attempts", g(d, "deadLetterPolicy.maxDeliveryAttempts")), ("Filter", d.get("filter")),
         ("Expires after", g(d, "expirationPolicy.ttl")), ("Labels", labels(d.get("labels")))]
    return F, "topic %s, %s" % (tail(d.get("topic")), "push" if push else "pull")


def dataset(d, get):
    F = [("Location", d.get("location")), ("Description", d.get("description")), ("Labels", labels(d.get("labels"))),
         ("Default table expiry", "%s days" % (int(d["defaultTableExpirationMs"]) // 86400000) if d.get("defaultTableExpirationMs") else None),
         ("Created", when(d["creationTime"]) if d.get("creationTime") else None), ("Last modified", when(d["lastModifiedTime"]) if d.get("lastModifiedTime") else None)]
    return F, "%s %s" % (d.get("location", ""), d.get("description", "") or "")


def node_pool(d, get):
    F = [("Machine type", g(d, "config.machineType")), ("Disk", "%s GB %s" % (g(d, "config.diskSizeGb"), g(d, "config.diskType", ""))), ("Nodes (initial)", d.get("initialNodeCount")),
         ("Autoscaling", "%s to %s" % (g(d, "autoscaling.minNodeCount"), g(d, "autoscaling.maxNodeCount")) if g(d, "autoscaling.enabled") else "off"), ("Version", d.get("version")),
         ("Status", d.get("status")), ("Service account", g(d, "config.serviceAccount")), ("Spot / preemptible", yn(g(d, "config.spot") or g(d, "config.preemptible")))]
    return F, "%s, %s" % (g(d, "config.machineType"), d.get("status"))


def firewall(d, get):
    rules = "; ".join("%s %s" % (r.get("IPProtocol"), ",".join(r.get("ports", [])) or "all") for r in (d.get("allowed") or d.get("denied") or []))
    F = [("Direction / priority", "%s / %s" % (d.get("direction"), d.get("priority"))), ("Action", ("allow " if d.get("allowed") else "deny ") + rules), ("Sources", ", ".join(d.get("sourceRanges", [])) or None),
         ("Destinations", ", ".join(d.get("destinationRanges", [])) or None), ("Target tags", ", ".join(d.get("targetTags", [])) or None), ("Network", tail(d.get("network"))),
         ("Disabled", yn(d.get("disabled"))), ("Description", d.get("description")), ("Created", when(d["creationTimestamp"]) if d.get("creationTimestamp") else None)]
    return F, "%s %s" % (("allow" if d.get("allowed") else "deny"), rules)


def address(d, get):
    F = [("Address", d.get("address")), ("Type", ("%s %s" % (d.get("addressType", ""), d.get("purpose", ""))).strip()), ("Status", d.get("status")), ("In use by", ", ".join(tail(u) for u in d.get("users", [])) or "nothing"),
         ("Region", tail(d.get("region")) or "global"), ("Description", d.get("description")), ("Created", when(d["creationTimestamp"]) if d.get("creationTimestamp") else None)]
    return F, "%s %s, %s" % (d.get("address", ""), d.get("addressType", ""), d.get("status", ""))


def disk(d, get):
    F = [("Size", "%s GB" % d.get("sizeGb")), ("Type", tail(d.get("type"))), ("Status", d.get("status")), ("Attached to", ", ".join(tail(u) for u in d.get("users", [])) or "nothing"),
         ("Zone", tail(d.get("zone"))), ("Labels", labels(d.get("labels"))), ("Created", when(d["creationTimestamp"]) if d.get("creationTimestamp") else None)]
    return F, "%s GB %s, %s" % (d.get("sizeGb"), tail(d.get("type")), "attached" if d.get("users") else "not attached")


def subnetwork(d, get):
    F = [("Range", d.get("ipCidrRange")), ("Region", tail(d.get("region"))), ("Network", tail(d.get("network"))), ("Private Google access", yn(d.get("privateIpGoogleAccess"))), ("Purpose", d.get("purpose"))]
    return F, d.get("ipCidrRange", "")


def service_account(d, get):
    F = [("Email", d.get("email")), ("Display name", d.get("displayName")), ("Description", d.get("description")), ("Disabled", yn(d.get("disabled")))]
    return F, d.get("displayName") or d.get("email", "")


def managed_zone(d, get):
    F = [("DNS name", d.get("dnsName")), ("Visibility", d.get("visibility")), ("Description", d.get("description")), ("Labels", labels(d.get("labels")))]
    return F, "%s (%s)" % (d.get("dnsName"), d.get("visibility"))


def instance(d, get):
    ips = ", ".join(i.get("networkIP", "") for i in d.get("networkInterfaces", []))
    F = [("Machine type", tail(d.get("machineType"))), ("Status", d.get("status")), ("Zone", tail(d.get("zone"))), ("Internal IPs", ips), ("Tags", ", ".join(g(d, "tags.items", [])) or None), ("Labels", labels(d.get("labels")))]
    return F, "%s, %s" % (tail(d.get("machineType")), d.get("status"))


def sql(d, get):
    F = [("Database version", d.get("databaseVersion")), ("Tier", g(d, "settings.tier")), ("State", d.get("state")), ("Region", d.get("region")), ("Availability", g(d, "settings.availabilityType")),
         ("Disk", "%s GB" % g(d, "settings.dataDiskSizeGb")), ("Labels", labels(g(d, "settings.userLabels")))]
    return F, "%s %s %s" % (d.get("databaseVersion"), g(d, "settings.tier"), d.get("state"))


def cluster(d, get):
    F = [("Version", d.get("currentMasterVersion")), ("Location", d.get("location")), ("Status", d.get("status")), ("Nodes", d.get("currentNodeCount")), ("Network", d.get("network")), ("Labels", labels(d.get("resourceLabels")))]
    return F, "%s %s" % (d.get("currentMasterVersion"), d.get("status"))


def router(d, get):
    return [("Region", tail(d.get("region"))), ("Network", tail(d.get("network"))), ("NATs", ", ".join(n.get("name", "") for n in d.get("nats", [])) or None)], tail(d.get("network"))


def registry(d, get):
    return [("Format", d.get("format")), ("Description", d.get("description")), ("Labels", labels(d.get("labels"))), ("Created", when(d["createTime"]) if d.get("createTime") else None)], d.get("format", "")


DESCRIBERS = {"monitoring.googleapis.com/AlertPolicy": alert_policy, "logging.googleapis.com/LogMetric": log_metric, "storage.googleapis.com/Bucket": bucket,
              "pubsub.googleapis.com/Topic": topic, "pubsub.googleapis.com/Subscription": subscription, "bigquery.googleapis.com/Dataset": dataset,
              "container.googleapis.com/NodePool": node_pool, "container.googleapis.com/Cluster": cluster, "compute.googleapis.com/Firewall": firewall,
              "compute.googleapis.com/Address": address, "compute.googleapis.com/Disk": disk, "compute.googleapis.com/Subnetwork": subnetwork,
              "compute.googleapis.com/Instance": instance, "compute.googleapis.com/Router": router, "iam.googleapis.com/ServiceAccount": service_account,
              "dns.googleapis.com/ManagedZone": managed_zone, "sqladmin.googleapis.com/Instance": sql, "artifactregistry.googleapis.com/Repository": registry}


def base_facts(a, who=None):
    """From the asset inventory record alone: what it is, where, labels, description, when."""
    F = [("GCP resource", a.get("name", "").replace("//", "", 1)), ("Kind", a.get("assetType")), ("Location", a.get("location"))]
    if a.get("description"): F.append(("Description", a["description"]))
    if a.get("labels"): F.append(("Labels", labels(a["labels"])))
    if a.get("createTime"): F.append(("Created", when(a["createTime"])))
    if who: F.append(("Created by (audit log)", who))
    if a.get("updateTime"): F.append(("Updated", when(a["updateTime"])))
    return F


def facts_for(a, get, who=None):
    """-> (facts [[label, value]], one-line summary). Never raises: a resource that cannot be read says so and keeps the inventory facts."""
    F, summary = base_facts(a, who), ""
    fn, url = DESCRIBERS.get(a.get("assetType")), url_for(a)
    if fn and url:
        try:
            more, summary = fn(get(url), get)
            more = [(k, str(v)) for k, v in more if v not in (None, "", "None")]
            F = [kv for kv in F if kv[0] not in {k for k, _ in more}] + more      # the service's own record is more precise than the inventory's
        except urllib.error.HTTPError as e:
            F.append(("Details", "could not be read from the API (HTTP %d); only inventory data is shown" % e.code))
        except Exception as e:
            F.append(("Details", "could not be read: %s" % str(e)[:150]))
    return [[k, str(v)[:700]] for k, v in F if v not in (None, "")], (summary or "").strip(" |")[:220]


def attach(findings, get, workers=8):
    """Fill f['facts'] and f['summary'] for every 'in GCP, not in Terraform' finding. Returns how many could not be fully read."""
    todo = [f for f in findings if f["category"] == "new_in_gcp"]
    def one(f):
        f["facts"], f["summary"] = facts_for(dict(f["asset"], assetType=f["asset"]["assetType"]), get, f.get("who"))
        if (f.get("details") or "").startswith("GCP resource"):      # the facts table already says this
            f["details"] = f["details"].split("\n\n", 1)[1] if "\n\n" in f["details"] else ""
        return any(k == "Details" for k, _ in f["facts"])
    with concurrent.futures.ThreadPoolExecutor(workers) as ex:
        return sum(ex.map(one, todo))


def http_get(token_fn):
    def get(url):
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token_fn(), "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    return get
