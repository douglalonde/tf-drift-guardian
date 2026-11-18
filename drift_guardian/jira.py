import base64, json, urllib.request

def create_ticket(base_url, email, api_token, project_key, summary, description, issue_type="Task"):
    body = {"fields": {"project": {"key": project_key}, "issuetype": {"name": issue_type}, "summary": summary,
            "description": {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": description[:30000]}]}]}}}
    auth = base64.b64encode(("%s:%s" % (email, api_token)).encode()).decode()
    req = urllib.request.Request(base_url.rstrip("/") + "/rest/api/3/issue", data=json.dumps(body).encode(),
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))["key"]
