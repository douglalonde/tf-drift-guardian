"""Plan, then (only if the person says so) apply, the items ticked on the report's confirm page. Used by `review serve`.
Everything runs with the PERSON's own login. The commands are built here from the report; the page only sends finding ids and choices.
  plan   : headless Claude edits a throwaway local worktree for add/edit items (nothing pushed), then `terraform plan -out` (targeted) per project.
  apply  : `terraform apply` of exactly the saved plan files, only after a second explicit request.
  delete : the report's own `gcloud ... delete` commands for 'Remove from GCP' items, a separate request, never part of the terraform apply."""
import os, re, shlex, subprocess, threading, time, uuid
from . import acks, act, codegen, config, done, stacks, terraform_local

JOBS = {}
_BUSY = threading.Lock()
PLANFILE = "drift-review.tfplan"
ERRORS = re.compile(r"(?m)^[│\s]*Error\b(?!\s+decoding)")       # a real error (not the state-decoding warnings, which are judged separately)
DECODE_ADDR = re.compile(r'Error decoding\s+"([^"]+)"\s+from prior state')
PLANNED = re.compile(r"(?m)^\s*# (\S+) (?:will be|must be|has changed|has moved)")


def judge(out, targets):
    """-> (blocking error lines, note or None). 'Failed to decode resource from state' means this provider version cannot fully read what is recorded for a resource.
    It matters only if that resource is IN the plan (planned or targeted). A targeted plan also decodes unrelated resources, and the warnings about those do not affect it."""
    errs = [l.strip(" │") for l in out.splitlines() if ERRORS.match(l)][:12]
    decode = sorted(set(DECODE_ADDR.findall(out)))
    inplan = set(PLANNED.findall(out)) | set(targets or [])
    bad = [a for a in decode if a in inplan or a.split("[")[0] in inplan]
    errs += ["Error decoding %s from prior state: the plan includes this resource, so it cannot be trusted" % a for a in bad]
    harmless = [a for a in decode if a not in bad]
    note = None
    if harmless:
        note = ("Terraform could not fully read the saved state of %d resource(s) that are NOT part of this plan (%s%s). The provider version in use does not know one of their "
                "attributes. They are not changed by this apply; pinning the provider version in the repository would remove the warning." % (len(harmless), ", ".join(harmless[:3]), ", ..." if len(harmless) > 3 else ""))
    return errs, note
RISKY = ("will be destroyed", "must be replaced", "forces replacement", "will be replaced")


class Job:
    def __init__(self, run_id):
        self.id, self.run_id, self.state = uuid.uuid4().hex[:12], run_id, "planning"
        self.lines, self.plans, self.deletes, self.notes, self.prs = [], [], [], [], []
        self.key_ids, self.extra = {}, {}
        self.lock = threading.Lock()
        self.proc, self.cancelled, self.started = None, False, time.time()

    def cancel(self):
        """Stop a plan that is still being prepared (never an apply: killing terraform apply half way can leave the state locked or half changed)."""
        if self.state != "planning": return False
        self.cancelled = True; codegen.kill_children()
        p = self.proc
        if p and p.poll() is None:
            try: p.kill()
            except Exception: pass
        self.log("Stopped by the user."); return True

    def log(self, t):
        with self.lock:
            self.lines.append(t)

    def view(self, since=0):
        with self.lock:
            return {"state": self.state, "lines": self.lines[since:], "next": len(self.lines), "notes": list(self.notes), "prs": list(self.prs), "extra": dict(self.extra),
                    "plans": [{k: v for k, v in p.items() if k in ("key", "summary", "changes", "warnings", "errors", "error", "local_branch", "targets", "applied", "published", "skipped")} for p in self.plans],
                    "deletes": [{"id": d["id"], "desc": d["desc"], "cmd": d["cmd"], "done": d.get("done")} for d in self.deletes]}


def stream(job, cmd, cwd, env, timeout=1800):
    """Run a command, copying its output into the job log as it arrives. -> (returncode, whole output)"""
    if job.cancelled: raise RuntimeError("stopped by the user")
    job.log("$ " + " ".join(shlex.quote(c) for c in cmd))
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True); job.proc = p
    timer = threading.Timer(timeout, p.kill); timer.start()
    out = []
    try:
        for line in p.stdout:
            out.append(line); job.log(line.rstrip("\n"))
        p.wait()
    finally:
        timer.cancel()
    return p.returncode, "".join(out)


