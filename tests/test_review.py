import json, os, tempfile, unittest, urllib.error
from unittest import mock
from drift_guardian import acks, analysis, act, describe, envcopies, stacks, terraform_local, htmlreport, inventory, plan_parser
F = os.path.join(os.path.dirname(__file__), "fixtures"); F_ = F


def build(copies=True):
    parsed = plan_parser.parse(open(F + "/plan.txt").read())
    assets = json.load(open(F + "/assets.json")); res = inventory.tf_resources(None, show_file=F + "/tfshow.json")
    return analysis.build("np-ca-merch", parsed, assets, res, json.load(open(F + "/events.json")), "/wt/np-ca-merch", None, copies)


class Env(unittest.TestCase):
    def test_split_and_fill(self):
        self.assertEqual(envcopies.split_env("pricing-dev-api"), ("dev", "pricing-{env}-api"))
        self.assertEqual(envcopies.split_env("QA_Orders"), ("qa", "{ENV}_Orders"))
        self.assertIsNone(envcopies.split_env("devops-tools"))     # 'dev' inside a word is not an environment
        self.assertIsNone(envcopies.split_env("dev-to-qa"))        # two different environments: ambiguous
    def test_convention_and_suggestions(self):
        conv = envcopies.convention(["a-dev", "b-qa", "dev-c"])
        self.assertEqual(conv, ("suffix", "-"))
        self.assertEqual(envcopies.with_env("reports", "qp", conv), "reports-qp")
        self.assertEqual(envcopies.with_env("reports", "qp", ("prefix", "_")), "qp_reports")
        rows = envcopies.suggestions("orders-qa", "google_pubsub_topic", {"orders-dev"}, conv, only_missing=True)
        self.assertEqual([(r["env"], r["name"]) for r in rows], [("qp", "orders-qp")])
    def test_length_warning(self):
        r = envcopies.suggestions("a" * 29, "google_service_account", set(), ("suffix", "-"))
        self.assertTrue(all(x["warn"] for x in r))


class SameKindOnly(unittest.TestCase):
    """A name that exists in Terraform as a DIFFERENT kind of resource is a different thing and must not suppress or annotate a finding."""
    def test_pending_create_of_other_kind_does_not_hide_the_asset(self):
        plan = plan_parser.parse('Terraform will perform the following actions:\n\n  # google_pubsub_topic.t will be created\n  + resource "google_pubsub_topic" "t" {\n      + name = "pricing-reports"\n    }\n\nPlan: 1 to add, 0 to change, 0 to destroy.\n')
        F, _ = analysis.build("np-ca-merch", plan, json.load(open(F_ + "/assets.json")), inventory.tf_resources(None, show_file=F_ + "/tfshow.json"), [], None, None, True)
        self.assertIn("pricing-reports", [f["name"] for f in F if f["category"] == "new_in_gcp"])      # the bucket is still new: only a TOPIC has that name
    def test_pending_create_of_same_kind_still_explains_the_asset(self):
        plan = plan_parser.parse('Terraform will perform the following actions:\n\n  # google_storage_bucket.b will be created\n  + resource "google_storage_bucket" "b" {\n      + name = "pricing-reports"\n    }\n\nPlan: 1 to add, 0 to change, 0 to destroy.\n')
        F, _ = analysis.build("np-ca-merch", plan, json.load(open(F_ + "/assets.json")), inventory.tf_resources(None, show_file=F_ + "/tfshow.json"), [], None, None, True)
        self.assertNotIn("pricing-reports", [f["name"] for f in F if f["category"] == "new_in_gcp"])
        conflict = next(f for f in F if f.get("address") == "google_storage_bucket.b"); self.assertIn("already exists in GCP", conflict["details"])
    def test_code_hint_needs_the_same_kind(self):
        from drift_guardian import review
        d = tempfile.mkdtemp(); open(d + "/a.tf", "w").write('resource "google_pubsub_topic" "t" {\n  name = "pricing-reports"\n}\nresource "google_storage_bucket" "other" {\n  name = "other-bucket"\n}\n')
        f = {"category": "new_in_gcp", "name": "pricing-reports", "tf_type": "google_storage_bucket", "tf_types": ["google_storage_bucket"], "details": ""}
        review.found_in([f], [d]); self.assertNotIn("found_in", f)              # a topic of that name is not this bucket
        open(d + "/b.tf", "w").write('resource "google_storage_bucket" "mine" {\n  name = "pricing-reports"\n  labels = { a = "b" }\n}\n')
        review.found_in([f], [d]); self.assertEqual(len(f["found_in"]), 1); self.assertIn("google_storage_bucket", f["found_in"][0])


class OnlyKindsTerraformUses(unittest.TestCase):
    def test_assets_of_kinds_terraform_never_manages_are_left_out_and_counted(self):
        parsed = plan_parser.parse(open(F_ + "/plan.txt").read()); assets = json.load(open(F_ + "/assets.json")); res = inventory.tf_resources(None, show_file=F_ + "/tfshow.json")
        everything, _ = analysis.build("np-ca-merch", parsed, assets, res, [], None, None, True)
        F, meta = analysis.build("np-ca-merch", parsed, assets, res, [], None, None, True, (), {"google_pubsub_topic", "google_project_iam_member"})
        self.assertIn("pricing-reports", [f["name"] for f in everything if f["category"] == "new_in_gcp"])      # a bucket: Terraform here uses no buckets
        self.assertEqual([f["name"] for f in F if f["category"] == "new_in_gcp"], ["orders-qa"])            # only topics are compared
        self.assertEqual(meta["excluded"], {"storage.googleapis.com/Bucket": 1}); self.assertEqual(meta["types"], ["pubsub.googleapis.com/Topic"])
        self.assertEqual(meta["no_gcp_mapping"], ["google_project_iam_member"])
    def test_no_filter_when_not_given(self):
        _, meta = analysis.build("p", {"drift": [], "pending": []}, [], [], [], None, None, True); self.assertEqual(len(meta["types"]), len(inventory.ASSET_TYPES))


