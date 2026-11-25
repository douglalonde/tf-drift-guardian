# tf-drift-guardian

Compares what is **really deployed in GCP** with what your **Terraform code on `master`** says, shows every difference on one web page, and lets you fix each one: bring it into Terraform, change Terraform to match, change GCP to match, remove it, or ignore it. Nothing is changed until you review a `terraform plan` and confirm.

## Quick start: use it from the web page (no prior knowledge needed)

**1. Install once** (macOS or Linux; about 10 minutes). You need `git`, `python3` (3.9 or newer), [Terraform](https://developer.hashicorp.com/terraform/install), [gcloud](https://cloud.google.com/sdk/docs/install), and SSH access to your Git host (try `git ls-remote git@bitbucket.org:thdca/merchdevops.git`). The `claude` CLI ([Claude Code](https://docs.claude.com/en/docs/claude-code)) is needed for the "Add to Terraform / Edit" steps, which write the Terraform code for you. You do **not** need any Terraform repository checked out: the tool keeps its own clones under `~/.drift-guardian/work`.
```
git clone git@bitbucket.org:thdca/tf-drift-guardian.git
cd tf-drift-guardian
pip3 install -r requirements.txt        # only needed for the Slack workflow; the web page itself uses just the Python standard library
gcloud auth login
gcloud auth application-default login
```
**2. Start it**
```
python3 -m drift_guardian.review serve --open
```
Your browser opens http://127.0.0.1:8765/ (only your own computer can reach it). Leave the terminal window open while you use the page; press Ctrl-C there to stop it. Starting it again is safe, but **a restart ends any run in progress** (the page then says "The server was restarted, so this run was lost"; nothing is applied by a lost run, reload and run it again).

**3. First launch: the Setup page.** It opens by itself the first time (and any time later from the gear icon at the top right).
- Add each Terraform project: the **GCP project id**, the **Git repository URL** and the **folder inside it** that holds the Terraform (**Scan repository** lists the Terraform folders it finds in a repository), and the branch (normally `master`). Tick or untick **enabled** to include or skip a project. To use a different repository, press **Select Terraform Repository** at the top of the report (or open the gear): enter its URL and branch, then either **Scan repository** to list its Terraform folders or type the folder paths yourself (one per line); each folder becomes a project row where you fill in the GCP project id.
- Use **+ Add a project** for each one, then **Save and run a scan now**. A scan reads every enabled project (a few minutes per project; the progress is shown) and builds the report. Scan again whenever you want a fresh comparison.

**4. Read the report.** The **categories menu** (a list of tickboxes) chooses which sections are shown; it starts with *Terraform differs from GCP* and *In Terraform, not in GCP*, and remembers your choice. The **Scan project** button rescans just one project and updates the page; the **☰ menu** at the top right holds *Download decisions.json* and *Copy decisions*. Each project lists its findings in sections: *in GCP, not in Terraform*, *Terraform differs from GCP*, *in Terraform, not in GCP*, and missing or different dev / qa / qp copies. Open a finding to see the details. The **Ask Claude** box under a finding answers questions about it (read-only). For each finding pick one option, for example *Add to Terraform*, *Edit Terraform*, *Edit GCP*, *Remove from GCP*, or leave it. Each choice says which system it changes: **Terraform** or **GCP**. At the top of each category, **Apply to all in this category** gives every other item the same choice as the first item you chose there. It opens a warning that must be ticked before it applies, and nothing runs until you use Review & apply. Tick **Don't ask again** (with a note) to hide a finding you accept; it is recorded with your name and can be shown again with *Show acknowledged and completed*.

**5. Review & apply.** Press **Review & apply…**.
- The list shows only the items you chose, grouped *Add / Edit / Remove / Ignore* and labelled with the system they affect (for example "Add to Terraform (5)"). Everything is ticked; untick any you want to leave out, or use **Select all**. Items already done are hidden.
- **Confirm** starts the work: for items that change Terraform, Claude writes the code in a local, throwaway copy of the repository (nothing is pushed yet), then `terraform plan` runs for just those resources and the output is shown live.
- Read the plan. If it contains **errors, the tool does not offer apply** and explains them. A plan that would destroy or replace something is called out.
- Choose how to publish, then **Apply**:
  - **Push directly to master** (the default): the code is committed to `master` and the saved plan is applied.
  - **Push to a feature branch and create a pull request**: use this if your repository needs review before merging.
- Removing something from GCP is a separate, unticked `gcloud ... delete` step that runs only when you tick it and press its button.
- Import statements never end up in the repository: they are used only to run the plan and are removed before the commit.

**6. If Google sign-in expires** a popup appears with a **Sign in** button; it opens your browser. Complete the sign-in and the popup closes. Everything the page does uses **your own** Google login, so you can only do what your account is allowed to do.

**Check before you apply:** the plan runs against the whole Terraform folder, so it also shows any unrelated pending change in that folder. If the plan contains changes you did not choose, do not apply: cancel and get the folder clean first.

**Troubleshooting**
| Symptom | What to do |
|---|---|
| Page says "forbidden" or "server was restarted" | Reload the page (Cmd/Ctrl-R). The page and server must come from the same start. |
| "Another job is still running" | One scan/plan runs at a time. Wait for it to finish. |
| Sign-in popup opens no browser window | Run `gcloud auth login` and `gcloud auth application-default login` in a terminal, then press the popup's button again. |
| A project fails with a permission error | Your Google account needs to read that project and its Terraform state bucket (Viewer plus read on the state bucket). The scan names every project it could not read; it never treats a failure as "no drift". |
| Plan shows "state was written by a newer provider" or decode warnings | Pin the Google provider in the project's Terraform (`required_providers`), or set `provider_pins` for the project in `config.json`. |
| Everything is empty | No project is enabled, or no scan has run yet: open the gear icon, add a project, Save and run a scan now. |
| Start over | Stop the server and delete `~/.drift-guardian/config.json` to get the Setup page again (reports and clones in the same folder are safe to delete). |

Everything of yours lives in `~/.drift-guardian` (set `DRIFT_HOME` to move it). Nothing personal is stored in this repository.

The rest of this file is reference for the scheduled Slack workflow, the report options and the config file.

## Slack workflow (optional, scheduled)
Finds GCP changes made by hand (outside Terraform), asks the person who made each one whether to keep it, and opens a Terraform PR if they say yes. It never runs `terraform apply`.

## How it works
1. `python3 -m drift_guardian.main scan` (scheduled weekdays 07:00 by a launchd job that setup writes) plans the **current `origin/master`** Terraform of each project in its own work folder (your checkout is never touched), then checks the audit log for resources created by hand.
2. Each finding is attributed to a person (audit log) and sent to them in Slack with **Make permanent** / **Revert it**.
3. `python3 -m drift_guardian.responder` (long-running, Slack Socket Mode) handles the buttons: *Make permanent* creates a Jira ticket and a PR with the Terraform (headless Claude edits a throwaway worktree); *Revert it* only notifies DevOps. Applying is always a human step through TFE.

## What a scan does, and what the answers do
**Scan** (`scan [--dry-run] [--project NAME]`): for each enabled project it fetches `origin/<branch>` (default `master`), plans that code in its own worktree (`~/.drift-guardian/work/master-<project>`, read-only: `init` + `plan -lock=false`, never `apply`) against the project's real state, and reads the last `lookback_days` of the Admin Activity audit log.
- **Drift**: a resource Terraform manages that was changed outside Terraform.
- **Unmanaged create**: a resource someone created by hand that is not in the state or the `.tf` files (it never appears in a plan, so it comes from the audit log).
- **Pending** changes (code in master that is not applied yet) are not drift and are ignored.
- Each finding is matched to the person who made the change. Changes by the automation accounts in `config.json` are ignored. A person with a Slack account gets a DM with the diff; everything else goes to the DevOps channel in one summary.
- If a plan fails the scan **stops with an error** (it is never read as "no drift"). Resources that cannot be read (stopped instances, no access) are skipped and listed in Slack as a coverage gap.

**Make permanent**: the finding is closed, a Jira task is created ("Codify GCP drift: ..." with the diff), and the person gets the ticket key. A headless Claude then edits the `.tf` in a throwaway worktree off `origin/<branch>` so Terraform matches what is deployed (or adds an `import` block), checks it with `fmt`/`validate`/`plan`, pushes a branch `<JIRA-KEY>-drift-codify-<id>` and opens a PR. DevOps is told in the channel with the Jira and PR links. Nothing is applied: review and merge the PR, and TFE applies.

**Revert it**: the finding is closed and DevOps is told in the channel. Nothing else happens; the next Terraform apply restores the resource. This only works for resources Terraform manages: a resource created by hand is not removed by an apply and has to be deleted by a person.

An unanswered question stays open and is not asked again.

## Set up (about 10 minutes)
You need: Python 3, git, [Terraform](https://developer.hashicorp.com/terraform/install), [gcloud](https://cloud.google.com/sdk/docs/install), and (for the *Make permanent* PRs) the `claude` CLI.

```
git clone git@bitbucket.org:thdca/tf-drift-guardian.git && cd tf-drift-guardian
python3 -m drift_guardian.setup
```
The guided setup checks your tools, asks for the Slack channel, Jira project and the Terraform folder of each project to scan, asks for the secrets, creates a private Python environment, checks the result, and offers to schedule everything with macOS launchd (weekdays 07:00 plus the Slack button listener). Run it again any time; it keeps what is already set.

**Everything of yours is in one folder, `~/.drift-guardian`** (nothing personal is in this repo):

| File | What | Secret |
|---|---|---|
| `env` | **all the secrets**: Slack bot + app token, Jira email + token, Bitbucket user + token (mode 600) | yes |
| `sa-key.json` | optional read-only GCP service-account key (copied here by setup, mode 600) | yes |
| `config.json` | projects, Slack channel, Jira project | no |
| `state.db`, `work/`, `logs/` | what the app keeps | no |

Secrets to get: Slack app (Socket Mode on, Interactivity on, bot scopes `chat:write users:read users:read.email im:write`, app token with `connections:write`), an Atlassian API token, a Bitbucket app password with pull-request write.
GCP access is either your own `gcloud auth application-default login` or a read-only service-account key (`gcp_credentials_file`, per project or global). A key needs, on each scanned project: `roles/viewer`, `roles/iam.securityReviewer` (reads the IAM policies of buckets, Pub/Sub, etc. that `plan` refreshes) and `roles/logging.viewer` (audit log), plus `roles/storage.objectViewer` on the Terraform state bucket. Grant them through the project's Terraform and allow a few minutes for IAM to take effect. (For `np-ca-finance` this is `core/iam/drift_guardian.tf` in `tfe-np-ca-finance`.)

Other commands: `python3 -m drift_guardian.setup doctor [--online]` (what is still wrong), `--secrets` (re-enter secrets), `--uninstall` (remove the scheduled jobs).
Try it without sending any Slack messages: `.venv/bin/python -m drift_guardian.main scan --dry-run`. Set `"enabled": false` on a project in `config.json` to skip it.

## Review report with options (on demand or scheduled)
A full comparison of GCP, Terraform and the dev / qa / qp copies, as one HTML page where you pick what to do with each finding.
```
python3 -m drift_guardian.review report [--project P] [--open]     # read-only: plan of origin/master + Cloud Asset inventory + audit log
python3 -m drift_guardian.review serve [--open]                    # the same report with the 'Ask Claude' box working, on http://127.0.0.1:8765/
python3 -m drift_guardian.review act [decisions.json] [--open-prs] [--jira KEY]
python3 -m drift_guardian.review schedule [--day weekdays|daily|mon..sun] [--time 07:30]     # launchd; `unschedule` removes it
```
The report lists, per project (`~/.drift-guardian/reports/review-latest.html`):

| Section | Options |
|---|---|
| **In GCP, not in Terraform** (new infrastructure) | Add permanently / Edit, then add permanently / Remove from GCP. Add and Edit also offer every missing dev, qa or qp copy, with a suggested name (editable) that follows the convention already used in the project (prefix or suffix, and the separator) |
| **Terraform differs from GCP** | Update Terraform to match GCP / Update GCP to match Terraform |
| **In Terraform, not in GCP** | Create it in GCP (apply) / Remove it from Terraform |
| **Missing dev / qa / qp copy** (resources whose name has dev, qa or qp) | Add the selected copies to Terraform / Add and create them in GCP |
| **dev / qa / qp copies that differ** | Make the copy match the reference (qp, else qa) in Terraform, or in Terraform and GCP |

**Ask Claude**: under *What was found* on each finding there is a question box. It works when the report is opened through `review serve` (a file opened from disk shows the box disabled). Each question runs a headless, read-only Claude in the project's master Terraform folder: it can read the code and run `gcloud ... describe/list`, nothing else. Only the served page can ask (loopback only, per-start token, Host/Origin checks).

**Don't ask again**: next to *Leave it for now* there is a tickbox with an optional note. It records the name in the *Your name* box at the top (prefilled from `git config user.name`), your signed-in Google account, the time and the note. Acknowledged findings are hidden from later reports (they are still in the page, and counted in the header) until **Show previously acknowledged** is ticked; they then show who acknowledged them, when and why, and a warning if the details have changed since. Untick the box to undo it.
- **Shared between people**: set `"acknowledged_store": "gs://{project}-terraform-state/drift-guardian/acknowledged.json"` in `config.json` (global, or on one project; `{project}` is filled in). Each project gets one JSON object, here in that project's Terraform state bucket under its own `drift-guardian/` prefix, so everyone who can run the tool sees the same list. Saves use the Cloud Storage `ifGenerationMatch` precondition: two people saving at once never overwrite each other (the second re-reads and retries). It uses **your own** gcloud login (`gcloud auth login`), not the read-only scan key, so you need `storage.objects.create/get/delete` on that bucket. Without the setting it is a local file, `~/.drift-guardian/acknowledged.json`.
- On the served page (`review serve`) a tick is saved at once; on a report opened from disk it is saved when you run `review act` on the downloaded decisions.json. If the list cannot be read (no login, no access) nothing is hidden and the report says so; a damaged list is never overwritten.

Choose, then download **decisions.json** from the Setup page (gear icon, *Review decisions*; choices are also kept in the browser). `review act` reads it:
- **Terraform side**: one branch and one PR per project, written by headless Claude in a throwaway worktree (`--open-prs`; without it the tasks are only listed). It never applies.
- **GCP side** (remove a resource, apply, create copies): written to `actions-<run>.sh`. **Nothing has run.** Each step prints what it will do and asks y/N, and applies are always a `terraform plan` first. It uses your own login, not the read-only scan key.

What it compares: only the kinds of resource the project's Terraform actually uses (read from its state and its `.tf` files), out of the 21 GCP resource types the tool knows how to compare; GCP resources of any other kind are left out and counted in the report footer, as are Terraform kinds that have no GCP counterpart to compare. The 21 types (buckets, Pub/Sub, firewalls, networks, VMs, disks, Cloud SQL, GKE clusters and node pools, service accounts, BigQuery datasets, DNS zones, KMS key rings, Cloud Run, log metrics, alert policies, Artifact Registry; see `inventory.TYPES`). Secret Manager is never touched. GKE/Google generated objects, default networks and Google-managed service accounts are ignored; add more with `"inventory": {"ignore": ["regex matched against 'assetType name'"]}` or per project `"ignore"`. dev / qa / qp copies are checked for `np-*` projects only (set `"env_copies": true|false` per project); names that contain no dev, qa or qp are not guessed at, except for new GCP resources, where you are offered all three. Attributes that look like secrets are never written to the report. The Cloud Asset search worked with the read-only service account's existing roles on np-ca-finance; if it is refused on another project, grant `roles/cloudasset.viewer` there.

### Extra Terraform roots (`stacks`)
A project can list more Terraform roots than its main `tf_path`, for example another repo that deploys part of the same GCP project and has its own backend and variables. In `config.json`:
```
"stacks": [{"name": "sandbox", "repo_url": "git@ssh.bitbucket.org:thdca/ca-finance-sovos-s4-adapter.git", "tf_dir": "tf/gcp/sandbox", "branch": "master", "scm": "bitbucket",
            "backend": {"bucket": "np-ca-finance-terraform-state", "prefix": "gtd-s4-adapter/sandbox"}, "vars": {"sap_env": "bs7"}}]
```
Per root the report reads the state (`terraform state pull`, via `init -reconfigure -backend-config=...`) so what it manages is not reported as new in GCP, and takes the "changed outside of Terraform" part of a normal `plan`. Variables without a default get the placeholder `unused` unless `vars` sets them, so **unapplied code in these roots is ignored** (placeholders would invent it). A root with no state object yet is skipped and named in the footer (it starts being read when its first state appears). Findings in a root offer Terraform changes only (no apply from here: its own pipeline applies), and `review act --open-prs` opens that root's PR in its own repo.

## Options and notes
- `config.json` per project: `project`, `repo_url` + `tf_dir` (the Git remote and the Terraform folder inside it; the app keeps its own clone under `<workdir>/repos/`, so NOTHING needs to be checked out on your machine, and the scan, the plans and the PRs all work from `origin/<branch>`). The older `tf_path` (a folder in a local checkout) still works if `repo_url` is absent, `branch`, `scm` (`bitbucket` or `github`), `terraform_bin`, `enabled` (`false` skips it; `--project NAME` still runs it), `gcp_credentials_file`.
- Global: `devops_channel`, `automation_principals`, `lookback_days`, `jira`, `plan_source` (`local`, or `jenkins` to read the archived plan of the Jenkins job in `deploy/Jenkinsfile.drift-plan`), `workdir`, `db`.
- Set `DRIFT_HOME` to keep everything in another folder; `DRIFT_CONFIG` to use another config file.
- The scan needs network access to the git remote and the Terraform backend (a failed `git fetch` is an error, not a stale scan).
- Branches: `master` (default), `canary` and `develop` are kept in step.

## Run / test
`deploy/run.sh scan --dry-run` (no Slack messages), `deploy/run.sh responder`, `python3 -m unittest discover -s tests`.

## Review & apply (served page)

On the page opened by `review serve`, **Review & apply…** lists only the items you chose, grouped Add / Edit / Remove / Ignore, each ticked (untick to leave one out). **Confirm** then:
1. records the ticked "don't ask again" items;
2. for add/edit items, has headless Claude make the Terraform edits in a throwaway local worktree (nothing pushed) and runs `terraform plan -out` for just those resources, showing the live output with any destroy/replace called out;
3. asks whether to run `terraform apply`, which applies exactly the saved plan (optionally pushing the branch and opening the PR afterwards);
4. "Remove from GCP" items are separate `gcloud ... delete` commands, each unticked, run only when you tick them and press the button.
Everything uses your own gcloud login, not the read-only scan key. Roots with Terraform variables you have not set under the stack's `vars` are not planned.
