"""Turn what exists in GCP, what Terraform manages and what `terraform plan` says into findings, each with the options a person can choose.
Pure functions (no network): review.py feeds them. Nothing here changes anything."""
import hashlib, json, re
from . import envcopies, inventory

SENSITIVE = re.compile(r"(password|secret|token|credential|private|api_?key|passphrase|certificate)", re.I)
VOLATILE = {"id", "self_link", "etag", "creation_timestamp", "fingerprint", "project_number", "unique_id", "email", "timeouts", "self_link_with_id",
            "label_fingerprint", "effective_labels", "terraform_labels", "create_time", "update_time", "tags_fingerprint", "numeric_id"}

CAT = {"new_in_gcp": "In GCP, not in Terraform", "changed": "Terraform differs from GCP", "missing_in_gcp": "In Terraform, not in GCP",
       "stopped_db": "Stopped Cloud SQL instances", "env_copy_missing": "Missing dev / qa / qp copy", "env_copy_differs": "dev / qa / qp copies that differ"}


STACK = re.compile(r"^([A-Za-z0-9_.-]+):")


def fid(*parts):
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def opt(key, label, side, **kw):
    return dict({"key": key, "label": label, "side": side}, **kw)

LEAVE = opt("leave", "Leave it for now", "none")


# ------------------------------------------------------------------ helpers
def creator(a, events):
    """(who, time) of the newest audit-log create event that mentions the asset, else (None, asset createTime)."""
    n = inventory.asset_short(a).lower()
    for e in events:
        p = e.get("protoPayload") or {}
        who = (p.get("authenticationInfo") or {}).get("principalEmail")
        if who and re.search(r"(^|[.])(create|insert)", p.get("methodName", ""), re.I) and n in json.dumps(p).lower():
            return who, e.get("timestamp")
    return None, a.get("createTime")


_READ = re.compile(r"(^|\.)(get|list|watch|read|describe|search|test|check|export)", re.I)


def last_modified(short, events):
    """Newest audit-log WRITE event on the resource whose last path segment is `short`: {"who", "when", "method"} or None.
    `events` come newest first. Reads (get, list, ...) are not modifications."""
    pat = re.compile(r"(^|/)%s(@[^/]*)?(/|$)" % re.escape(short), re.I)
    for e in events:
        p = e.get("protoPayload") or {}
        who = (p.get("authenticationInfo") or {}).get("principalEmail")
        meth = p.get("methodName", "")
        if who and not who.startswith("system:") and not _READ.search(meth) and pat.search(p.get("resourceName") or ""):
            return {"who": who, "when": e.get("timestamp"), "method": meth}
    return None


def stopped_findings(project, instances, resources, existing_ids=()):
    """One finding per stopped Cloud SQL instance, offering to remove it. Removing it from Terraform (or commenting it out) makes the next apply destroy it."""
    out = []
    for i in instances:
        n = i["name"]
        addr = next((r.get("address") for r in resources if r.get("type") == "google_sql_database_instance" and n.lower() in inventory.tf_names(r)), None)
        asset = {"assetType": "sqladmin.googleapis.com/Instance", "name": "//sqladmin.googleapis.com/projects/%s/instances/%s" % (project, n), "displayName": n}
        det = ("Cloud SQL instance %s (%s, %s, %s) is STOPPED (activation policy NEVER). It is not serving anything, Terraform cannot read its databases and users, "
               "and its disk (%s GB) is still billed. %s%s" % (n, i.get("version"), i.get("tier"), i.get("region"), i.get("disk_gb"),
               "Deletion protection is ON, so a destroy is blocked until it is turned off. " if i.get("protected") else "",
               ("It is declared in Terraform as %s." % addr) if addr else "It is not in Terraform."))
        o = []
        if addr:
            o += [opt("remove_tf", "Remove it from Terraform (the next apply destroys the instance)", "terraform", destructive=True, note="Apply deletes the instance and ALL its data. Take a backup first."),
                  opt("comment_tf", "Comment it out in Terraform (keep the code; the next apply destroys the instance)", "terraform", destructive=True, note="Apply deletes the instance and ALL its data. Take a backup first.")]
        o += [opt("remove", "Delete the instance from GCP now", "gcp", destructive=True, note="Deletes the instance and ALL its data. Take a backup first (gcloud sql backups create --instance %s)." % n), LEAVE]
        out.append({"id": fid(project, "stopped", n), "project": project, "category": "stopped_db", "title": "Cloud SQL instance %s (stopped)" % n, "name": n,
                    "tf_type": "google_sql_database_instance", "address": addr, "asset": asset, "details": det,
                    "delete_cmd": inventory.delete_command(asset, project), "options": o})
    return out


