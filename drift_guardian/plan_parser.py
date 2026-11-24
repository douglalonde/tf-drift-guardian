"""Parse `terraform plan -no-color` text. Only the 'changed outside of Terraform' section is drift
(someone changed GCP directly). Pending creates/updates in the plan are just unapplied code, reported
as a count only."""
import re

HDR = re.compile(r"^  # (?P<addr>\S+) (?P<what>has changed|has been deleted|will be (?:updated in-place|created|destroyed|read during apply)|must be replaced)")

def parse(text):
    drift, pending = [], []
    section = None
    cur = None
    for line in text.splitlines():
        if line.startswith("Note: Objects have changed outside of Terraform"):
            section = "drift"; continue
        if line.startswith("Terraform will perform the following actions") or \
           line.startswith("Terraform used the selected providers to generate the following execution"):
            section = "pending"; cur = None; continue
        m = HDR.match(line)
        if m and section:
            what = m.group("what")
            cur = {"address": m.group("addr"), "action": what, "diff": []}
            (drift if section == "drift" else pending).append(cur)
            continue
        if cur is not None:
            if line.startswith(("Unless you have made equivalent changes", "Plan:", "This is a refresh-only plan", "If you were expecting these changes")):
                cur = None; continue
            cur["diff"].append(line)
    for f in drift + pending:
        f["diff"] = "\n".join(f["diff"]).strip()
        f["type"] = f["address"].split(".")[-2] if "." in f["address"] else f["address"]
    return {"drift": drift, "pending": pending}
