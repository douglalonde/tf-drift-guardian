"""Attribute drift to a principal using GCP Admin Activity audit logs (writes only)."""
import json, re, subprocess

def fetch(project, lookback_days, gcloud="gcloud", limit=2000, env=None):
    import datetime
    since = (datetime.datetime.utcnow() - datetime.timedelta(days=lookback_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    # exclude Kubernetes control-plane noise server-side, or it fills the limit and pushes real changes out
    flt = ('logName="projects/%s/logs/cloudaudit.googleapis.com%%2Factivity" AND timestamp>="%s" '
           'AND NOT protoPayload.authenticationInfo.principalEmail:"system:" AND NOT protoPayload.methodName:"io.k8s"') % (project, since)
    r = subprocess.run([gcloud, "logging", "read", flt, "--project=" + project, "--limit=%d" % limit, "--format=json"],
                       capture_output=True, text=True, timeout=300, env=env)
    if r.returncode:
        raise RuntimeError("gcloud logging read failed (run `gcloud auth login`?): " + r.stderr.strip()[:300])
    return json.loads(r.stdout or "[]")

TOKEN = re.compile(r'^\s+[~+-]?\s*(name|id|email|account_id|member|role|instance|display_name)\s+=\s+"?([^"\s]+)"?', re.M)

def tokens_for(diff, address):
    toks = {m.group(2).lower() for m in TOKEN.finditer(diff or "") if len(m.group(2)) > 3 and m.group(2) != "(known"}
    toks.add(address.split(".")[-1].replace("_", "-").lower())
    return toks

def attribute(finding, events, ignore_principals):
    """Return (actor_email, confidence, evidence) for the newest matching human write, else (None,'none',None).
    Confidence 'matched' = a token from the drift diff appears in the event; it is a correlation, not proof."""
    toks = tokens_for(finding["diff"], finding["address"])
    best = None
    for e in events:  # gcloud returns newest first
        p = (e.get("protoPayload") or {})
        who = (p.get("authenticationInfo") or {}).get("principalEmail")
        if not who or who in ignore_principals: continue
        meth = p.get("methodName", "")
        if re.search(r"(^|\.)(get|list|watch)", meth, re.I): continue
        blob = json.dumps(p).lower()
        hit = [t for t in toks if t in blob]
        if hit:
            best = (who, "matched", {"method": meth, "time": e.get("timestamp"), "resource": p.get("resourceName"), "matched_on": sorted(hit)[:4]})
            break
    return best or (None, "none", None)

def unmanaged_creates(events, ignore_principals, known_blob):
    """Human create events for GCP resources that appear nowhere in Terraform state or .tf files
    (known_blob, lowercased). These never show up in `terraform plan`. Returns drift-shaped findings."""
    out, seen = [], set()
    for e in events:
        p = e.get("protoPayload") or {}
        who = (p.get("authenticationInfo") or {}).get("principalEmail")
        meth = p.get("methodName", "")
        if not who or who in ignore_principals or who.startswith("system:"): continue
        if meth.startswith("io.k8s") or not re.search(r"(^|[.])(create|insert)", meth, re.I): continue
        res = p.get("resourceName") or ""
        short = res.rstrip("/").split("/")[-1].lower()
        if len(short) < 4 or short in known_blob or res in seen: continue
        seen.add(res)
        out.append({"address": "unmanaged:" + short, "action": "created outside Terraform", "type": meth,
                    "diff": "%s\n%s by %s at %s" % (res, meth, who, e.get("timestamp")),
                    "actor": who, "confidence": "audit-log",
                    "evidence": {"method": meth, "time": e.get("timestamp"), "resource": res}})
    return out