def who_rows(f, events, limit=12):
    """Everyone with a write event on this finding's resource in `events` (newest first), one row per person and kind of change:
    [{"who", "when", "method", "count", "managed"}], plus {"created": the earliest create event or None}. A correlation from the audit log, not proof."""
    from .auditlog import attribute_all, managed
    rows = {}
    if f.get("category") == "new_in_gcp":
        pat = re.compile(r"(^|/)%s(@[^/]*)?(/|$)" % re.escape(inventory.asset_short(f["asset"])), re.I)
        for e in events:
            p = e.get("protoPayload") or {}
            who = (p.get("authenticationInfo") or {}).get("principalEmail"); meth = p.get("methodName", "")
            if not who or who.startswith("system:") or _READ.search(meth) or not pat.search(p.get("resourceName") or ""): continue
            r = rows.setdefault((who, meth), {"who": who, "when": e.get("timestamp"), "method": meth, "count": 0, "managed": managed(who), "first": e.get("timestamp")})
            r["count"] += 1; r["first"] = e.get("timestamp")
    elif f.get("category") == "changed":
        addr = f["address"].split(":", 1)[1] if f.get("stack") and ":" in f["address"] else f["address"]
        for r in attribute_all({"diff": f.get("details") or "", "address": addr}, events, set()):
            rows[(r["who"], r["method"])] = {"who": r["who"], "when": r["time"], "method": r["method"], "count": r.get("count", 1), "managed": managed(r["who"]), "first": r["time"]}
    out = sorted(rows.values(), key=lambda r: r["when"] or "", reverse=True)[:limit]
    creates = [r for r in rows.values() if re.search(r"(^|[.])(create|insert)", r["method"], re.I)]
    created = min(creates, key=lambda r: r["first"] or "") if creates else None
    return out, created


def modified_text(m, lookback_days):
    """One line for the 'Last modified by' row."""
    from .auditlog import managed
    from .report import fmt_et
    if not m:
        return "no change in the audit log for the last %d days (older changes are not read)" % lookback_days
    try: t = fmt_et(m["when"])
    except Exception: t = m["when"]
    return "%s%s, %s (%s)" % (m["who"], " [Google-managed account]" if managed(m["who"]) else "", t, m["method"])


def add_last_modified(findings, events, lookback_days):
    """Add a 'Last modified by' fact to every finding about a real GCP resource, from the audit log (a correlation, not proof for drift)."""
    from .auditlog import attribute_all
    for f in findings:
        m = None
        if f["category"] == "new_in_gcp":
            m = last_modified(inventory.asset_short(f["asset"]), events)
        elif f["category"] == "changed" or (f["category"] == "missing_in_gcp" and (f.get("details") or "").startswith("Deleted from GCP")):
            addr = f["address"].split(":", 1)[1] if f.get("stack") and ":" in f["address"] else f["address"]
            rows = attribute_all({"diff": f.get("details") or "", "address": addr}, events, set())
            m = {"who": rows[0]["who"], "when": rows[0]["time"], "method": rows[0]["method"]} if rows else None
        else:
            continue
        row = ["Last modified by", modified_text(m, lookback_days) + ("  (matched on the resource name in the diff)" if f["category"] != "new_in_gcp" and m else "")]
        f["facts"] = (f.get("facts") or []) + [row]
        f["modified"] = m


def pending_names(diff):
    m = re.search(r'^\s+\+\s+(?:name|account_id|dataset_id)\s+=\s+"([^"]+)"', diff or "", re.M)
    return m.group(1) if m else None


