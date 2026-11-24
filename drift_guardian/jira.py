import base64, json, urllib.request

def create_ticket(base_url, email, api_token, project_key, summary, description, issue_type="Task"):
    body = {"fields": {"project": {"key": project_key}, "issuetype": {"name": issue_type}, "summary": summary,
            "description": {"type": "doc", "version": 1, "content": [{"type": "paragraph", "content": [{"type": "text", "text": description[:30000]}]}]}}}
    auth = base64.b64encode(("%s:%s" % (email, api_token)).encode()).decode()
    req = urllib.request.Request(base_url.rstrip("/") + "/rest/api/3/issue", data=json.dumps(body).encode(),
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))["key"]


def _jql_text(term):
    return 'text ~ "%s"' % term.replace("\\", " ").replace('"', " ").strip()

def search_related(base_url, email, api_token, projects, terms, limit=3):
    """Read-only: open or closed tickets in `projects` whose text mentions any of `terms`, newest first.
    A text match is a lead, not proof that the ticket is about this change."""
    terms = [t for t in dict.fromkeys(terms) if t and len(t) > 3]
    if not terms:
        return []
    jql = "project in (%s) AND (%s) ORDER BY updated DESC" % (", ".join(projects), " OR ".join(_jql_text(t) for t in terms))
    auth = base64.b64encode(("%s:%s" % (email, api_token)).encode()).decode()
    req = urllib.request.Request(base_url.rstrip("/") + "/rest/api/3/search/jql",
        data=json.dumps({"jql": jql, "maxResults": limit, "fields": ["summary", "status"]}).encode(),
        headers={"Authorization": "Basic " + auth, "Content-Type": "application/json", "Accept": "application/json"})
    out = json.load(urllib.request.urlopen(req, timeout=30))
    return [{"key": i["key"], "summary": i["fields"]["summary"], "status": (i["fields"].get("status") or {}).get("name", ""),
             "url": base_url.rstrip("/") + "/browse/" + i["key"]} for i in out.get("issues", [])]