def current():
    """The plan / apply / scan that holds the lock right now, newest first, or None."""
    live = [j for j in JOBS.values() if j.state in ("planning", "applying", "deleting", "scanning")]
    return max(live, key=lambda j: j.started) if live else None


def own_env():
    e = acks.own_login_env(); e["TF_IN_AUTOMATION"] = "1"
    extra = [os.path.dirname(config.tool({}, t)) for t in ("gcloud", "terraform", "claude")]      # launchd / minimal shells do not have these on PATH
    e["PATH"] = os.pathsep.join([d for d in dict.fromkeys(extra) if d] + [e.get("PATH", "")])
    return e


def workdir(cfg):
    return os.path.expanduser(cfg.get("workdir", os.path.join(config.home_dir(), "work")))


def start_plan(cfg, doc, decisions, acknowledge, reviewer, run=None):
    """Validate, record the 'don't ask again' items, and start planning in the background. Returns the Job. Raises ValueError for a bad request."""
    if not _BUSY.acquire(blocking=False):
        raise ValueError("another plan or apply is still running")
    codegen.STOPPED[0] = False
    try:
        fm = {f["id"]: f for f in doc["findings"]}
        sel = [d for d in decisions if d.get("id") in fm and d.get("option") not in (None, "leave")]
        ack_items = [dict(a, project=fm[a["id"]]["project"], category=fm[a["id"]]["category"], title=fm[a["id"]]["title"]) for a in acknowledge if a.get("id") in fm]
        if not sel and not ack_items:
            raise ValueError("nothing selected")
        if ack_items and not str(reviewer or "").strip():
            raise ValueError("enter your name first: every 'don't ask again' records who asked")
        job = Job(doc["run_id"]); JOBS[job.id] = job
    except Exception:
        _BUSY.release(); raise
    threading.Thread(target=_plan_thread, args=(job, cfg, doc, sel, ack_items, reviewer, run or stream), daemon=True).start()
    return job


# Options that only edit the repository for a resource that GCP no longer has: nothing in GCP can change, so a terraform plan adds nothing.
# Anything that touches a live resource (import, edit, create, delete, a stopped database that the next apply would destroy) is always planned.
REPO_ONLY = {"remove_tf", "comment_tf"}


def repo_only_keys(doc, sel):
    """Project keys whose chosen items ALL only edit the Terraform code of resources that are already gone from GCP."""
    fm = {f["id"]: f for f in doc["findings"]}; ok = {}
    for d in sel:
        f = fm[d["id"]]; k = f["project"] + ("|" + f["stack"] if f.get("stack") else "")
        ok[k] = ok.get(k, True) and d["option"] in REPO_ONLY and f.get("category") == "missing_in_gcp"
    return {k for k, v in ok.items() if v}


def _plan_thread(job, cfg, doc, sel, ack_items, reviewer, run):
    try:
        for a in ack_items:
            acks.add(a, reviewer, a.get("note")); job.log("Recorded 'don't ask again': %s" % a["title"])
        acts = act.plan_actions(doc, {"decisions": sel})
        job.notes += acts["notes"]
        pj = act.project_map(cfg)
        env = own_env()
        targets, keys = {}, []
        for key, steps in acts["gcp"].items():
            for s in steps:
                if s["kind"] == "delete":
                    if s["cmd"]: job.deletes.append({"id": "d%d" % len(job.deletes), "desc": s["desc"], "cmd": s["cmd"], "project": s["project"], "fid": s.get("fid")})
                    else: job.notes.append(s["desc"] + ": no safe automatic command; delete it in the Cloud Console")
                elif s["kind"] == "target":
                    targets.setdefault(key, []).append(s["address"].split(":", 1)[1] if "|" in key else s["address"])
        fm = {f["id"]: f for f in doc["findings"]}
        for d in sel:     # which findings a project's plan is for, so they can be marked done once it is applied
            f = fm[d["id"]]; tf, gcp, _ = act.tasks_and_steps(f, d)
            if tf or any(s["kind"] in ("target", "branch") for s in gcp):
                job.key_ids.setdefault(f["project"] + ("|" + f["stack"] if f.get("stack") else ""), []).append(f["id"])
        keys = [k for k in dict.fromkeys(list(acts["tf"]) + list(targets)) if acts["tf"].get(k) or targets.get(k)]
        skip = repo_only_keys(doc, sel)
        for key in keys:
            try:
                _plan_one(job, cfg, pj[key], key, acts["tf"].get(key) or [], targets.get(key, []), env, run, skip_plan=key in skip and not targets.get(key))
            except Exception as e:   # name the gap, carry on with the other projects
                job.plans.append({"key": key, "changes": False, "summary": "", "warnings": [], "error": str(e)[:600]}); job.log("ERROR [%s]: %s" % (key, str(e)[:600]))
        has = any(p.get("changes") for p in job.plans)
        job.state = "failed" if job.cancelled else "planned" if (has or job.deletes) else "nothing"
        job.log("Planning finished." if job.state == "planned" else "Nothing to apply.")
    except Exception as e:
        job.log("ERROR: %s" % str(e)[:600]); job.state = "failed"
    finally:
        _BUSY.release()


