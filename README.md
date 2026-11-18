# tf-drift-guardian

Finds GCP changes made by hand (outside Terraform), asks the person who made each one whether to keep it, and opens a Terraform PR if they say yes. It never runs `terraform apply`.

## How it works
1. `python3 -m drift_guardian.main scan` (scheduled weekdays 07:00 by `deploy/com.homedepot.drift-guardian.plist`) plans the **current `origin/master`** Terraform of each project in its own work folder (your checkout is never touched), then checks the audit log for resources created by hand.
2. Each finding is attributed to a person (audit log) and sent to them in Slack with **Make permanent** / **Revert it**.
3. `python3 -m drift_guardian.responder` (long-running, Slack Socket Mode) handles the buttons: *Make permanent* creates a Jira ticket and a PR with the Terraform (headless Claude edits a throwaway worktree); *Revert it* only notifies DevOps. Applying is always a human step through TFE.

## Config
Copy `config.example.json` to `~/.drift-guardian/config.json`. Per project: `project`, `tf_path`, `branch`, `terraform_bin`, optional `enabled: false` to skip it, optional `gcp_credentials_file`.
Secrets (`SLACK_BOT_TOKEN`, `SLACK_APP_TOKEN`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `BITBUCKET_USER`, `BITBUCKET_TOKEN`) go in `~/.drift-guardian/env`, never in the repo; `deploy/run.sh` loads them.

## Run / test
`deploy/run.sh scan --dry-run` (no Slack messages), `deploy/run.sh responder`, `python3 -m unittest discover -s tests`.
Read-only service account needs: `roles/viewer`, `roles/logging.viewer` on the project and `roles/storage.objectViewer` on its Terraform state bucket.