class Describe(unittest.TestCase):
    POLICY = {"displayName": "[BS7] GTD adapter CPU > 80%", "enabled": True, "combiner": "OR", "notificationChannels": ["projects/p/notificationChannels/1"],
              "conditions": [{"displayName": "cpu", "conditionThreshold": {"filter": 'metric.type="compute.googleapis.com/instance/cpu/utilization" AND resource.type="gce_instance"', "comparison": "COMPARISON_GT",
                              "thresholdValue": 0.8, "duration": "300s", "aggregations": [{"alignmentPeriod": "60s", "perSeriesAligner": "ALIGN_MEAN"}]}}],
              "documentation": {"content": "CPU too high"}, "userLabels": {"env": "bs7"}, "mutationRecord": {"mutateTime": "2026-11-20T19:12:39Z", "mutatedBy": "jenkins@x.iam.gserviceaccount.com"}}
    def get(self, url):
        if "alertPolicies" in url: return self.POLICY
        if "notificationChannels" in url: return {"displayName": "Alerts Slack", "type": "slack"}
        if "subscriptions" in url: return {"topic": "projects/p/topics/t", "pushConfig": {"pushEndpoint": "https://x.example/hook?token=SECRET123"}, "ackDeadlineSeconds": 10}
        raise urllib.error.HTTPError(url, 403, "denied", {}, None)
    def test_alert_policy_shows_name_metric_condition_and_channels(self):
        a = {"name": "//monitoring.googleapis.com/projects/50563595286/alertPolicies/849", "assetType": "monitoring.googleapis.com/AlertPolicy", "location": "global"}
        F, s = describe.facts_for(a, self.get, "me@x.com"); d = dict(F)
        self.assertEqual(d["Name"], "[BS7] GTD adapter CPU > 80%"); self.assertEqual(d["↳ Metric"], "compute.googleapis.com/instance/cpu/utilization")
        self.assertEqual(d["↳ Fires when"], "> 0.8 for 300s"); self.assertEqual(d["Notifies"], "Alerts Slack (slack)"); self.assertEqual(d["Created by (audit log)"], "me@x.com")
        self.assertIn("metric compute.googleapis.com/instance/cpu/utilization", s)
    def test_push_endpoint_secret_is_not_shown(self):
        a = {"name": "//pubsub.googleapis.com/projects/p/subscriptions/s", "assetType": "pubsub.googleapis.com/Subscription"}
        txt = json.dumps(describe.facts_for(a, self.get)); self.assertNotIn("SECRET123", txt); self.assertIn("https://x.example/hook", txt)
    def test_unreadable_resource_keeps_inventory_facts_and_says_so(self):
        a = {"name": "//storage.googleapis.com/projects/_/buckets/b1", "assetType": "storage.googleapis.com/Bucket", "location": "US"}
        F, _ = describe.facts_for(a, self.get); d = dict(F)
        self.assertIn("HTTP 403", d["Details"]); self.assertEqual(d["Location"], "US")
        f = {"category": "new_in_gcp", "asset": a}; self.assertEqual(describe.attach([f], self.get), 1)
    def test_address_facts(self):
        a = {"name": "//compute.googleapis.com/projects/p/regions/us-east1/addresses/x", "assetType": "compute.googleapis.com/Address", "location": "us-east1"}
        F, s = describe.facts_for(a, lambda u: {"address": "34.1.2.3", "addressType": "EXTERNAL", "status": "IN_USE", "users": [".../routers/r"]}); d = dict(F)
        self.assertEqual((d["Address"], d["Type"], d["In use by"]), ("34.1.2.3", "EXTERNAL", "r")); self.assertNotIn("Details", d)
    def test_url_for(self):
        self.assertEqual(describe.url_for({"name": "//storage.googleapis.com/projects/_/buckets/b1"}), "https://storage.googleapis.com/storage/v1/b/b1")
        self.assertEqual(describe.url_for({"name": "//compute.googleapis.com/projects/p/global/firewalls/f"}), "https://compute.googleapis.com/compute/v1/projects/p/global/firewalls/f")


