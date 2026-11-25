"""Scheduled entry point:  python3 -m drift_guardian.main scan [--dry-run] [--plan-file F --events-file F]"""
import argparse, json, os, sys, time
from . import config, plan_parser, auditlog, terraform_local, jenkins, slack
from .state import State

RENAG_SECS = 3 * 86400

def notify_on(cfg, which):
    """Notifications are disabled unless config.json turns them on:  "notify": {"devops": true, "owner_dm": true}"""
    return bool((cfg.get("notify") or {}).get(which, False))

def gather(cfg, proj, plan_file=None, events_file=None, lookback_days=None, unmanaged=True):
    """Plan + audit log for one project. Returns (cfg, src, parsed, skipped, events, items). Sends nothing."""
    cfg = dict(cfg, **({"gcp_credentials_file": proj["gcp_credentials_file"]} if "gcp_credentials_file" in proj else {}))
    skipped = []
    if plan_file:
        text, src = open(plan_file).read(), "fixture"
    elif cfg.get("plan_source", "local") == "jenkins":
        n, _, text = jenkins.latest_plan(proj["jenkins_job_url"]); src = "jenkins#%s" % n
    else:
        commit, text, skipped = terraform_local.plan(proj, os.path.expanduser(cfg.get("workdir", os.path.join(config.home_dir(), "work"))), config.gcp_env(cfg), os.path.join(config.home_dir(), "logs")); src = "local@" + commit[:8]
    parsed = plan_parser.parse(text)
    events = json.load(open(events_file)) if events_file else auditlog.fetch(proj["project"], lookback_days or cfg.get("lookback_days", 7), config.tool(cfg, "gcloud"), env=config.gcp_env(cfg))
    items = list(parsed["drift"])
    if unmanaged and (proj.get("tf_path") or proj.get("repo_url")) and not plan_file:   # resources created by hand never appear in the plan: use the audit log
        blob = terraform_local.known_blob(proj, config.gcp_env(cfg), cfg.get("workdir", os.path.join(config.home_dir(), "work")))
        items += auditlog.unmanaged_creates(events, set(cfg.get("automation_principals", [])), blob)
    return cfg, src, parsed, skipped, events, items

def scan(cfg, proj, st, dry, plan_file=None, events_file=None):
    cfg, src, parsed, skipped, events, items = gather(cfg, proj, plan_file, events_file)
    print("[%s] source=%s drift=%d pending=%d" % (proj["project"], src, len(parsed["drift"]), len(parsed["pending"])))
    if skipped:   # name the gap: these were NOT checked for drift
        print("  COVERAGE GAP: %d resources could not be refreshed and were skipped: %s" % (len(skipped), ", ".join(skipped)))
        if not dry and notify_on(cfg, "devops"):
            slack.post(config.env("SLACK_BOT_TOKEN"), cfg["devops_channel"],
                "*Drift scan of `%s` skipped %d unreadable resources* (stopped instance or no access): %s" % (proj["project"], len(skipped), ", ".join("`%s`" % a for a in skipped)))
    print("[%s] unmanaged creates found in audit log: %d" % (proj["project"], sum(1 for i in items if i["address"].startswith("unmanaged:"))))
    if not items:
        return
    ignore = set(cfg.get("automation_principals", []))
    tok = None if dry else config.env("SLACK_BOT_TOKEN")
    devops, unattributed = cfg["devops_channel"], []
    for d in items:
        d["project"] = proj["project"]; d["id"] = State.fid(proj["project"], d["address"], d["diff"])
        actor, conf, ev = (d["actor"], d["confidence"], d["evidence"]) if d.get("actor") else auditlog.attribute(d, events, ignore)
        d.update(actor=actor, confidence=conf, evidence=ev)
        old = st.get(d["id"])
        if old and old["status"] in ("permanent", "revert", "ignored", "asked"):
            continue  # already decided, or already asked and waiting for an answer
        st.upsert_new(d)
        human = actor and not actor.endswith(".gserviceaccount.com")
        print("  %s -> %s (%s)" % (d["address"], actor or "unattributed", conf))
        if dry:
            continue
        if human and notify_on(cfg, "owner_dm"):
            uid = slack.user_by_email(tok, actor)
            if uid:
                slack.ask_owner(tok, uid, d); st.set(d["id"], actor=actor, confidence=conf, status="asked")
                continue
        unattributed.append(d)
    if unattributed and not dry and notify_on(cfg, "devops"):
        lines = ["*Terraform drift in `%s` with no human owner found* (SA change, no audit match, or no Slack user):" % proj["project"]]
        lines += ["- `%s` (%s) actor=%s" % (d["address"], d["action"], d["actor"] or "unknown") for d in unattributed]
        slack.post(tok, devops, "\n".join(lines))

def main():
    config.ensure_path()
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["scan"]); ap.add_argument("--config")
    ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--project")
    ap.add_argument("--plan-file"); ap.add_argument("--events-file")
    a = ap.parse_args()
    cfg = config.load(a.config)
    st = State(os.path.expanduser(cfg.get("db", os.path.join(config.home_dir(), "state.db"))))
    rc = 0
    for proj in cfg["projects"]:
        if a.project and proj["project"] != a.project: continue
        if proj.get("enabled", True) is False and not a.project:
            print("[%s] disabled in config (enabled: false), skipped" % proj["project"]); continue
        try: scan(cfg, proj, st, a.dry_run, a.plan_file, a.events_file)
        except Exception as e:   # name the gap, don't route silently around it
            print("[%s] SCAN FAILED: %s" % (proj["project"], e), file=sys.stderr); rc = 1
    sys.exit(rc)

if __name__ == "__main__":
    main()
