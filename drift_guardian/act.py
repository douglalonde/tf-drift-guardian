"""Turn the choices made in the HTML report into actions.
Terraform side: plain-English tasks, and with --open-prs one branch + PR per project (headless Claude edits a throwaway worktree; never applies).
GCP side: a shell script of exact commands. NOTHING in it has been run, and every step asks y/N before it runs.
This module never changes GCP itself."""
import os, re, shlex
from . import codegen

# what each option means to the reviewer on the confirm page
GROUP = {"add": "add", "edit_add": "add", "create_tf": "add", "create_tf_gcp": "add", "apply": "add",
         "tf_to_gcp": "edit", "gcp_to_tf": "edit", "match_ref_tf": "edit", "match_ref_gcp": "edit",
         "remove": "remove", "remove_tf": "remove", "comment_tf": "remove"}
# what each option does and to WHICH system (shown on the confirm page)
WHAT = {"add": "Add to Terraform", "edit_add": "Add to Terraform (edited)", "create_tf": "Add to Terraform", "create_tf_gcp": "Add to Terraform and GCP", "apply": "Add to GCP",
        "tf_to_gcp": "Edit Terraform", "gcp_to_tf": "Edit GCP", "match_ref_tf": "Edit Terraform", "match_ref_gcp": "Edit Terraform and GCP",
        "remove": "Remove from GCP", "remove_tf": "Remove from Terraform", "comment_tf": "Comment out in Terraform"}
NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _copies(f, d, mode):
    """Tasks (and rejected names) for the dev/qa/qp copies the person ticked."""
    out, bad = [], []
    for c in d.get("env_copies") or []:
        if not NAME_OK.match(c.get("name", "")):
            bad.append("copy %r of %s skipped: not a valid resource name" % (c.get("name"), f["title"])); continue
        src = f.get("address") or f.get("name")
        out.append("Add a NEW %s for the %s environment named '%s'. Base it on %s ('%s'): copy its declaration and change what is environment-specific "
                   "(name, labels, references to other %s resources, project-specific ids). It is created by the apply; do not import anything for it."
                   % (f.get("tf_type"), c["env"], c["name"], "the declaration of " + src if f.get("address") else "the GCP resource " + (f.get("asset") or {}).get("name", ""), f.get("name") or src, c["env"]))
    return out, bad


def plain(f):
    """The Terraform address without the 'stack:' prefix the report adds."""
    a = f.get("address") or ""
    return a.split(":", 1)[1] if f.get("stack") and ":" in a else a


