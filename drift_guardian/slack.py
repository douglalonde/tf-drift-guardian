import json, urllib.request

def _call(token, method, payload):
    req = urllib.request.Request("https://slack.com/api/" + method, data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=utf-8"})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    if not r.get("ok"): raise RuntimeError("slack %s: %s" % (method, r.get("error")))
    return r

def user_by_email(token, email):
    req = urllib.request.Request("https://slack.com/api/users.lookupByEmail?email=" + urllib.request.quote(email),
                                 headers={"Authorization": "Bearer " + token})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    return r["user"]["id"] if r.get("ok") else None

def ask_owner(token, user_id, f):
    text = ("*GCP change not reflected in Terraform* - project `%s`\n`%s` (%s)\n"
            "Audit log shows you changed it (%s, %s). Should this stay permanently?"
            % (f["project"], f["address"], f["action"], f["evidence"]["method"], f["evidence"]["time"]))
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": text}},
              {"type": "section", "text": {"type": "mrkdwn", "text": "```%s```" % f["diff"][:2500]}},
              {"type": "actions", "elements": [
                  {"type": "button", "style": "primary", "text": {"type": "plain_text", "text": "Make permanent"}, "action_id": "permanent", "value": f["id"]},
                  {"type": "button", "style": "danger", "text": {"type": "plain_text", "text": "Revert it"}, "action_id": "revert", "value": f["id"]}]}]
    return _call(token, "chat.postMessage", {"channel": user_id, "text": text, "blocks": blocks})

def post(token, channel, text):
    return _call(token, "chat.postMessage", {"channel": channel, "text": text})


def create_canvas(token, title, markdown, channel_id):
    """Create a standalone canvas and give every member of `channel_id` edit access. Needs the canvases:write scope.
    Returns the canvas id; use canvas_url() for a link."""
    cid = _call(token, "canvases.create", {"title": title, "document_content": {"type": "markdown", "markdown": markdown}})["canvas_id"]
    _call(token, "canvases.access.set", {"canvas_id": cid, "access_level": "write", "channel_ids": [channel_id]})
    return cid

def canvas_url(token, canvas_id):
    req = urllib.request.Request("https://slack.com/api/auth.test", method="POST", headers={"Authorization": "Bearer " + token})
    r = json.load(urllib.request.urlopen(req, timeout=30))
    return "%s/docs/%s/%s" % (r["url"].rstrip("/"), r["team_id"], canvas_id)

def post_blocks(token, channel, text, blocks):
    return _call(token, "chat.postMessage", {"channel": channel, "text": text, "blocks": blocks, "unfurl_links": False})


def scopes(token):
    """The scopes the bot token really has right now (a scope added in the app settings only counts after reinstall)."""
    req = urllib.request.Request("https://slack.com/api/auth.test", method="POST", headers={"Authorization": "Bearer " + token})
    return set((urllib.request.urlopen(req, timeout=30).headers.get("x-oauth-scopes") or "").split(","))