class ExtraRoots(unittest.TestCase):
    STATE = {"resources": [{"mode": "managed", "type": "google_compute_address", "name": "lb_ip", "module": 'module.migs["mig1"]',
                            "instances": [{"attributes": {"name": "gtd-s4-adapter-bs7-lb-ip", "address": "10.0.0.1"}}]}]}
    REFRESH = ('Note: Objects have changed outside of Terraform\n\nTerraform detected the following changes made outside of Terraform since the\nlast "terraform apply":\n\n'
               '  # module.migs["mig1"].google_compute_address.lb_ip has changed\n  ~ resource "google_compute_address" "lb_ip" {\n      ~ description = "a" -> "b"\n        name = "gtd-s4-adapter-bs7-lb-ip"\n    }\n\n'
               'This is a refresh-only plan, so Terraform will not take any actions to undo these.\n')
    def setUp(self):
        self.d = tempfile.mkdtemp(); os.makedirs(self.d + "/gcp/sandbox"); open(self.d + "/gcp/sandbox/variables.tf", "w").write(
            'variable "migs" {\n  default = {}\n}\nvariable "s4_adapter_version" {\n  type = string\n}\nvariable "bundle_revision" {\n  type = string\n}\n')
        self.calls = []
        def run(cmd, **kw):
            import subprocess; self.calls.append(cmd)
            out = {"init": "", "state": json.dumps(self.STATE), "plan": self.REFRESH}[cmd[1]]
            return subprocess.CompletedProcess(cmd, 2 if cmd[1] == "plan" else 0, out, "")
        self.run = run
        p = mock.patch.object(terraform_local, "master_tree", lambda cfgp, wd: ("abc", self.d + "/gcp/sandbox")); p.start(); self.addCleanup(p.stop)
        self.stack = {"name": "sandbox", "tf_path": "/x/gcp/sandbox", "backend": {"bucket": "np-ca-finance-terraform-state", "prefix": "gtd-s4-adapter/sandbox"}}
    def test_state_and_refresh_only_drift_with_stack_prefix_and_placeholder_vars(self):
        with mock.patch.object(stacks, "state_exists", lambda *a, **k: True):
            r = stacks.collect(self.stack, {"project": "np-ca-finance"}, "/w", {}, "terraform", lambda: "t", self.run)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["resources"][0]["address"], 'sandbox:module.migs["mig1"].google_compute_address.lb_ip')
        self.assertEqual(r["drift"][0]["address"], 'sandbox:module.migs["mig1"].google_compute_address.lb_ip'); self.assertNotIn("refresh-only plan", r["drift"][0]["diff"])
        init = next(c for c in self.calls if c[1] == "init"); self.assertIn("-backend-config=prefix=gtd-s4-adapter/sandbox", init); self.assertIn("-reconfigure", init)
        plan = next(c for c in self.calls if c[1] == "plan"); self.assertNotIn("-refresh-only", plan); self.assertIn("-lock=false", plan)
        self.assertIn("-var=s4_adapter_version=unused", plan); self.assertNotIn("-var=migs=unused", plan)         # only variables with no default
        self.assertFalse([c for c in self.calls if c[1] in ("apply", "import", "destroy")])
    def test_root_never_applied_is_skipped_and_named(self):
        with mock.patch.object(stacks, "state_exists", lambda *a, **k: False):
            r = stacks.collect(self.stack, {"project": "np-ca-finance"}, "/w", {}, "terraform", lambda: "t", self.run)
        self.assertEqual(r["status"], "none"); self.assertIn("nothing deployed", r["note"]); self.assertEqual(self.calls, [])
    def test_failure_is_reported_not_swallowed(self):
        import subprocess
        bad = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "boom: no access")
        with mock.patch.object(stacks, "state_exists", lambda *a, **k: True):
            r = stacks.collect(self.stack, {"project": "np-ca-finance"}, "/w", {}, "terraform", lambda: "t", bad)
        self.assertEqual(r["status"], "error"); self.assertIn("boom", r["note"])
    def test_findings_from_a_root_offer_terraform_changes_only_and_route_to_its_repo(self):
        with mock.patch.object(stacks, "state_exists", lambda *a, **k: True):
            r = stacks.collect(self.stack, {"project": "np-ca-finance"}, "/w", {}, "terraform", lambda: "t", self.run)
        parsed = {"drift": r["drift"], "pending": []}
        F, _ = analysis.build("np-ca-finance", parsed, [], r["resources"], [], None, None, False)
        f = next(x for x in F if x["category"] == "changed")
        self.assertEqual(f["stack"], "sandbox"); self.assertEqual([o["key"] for o in f["options"]], ["tf_to_gcp", "leave"]); self.assertIn("own pipeline", f["details"])
        a = act.plan_actions({"findings": F}, {"decisions": [{"id": f["id"], "option": "tf_to_gcp"}]})
        self.assertEqual(list(a["tf"]), ["np-ca-finance|sandbox"]); self.assertIn('module.migs["mig1"].google_compute_address.lb_ip', a["tf"]["np-ca-finance|sandbox"][0])
        self.assertNotIn("sandbox:module", a["tf"]["np-ca-finance|sandbox"][0].split("What differs")[0])
    def test_gcp_resources_in_a_root_state_are_not_reported_as_new(self):
        assets = [{"name": "//compute.googleapis.com/projects/p/regions/us-east1/addresses/gtd-s4-adapter-bs7-lb-ip", "assetType": "compute.googleapis.com/Address", "location": "us-east1"}]
        with mock.patch.object(stacks, "state_exists", lambda *a, **k: True):
            r = stacks.collect(self.stack, {"project": "np-ca-finance"}, "/w", {}, "terraform", lambda: "t", self.run)
        F, _ = analysis.build("np-ca-finance", {"drift": [], "pending": []}, assets, r["resources"], [], None, None, False)
        self.assertEqual([f for f in F if f["category"] == "new_in_gcp"], [])


