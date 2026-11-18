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
