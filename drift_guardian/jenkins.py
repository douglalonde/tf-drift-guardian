"""Jenkins access via ~/.netrc (curl -n); credentials never appear in args or output."""
import json, subprocess, urllib.parse

def _curl(args):
    r = subprocess.run(["curl", "-n", "-s", "-f", "--max-time", "60"] + args, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("jenkins call failed (curl rc=%s): %s" % (r.returncode, r.stderr.strip()[:200]))
    return r.stdout

def latest_plan(job_url):
    """Return (build_number, meta, plan_text) of the last completed build that archived plan.txt."""
    info = json.loads(_curl([job_url.rstrip("/") + "/lastCompletedBuild/api/json?tree=number,result"]))
    n = info["number"]
    base = "%s/%s/artifact/" % (job_url.rstrip("/"), n)
    meta = json.loads(_curl([base + "plan.meta.json"]))
    if meta.get("exit_code") == 1:
        raise RuntimeError("plan build #%s failed (terraform error) - not scanning" % n)
    return n, meta, _curl([base + "plan.txt"])

def trigger(job_url, params):
    """POST buildWithParameters. Caller is responsible for only calling this after human approval."""
    args = ["-X", "POST", job_url.rstrip("/") + "/buildWithParameters"]
    for k, v in params.items():
        args += ["--data-urlencode", "%s=%s" % (k, v)]
    _curl(args)