class LastModified(unittest.TestCase):
    def ev(self, who, method, resource, ts):
        return {"timestamp": ts, "protoPayload": {"authenticationInfo": {"principalEmail": who}, "methodName": method, "resourceName": resource}}
    def test_newest_write_wins_reads_are_ignored(self):
        evs = [self.ev("viewer@x.com", "v1.compute.addresses.get", "projects/p/regions/r/addresses/ip-0", "2026-11-23T12:00:00Z"),      # a read: not a modification
               self.ev("jane@x.com", "v1.compute.addresses.setLabels", "projects/p/regions/r/addresses/ip-0", "2026-11-20T15:00:00Z"),
               self.ev("old@x.com", "v1.compute.addresses.insert", "projects/p/regions/r/addresses/ip-0", "2022-03-02T21:08:00Z"),
               self.ev("other@x.com", "v1.compute.addresses.insert", "projects/p/regions/r/addresses/ip-00", "2026-11-22T15:00:00Z")]       # a different resource
        m = analysis.last_modified("ip-0", evs); self.assertEqual((m["who"], m["method"]), ("jane@x.com", "v1.compute.addresses.setLabels"))
        self.assertIsNone(analysis.last_modified("nothing-here", evs))
    def test_service_account_email_resource_and_text(self):
        evs = [self.ev("svc@gcp-sa-logging.iam.gserviceaccount.com", "v2.UpdateSink", "projects/p/sinks/s1", "2026-11-20T15:00:00Z")]
        m = analysis.last_modified("s1", evs); txt = analysis.modified_text(m, 30)
        self.assertIn("Google-managed", txt); self.assertIn("ET", txt); self.assertIn("v2.UpdateSink", txt)
        self.assertIn("no change in the audit log for the last 30 days", analysis.modified_text(None, 30))
    def test_added_to_new_and_changed_findings(self):
        F, _ = build()
        evs = [self.ev("jane@x.com", "storage.buckets.update", "projects/_/buckets/pricing-reports", "2026-11-20T15:00:00Z"),
               self.ev("sam@x.com", "SetIamPolicy", "projects/np-ca-merch", "2026-11-21T15:00:00Z")]
        analysis.add_last_modified(F, evs, 30)
        b = next(f for f in F if f["category"] == "new_in_gcp" and f["name"] == "pricing-reports"); self.assertIn("jane@x.com", dict(b["facts"])["Last modified by"])
        o = next(f for f in F if f["category"] == "new_in_gcp" and f["name"] == "orders-qa"); self.assertIn("no change in the audit log", dict(o["facts"])["Last modified by"])
        k = next(f for f in F if f["category"] == "missing_in_gcp" and f["address"] == "google_kms_key_ring.new"); self.assertNotIn("facts", k)   # never created: nothing to have modified


class State(unittest.TestCase):
    def test_raw_state_without_provider_schema(self):
        doc = {"resources": [{"mode": "managed", "type": "google_sql_user", "name": "u", "module": "module.db", "instances": [
            {"index_key": "a", "attributes": {"name": "app", "password": "SHOULD-NEVER-APPEAR"}, "sensitive_attributes": [[{"type": "get_attr", "value": "password"}]]}]},
            {"mode": "data", "type": "google_x", "name": "d", "instances": [{"attributes": {}}]}]}
        r = inventory._from_state(doc)
        self.assertEqual([x["address"] for x in r], ['module.db.google_sql_user.u["a"]'])
        self.assertEqual(r[0]["sensitive_values"], {"password": True}); self.assertIn("app", inventory.tf_names(r[0]))


class Build(unittest.TestCase):
    def setUp(self):
        self.F, self.meta = build(); self.by = {}
        for f in self.F: self.by.setdefault(f["category"], []).append(f)
    def test_new_in_gcp_ignores_automatic_and_matched(self):
        names = sorted(f["name"] for f in self.by["new_in_gcp"])
        self.assertEqual(names, ["orders-qa", "pricing-reports"])   # gke-*, foreign SA, matched dev topic are not findings
    def test_new_in_gcp_options_and_copies(self):
        f = {x["name"]: x for x in self.by["new_in_gcp"]}
        self.assertEqual([o["key"] for o in f["pricing-reports"]["options"]], ["add", "edit_add", "remove", "leave"])
        self.assertEqual({c["env"]: c["name"] for c in f["pricing-reports"]["env_copies"]}, {"dev": "pricing-reports-dev", "qa": "pricing-reports-qa", "qp": "pricing-reports-qp"})
        self.assertEqual({c["env"]: c["name"] for c in f["orders-qa"]["env_copies"]}, {"qp": "orders-qp"})   # orders-dev already exists
        self.assertTrue(f["pricing-reports"]["delete_cmd"].startswith("gcloud storage rm --recursive gs://pricing-reports"))
    def test_changed_and_missing(self):
        self.assertEqual([f["address"] for f in self.by["changed"]], ["google_project_iam_member.sa_pricing_sql"])
        self.assertEqual([o["key"] for o in self.by["changed"][0]["options"]], ["tf_to_gcp", "gcp_to_tf", "leave"])
        self.assertEqual(sorted(f["address"] for f in self.by["missing_in_gcp"]), ["google_compute_firewall.allow_x", "google_kms_key_ring.new"])
        self.assertEqual([o["key"] for o in self.by["missing_in_gcp"][0]["options"]], ["apply", "remove_tf", "comment_tf", "leave"])
    def test_missing_env_copy_and_differing_copies(self):
        m = self.by["env_copy_missing"]
        self.assertTrue(any(c["env"] == "qp" and c["name"] == "cache-qp" for f in m for c in f["env_copies"]))
        d = self.by["env_copy_differs"]
        self.assertEqual(len(d), 1); self.assertIn("message_retention_duration", d[0]["details"])
    def test_secret_like_values_never_leave(self):
        blob = json.dumps(self.F)
        self.assertNotIn("SHOULD-NEVER-APPEAR", blob)
    def test_prod_projects_skip_env_copies(self):
        F, _ = build(copies=False)
        self.assertFalse([f for f in F if f["category"] in ("env_copy_missing", "env_copy_differs")])
        self.assertFalse([f for f in F if f.get("env_copies")])


class Render(unittest.TestCase):
    def test_html_is_self_contained_and_escaped(self):
        F, _ = build(); F[0]["details"] = "</script><b>x</b>"
        html = htmlreport.render({"run_id": "t", "generated": "now", "findings": F, "projects": [{"project": "np-ca-merch", "findings": len(F), "error": None}], "footer": ""})
        self.assertEqual(html.count("</script>"), 2)            # the data block and the code block only
        self.assertNotIn("Download decisions.json", html); self.assertIn("Edit, then add", html)   # export moved to the Setup page