def tasks_and_steps(f, d):
    """-> (terraform tasks, gcp steps, notes) for one decision. A gcp step is {"kind": delete|target|branch, ...}."""
    o, tf, gcp, notes = d["option"], [], [], []
    if o in ("add", "edit_add"):
        a = f["asset"]
        t = ("Bring the existing GCP resource under Terraform: %s '%s' (%s). Declare it with a resource block whose arguments match what is deployed, plus an `import` block placed ONLY in a new file zz_drift_imports.tf (never in imports.tf or another existing file; "
             "that file is deleted before the commit). The resource block must match what is "
             "deployed (read it with gcloud describe or list only). Do not change the GCP resource itself." % (a["assetType"], f["name"], a["name"].replace("//", "", 1)))
        if o == "edit_add" and (d.get("edits") or "").strip():
            t += "\nThe reviewer wants these edits made in the Terraform declaration, so the plan shows them as an in-place update after the import: " + d["edits"].strip()
        if f.get("facts"): t += "\nWhat the GCP API says about it (from the report):\n" + "\n".join("- %s: %s" % (k, v) for k, v in f["facts"] if k not in ("GCP resource", "Kind"))[:2500]
        tf.append(t)
        c, bad = _copies(f, d, o); tf += c; notes += bad
    elif o == "remove":
        gcp.append({"kind": "delete", "project": f["project"], "desc": "DELETE %s %s from GCP" % (f["asset"]["assetType"], f["name"]), "cmd": f.get("delete_cmd")})
    elif o == "tf_to_gcp":
        tf.append("Edit the declaration of %s so Terraform matches what is deployed in GCP. Keep unrelated attributes as they are.\nWhat differs:\n%s" % (plain(f), f["details"]))
    elif o in ("gcp_to_tf", "apply"):
        gcp.append({"kind": "target", "project": f["project"], "address": f["address"],
                    "desc": ("Update GCP to match Terraform: " if o == "gcp_to_tf" else "Create in GCP: ") + f["address"]})
    elif o in ("remove_tf", "comment_tf"):
        verb = "Remove %s from Terraform: delete its resource block" if o == "remove_tf" else \
               ("Comment out %s in Terraform: keep its resource block in the file but turn every line of it into a comment (prefix each line with `# `, do not delete any of it), "
                "with one comment line above it saying it was commented out by the drift review and why")
        if f.get("category") == "stopped_db":
            t = (verb % plain(f) + ". The instance still exists in GCP and is stopped: after this change the next apply WILL DESTROY the instance and all its data. The reviewer has been told this; "
                 "do not add a `removed` block and do not change `deletion_protection` (if the block sets it to true, leave it and say so in your reply: the destroy will be blocked until it is turned off).\nContext:\n%s" % f["details"])
        else:
            t = (verb % plain(f) + ". If it is in the state because it was deleted from GCP outside Terraform, add a `removed` block with "
                 "lifecycle { destroy = false } (if the Terraform version supports it) so that nothing is destroyed. That `removed` block stays live code, only the resource block is commented out.\nContext:\n%s" % f["details"])
        tf.append(t)
    elif o in ("create_tf", "create_tf_gcp"):
        c, bad = _copies(f, d, o); tf += c; notes += bad
        if o == "create_tf_gcp" and c:
            gcp.append({"kind": "branch", "project": f["project"], "desc": "Create the new %s copies in GCP" % f["tf_type"]})
    elif o in ("match_ref_tf", "match_ref_gcp"):
        tf.append("Make %s (%s) match %s (%s): change the attributes below on %s, keeping what is environment-specific (names, project ids).\n%s"
                  % (f["address"], f["env"], f["ref_address"], f["ref_env"], f["address"], f["details"]))
        if o == "match_ref_gcp":
            gcp.append({"kind": "branch", "project": f["project"], "desc": "Update %s in GCP" % f["address"]})
    return tf, gcp, notes


def plan_actions(doc, decisions):
    """-> {"tf": {project: [tasks]}, "gcp": {project: [steps]}, "notes": [..]}"""
    fm = {f["id"]: f for f in doc["findings"]}
    res = {"tf": {}, "gcp": {}, "notes": []}
    for d in decisions.get("decisions", []):
        f = fm.get(d.get("id"))
        if not f:
            res["notes"].append("decision %s skipped: not in this report" % d.get("id")); continue
        if d.get("option") not in {o["key"] for o in f["options"]}:
            res["notes"].append("decision for %s skipped: unknown option %r" % (f["title"], d.get("option"))); continue
        if d["option"] == "leave":
            continue
        tf, gcp, notes = tasks_and_steps(f, d)
        for s in gcp: s["fid"] = f["id"]
        key = f["project"] + ("|" + f["stack"] if f.get("stack") else "")      # an extra root has its own repo and its own PR
        res["tf"].setdefault(key, []).extend(tf)
        res["gcp"].setdefault(key, []).extend(gcp)
        res["notes"] += notes
    return res