def safe_value(k, v, sens):
    if sens is True or SENSITIVE.search(k):
        return "(hidden)"
    s = json.dumps(v, sort_keys=True) if not isinstance(v, str) else v
    return s if len(s) <= 90 else s[:87] + "..."


def flat(values, sens, prefix=""):
    out = {}
    for k, v in (values or {}).items():
        if k in VOLATILE:
            continue
        key = prefix + k
        s = sens.get(k) if isinstance(sens, dict) else sens
        if isinstance(v, dict) and v and isinstance(s, (dict, type(None))):
            out.update(flat(v, s or {}, key + "."))
        elif v not in (None, "", [], {}):
            out[key] = safe_value(k, v, s)
    return out


def normalise(text, project):
    t = re.sub(r"(?<![A-Za-z0-9])(dev|qa|qp)(?![A-Za-z0-9])", "{env}", str(text), flags=re.I)
    return t.replace(project, "{project}")


def tf_copy_groups(resources):
    """{(type, template): {env: resource}} for Terraform resources whose name carries dev, qa or qp."""
    g = {}
    for r in resources:
        s = envcopies.split_env(inventory.tf_primary(r))
        if s:
            g.setdefault((r["type"], s[1]), {})[s[0]] = r
    return g


# ------------------------------------------------------------------ the builder
def build(project, parsed, assets, resources, events, tfdir=None, rel=None, env_copies=True, extra_ignore=(), tf_types_used=None):
    """Returns (findings, meta). parsed = plan_parser.parse(plan text); assets = Cloud Asset search results; resources = inventory.tf_resources()."""
    F = []
    assets = [a for a in assets if not inventory.automatic(a, project, extra_ignore)]
    excluded = {}
    if tf_types_used is not None:   # only kinds of resource this Terraform actually uses: others are not its business
        keep = []
        for a in assets:
            if set(inventory.TYPES.get(a.get("assetType"), ([], None))[0]) & set(tf_types_used): keep.append(a)
            else: excluded[a["assetType"]] = excluded.get(a["assetType"], 0) + 1
        assets = keep
    matched, only_gcp, _only_tf = inventory.match(assets, resources)
    by_addr = {}
    for d in parsed["drift"]:
        by_addr.setdefault(d["address"], {})["drift"] = d
    for d in parsed["pending"]:
        by_addr.setdefault(d["address"], {})["pending"] = d

    # names that already exist or are about to: used to avoid suggesting a copy that is there
    existing = {}
    def have(tf_type, name):
        existing.setdefault(tf_type, set()).add(name.lower())
    for r in resources:
        for n in inventory.tf_names(r): have(r["type"], n)
    for a in assets:
        for t in inventory.TYPES.get(a.get("assetType"), ([], None))[0]:
            for n in inventory.asset_names(a): have(t, n)
    declared, declared_by_type = {}, set()
    for addr, v in by_addr.items():
        p = v.get("pending")
        if p and "will be created" in p["action"]:
            n = pending_names(p["diff"]); declared[addr] = n
            if n: have(p["type"], n); declared_by_type.add((p["type"], n.lower()))
    conv = envcopies.convention([inventory.tf_primary(r) for r in resources] + [inventory.asset_label(a) for a in assets])

    def copies(name, tf_type, of):
        return [dict(s, source=of) for s in envcopies.suggestions(name, tf_type, existing.get(tf_type, set()), conv, only_missing=True)] if env_copies else []

    # 1. in GCP, not in Terraform
    for a in only_gcp:
        nm = inventory.asset_label(a)
        tf_types = inventory.TYPES[a["assetType"]][0]
        if any((t, n) in declared_by_type for t in tf_types for n in inventory.asset_names(a) | {nm.lower()}):
            continue   # declared in Terraform as the SAME kind of resource but not applied yet: shown as a conflict under 'In Terraform, not in GCP'. The same name on a different kind of resource does not count
        who, when = creator(a, events)
        tf_type = inventory.TYPES[a["assetType"]][0][0]
        F.append({"id": fid(project, "new", a["name"]), "project": project, "category": "new_in_gcp", "title": "%s  %s" % (a["assetType"].split("/")[-1], nm),
                  "name": nm, "tf_type": tf_type, "tf_types": tf_types, "asset": {k: a.get(k) for k in ("name", "assetType", "displayName", "location", "labels", "createTime", "updateTime", "description")},
                  "who": who, "when": when, "details": "GCP resource %s\nlocation: %s" % (a["name"].replace("//", "", 1), a.get("location") or "n/a"),
                  "delete_cmd": inventory.delete_command(a, project),
                  "env_copies": copies(nm, tf_type, nm),
                  "options": [opt("add", "Add to Terraform permanently", "terraform", copies=True),
                              opt("edit_add", "Edit, then add to Terraform permanently", "terraform", edit=True, copies=True),
                              opt("remove", "Remove from GCP", "gcp", destructive=True,
                                  note=None if inventory.delete_command(a, project) else "No safe automatic command exists for this type: delete it in the Cloud Console."), LEAVE]})

    # 2. in both, but different
    for addr, v in by_addr.items():
        d, p = v.get("drift"), v.get("pending")
        if d and "has been deleted" in d["action"]:
            continue
        upd = p if p and re.search(r"updated in-place|must be replaced", p["action"]) else None
        chg = d if d and "has changed" in d["action"] else None
        if not (chg or upd):
            continue
        parts = []
        if chg: parts.append("Changed in GCP after the last apply (someone changed it outside Terraform):\n" + chg["diff"])
        if upd: parts.append("Terraform code and GCP differ (%s):\n%s" % (upd["action"], upd["diff"]))
        typ = (chg or upd)["type"]
        F.append({"id": fid(project, "chg", addr), "project": project, "category": "changed", "title": addr, "address": addr, "tf_type": typ,
                  "kind": "gcp_changed" if chg else "tf_ahead", "details": "\n\n".join(parts),
                  "options": [opt("tf_to_gcp", "Update Terraform to match GCP", "terraform"),
                              opt("gcp_to_tf", "Update GCP to match Terraform", "gcp", destructive=True, note="Runs a targeted terraform plan, then apply, from current master."), LEAVE]})

    # 3. in Terraform, not in GCP
    for addr, v in by_addr.items():
        d, p = v.get("drift"), v.get("pending")
        if d and "has been deleted" in d["action"]:
            why, diff, typ = "Deleted from GCP outside Terraform.", d["diff"], d["type"]
        elif p and "will be created" in p["action"]:
            why, diff, typ = "Declared in Terraform and not created in GCP yet.", p["diff"], p["type"]
            n = declared.get(addr)
            if n and any(n.lower() in inventory.asset_names(a) and typ in inventory.TYPES[a["assetType"]][0] for a in assets):
                why += " A resource with this name already exists in GCP, so an apply will fail with 'already exists': import it into the state first."
        else:
            continue
        F.append({"id": fid(project, "gone", addr), "project": project, "category": "missing_in_gcp", "title": addr, "address": addr, "tf_type": typ,
                  "details": why + "\n\n" + diff,
                  "options": [opt("apply", "Create it in GCP (targeted terraform apply)", "gcp", destructive=True, note="Runs a targeted terraform plan, then apply, from current master."),
                              opt("remove_tf", "Remove it from Terraform", "terraform"),
                              opt("comment_tf", "Comment it out in Terraform (keep the code)", "terraform"), LEAVE]})

    # 4. missing dev / qa / qp copies of resources Terraform manages, and copies that differ
    if env_copies:
        for (typ, tpl), members in sorted(tf_copy_groups(resources).items()):
            names = {e: inventory.tf_primary(r) for e, r in members.items()}
            ref_env = next(e for e in ("qp", "qa", "dev") if e in members)
            miss = [dict(s, source=names[ref_env]) for s in (
                {"env": e, "name": envcopies.fill(tpl, e), "exists": False, "warn": ""} for e in envcopies.ENVS if e not in members)
                if s["name"].lower() not in existing.get(typ, set())]
            for m in miss:
                lim = envcopies.MAXLEN.get(typ)
                if lim and len(m["name"]) > lim: m["warn"] = "%d characters, the limit is %d" % (len(m["name"]), lim)
            if miss:
                F.append({"id": fid(project, "cm", typ, tpl), "project": project, "category": "env_copy_missing",
                          "title": "%s  %s" % (typ, tpl.replace("{env}", "<env>").replace("{ENV}", "<ENV>")), "tf_type": typ, "name": names[ref_env],
                          "details": "Exists for: %s.\nSource for the new copies: %s (%s)." % (", ".join(sorted(members)), members[ref_env]["address"], ref_env),
                          "address": members[ref_env]["address"], "env_copies": miss,
                          "options": [opt("create_tf", "Add the selected copies to Terraform (PR)", "terraform", copies=True),
                                      opt("create_tf_gcp", "Add to Terraform and create them in GCP now", "gcp", copies=True, destructive=True,
                                          note="Opens the PR, then a targeted plan/apply from the PR branch creates them."), LEAVE]})
            if len(members) > 1:
                ref = members[ref_env]
                rflat = {k: normalise(v, project) for k, v in flat(ref.get("values"), ref.get("sensitive_values") or {}).items()}
                for e, r in members.items():
                    if e == ref_env: continue
                    cur = flat(r.get("values"), r.get("sensitive_values") or {})
                    nflat = {k: normalise(v, project) for k, v in cur.items()}
                    diffs = [(k, rflat.get(k, "(not set)"), cur.get(k, "(not set)")) for k in sorted(set(rflat) | set(nflat)) if rflat.get(k) != nflat.get(k)]
                    if diffs:
                        txt = "\n".join("%s\n    %s (%s): %s\n    %s (%s): %s" % (k, ref_env, names[ref_env], rv, e, names[e], cv) for k, rv, cv in diffs[:12])
                        F.append({"id": fid(project, "cd", typ, tpl, e), "project": project, "category": "env_copy_differs", "tf_type": typ, "address": r["address"],
                                  "title": "%s  (%s differs from %s)" % (r["address"], e, ref_env), "ref_address": ref["address"], "env": e, "ref_env": ref_env,
                                  "details": "%d attribute(s) differ%s. Differences that are only the environment name or project id are ignored. Some differences are intended (sizes, replicas).\n\n%s"
                                             % (len(diffs), " (first 12 shown)" if len(diffs) > 12 else "", txt),
                                  "options": [opt("match_ref_tf", "Make %s match %s in Terraform (PR)" % (e, ref_env), "terraform"),
                                              opt("match_ref_gcp", "Make %s match %s in Terraform and GCP now" % (e, ref_env), "gcp", destructive=True,
                                                  note="Opens the PR, then a targeted plan/apply from the PR branch updates GCP."), LEAVE]})
    for f in F:      # resources of an extra Terraform root (address "stack:..."): its own repo and pipeline applies them, so only Terraform changes are offered
        m = STACK.match(f.get("address") or "")
        if m:
            f["stack"] = m.group(1)
            f["options"] = [o for o in f["options"] if o["side"] != "gcp"]
            f["details"] = (f.get("details") or "") + "\n\nThis is in the Terraform root '%s'. That root is applied by its own pipeline, so only Terraform changes are offered here." % m.group(1)
    order = list(CAT)
    F.sort(key=lambda f: (order.index(f["category"]), f["title"].lower()))
    used = sorted(tf_types_used) if tf_types_used is not None else None
    compared = sorted({t for t in inventory.ASSET_TYPES if tf_types_used is None or set(inventory.TYPES[t][0]) & set(tf_types_used)})
    meta = {"project": project, "assets_compared": len(assets), "terraform_resources": len(resources), "matched": len(matched),
            "types": compared, "excluded": excluded, "tf_types_used": used,
            "no_gcp_mapping": sorted(set(used) - set(inventory.TF_TO_ASSET)) if used is not None else [], "tfdir": tfdir, "rel": rel, "convention": "%s, separator '%s'" % conv}
    return F, meta