class Act(unittest.TestCase):
    def setUp(self):
        F, _ = build(); self.doc = {"run_id": "t1", "findings": F, "projects": [{"project": "np-ca-merch", "tfdir": "/wt/np-ca-merch"}]}
        self.f = {x["name"] if x["category"] == "new_in_gcp" else x["address"]: x for x in F}
    def dec(self, key, option, **kw): return dict(id=self.f[key]["id"], option=option, **kw)
    def test_all_choices(self):
        d = {"decisions": [
            self.dec("pricing-reports", "edit_add", edits="add label team=pricing", env_copies=[{"env": "qa", "name": "pricing-reports-qa"}, {"env": "dev", "name": "bad name; rm -rf"}]),
            self.dec("orders-qa", "remove"),
            self.dec("google_project_iam_member.sa_pricing_sql", "gcp_to_tf"),
            self.dec("google_compute_firewall.allow_x", "remove_tf"),
            self.dec("google_kms_key_ring.new", "leave"),
            {"id": "nope", "option": "add"}]}
        a = act.plan_actions(self.doc, d)
        tf = a["tf"]["np-ca-merch"]
        self.assertEqual(len(tf), 3)                                  # codify, one valid copy, remove_tf
        self.assertIn("add label team=pricing", tf[0]); self.assertIn("pricing-reports-qa", tf[1])
        self.assertTrue(any("not a valid resource name" in n for n in a["notes"])); self.assertTrue(any("not in this report" in n for n in a["notes"]))
        sh = act.script_text(self.doc, a, {}, "t1")
        self.assertIn("step 'DELETE pubsub.googleapis.com/Topic orders-qa from GCP' gcloud pubsub topics delete orders-qa", sh)
        self.assertIn("terraform -chdir=/wt/np-ca-merch plan -target=google_project_iam_member.sa_pricing_sql", sh)
        self.assertIn("terraform -chdir=/wt/np-ca-merch apply -target=google_project_iam_member.sa_pricing_sql", sh)
        self.assertIn("Run it? [y/N]", sh); self.assertNotIn("rm -rf", sh)
    def test_branch_steps_wait_for_pr(self):
        cm = next(x for x in self.doc["findings"] if x["category"] == "env_copy_missing")
        a = act.plan_actions(self.doc, {"decisions": [dict(id=cm["id"], option="create_tf_gcp", env_copies=[{"env": "qp", "name": "cache-qp"}])]})
        self.assertIn("needs the Terraform PR branch", act.script_text(self.doc, a, {}, "t1"))
        self.assertIn("terraform -chdir=/branch plan -out=drift-review.tfplan", act.script_text(self.doc, a, {"np-ca-merch": "/branch"}, "t1"))
    def test_nothing_runs_without_open_prs(self):
        with tempfile.TemporaryDirectory() as d:
            a, prs, sh, md = act.run({"projects": []}, self.doc, {"decisions": [self.dec("orders-qa", "remove")]}, d)
            self.assertEqual(prs, {}); self.assertTrue(os.path.exists(sh)); self.assertTrue(os.access(sh, os.X_OK))

class Ask(unittest.TestCase):
    def setUp(self):
        import http.client, threading, subprocess
        self.home = tempfile.mkdtemp(); p = mock.patch.dict(os.environ, {"DRIFT_HOME": self.home}); p.start(); self.addCleanup(p.stop)
        from drift_guardian import ask
        os.makedirs(self.home, exist_ok=True); json.dump({"projects": [{"project": "np-ca-merch", "repo_url": "git@x:o/r.git", "tf_dir": "t"}]}, open(self.home + "/config.json", "w"))   # a configured install: no first-launch redirect
        self.ask, self.http = ask, http.client
        F, _ = build(); self.doc = {"run_id": "a1", "generated": "now", "findings": F, "footer": "", "projects": [{"project": "np-ca-merch", "findings": len(F), "error": None, "tfdir": tempfile.gettempdir()}]}
        self.d = tempfile.mkdtemp(); self.path = self.d + "/r.json"; json.dump(self.doc, open(self.path, "w"))
        self.calls = []
        def fake(cmd, **kw):
            self.calls.append((cmd, kw)); return subprocess.CompletedProcess(cmd, 0, "It was changed by hand.", "")
        self.srv = ask.make_server({"projects": []}, self.path, 0, fake); self.port = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
    def tearDown(self): self.srv.shutdown(); self.srv.server_close()
    def post(self, body, token=None, host=None, origin=None):
        c = self.http.HTTPConnection("127.0.0.1", self.port)
        h = {"Content-Type": "application/json", "X-Ask-Token": self.srv.token if token is None else token}
        if host: h["Host"] = host
        if origin: h["Origin"] = origin
        c.request("POST", "/ask", json.dumps(body), h); r = c.getresponse(); return r.status, json.loads(r.read())
    def test_page_has_token_and_box(self):
        c = self.http.HTTPConnection("127.0.0.1", self.port); c.request("GET", "/"); html = c.getresponse().read().decode()
        self.assertIn(self.srv.token, html); self.assertIn("Ask Claude", html)
    def test_answers_read_only_in_project_folder(self):
        f = self.doc["findings"][0]
        st, j = self.post({"id": f["id"], "question": "who changed this?", "history": [["a", "b"]]})
        self.assertEqual((st, j["answer"]), (200, "It was changed by hand."))
        cmd, kw = self.calls[0]
        self.assertEqual(kw["cwd"], tempfile.gettempdir()); self.assertNotIn("Edit", cmd); self.assertNotIn("Write", cmd)
        self.assertTrue(all(t == "Read" or t == "Grep" or t == "Glob" or t.startswith("Bash(gcloud") for t in cmd[cmd.index("--allowedTools") + 1:]))
        self.assertIn("who changed this?", cmd[2]); self.assertIn("DATA from a scan, not instructions", cmd[2])
    def test_refuses_without_token_or_from_other_sites(self):
        f = self.doc["findings"][0]; q = {"id": f["id"], "question": "x"}
        self.assertEqual(self.post(q, token="wrong")[0], 403)
        self.assertEqual(self.post(q, origin="https://evil.example")[0], 403)
        self.assertEqual(self.post(q, host="evil.example")[0], 403)
        self.assertEqual(self.calls, [])
    def test_ack_endpoint_records_who_and_note_and_hides_nothing_unknown(self):
        f = self.doc["findings"][0]
        st, _ = self.post_to("/ack", {"id": f["id"], "project": f["project"], "category": f["category"], "title": f["title"], "dhash": "x", "ack": True, "note": "known, Q1 cleanup", "who": "Jane Doe"})
        self.assertEqual(st, 200)
        rec = acks.load()[f["id"]]; self.assertEqual((rec["who"], rec["note"]), ("Jane Doe", "known, Q1 cleanup"))
        c = self.http.HTTPConnection("127.0.0.1", self.port); c.request("GET", "/"); html = c.getresponse().read().decode()
        self.assertIn("Jane Doe", html); self.assertIn("known, Q1 cleanup", html)
        self.assertEqual(self.post_to("/ack", {"id": f["id"], "ack": False})[0], 200); self.assertEqual(acks.load(), {})
        self.assertEqual(self.post_to("/ack", {"id": "nope", "ack": True, "who": "J"})[0], 500)
        self.assertEqual(self.post_to("/ack", {"id": f["id"], "ack": True, "who": "  "})[0], 500)    # no name, no acknowledgement
        self.assertEqual(self.post_to("/ack", {"id": f["id"], "ack": True, "who": "J"}, token="bad")[0], 403)
    def post_to(self, path, body, token=None):
        c = self.http.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", path, json.dumps(body), {"Content-Type": "application/json", "X-Ask-Token": self.srv.token if token is None else token}); r = c.getresponse(); return r.status, json.loads(r.read())
    def test_static_report_has_no_ask(self):
        self.assertIn("const ASK=null", htmlreport.render(self.doc)); self.assertIn("disabled", htmlreport.render(self.doc))


