# tf-drift-guardian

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
You need: Python 3, git, [Terraform](https://developer.hashicorp.com/terraform/install), [gcloud](https://cloud.google.com/sdk/docs/install), a clone of the Terraform repo you want checked, and (for the *Make permanent* PRs) the `claude` CLI.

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

## Options and notes
- `config.json` per project: `project`, `tf_path` (folder of the Terraform in a local clone; the scan plans `origin/<branch>` of that clone's repo, not your checkout), `branch`, `scm` (`bitbucket` or `github`), `terraform_bin`, `enabled` (`false` skips it; `--project NAME` still runs it), `gcp_credentials_file`.
- Global: `devops_channel`, `automation_principals`, `lookback_days`, `jira`, `plan_source` (`local`, or `jenkins` to read the archived plan of the Jenkins job in `deploy/Jenkinsfile.drift-plan`), `workdir`, `db`.
- Set `DRIFT_HOME` to keep everything in another folder; `DRIFT_CONFIG` to use another config file.
- The scan needs network access to the git remote and the Terraform backend (a failed `git fetch` is an error, not a stale scan).
- Branches: `master` (default), `canary` and `develop` are kept in step.

## Run / test
`deploy/run.sh scan --dry-run` (no Slack messages), `deploy/run.sh responder`, `python3 -m unittest discover -s tests`.
