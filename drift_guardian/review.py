"""On-demand or scheduled drift REVIEW: a report with the options for every finding, and the step that carries out the chosen ones.

  python3 -m drift_guardian.review report [--project P] [--open]        build the HTML report (read-only)
  python3 -m drift_guardian.review act [decisions.json] [--open-prs] [--jira KEY]
                                                                          Terraform PRs + a confirm-each-step script for GCP
  python3 -m drift_guardian.review serve [--open]                        same report, with the Ask Claude box working (http://127.0.0.1:8765/)
  python3 -m drift_guardian.review schedule [--day weekdays|daily|mon..sun] [--time HH:MM]   |   unschedule

`report` only reads: terraform plan (of origin/master), the GCP Cloud Asset inventory and the audit log. `act` never changes GCP."""
import argparse, datetime, glob, json, os, plistlib, subprocess, sys
from zoneinfo import ZoneInfo
from . import acks, act, analysis, config, describe, stacks, htmlreport, inventory, terraform_local, trace
from .main import gather
from .report import fmt_et

ET = ZoneInfo("America/Toronto")
LABEL = "com.homedepot.drift-guardian.review"
DAYS = {"mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 0}


def reviewer():
    """Default name for 'Don't ask again': git's user.name, else the login name. The person can change it in the report."""
    try:
        n = subprocess.run(["git", "config", "user.name"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        n = ""
    return n or os.environ.get("USER", "")


def reports_dir():
    d = os.path.join(config.home_dir(), "reports"); os.makedirs(d, exist_ok=True); return d


_POS = __import__("re").compile(r'^[ \t]*resource[ \t]+"([^"]+)"[ \t]+"([^"]+)"', __import__("re").M)
_BLOCK = __import__("re").compile(r'^[ \t]*resource[ \t]+"([A-Za-z0-9_]+)"[ \t]+"[^"]+"[ \t]*\{', __import__("re").M)


def tf_blocks(root):
    """[(resource type, relative file, block text)] for every `resource "type" "label" { ... }` in the .tf files under root."""
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in (".terraform", ".git")]
        for f in fn:
            if not f.endswith(".tf"): continue
            try: txt = open(os.path.join(dp, f), errors="ignore").read()
            except OSError: continue
            for m in _BLOCK.finditer(txt):
                depth, i = 1, m.end()
                while i < len(txt) and depth:
                    depth += (txt[i] == "{") - (txt[i] == "}"); i += 1
                out.append((m.group(1), os.path.relpath(os.path.join(dp, f), root), txt[m.end():i]))
    return out


def tf_positions(root):
    """{"type.label": [relative file, line]} for every resource block in the .tf files under root, files in name order: the order they are found in the code."""
    out = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in (".terraform", ".git"))
        for f in sorted(fn):
            if not f.endswith(".tf"): continue
            try: txt = open(os.path.join(dp, f), errors="ignore").read()
            except OSError: continue
            rel = os.path.relpath(os.path.join(dp, f), root)
            for m in _POS.finditer(txt):
                out.setdefault("%s.%s" % (m.group(1), m.group(2)), [rel, txt.count("\n", 0, m.start()) + 1])
    return out


def add_positions(F, roots):
    """Give every finding about a Terraform resource its place in the code (src = [file, line]) so the page can list them in the order they appear in the files."""
    import re
    pos = [tf_positions(r) for r in roots if r and os.path.isdir(r)]
    for f in F:
        a = f.get("address")
        if not a: continue
        key = re.sub(r"\[[^\]]*\]$", "", a.split(":", 1)[1] if f.get("stack") and ":" in a else a)
        for d in pos:
            if key in d: f["src"] = d[key]; break


def found_in(F, roots):
    """For findings 'in GCP, not in Terraform': is the same name already declared in Terraform code AS THE SAME KIND OF RESOURCE (this project's
    folder, plus other folders in the project's `search_paths`)? A hint that another state may manage it. The same name on a different kind
    of resource (a topic called x when this is a bucket called x) is a different thing and is not mentioned."""
    import re
    blocks = [(r, tf_blocks(r)) for r in roots if r and os.path.isdir(r)]
    for f in F:
        if f["category"] != "new_in_gcp" or len(f["name"]) < 5: continue
        want, pat, hits = set(f.get("tf_types") or [f["tf_type"]]), re.compile(r"(?<![A-Za-z0-9_-])%s(?![A-Za-z0-9_-])" % re.escape(f["name"]), re.I), []
        for r, bl in blocks:
            hits += ["%s/%s (%s)" % (os.path.basename(r.rstrip("/")), rel, typ) for typ, rel, txt in bl if typ in want and pat.search(txt)]
        if hits:
            f["found_in"] = hits[:3]
            f["details"] += "\n\nThe name is already declared in Terraform code as the same kind of resource, so it may be managed by another state or stack: " + ", ".join(hits[:3])


def scan_token(c):
    """Access token of the identity the scan uses (the read-only service account if configured). Cached for the run."""
    box = {}
    def f():
        if "t" not in box:
            r = subprocess.run([config.tool(c, "gcloud"), "auth", "print-access-token"], capture_output=True, text=True, timeout=60, env=config.gcp_env(c))
            if r.returncode: raise RuntimeError("gcloud auth print-access-token failed: " + r.stderr.strip()[-150:])
            box["t"] = r.stdout.strip()
        return box["t"]
    return f


def collect(cfg, proj, fx=None):
    """One project's findings. `fx` = {plan, events, assets, tfshow} fixture files (tests, offline demo)."""
    fx = fx or {}
    res = {"project": proj["project"], "findings": [], "error": None, "meta": {}, "skipped": []}
    trace.say("== %s: reading the Terraform plan, the GCP inventory, the audit log and the state" % proj["project"])
    try:
        lookback = (cfg.get("review") or {}).get("lookback_days", 30)
        c, src, parsed, skipped, events, _ = gather(cfg, proj, fx.get("plan"), fx.get("events"), lookback_days=lookback, unmanaged=False)
        env = dict(config.gcp_env(c), GOOGLE_PROJECT=proj.get("gcp_project") or proj["project"])      # resources that name no project use this one
        rel = None
        if fx.get("assets"):
            assets, resources, tfdir = json.load(open(fx["assets"])), inventory.tf_resources(None, show_file=fx["tfshow"]), None
        else:
            wd = os.path.expanduser(cfg.get("workdir", os.path.join(config.home_dir(), "work")))
            _, tfdir = terraform_local.master_tree(proj, wd)
            assets = inventory.fetch_assets(proj["project"], config.tool(c, "gcloud"), env)
            resources = inventory.tf_resources(tfdir, proj.get("terraform_bin") or config.tool(c, "terraform"), env)
        used = {r["type"] for r in resources} | ({t for t, _, _ in tf_blocks(tfdir)} if tfdir else set())   # kinds in the state plus kinds declared in the code
        sres, extra_roots = [], []
        if not fx:      # extra Terraform roots of this project (config "stacks"): their state and what changed outside Terraform
            wd = os.path.expanduser(cfg.get("workdir", os.path.join(config.home_dir(), "work"))); tok = scan_token(c)
            term = proj.get("terraform_bin") or config.tool(c, "terraform")
            for st in proj.get("stacks", []):
                s = stacks.collect(st, proj, wd, env, term, tok); sres.append(s)
                if s["status"] == "ok":
                    resources += s["resources"]; parsed["drift"] += s["drift"]
                    used |= s["used"] | ({t for t, _, _ in tf_blocks(s["root"])} if s["root"] else set())
                    if s["root"] and s["root"] not in extra_roots: extra_roots.append(s["root"])
        copies = proj.get("env_copies", not proj["project"].startswith("pr-"))
        extra = list((cfg.get("inventory") or {}).get("ignore", [])) + list(proj.get("ignore", []))
        F, meta = analysis.build(proj["project"], parsed, assets, resources, events, tfdir, rel, copies, extra, used)
        found_in(F, ([tfdir] if tfdir else []) + extra_roots + [os.path.expanduser(x) for x in proj.get("search_paths", [])])
        add_positions(F, ([tfdir] if tfdir else []) + extra_roots)
        if fx and fx.get("assets") and not fx.get("get"): unread = 0          # offline fixtures: no API to ask
        else: unread = describe.attach(F, (fx or {}).get("get") or describe.http_get(scan_token(c)))
        if not fx:      # stopped Cloud SQL instances: offer to remove them (a failed read is named in the footer, never read as 'none stopped')
            try:
                have = {f.get("name") for f in F if f["category"] == "new_in_gcp" and "sqladmin" in ((f.get("asset") or {}).get("assetType") or "")}
                F += analysis.stopped_findings(proj["project"], [i for i in inventory.stopped_sql(proj["project"], config.tool(c, "gcloud"), env) if i["name"] not in have], resources)
            except Exception as e:
                res["stopped_note"] = str(e)[:200]
        analysis.add_last_modified(F, events, lookback)
        for f in F:
            if f.get("when"):
                try: f["when_et"] = fmt_et(f["when"])
                except Exception: pass
        meta.update(src=src, env_copies=copies, skipped=skipped, lookback=lookback, details_unread=unread,
                    stacks=[{"name": s["name"], "status": s["status"], "note": s["note"]} for s in sres])
        meta["skip_detail"] = dict(terraform_local.SKIP_DETAIL.get(proj["project"], {})) if skipped else {}
        res.update(findings=F, meta=meta, skipped=skipped)
    except Exception as e:   # name the gap, still report the other projects
        res["error"] = str(e)[:8000]
    return res


def stack_note(sts):
    if not sts: return ""
    ok = [s for s in sts if s["status"] == "ok"]; none = [s["name"] for s in sts if s["status"] == "none"]; err = [s for s in sts if s["status"] == "error"]
    t = " Extra Terraform roots read: %s." % (", ".join("%s (%s)" % (s["name"], s["note"]) for s in ok) or "none")
    if none: t += " No state yet (not deployed): %s." % ", ".join(none)
    if err: t += " COULD NOT BE READ: %s." % "; ".join("%s: %s" % (s["name"], s["note"][:160]) for s in err)
    return t + " For these roots only drift (changed outside Terraform) is checked, not unapplied code."


def _note(pj, tx):
    """A footer note with the project it belongs to; a skipped-resources note also carries one bullet per resource with the provider's full error."""
    return {"project": pj["project"], "text": tx, "bullets": pj["bullets"]} if isinstance(pj, dict) else {"project": pj, "text": tx}


def build_doc(cfg, only=None, fx=None, now=None):
    now = now or datetime.datetime.now(ET)
    projects = [p for p in cfg["projects"] if (not only and p.get("enabled", True) is not False) or p["project"] == only]
    results = [collect(cfg, p, fx) for p in projects]
    foot, items = [], []      # items: the same notes with the project each belongs to, so a page showing one project shows only its notes
    for r in results:
        m = r["meta"]
        if m:
            ex = ", ".join("%s x%d" % (k.split("/")[-1], v) for k, v in sorted(m["excluded"].items()))
            items.append(r["project"]); foot.append("%s: only the kinds of resource this Terraform uses are compared: %d GCP resources of %d kinds against %d Terraform resources (source %s). "
                        "%sName convention seen: %s; dev/qa/qp copies %s.%s%s%s%s" % (
                r["project"], m["assets_compared"], len(m["types"]), m["terraform_resources"], m["src"],
                ("Left out because this Terraform never manages that kind: %s. " % ex) if ex else "",
                m["convention"], "checked" if m["env_copies"] else "not checked (prod project)",
                "",
                stack_note(m.get("stacks")),
                (" Details could not be read from the API for %d resources (shown from the inventory only)." % m["details_unread"]) if m.get("details_unread") else "",
                (" Kinds Terraform uses that the tool cannot compare with GCP: " + ", ".join(m["no_gcp_mapping"][:12]) + (" ..." if len(m["no_gcp_mapping"]) > 12 else "") + ".") if m["no_gcp_mapping"] else ""))
    for r in results:
        m = r["meta"]
        if m and m.get("skipped"):
            items.append(r["project"]); foot.append("SKIPPED in %s: %d resource(s) were not checked for drift because Terraform could not read them, so any change to them is not in this report: %s." % (r["project"], len(m["skipped"]), "; ".join(m["skipped"])))
            items[-1] = {"project": r["project"], "bullets": [{"text": s, "full": (m.get("skip_detail") or {}).get(s.split(" (", 1)[0], "")} for s in m["skipped"]]}
    for r in results:
        if r.get("stopped_note"): items.append(r["project"]); foot.append("%s: stopped Cloud SQL instances could not be checked (%s)." % (r["project"], r["stopped_note"]))
    items.append(None); foot.append("Not compared: GCP resource types outside the list the tool knows, Secret Manager (always left alone), and objects GKE or Google create themselves. "
                "'Created by' is the audit-log principal, a correlation and not proof. Times are Eastern.")
    doc = {"run_id": now.strftime("%Y%m%d-%H%M"), "generated": now.strftime("%b %d, %Y %I:%M %p ET").replace(" 0", " "),
           "findings": [f for r in results for f in r["findings"]],
           "projects": [{"project": r["project"], "findings": len(r["findings"]), "error": r["error"], "tfdir": r["meta"].get("tfdir")} for r in results],
           "footer": " ".join(foot), "footer_items": [_note(pj, tx) for pj, tx in zip(items, foot)], "reviewer": reviewer()}
    return acks.annotate(doc)


def merge_doc(old, new, project):
    """Put one rescanned project into the newest report: its findings and status are replaced, every other project stays as it was."""
    out = dict(new)
    out["findings"] = [f for f in old["findings"] if f.get("project") != project] + new["findings"]
    stamp = dict(new["projects"][0], scanned=new["generated"]) if new["projects"] else None
    names = [p["project"] for p in old["projects"]]
    out["projects"] = [stamp if p["project"] == project and stamp else p for p in old["projects"]] + ([stamp] if stamp and project not in names else [])
    out["footer"] = ((old.get("footer") or "") + " Rescanned " + new["generated"] + ": " + (new.get("footer") or "")).strip()
    keep = [i for i in (old.get("footer_items") or []) if i.get("project") != project and i.get("project") is not None]
    gen = [i for i in (new.get("footer_items") or []) if i.get("project") is None] or [i for i in (old.get("footer_items") or []) if i.get("project") is None]
    out["footer_items"] = keep + [i for i in (new.get("footer_items") or []) if i.get("project") == project] + gen
    return out


def cmd_report(a, cfg):
    fx = {k: getattr(a, k) for k in ("plan", "events", "assets", "tfshow") if getattr(a, k, None)} or None
    doc = build_doc(cfg, a.project, fx)
    if getattr(a, "merge", False) and a.project:      # rescan one project into the newest report
        prev = sorted(glob.glob(os.path.join(reports_dir(), "review-2*.json")))
        if prev: doc = merge_doc(json.load(open(prev[-1])), doc, a.project)
        names = {p["project"] for p in cfg["projects"]}         # a project removed in Setup does not stay in the saved report
        doc["projects"] = [p for p in doc["projects"] if p["project"] in names]; doc["findings"] = [f for f in doc["findings"] if f.get("project") in names]
        doc["footer_items"] = [i for i in doc.get("footer_items") or [] if i.get("project") is None or i["project"] in names]
    d = reports_dir(); base = os.path.join(d, "review-%s" % doc["run_id"])
    json.dump(doc, open(base + ".json", "w"), indent=1)
    open(base + ".html", "w").write(htmlreport.render(doc))
    latest = os.path.join(d, "review-latest.html")
    try:
        if os.path.lexists(latest): os.remove(latest)
        os.symlink(base + ".html", latest)
    except OSError: pass
    n = sum(1 for f in doc["findings"] if not f.get("ack")); bad = [p for p in doc["projects"] if p["error"] and (not getattr(a, "merge", False) or p["project"] == a.project)]
    print("report: %s  (%d findings across %d projects; %d previously acknowledged are hidden)" % (base + ".html", n, len(doc["projects"]), doc.get("acknowledged", 0)))
    if doc.get("ack_error"): print("  WARNING: " + doc["ack_error"], file=sys.stderr)
    for p in bad: print("  [%s] NOT SCANNED: %s" % (p["project"], p["error"]), file=sys.stderr)
    if a.open:
        subprocess.run(["open", base + ".html"])
    elif sys.platform == "darwin" and not a.quiet:
        subprocess.run(["osascript", "-e", 'display notification "%d findings. Open ~/.drift-guardian/reports/review-latest.html" with title "Terraform drift review"' % n], capture_output=True)
    return 1 if bad else 0


def cmd_act(a, cfg):
    path = a.decisions or next(iter(sorted(glob.glob(os.path.expanduser("~/Downloads/drift-decisions-*.json")), key=os.path.getmtime, reverse=True)), None)
    if not path:
        print("No decisions file. Download one from the report (button 'Download decisions.json') and pass its path.", file=sys.stderr); return 2
    dec = json.load(open(path))
    rep = a.report or os.path.join(reports_dir(), "review-%s.json" % dec["run_id"])
    if not os.path.exists(rep):
        print("The report these decisions belong to is missing: %s" % rep, file=sys.stderr); return 2
    doc = json.load(open(rep))
    print("decisions: %s  |  report: %s  |  %d chosen" % (path, rep, len(dec.get("decisions", []))))
    added, removed, places = acks.apply(dec, json.load(open(rep)))
    if added or removed: print("Don't ask again: %d recorded, %d undone (%s)" % (added, removed, ", ".join(places)))
    acts, prs, sh, md = act.run(cfg, doc, dec, reports_dir(), a.open_prs, a.jira)
    print(open(md).read())
    print("GCP script (nothing has run; each step asks first): %s" % sh)
    if not a.open_prs and any(acts["tf"].values()):
        print("Terraform changes are only listed. Add --open-prs to have them written into a branch and a pull request.")
    return 0


def cmd_serve(a, cfg):
    from . import ask
    path = a.report          # None = always the newest report; with none yet the page starts at Setup
    srv = ask.make_server(cfg, path, a.port)
    url = "http://127.0.0.1:%d/" % a.port
    print("Serving %s at %s  (Ctrl+C to stop). Questions run a read-only Claude in the project's Terraform folder." % (os.path.basename(path) if path else "the newest report (or Setup)", url))
    if a.open: subprocess.run(["open", url])
    try: srv.serve_forever()
    except KeyboardInterrupt: print("stopped")
    return 0


def plist(days, hour, minute, py, tools_path, home):
    sched = [{"Weekday": d, "Hour": hour, "Minute": minute} for d in days] if days else {"Hour": hour, "Minute": minute}
    env = {"PATH": tools_path}
    if home != config.HOME_DIR: env["DRIFT_HOME"] = home
    log = os.path.join(home, "logs", "review.log")
    return plistlib.dumps({"Label": LABEL, "ProgramArguments": [py, "-m", "drift_guardian.review", "report"], "WorkingDirectory": os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "EnvironmentVariables": env, "StandardOutPath": log, "StandardErrorPath": log, "StartCalendarInterval": sched})


def cmd_schedule(a):
    from . import setup
    day = a.day.lower()
    days = [1, 2, 3, 4, 5] if day == "weekdays" else [] if day == "daily" else [DAYS[day[:3]]]
    h, m = (int(x) for x in a.time.split(":"))
    home = config.home_dir(); os.makedirs(os.path.join(home, "logs"), exist_ok=True)
    f = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents", LABEL + ".plist")
    open(f, "wb").write(plist(days, h, m, setup.venv_python() if os.path.exists(setup.venv_python()) else sys.executable, setup.launchd_path(setup.find_tools()), home))
    subprocess.run(["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), LABEL)], capture_output=True)
    r = subprocess.run(["launchctl", "bootstrap", "gui/%d" % os.getuid(), f], capture_output=True, text=True)
    print("%s: %s (%s at %02d:%02d)" % (LABEL, "scheduled" if r.returncode == 0 else "NOT loaded: " + r.stderr.strip()[:200], a.day, h, m))
    return r.returncode


def cmd_unschedule():
    subprocess.run(["launchctl", "bootout", "gui/%d/%s" % (os.getuid(), LABEL)], capture_output=True)
    f = os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents", LABEL + ".plist")
    if os.path.exists(f): os.remove(f)
    print("Scheduled review removed."); return 0


def main(argv=None):
    config.ensure_path()
    ap = argparse.ArgumentParser(prog="drift_guardian.review"); ap.add_argument("--config")
    sp = ap.add_subparsers(dest="cmd", required=True)
    r = sp.add_parser("report"); r.add_argument("--project"); r.add_argument("--open", action="store_true"); r.add_argument("--quiet", action="store_true"); r.add_argument("--merge", action="store_true", help="with --project: put the result into the newest report instead of a one-project report")
    for k in ("plan", "events", "assets", "tfshow"): r.add_argument("--" + k + "-file", dest=k)
    t = sp.add_parser("act"); t.add_argument("decisions", nargs="?"); t.add_argument("--report"); t.add_argument("--open-prs", action="store_true"); t.add_argument("--jira")
    v = sp.add_parser("serve"); v.add_argument("--report", help="a review-*.json file (default: the newest)"); v.add_argument("--port", type=int, default=8765); v.add_argument("--open", action="store_true")
    s = sp.add_parser("schedule"); s.add_argument("--day", default="weekdays"); s.add_argument("--time", default="07:30")
    sp.add_parser("unschedule")
    a = ap.parse_args(argv)
    if a.cmd == "schedule": return cmd_schedule(a)
    if a.cmd == "unschedule": return cmd_unschedule()
    if a.cmd == "serve" and not os.path.exists(a.config or os.path.join(config.home_dir(), "config.json")):
        cfg = {}          # first launch: the page starts at Setup and writes config.json
    else:
        cfg = config.load(a.config)
    return cmd_report(a, cfg) if a.cmd == "report" else cmd_serve(a, cfg) if a.cmd == "serve" else cmd_act(a, cfg)


if __name__ == "__main__":
    sys.exit(main())
