"""Weekly drift report.   python3 -m drift_guardian.report [--dry-run] [--project P] [--plan-file F --events-file F]

For every enabled project: terraform plan + GCP audit log, then ONE report with, per changed resource, what changed,
when and by whom (Eastern Time), related MDP / PMFTO Jira tickets, and an empty Notes column. The report is a Slack
canvas that every member of the channel can edit, plus a short message in the channel linking to it. Nothing is applied,
no ticket is written, nobody is messaged individually. If the canvas cannot be created the message carries the table instead
and says why."""
import argparse, datetime, os, re, sys
from zoneinfo import ZoneInfo
from . import config, auditlog, jira, slack
from .main import gather

ET = ZoneInfo("America/Toronto")
JIRA_PROJECTS = ("MDP", "PMFTO")

def parse_ts(ts):
    """gcloud timestamps carry nanoseconds; datetime wants microseconds."""
    ts = re.sub(r"(\.\d{6})\d+", r"\1", ts.replace("Z", "+00:00"))
    return datetime.datetime.fromisoformat(ts)

def fmt_et(ts):
    if not ts:
        return "not in the audit log window"
    d = parse_ts(ts).astimezone(ET)
    return d.strftime("%b %d, %Y %I:%M %p ET").replace(" 0", " ")

def describe(f):
    """One short line on what changed."""
    if f["address"].startswith("unmanaged:"):
        return "Created by hand (%s), not in Terraform" % (f.get("type") or "create")
    attrs = [re.sub(r"\s+", " ", l.strip()) for l in (f.get("diff") or "").splitlines() if re.match(r"\s+[~+-]\s", l)][:3]
    what = {"has been deleted": "Deleted outside Terraform", "has changed": "Changed outside Terraform"}.get(f["action"], f["action"].capitalize())
    return what + (": " + "; ".join(attrs) if attrs else "")

def search_terms(f):
    leaf = f["address"].split(":", 1)[1] if f["address"].startswith("unmanaged:") else f["address"].split(".")[-1]
    return [leaf, leaf.replace("_", "-"), leaf.replace("-", "_")]

def related_jira(cfg, findings):
    """Fill f['jira'] for every finding. Returns a gap message or None. Never raises."""
    jc = cfg.get("jira") or {}
    email, tok = config.env("JIRA_EMAIL", False), config.env("JIRA_API_TOKEN", False)
    if not (jc.get("base_url") and email and tok):
        for f in findings: f["jira"] = None
        return "Jira lookup not configured (JIRA_EMAIL / JIRA_API_TOKEN missing), so no related tickets are shown."
    failed = 0
    for f in findings:
        try: f["jira"] = jira.search_related(jc["base_url"], email, tok, JIRA_PROJECTS, search_terms(f))
        except Exception as e:
            f["jira"] = None; failed += 1; last = str(e)[:120]
    return ("Jira lookup failed for %d of %d resources (%s)." % (failed, len(findings), last)) if failed else None

def collect(cfg, proj, plan_file=None, events_file=None):
    res = {"project": proj["project"], "rows": [], "pending": 0, "skipped": [], "error": None, "src": None}
    try:
        lookback = (cfg.get("report") or {}).get("lookback_days", 30)
        c, src, parsed, skipped, events, items = gather(cfg, proj, plan_file, events_file, lookback_days=lookback)
    except Exception as e:   # name the gap, still report the other projects
        res["error"] = str(e)[:400]; return res
    ignore = set(c.get("automation_principals", []))
    for f in items:
        actors = auditlog.attribute_all(f, events, ignore)
        f["actors"] = actors
        f["when"] = max((a["time"] for a in actors if a["time"]), default=None)
        res["rows"].append(f)
    res.update(src=src, pending=len(parsed["pending"]), skipped=skipped, lookback=lookback)
    return res

# ---------------------------------------------------------------- rendering
def cell(s):
    return re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()

def who_cell(f):
    if not f["actors"]:
        return "Not found in audit log"
    return ", ".join("%s%s" % (a["who"], " (%dx)" % a["count"] if a["count"] > 1 else "") for a in f["actors"])

def jira_cell(f, md=True):
    if f["jira"] is None: return "lookup unavailable"
    if not f["jira"]: return "none found"
    return "<br>".join(("[%s](%s) %s" % (j["key"], j["url"], cell(j["summary"])[:70]) if md else "%s %s" % (j["key"], cell(j["summary"])[:70])) for j in f["jira"])