def _plan_one(job, cfg, cp, key, tasks, targets, env, run, skip_plan=False):
    tf = config.tool(cp, "terraform")
    wd, local_branch, prep = workdir(cfg), None, None
    job.log("== %s" % key)
    if tasks:
        job.log("Claude is making the Terraform edits in a local worktree (nothing is pushed)...")
        stop, t0 = threading.Event(), time.time()
        def beat():      # the edit step is silent for minutes: say it is still working
            while not stop.wait(30): job.log("  ...Claude is still editing (%d s so far)" % (time.time() - t0))
        threading.Thread(target=beat, daemon=True).start()
        try:
            prep = codegen.prepare_batch(cp, wd, job.run_id, tasks, claude=config.tool(cfg, "claude"), env=env,
                                         branch="drift-plan-%s-%s-%d" % (job.run_id, cp["project"], int(time.time())))
        finally:
            stop.set()
        job.log("Edits finished in %d s." % (time.time() - t0))
        tfdir, local_branch = prep["tfdir"], prep["branch"]
        found = prep["targets"]
        if not found:
            job.notes.append("[%s] Claude did not list which resources it changed, so the plan covers EVERYTHING pending in that branch: read it carefully" % key)
        targets = list(dict.fromkeys(found + targets)) if found else []
        job.log("Edits made in %s" % tfdir)
    else:
        _, tfdir = terraform_local.master_tree(dict(cp, project=cp["project"]), wd)
    if skip_plan and prep:
        job.log("Terraform plan skipped: these edits only comment out or remove code for resources that GCP no longer has, so nothing in GCP can change.")
        rc, out = run(job, [tf, "fmt", "-check", "-write=false", "-no-color", "-list=false"], tfdir, env)      # syntax check only (no init, no state, no GCP); exit 2 = the files do not parse
        if rc == 2:
            raise RuntimeError("the edited Terraform does not parse, so it was not offered for pushing: " + out[-400:])
        job.plans.append({"key": key, "tf": tf, "tfdir": tfdir, "changes": False, "skipped": True, "summary": "Terraform plan skipped: the edits only touch code for resources GCP no longer has. Syntax check passed.",
                          "warnings": [], "errors": [], "targets": [], "prep": prep, "local_branch": local_branch, "cp": cp})
        return
    repinned = terraform_local.apply_pins(cp, tfdir)          # the repo may not pin the provider: use the project's pins so the state can be read
    st, varargs = cp.get("_stack"), []
    if st:
        b = st["backend"]
        run(job, [tf, "init", "-input=false", "-no-color", "-reconfigure"] + (["-upgrade"] if repinned or cp.get("provider_pins") else []) + ["-backend-config=bucket=" + b["bucket"], "-backend-config=prefix=" + b["prefix"]], tfdir, env)
        need = [v for v in stacks.required_vars(tfdir) if v not in (st.get("vars") or {})]
        if need:
            raise RuntimeError("this Terraform root needs values for %s that are not set under `vars` for the stack in config.json, so a real plan is not possible" % ", ".join(need))
        varargs = ["-var=%s=%s" % kv for kv in sorted((st.get("vars") or {}).items())]
    elif repinned or not os.path.isdir(os.path.join(tfdir, ".terraform")):
        rc, out = run(job, [tf, "init", "-input=false", "-no-color"] + (["-upgrade"] if cp.get("provider_pins") else []), tfdir, env)
        if rc: raise RuntimeError("terraform init failed (`gcloud auth application-default login`?): " + out[-400:])
        terraform_local.record_pins(cp, tfdir)
    cmd = [tf, "plan", "-input=false", "-no-color", "-detailed-exitcode", "-out=" + PLANFILE] + ["-target=" + a for a in targets] + varargs
    rc, out = run(job, cmd, tfdir, env)
    if rc == 1:
        raise RuntimeError("terraform plan failed: " + out[-500:])
    summ = next((l.strip() for l in out.splitlines() if l.startswith("Plan:")), "No changes. Infrastructure matches the configuration." if rc == 0 else "")
    warn = [l.strip() for l in out.splitlines() if any(r in l for r in RISKY)][:20]
    errs, dnote = judge(out, targets)
    if dnote: job.notes.append("[%s] %s" % (key, dnote))
    job.plans.append({"key": key, "tf": tf, "tfdir": tfdir, "env_stack": bool(st), "changes": rc == 2, "summary": summ, "warnings": warn, "errors": errs, "targets": targets, "prep": prep,
                      "local_branch": local_branch, "cp": cp})


