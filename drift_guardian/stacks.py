"""Extra Terraform roots for a project (for example another repo that deploys part of the same GCP project, with its own backend and variables).
Each one is read-only here: its state (`terraform state pull`) says what Terraform manages, and the "changed outside of Terraform" part of a normal `plan`
says what someone changed by hand. Only that part is used: with placeholder variable values the planned (unapplied) changes would be invented, and a
refresh-only plan would list every attribute the provider fills in (empty labels, etags, timestamps) as a change. Nothing is ever applied."""
import json, os, re, subprocess, urllib.error, urllib.parse, urllib.request
from . import inventory, plan_parser, terraform_local


def safe(name):
    return re.sub(r"[^A-Za-z0-9_.-]", "-", name)


def required_vars(tfdir):
    """Variables the root declares without a default: terraform would prompt for them. Placeholders are used for the read-only refresh."""
    out = []
    for f in sorted(os.listdir(tfdir)):
        if not f.endswith(".tf"): continue
        txt = open(os.path.join(tfdir, f), errors="ignore").read()
        for m in re.finditer(r'(?m)^variable\s+"([^"]+)"\s*\{(.*?)^\}', txt, re.S):
            if not re.search(r"(?m)^\s*default\s*=", m.group(2)):
                out.append(m.group(1))
    return out


def state_exists(stack, token_fn, api=None):
    """Is there a state object yet? A root that has never been applied has nothing to compare: it is skipped, not reported as empty."""
    b = stack["backend"]
    obj = b["prefix"].strip("/") + "/default.tfstate"
    url = "%s/storage/v1/b/%s/o/%s?fields=generation" % ((api or "https://storage.googleapis.com").rstrip("/"), b["bucket"], urllib.parse.quote(obj, safe=""))
    try:
        urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": "Bearer " + token_fn()}), timeout=30)
        return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise RuntimeError("could not check gs://%s/%s: HTTP %d" % (b["bucket"], obj, e.code))


def collect(stack, proj, workdir, base_env, terraform, token_fn, run=subprocess.run, api=None):
    """-> {"name","status","note","resources","drift","used","tfdir","root"}; status is ok | none (no state yet) | error."""
    name = stack["name"]; out = {"name": name, "status": "ok", "note": "", "resources": [], "drift": [], "used": set(), "tfdir": None, "root": None}
    try:
        if not state_exists(stack, token_fn, api):
            out.update(status="none", note="no state yet at gs://%s/%s: nothing deployed from this root" % (stack["backend"]["bucket"], stack["backend"]["prefix"]))
            return out
        cfgp = {"project": "%s--%s" % (proj["project"], safe(name)), "tf_path": stack.get("tf_path"), "repo_url": stack.get("repo_url"), "tf_dir": stack.get("tf_dir"), "branch": stack.get("branch", "master")}
        _, tfdir = terraform_local.master_tree(cfgp, workdir)
        env = dict(base_env, TF_IN_AUTOMATION="1")
        b = stack["backend"]
        r = run([terraform, "init", "-input=false", "-no-color", "-reconfigure", "-backend-config=bucket=" + b["bucket"], "-backend-config=prefix=" + b["prefix"]],
                cwd=tfdir, capture_output=True, text=True, timeout=1800, env=env)
        if r.returncode: raise RuntimeError("terraform init failed: " + (r.stdout + r.stderr)[-300:])
        sp = run([terraform, "state", "pull"], cwd=tfdir, capture_output=True, text=True, timeout=600, env=env)
        if sp.returncode: raise RuntimeError("terraform state pull failed: " + sp.stderr[-300:])
        res = inventory._from_state(json.loads(sp.stdout))
        vars_ = dict({v: "unused" for v in required_vars(tfdir)}, **(stack.get("vars") or {}))
        pl = run([terraform, "plan", "-input=false", "-no-color", "-lock=false", "-detailed-exitcode"] + ["-var=%s=%s" % kv for kv in sorted(vars_.items())],
                 cwd=tfdir, capture_output=True, text=True, timeout=1800, env=env)
        if pl.returncode == 1: raise RuntimeError("terraform plan failed: " + (pl.stdout + pl.stderr)[-400:])
        drift = plan_parser.parse(pl.stdout)["drift"]
        root = os.path.dirname(tfdir.rstrip("/"))      # the folder that holds all roots and modules (tf/gcp)
        for x in res: x["address"] = "%s:%s" % (name, x["address"]); x["stack"] = name
        for d in drift: d["address"] = "%s:%s" % (name, d["address"]); d["stack"] = name
        used = {x["type"] for x in res}
        out.update(resources=res, drift=drift, used=used, tfdir=tfdir, root=root, note="%d resources in state" % len(res))
    except Exception as e:
        out.update(status="error", note=str(e)[:400])
    return out