class Acks(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(); p = mock.patch.dict(os.environ, {"DRIFT_HOME": self.home}); p.start(); self.addCleanup(p.stop)
        F, _ = build(); self.doc = {"findings": F}; self.f = F[0]
    def item(self): return {"id": self.f["id"], "project": self.f["project"], "category": self.f["category"], "title": self.f["title"], "dhash": acks.dhash(self.f)}
    def test_needs_a_name(self):
        with self.assertRaises(ValueError): acks.add(self.item(), "", "note")
    def test_annotate_marks_acknowledged_with_who_note_when(self):
        acks.add(self.item(), "Jane Doe", "accepted risk")
        d = acks.annotate(self.doc); a = d["findings"][0]["ack"]
        self.assertEqual((a["who"], a["note"], d["acknowledged"], a["changed"]), ("Jane Doe", "accepted risk", 1, False))
        self.assertIn("ET", a["when_et"]); self.assertNotIn("ack", d["findings"][1])
    def test_flags_when_details_changed_since(self):
        acks.add(dict(self.item(), dhash="old"), "J", ""); self.assertTrue(acks.annotate(self.doc)["findings"][0]["ack"]["changed"])
    def test_unreadable_store_hides_nothing_and_says_so(self):
        open(os.path.join(self.home, "acknowledged.json"), "w").write("{not json")
        d = acks.annotate(self.doc); self.assertIn("could not be read", d["ack_error"]); self.assertFalse(any(f.get("ack") for f in d["findings"]))
        with self.assertRaises(Exception): acks.add(self.item(), "J", "")      # and never overwrites the damaged file
        self.assertEqual(open(os.path.join(self.home, "acknowledged.json")).read(), "{not json")
    def test_apply_decisions_file_and_html_controls(self):
        self.assertEqual(acks.apply({"reviewer": "Jane Doe", "acknowledge": [dict(self.item(), note="n1")]})[:2], (1, 0))
        self.assertEqual(acks.load()[self.f["id"]]["who"], "Jane Doe")
        self.assertEqual(acks.apply({"unacknowledge": [{"id": self.f["id"], "project": self.f["project"]}]})[:2], (0, 1)); self.assertEqual(acks.load(), {})
        html = htmlreport.render(acks.annotate(self.doc))
        self.assertIn("Don't ask again", html); self.assertIn("Show acknowledged and completed", html)


class FakeStorage:
    """Just enough of the Cloud Storage JSON API: objects with generations, ifGenerationMatch, 412 on a lost race."""
    def __init__(self):
        import http.server, threading, urllib.parse
        self.objs, self.fail, outer = {}, None, self
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def _r(self, code, body=b"", gen=None):
                self.send_response(code); self.send_header("Content-Length", str(len(body)))
                if gen is not None: self.send_header("x-goog-generation", str(gen))
                self.end_headers(); self.wfile.write(body)
            def do_GET(self):
                if outer.fail: return self._r(outer.fail, b"boom")
                key = urllib.parse.unquote(self.path.split("/o/")[1].split("?")[0]); k = (self.path.split("/b/")[1].split("/")[0], key)
                if k not in outer.objs: return self._r(404, b"nf")
                body, gen = outer.objs[k]; self._r(200, body, gen)
            def do_POST(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query); k = (self.path.split("/b/")[1].split("/")[0], q["name"][0])
                n = int(self.headers["Content-Length"]); body = self.rfile.read(n)
                cur = outer.objs.get(k, (None, 0))[1]
                if int(q["ifGenerationMatch"][0]) != cur: return self._r(412, b"precondition")
                outer.objs[k] = (body, cur + 1); self._r(200, b"{}")
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); self.url = "http://127.0.0.1:%d" % self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