def canvas_markdown(results, gaps, now):
    out = ["# Terraform drift report", "%s  |  generated %s" % (now.strftime("Week of %A %b %d, %Y").replace(" 0", " "), now.strftime("%I:%M %p ET").lstrip("0")), "",
           "Edit the Notes column freely. This canvas is editable by everyone in the channel.", ""]
    for r in results:
        out.append("## " + r["project"])
        if r["error"]:
            out += ["**Could not scan this project:** " + cell(r["error"]), ""]; continue
        out.append("**%d** changed outside Terraform  |  %d pending changes in code (not applied, not listed)  |  %d resources skipped  |  audit log window %d days"
                   % (len(r["rows"]), r["pending"], len(r["skipped"]), r["lookback"]))
        out.append("")
        if r["rows"]:
            out += ["| Resource | What changed | Changed (ET) | Changed by | Related Jira (MDP, PMFTO) | Notes |", "|---|---|---|---|---|---|"]
            for f in sorted(r["rows"], key=lambda f: f["when"] or "", reverse=True):
                out.append("| %s | %s | %s | %s | %s |  |" % (cell(f["address"]), cell(describe(f))[:220], fmt_et(f["when"]), cell(who_cell(f)), jira_cell(f)))
        else:
            out.append("No drift found.")
        if r["skipped"]:
            out += ["", "**Not checked (could not be refreshed):** " + ", ".join(r["skipped"])]
        out.append("")
    out += ["---", "How to read this: the person is the principal on a GCP audit log write that mentions the resource, which is a correlation and not proof. "
            "Jira tickets are text matches on the resource name, so treat them as leads.", ""]
    out += [g for g in gaps]
    return "\n".join(out)

def message_blocks(results, gaps, url, fallback_reason, now):
    head = "Terraform drift report, %s" % now.strftime("%a %b %d").replace(" 0", " ")
    blocks = [{"type": "header", "text": {"type": "plain_text", "text": head}}]
    for r in results:
        if r["error"]:
            txt = "*%s*  could not be scanned: `%s`" % (r["project"], cell(r["error"])[:200])
        else:
            txt = "*%s*  %d changed outside Terraform  |  %d pending in code  |  %d skipped" % (r["project"], len(r["rows"]), r["pending"], len(r["skipped"]))
            lim = 8 if fallback_reason else 4
            for f in sorted(r["rows"], key=lambda f: f["when"] or "", reverse=True)[:lim]:
                txt += "\n• `%s`  %s  by %s  |  Jira: %s" % (f["address"][:60], fmt_et(f["when"]), cell(who_cell(f))[:80], jira_cell(f, md=False)[:90])
            if len(r["rows"]) > lim: txt += "\n_and %d more_" % (len(r["rows"]) - lim)
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": txt[:2900]}})
    if url:
        blocks.append({"type": "section", "text": {"type": "mrkdwn", "text": ":page_facing_up: *<%s|Open the full report>*  Anyone in this channel can edit the Notes column." % url}})
    if fallback_reason:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Editable canvas not created: %s. Notes cannot be added to this message." % fallback_reason}]})
    for g in gaps:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": g}]})
    return head, blocks

def run(cfg, only=None, dry=False, plan_file=None, events_file=None, now=None, allow_no_canvas=False):
    now = now or datetime.datetime.now(ET)
    projects = [p for p in cfg["projects"] if (not only and p.get("enabled", True) is not False) or p["project"] == only]
    results = [collect(cfg, p, plan_file, events_file) for p in projects]
    gaps = []
    allrows = [f for r in results for f in r["rows"]]
    if allrows:
        g = related_jira(cfg, allrows)
        if g: gaps.append(g)
    md = canvas_markdown(results, gaps, now)
    d = os.path.join(config.home_dir(), "reports"); os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "drift-report-%s.md" % now.strftime("%Y-%m-%d"))
    open(path, "w").write(md)
    print("report written to %s (%d changed resources across %d projects)" % (path, len(allrows), len(results)))
    for r in results:
        if r["error"]: print("  [%s] SCAN FAILED: %s" % (r["project"], r["error"]), file=sys.stderr)
    for g in gaps: print("  GAP: " + g)
    if dry:
        print("dry run: nothing posted to Slack"); return 1 if any(r["error"] for r in results) else 0
    tok = config.env("SLACK_BOT_TOKEN")
    if not allow_no_canvas and "canvases:write" not in slack.scopes(tok):
        print("NOT POSTED: the bot token has no canvases:write yet. Reinstall the Slack app after adding the scope "
              "(or pass --allow-no-canvas to post a message without the editable report).", file=sys.stderr); return 2
    channel = cfg.get("report_channel") or cfg["devops_channel"]
    url = reason = None
    try:
        cid = slack.create_canvas(tok, "Drift report " + now.strftime("%Y-%m-%d"), md, channel)
        url = slack.canvas_url(tok, cid)
    except Exception as e:
        reason = str(e)[:160]; print("  GAP: canvas not created: " + reason)
    text, blocks = message_blocks(results, gaps, url, reason, now)
    slack.post_blocks(tok, channel, text, blocks)
    print("posted to %s%s" % (channel, " with editable canvas " + url if url else " WITHOUT a canvas"))
    return 1 if any(r["error"] for r in results) else 0

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--config"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--project"); ap.add_argument("--allow-no-canvas", action="store_true"); ap.add_argument("--plan-file"); ap.add_argument("--events-file")
    a = ap.parse_args()
    sys.exit(run(config.load(a.config), a.project, a.dry_run, a.plan_file, a.events_file, allow_no_canvas=a.allow_no_canvas))

if __name__ == "__main__":
    main()