def start_apply(job_id, cfg, publish=False, run=None, direct=False):
    """terraform apply of the saved plans of a finished plan job. Only a job in state 'planned' can be applied, and only once."""
    job = JOBS.get(job_id)
    if not job or job.state != "planned" or not any(p.get("changes") and not p.get("errors") for p in job.plans):
        raise ValueError("there is no finished plan to apply")
    if not _BUSY.acquire(blocking=False):
        raise ValueError("another plan or apply is still running")
    job.state = "applying"
    threading.Thread(target=_apply_thread, args=(job, cfg, publish, run or stream, direct), daemon=True).start()


def _apply_thread(job, cfg, publish, run, direct=False):
    env, ok = own_env(), True
    try:
        for p in job.plans:
            if p.get("errors"): continue      # a plan that reported errors is never applied
            if not p.get("changes"):          # nothing for terraform to apply, but the Terraform edits (e.g. commented-out code) still have to reach the repository
                if p.get("prep") and not _publish_plan(job, p, publish, direct): ok = False
                continue
            job.log("== APPLY %s" % p["key"])
            rc, out = run(job, [p["tf"], "apply", "-input=false", "-no-color", PLANFILE], p["tfdir"], env)
            p["applied"] = rc == 0
            if rc == 0:
                done.mark(job.run_id, job.key_ids.get(p["key"], []), "applied with Terraform")
            if rc:
                ok = False; job.log("APPLY FAILED for %s (exit %d). Other projects were not stopped; nothing was rolled back." % (p["key"], rc))
            elif direct and p.get("prep"):
                try:
                    sha = codegen.publish_direct(p["prep"]); job.log("Committed directly to %s as %s" % (p["prep"]["base"], sha))
                except Exception as e:
                    ok = False; job.log("Applied, but the commit to %s FAILED: %s" % (p["prep"]["base"], str(e)[:400]))
            elif publish and p.get("prep"):
                try:
                    url = codegen.publish(p["cp"], p["prep"]); job.prs.append(url); job.log("PR opened: " + url)
                except Exception as e:
                    ok = False; job.log("Applied, but the PR was NOT opened: %s" % str(e)[:300])
            elif p.get("prep"):
                job.log("NOTE: these resources now exist in the state but the Terraform code is only in the local branch %s (%s). Open a PR for it soon, or the next plan on master will want to remove them." % (p["local_branch"], p["tfdir"]))
        job.state = "applied" if ok else "failed"
    except Exception as e:
        job.log("ERROR: %s" % str(e)[:600]); job.state = "failed"
    finally:
        _BUSY.release()


