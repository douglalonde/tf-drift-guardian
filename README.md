# tf-drift-guardian

Finds GCP changes made by hand (outside Terraform), asks the person who made each one whether to keep it, and opens a Terraform PR if they say yes. It never runs `terraform apply`.

## How it works
1. `python3 -m drift_guardian.main scan` (scheduled weekdays 07:00 by a launchd job that setup writes) plans the **current `origin/master`** Terraform of each project in its own work folder (your checkout is never touched), then checks the audit log for resources created by hand.
2. Each finding is attributed to a person (audit log) and sent to them in Slack with **Make permanent** / **Revert it**.
3. `python3 -m drift_guardian.responder` (long-running, Slack Socket Mode) handles the buttons: *Make permanent* creates a Jira ticket and a PR with the Terraform (headless Claude edits a throwaway worktree); *Revert it* only notifies DevOps. Applying is always a human step through TFE.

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
GCP access is either your own `gcloud auth application-default login` or a service-account key. It only needs read access: `roles/viewer`, `roles/iam.securityReviewer` and `roles/logging.viewer` on the project, and `roles/storage.objectViewer` on the Terraform state bucket.

Other commands: `python3 -m drift_guardian.setup doctor [--online]` (what is still wrong), `--secrets` (re-enter secrets), `--uninstall` (remove the scheduled jobs).
Try it without sending any Slack messages: `.venv/bin/python -m drift_guardian.main scan --dry-run`. Set `"enabled": false` on a project in `config.json` to skip it.

## Run / test
`deploy/run.sh scan --dry-run` (no Slack messages), `deploy/run.sh responder`, `python3 -m unittest discover -s tests`.