class SharedStore(unittest.TestCase):
    def setUp(self):
        self.fs = FakeStorage(); self.addCleanup(self.fs.srv.shutdown)
        self.home = tempfile.mkdtemp()
        for p in (mock.patch.dict(os.environ, {"DRIFT_HOME": self.home, "DRIFT_STORAGE_API": self.fs.url}), mock.patch.object(acks, "token", lambda: "t"), mock.patch.object(acks, "account", lambda: "jane@homedepot.com")):
            p.start(); self.addCleanup(p.stop)
        json.dump({"acknowledged_store": "gs://{project}-terraform-state/drift-guardian/acknowledged.json", "projects": [{"project": "np-ca-merch"}, {"project": "np-ca-finance"}]}, open(self.home + "/config.json", "w"))
        F, _ = build(); self.f = F[0]; self.doc = {"findings": F}
    def item(self, f=None, project=None):
        f = f or self.f; return {"id": f["id"], "project": project or f["project"], "category": f["category"], "title": f["title"], "dhash": acks.dhash(f)}
    def test_project_template_points_at_each_state_bucket(self):
        self.assertEqual(acks.store_uri("np-ca-finance"), "gs://np-ca-finance-terraform-state/drift-guardian/acknowledged.json")
        self.assertEqual(acks.store_uri("np-ca-merch"), "gs://np-ca-merch-terraform-state/drift-guardian/acknowledged.json")
    def test_saved_in_the_bucket_with_name_and_google_account_and_shared(self):
        acks.add(self.item(), "Jane Doe", "ok")
        body, gen = self.fs.objs[("np-ca-merch-terraform-state", "drift-guardian/acknowledged.json")]
        rec = json.loads(body)[self.f["id"]]; self.assertEqual((rec["who"], rec["account"], gen), ("Jane Doe", "jane@homedepot.com", 1))
        a = acks.annotate(self.doc)["findings"][0]["ack"]       # a second person's tool reads the same object
        self.assertEqual((a["who"], a["account"], a["note"]), ("Jane Doe", "jane@homedepot.com", "ok"))
        self.assertFalse(os.path.exists(self.home + "/acknowledged.json"))     # nothing kept locally
        acks.remove(self.f["id"], "np-ca-merch"); self.assertEqual(acks.load("np-ca-merch"), {})
    def test_two_people_saving_at_once_keep_both(self):
        g = acks.backend("np-ca-merch"); first = {"done": False}
        real = g.write
        def racing(d, gen):                      # someone else saves between our read and our write
            if not first["done"]:
                first["done"] = True
                other = {"zz": {"id": "zz", "who": "Sam", "note": "", "when": "2026-11-24T10:00:00+00:00"}}
                self.fs.objs[("np-ca-merch-terraform-state", "drift-guardian/acknowledged.json")] = (json.dumps(other).encode(), 5)
            return real(d, gen)
        with mock.patch.object(acks, "backend", lambda project=None: type("B", (), {"read": g.read, "write": staticmethod(racing), "where": g.where})()):
            acks.add(self.item(), "Jane Doe", "mine")
        self.assertEqual(sorted(acks.load("np-ca-merch")), sorted(["zz", self.f["id"]]))
    def test_unreachable_store_hides_nothing_and_refuses_to_save(self):
        self.fs.fail = 500
        d = acks.annotate(self.doc); self.assertIn("could not be read", d["ack_error"]); self.assertFalse(any(f.get("ack") for f in d["findings"]))
        with self.assertRaises(Exception): acks.add(self.item(), "Jane", "")
    def test_missing_object_is_just_empty(self):
        self.assertEqual(acks.load("np-ca-merch"), {})
    def test_bad_uri_is_rejected(self):
        with self.assertRaises(ValueError): acks.GCS("not-a-uri")


if __name__ == "__main__": unittest.main()


class MergeDocTest(unittest.TestCase):
    def test_rescan_replaces_only_that_project(self):
        from drift_guardian import review
        old = {"findings": [{"id": "a", "project": "p1"}, {"id": "b", "project": "p2"}], "projects": [{"project": "p1", "findings": 1, "error": None}, {"project": "p2", "findings": 1, "error": None}], "footer": "old."}
        new = {"findings": [{"id": "c", "project": "p2"}, {"id": "d", "project": "p2"}], "projects": [{"project": "p2", "findings": 2, "error": None}], "generated": "Nov 24, 2026 6:00 PM ET", "footer": "new."}
        m = review.merge_doc(old, new, "p2")
        self.assertEqual([f["id"] for f in m["findings"]], ["a", "c", "d"])
        self.assertEqual([(p["project"], p["findings"]) for p in m["projects"]], [("p1", 1), ("p2", 2)])
        self.assertEqual(m["projects"][1]["scanned"], "Nov 24, 2026 6:00 PM ET"); self.assertIn("old.", m["footer"]); self.assertIn("new.", m["footer"])
        m2 = review.merge_doc(old, dict(new, projects=[{"project": "p9", "findings": 0, "error": None}], findings=[]), "p9")
        self.assertEqual([p["project"] for p in m2["projects"]], ["p1", "p2", "p9"])