def script_text(doc, acts, branch_dirs, run_id):
    tfdirs = {p["project"]: p.get("tfdir") for p in doc["projects"]}
    L = ["#!/bin/bash",
         "# Drift review %s. NOTHING below has been run. Every step shows what it will do and asks y/N." % run_id,
         "# It uses YOUR gcloud/terraform login (not the read-only scan key): run `gcloud auth login` and `gcloud auth application-default login` first.",
         "unset GOOGLE_APPLICATION_CREDENTIALS CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE",
         "step() { d=\"$1\"; shift; printf '\\n>>> %s\\n    %s\\nRun it? [y/N] ' \"$d\" \"$*\"; read -r a; if [ \"$a\" = y ]; then \"$@\"; else echo skipped; fi; }", ""]
    for proj, steps in acts["gcp"].items():
        if not steps: continue
        L.append("# ---- %s" % proj)
        branch_done = False
        for s in steps:
            if s["kind"] == "delete":
                if s["cmd"]:
                    L.append("step %s %s" % (shlex.quote(s["desc"]), s["cmd"]))
                else:
                    L.append("# %s: no safe automatic command for this type. Delete it in the Cloud Console." % s["desc"])
            elif s["kind"] == "target":
                d = tfdirs.get(proj)
                if not d:
                    L.append("# %s: Terraform directory unknown, run the targeted plan/apply by hand." % s["desc"]); continue
                tgt = "-target=" + s["address"]
                L.append("step %s terraform -chdir=%s plan -target=%s" % (shlex.quote("PLAN (read only): " + s["desc"]), shlex.quote(d), shlex.quote(s["address"])))
                L.append("step %s terraform -chdir=%s apply %s" % (shlex.quote("APPLY: " + s["desc"]), shlex.quote(d), shlex.quote(tgt)))
            elif s["kind"] == "branch" and not branch_done:
                d = branch_dirs.get(proj)
                if not d:
                    L.append("# %s: needs the Terraform PR branch. Run `review act --open-prs` first, then re-run this script." % s["desc"]); continue
                branch_done = True
                L.append("# Review the plan: it must contain ONLY the resources you chose (it also shows anything else pending in that branch).")
                L.append("step %s terraform -chdir=%s plan -out=drift-review.tfplan" % (shlex.quote("PLAN (read only), PR branch: " + s["desc"]), shlex.quote(d)))
                L.append("step %s terraform -chdir=%s apply drift-review.tfplan" % (shlex.quote("APPLY the saved plan: " + s["desc"]), shlex.quote(d)))
        L.append("")
    return "\n".join(L) + "\n"


def summary_md(doc, acts, prs, branch_dirs, run_id):
    L = ["# Drift review %s: chosen actions" % run_id, ""]
    for proj in sorted(set(acts["tf"]) | set(acts["gcp"])):
        L.append("## " + proj)
        if acts["tf"].get(proj):
            L.append("**Terraform** (%s)" % (prs.get(proj) or "PR not opened"))
            L += ["%d. %s" % (i, t.replace("\n", " ")) for i, t in enumerate(acts["tf"][proj], 1)]
        if acts["gcp"].get(proj):
            L.append("**GCP** (commands are in the script, none have run)")
            L += ["- " + s["desc"] for s in acts["gcp"][proj]]
        L.append("")
    L += ["**Notes:**"] + ["- " + n for n in acts["notes"]] if acts["notes"] else []
    return "\n".join(L) + "\n"


def project_map(cfg):
    """{key: project config}: key is `project`, or `project|stack` for an extra root (its own repo, its own PR)."""
    pj = {p["project"]: p for p in cfg["projects"]}
    for p in cfg["projects"]:
        for st in p.get("stacks", []):
            pj["%s|%s" % (p["project"], st["name"])] = {"project": "%s-%s" % (p["project"], st["name"]), "gcp_project": p["project"], "tf_path": st.get("tf_path"), "repo_url": st.get("repo_url"), "tf_dir": st.get("tf_dir"),
                                                       "branch": st.get("branch", "master"), "scm": st.get("scm", p.get("scm", "bitbucket")),
                                                       "terraform_bin": p.get("terraform_bin"), "provider_pins": st.get("provider_pins", p.get("provider_pins")), "_stack": st}
    return pj


def run(cfg, doc, decisions, out_dir, open_prs=False, jira=None):
    run_id = doc["run_id"]
    acts = plan_actions(doc, decisions)
    prs, branch_dirs = {}, {}
    if open_prs:
        pj = project_map(cfg)
        wd = os.path.expanduser(cfg.get("workdir", os.path.join(os.path.expanduser("~"), ".drift-guardian", "work")))
        for proj, tasks in acts["tf"].items():
            if not tasks: continue
            try:
                prs[proj], branch_dirs[proj] = codegen.open_batch_pr(pj[proj], wd, run_id, tasks, jira)
                print("[%s] PR opened: %s" % (proj, prs[proj]))
            except Exception as e:   # name the gap, keep going with the other projects
                acts["notes"].append("[%s] PR NOT opened: %s" % (proj, str(e)[:300])); print(acts["notes"][-1])
    sh = os.path.join(out_dir, "actions-%s.sh" % run_id)
    open(sh, "w").write(script_text(doc, acts, branch_dirs, run_id)); os.chmod(sh, 0o700)
    md = os.path.join(out_dir, "actions-%s.md" % run_id)
    open(md, "w").write(summary_md(doc, acts, prs, branch_dirs, run_id))
    return acts, prs, sh, md