def job_diffs(job_id, limit=400000):
    """Read-only: what each plan's Terraform edits change, as `git diff` against the base commit (new files are listed too). Shown before anything is pushed."""
    job = JOBS.get(job_id)
    if not job: raise ValueError("unknown job")
    skip = ":(exclude,glob)**/drift-review.tfplan"
    out = []
    for p in job.plans:
        wt = (p.get("prep") or {}).get("wt")
        if not wt or not os.path.isdir(wt): continue
        def git(*a):
            r = subprocess.run(["git", "-c", "core.quotepath=off"] + list(a), cwd=wt, capture_output=True, text=True, timeout=120); return r.stdout
        stat = git("diff", "--no-color", "--stat", "HEAD", "--", ".", skip).strip()
        diff = git("diff", "--no-color", "HEAD", "--", ".", skip)
        new = [f for f in git("ls-files", "--others", "--exclude-standard").splitlines() if not f.endswith("drift-review.tfplan")]
        if new: stat += ("\n" if stat else "") + "New files not in the diff below: " + ", ".join(new[:20])
        trunc = len(diff) > limit
        out.append({"key": p["key"], "stat": stat or "(no changes in the working copy)", "diff": diff[:limit], "truncated": trunc})
    return out


def _publish_plan(job, p, publish, direct):
    """Commit one plan's Terraform edits: straight to the base branch (direct) or as a pull request. Returns True when it worked."""
    try:
        if direct:
            sha = codegen.publish_direct(p["prep"]); job.log("[%s] Committed directly to %s as %s" % (p["key"], p["prep"]["base"], sha))
        elif publish:
            url = codegen.publish(p["cp"], p["prep"]); job.prs.append(url); job.log("[%s] PR opened: %s" % (p["key"], url))
        else:
            job.log("[%s] NOTE: the edits are only in the local branch %s (%s); nothing was pushed." % (p["key"], p["local_branch"], p["tfdir"])); return True
        p["published"] = True
        done.mark(job.run_id, job.key_ids.get(p["key"], []), "Terraform edit committed to %s" % (p["prep"]["base"] if direct else "a pull request"))
        return True
    except Exception as e:
        job.log("[%s] The commit FAILED, nothing was pushed to master: %s" % (p["key"], str(e)[:400])); return False


def start_publish(job_id, cfg, publish=False, direct=True):
    """For a finished plan with no Terraform changes (the edits only comment code out): push the edits to master, or open a PR. No terraform apply runs."""
    job = JOBS.get(job_id)
    todo = [p for p in (job.plans if job else []) if p.get("prep") and not p.get("changes") and not p.get("errors") and not p.get("published")]
    if not job or job.state != "nothing" or not todo:
        raise ValueError("there are no Terraform edits waiting to be published")
    if not (publish or direct):
        raise ValueError("choose master or a pull request")
    if not _BUSY.acquire(blocking=False):
        raise ValueError("another plan or apply is still running")
    job.state = "applying"
    threading.Thread(target=_publish_thread, args=(job, todo, publish and not direct, direct), daemon=True).start()


def _publish_thread(job, todo, publish, direct):
    try:
        ok = True
        for p in todo:
            job.log("== PUBLISH %s (no terraform apply: the plan had no changes)" % p["key"])
            ok = _publish_plan(job, p, publish, direct) and ok
        job.state = "applied" if ok else "failed"
    except Exception as e:
        job.log("ERROR: %s" % str(e)[:600]); job.state = "failed"
    finally:
        _BUSY.release()


def start_delete(job_id, cfg, ids, run=None):
    job = JOBS.get(job_id)
    if not job or job.state not in ("planned", "nothing", "applied", "failed"):
        raise ValueError("no such finished job")
    todo = [d for d in job.deletes if d["id"] in ids and not d.get("done")]
    if not todo:
        raise ValueError("nothing selected")
    if not _BUSY.acquire(blocking=False):
        raise ValueError("another plan or apply is still running")
    prev, job.state = job.state, "deleting"
    threading.Thread(target=_delete_thread, args=(job, cfg, todo, prev, run or stream), daemon=True).start()


def _delete_thread(job, cfg, todo, prev, run):
    env = own_env()
    try:
        for d in todo:
            argv = shlex.split(d["cmd"])
            if argv[0] != "gcloud" or "delete" not in argv:
                job.log("REFUSED (not a gcloud delete): %s" % d["cmd"]); continue
            argv[0] = config.tool(cfg, "gcloud")
            rc, _ = run(job, argv + ["--quiet"], None, env)
            d["done"] = "deleted" if rc == 0 else "failed"
            if rc == 0: done.mark(job.run_id, [d.get("fid")], "deleted from GCP")
            job.log("%s: %s" % (d["desc"], d["done"]))
    except Exception as e:
        job.log("ERROR: %s" % str(e)[:600])
    finally:
        job.state = prev; _BUSY.release()