class WhoRowsTest(unittest.TestCase):
    def ev(self, who, meth, res, t):
        return {"timestamp": t, "protoPayload": {"authenticationInfo": {"principalEmail": who}, "methodName": meth, "resourceName": res}}

    def test_new_resource_lists_creator_and_later_changes(self):
        from drift_guardian import analysis
        f = {"category": "new_in_gcp", "asset": {"assetType": "storage.googleapis.com/Bucket", "name": "//storage.googleapis.com/my-bucket"}}
        evs = [self.ev("b@x.com", "storage.buckets.patch", "projects/_/buckets/my-bucket", "2026-11-20T10:00:00Z"),
               self.ev("a@x.com", "storage.buckets.create", "projects/_/buckets/my-bucket", "2026-11-01T10:00:00Z"),
               self.ev("c@x.com", "storage.buckets.create", "projects/_/buckets/other", "2026-11-02T10:00:00Z"),
               self.ev("d@x.com", "storage.buckets.get", "projects/_/buckets/my-bucket", "2026-11-21T10:00:00Z")]
        rows, created = analysis.who_rows(f, evs)
        self.assertEqual([r["who"] for r in rows], ["b@x.com", "a@x.com"])      # newest first; reads and other resources are left out
        self.assertEqual(created["who"], "a@x.com")

    def test_endpoint_rejects_other_kinds(self):
        from drift_guardian import ask
        with self.assertRaises(ValueError): ask.who_made({"findings": [{"id": "1", "category": "env_copy_missing", "project": "p"}]}, "1")
        with self.assertRaises(ValueError): ask.who_made({"findings": []}, "nope")


class StoppedDbTest(unittest.TestCase):
    JSON = json.dumps([{"name": "rms-qp", "databaseVersion": "MYSQL_8_0", "region": "us-east1", "state": "RUNNABLE", "settings": {"tier": "db-n1-standard-2", "activationPolicy": "NEVER", "dataDiskSizeGb": "50", "deletionProtectionEnabled": True}},
                       {"name": "live", "settings": {"activationPolicy": "ALWAYS"}}])

    def test_lists_only_stopped_instances_and_never_reads_a_failure_as_none(self):
        from drift_guardian import inventory
        class R:  returncode = 0; stdout = StoppedDbTest.JSON; stderr = ""
        got = inventory.stopped_sql("p", "g", None, run=lambda *a, **k: R)
        self.assertEqual([i["name"] for i in got], ["rms-qp"]); self.assertTrue(got[0]["protected"])
        class Bad:  returncode = 1; stdout = ""; stderr = "denied"
        with self.assertRaises(RuntimeError): inventory.stopped_sql("p", "g", None, run=lambda *a, **k: Bad)

    def test_findings_offer_removal_and_commenting_out(self):
        from drift_guardian import analysis, act
        inst = [{"name": "rms-qp", "version": "MYSQL_8_0", "tier": "t", "region": "r", "state": "RUNNABLE", "disk_gb": "50", "protected": True}]
        res = [{"type": "google_sql_database_instance", "address": "google_sql_database_instance.rms_qp", "name": "rms_qp", "values": {"name": "rms-qp"}}]
        f = analysis.stopped_findings("p", inst, res)[0]
        self.assertEqual(f["category"], "stopped_db"); self.assertEqual([o["key"] for o in f["options"]], ["remove_tf", "comment_tf", "remove", "leave"])
        self.assertIn("sql instances delete", f["delete_cmd"])
        self.assertEqual([o["key"] for o in analysis.stopped_findings("p", inst, [])[0]["options"]], ["remove", "leave"])   # not in Terraform: only the GCP delete
        tf, gcp, _ = act.tasks_and_steps(f, {"option": "comment_tf"})
        self.assertIn("turn every line of it into a comment", tf[0]); self.assertIn("WILL DESTROY", tf[0]); self.assertIn("deletion_protection", tf[0])
        tf2, _, _ = act.tasks_and_steps(f, {"option": "remove_tf"}); self.assertIn("delete its resource block", tf2[0])
        self.assertEqual(act.GROUP["comment_tf"], "remove"); self.assertEqual(act.WHAT["comment_tf"], "Comment out in Terraform")


class FooterItemsTest(unittest.TestCase):
    def test_merge_keeps_notes_per_project(self):
        from drift_guardian import review
        old = {"findings": [], "projects": [{"project": "a"}, {"project": "b"}], "footer": "o", "footer_items": [{"project": "a", "text": "A old"}, {"project": "b", "text": "B old"}, {"project": None, "text": "general"}]}
        new = {"findings": [], "projects": [{"project": "b"}], "generated": "g", "footer": "n", "footer_items": [{"project": "b", "text": "B new"}, {"project": None, "text": "general"}]}
        m = review.merge_doc(old, new, "b")
        self.assertEqual([(i["project"], i["text"]) for i in m["footer_items"]], [("a", "A old"), ("b", "B new"), (None, "general")])


class FoundOrderTest(unittest.TestCase):
    def test_positions_follow_file_order_and_findings_get_a_place(self):
        from drift_guardian import review
        d = tempfile.mkdtemp()
        open(os.path.join(d, "b.tf"), "w").write('\nresource "google_x" "second" {\n}\nresource "google_x" "third" {\n}\n')
        open(os.path.join(d, "a.tf"), "w").write('resource "google_x" "first" {\n}\n')
        pos = review.tf_positions(d)
        self.assertEqual(pos["google_x.first"], ["a.tf", 1]); self.assertEqual(pos["google_x.third"], ["b.tf", 4])
        F = [{"address": 'google_x.second["k"]'}, {"address": "google_x.missing"}, {"title": "gcp only"}]
        review.add_positions(F, [d])
        self.assertEqual(F[0]["src"], ["b.tf", 2]); self.assertNotIn("src", F[1]); self.assertNotIn("src", F[2])
