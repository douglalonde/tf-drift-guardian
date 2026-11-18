"""Long-running Slack Socket Mode listener for the Permanent / Revert buttons.
Needs: pip install slack_bolt ; env SLACK_BOT_TOKEN, SLACK_APP_TOKEN (xapp-, connections:write)."""
import os
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler
from . import config, jira, slack, codegen
from .state import State

cfg = config.load()
st = State(os.path.expanduser(cfg.get("db", os.path.join(config.home_dir(), "state.db"))))
app = App(token=config.env("SLACK_BOT_TOKEN"))

def _proj(name): return next(p for p in cfg["projects"] if p["project"] == name)

@app.action("permanent")
def permanent(ack, body, client):
    ack(); fid = body["actions"][0]["value"]; f = st.get(fid)
    if not f or f["status"] != "asked": return
    st.set(fid, status="permanent")
    j = cfg["jira"]
    key = jira.create_ticket(j["base_url"], config.env("JIRA_EMAIL"), config.env("JIRA_API_TOKEN"), j.get("project_key", "MDP"),
        "Codify GCP drift: %s (%s)" % (f["address"], f["project"]),
        "Console change by %s confirmed permanent.\nResource: %s\nProject: %s\n\nDrift diff:\n%s" % (f["actor"], f["address"], f["project"], f["diff"]))
    st.set(fid, jira=key)
    client.chat_postMessage(channel=body["user"]["id"], text="Thanks - tracked in %s. A PR with the Terraform will follow." % key)
    try:
        pr = codegen.open_pr(_proj(f["project"]), os.path.expanduser(cfg.get("workdir", os.path.join(config.home_dir(), "work"))), f, key)
    except Exception as e:
        pr = "PR generation FAILED (%s) - needs a human" % str(e)[:200]
    slack.post(config.env("SLACK_BOT_TOKEN"), cfg["devops_channel"],
        "*Drift made permanent* in `%s`: `%s` by %s\nJira: %s/browse/%s\nTerraform PR: %s\nNothing was applied; merge via the normal TFE pipeline." % (f["project"], f["address"], f["actor"], j["base_url"], key, pr))

@app.action("revert")
def revert(ack, body, client):
    ack(); fid = body["actions"][0]["value"]; f = st.get(fid)
    if not f or f["status"] != "asked": return
    st.set(fid, status="revert")
    client.chat_postMessage(channel=body["user"]["id"], text="Noted - DevOps will let the next Terraform run revert it.")
    slack.post(config.env("SLACK_BOT_TOKEN"), cfg["devops_channel"],
        "*Drift to be reverted* in `%s`: `%s` (changed by %s, owner says temporary). Terraform apply via TFE will restore it; apply is a human step." % (f["project"], f["address"], f["actor"]))

if __name__ == "__main__":
    SocketModeHandler(app, config.env("SLACK_APP_TOKEN")).start()
