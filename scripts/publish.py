#!/usr/bin/env python3
"""Publish job: the only job with GitHub tokens. No model calls, and
generated code is pushed as text, never executed here.
BEEHIVE_GITHUB_TOKEN (PAT secret) creates/pushes target repos;
GITHUB_TOKEN (workflow token) updates beehive status/projects and
comments on the issue."""
import base64, json, os, sys, urllib.request, urllib.error
from pathlib import Path

OUT = Path(os.environ.get("BEEHIVE_OUT", "out"))
ORG = "Ohad-apps"

def api(method, path, token, body=None):
    req = urllib.request.Request("https://api.github.com" + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "Content-Type": "application/json", "User-Agent": "beehive-factory"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else {"message": str(e)})

def put_file(repo, path, content, token, message):
    status, existing = api("GET", f"/repos/{repo}/contents/{path}?ref=main", token)
    body = {"message": message, "branch": "main",
            "content": base64.b64encode(content.encode()).decode()}
    if status == 200 and isinstance(existing, dict) and existing.get("sha"):
        body["sha"] = existing["sha"]
    status, data = api("PUT", f"/repos/{repo}/contents/{path}", token, body)
    if status not in (200, 201):
        raise RuntimeError(f"push {path} to {repo} failed HTTP {status}: {data.get('message')}")
    print(f"pushed {path} -> {repo}")

def get_json_file(repo, path, token, default):
    status, data = api("GET", f"/repos/{repo}/contents/{path}?ref=main", token)
    if status == 200 and data.get("content"):
        return json.loads(base64.b64decode(data["content"]).decode())
    return default

def main():
    pat = os.environ.get("BEEHIVE_GITHUB_TOKEN", "")
    gh = os.environ.get("GITHUB_TOKEN", "")
    issue = os.environ.get("ISSUE_NUMBER", "")
    status = json.loads((OUT / "status.json").read_text())
    dest_kind, dest_name = status["destination"].split(":", 1)
    repo = f"{ORG}/{dest_name}"
    unjudged = status.get("judge", "").startswith("skipped-503-unjudged")
    lines = [f"## Beehive report for issue #{issue}", ""]
    for bee in ("designer", "engineer", "programmer", "critic"):
        b = status["bees"][bee]
        lines.append(f"- **{bee} bee**: {b['state']} ({b.get('seconds', 0)}s)")
        if b.get("thinking"):
            lines.append(f"  - thinking excerpt: {b['thinking'][:600]}")
    if status.get("fallbacks"):
        lines.append("- model fallbacks (visible): " + "; ".join(status["fallbacks"]))
    if unjudged:
        lines.append("- **visual judge skipped (NVIDIA 503): published UNJUDGED.** "
                     "Mechanical gates passed; quality is not verified.")
    elif status.get("judge"):
        lines.append("- visual judge: " + status["judge"][:600])

    result_ok = status.get("result") == "built, ready to publish"
    if result_ok:
        if not pat:
            lines.append("\nBuild succeeded but BEEHIVE_GITHUB_TOKEN secret is not set, "
                         "so the publish job cannot create/push the target repo. "
                         "Add the secret and rerun.")
            result_ok = False
        else:
            files = json.loads((OUT / "files.json").read_text())
            if dest_kind == "new":
                code, data = api("POST", f"/orgs/{ORG}/repos", pat,
                                 {"name": dest_name, "private": False, "auto_init": True,
                                  "description": "Built by the beehive factory" +
                                                 (" (unjudged)" if unjudged else "")})
                if code not in (201, 422):
                    raise RuntimeError(f"create repo failed HTTP {code}: {data.get('message')}")
                print(f"repo {repo} ready (HTTP {code})")
            for name, content in files.items():
                put_file(repo, name, content, pat, "beehive: build from issue #" + issue)
            if status["type"] == "web":
                code, data = api("POST", f"/repos/{repo}/pages", pat,
                                 {"source": {"branch": "main", "path": "/"}})
                print(f"pages enable HTTP {code}: {data.get('message', 'ok')}")
                site = f"https://{ORG.lower()}.github.io/{dest_name}/"
            else:
                site = f"https://github.com/{repo}"
            lines.append(f"\nPublished: {site}\nRepo: https://github.com/{repo}")
            status["result"] = "published" + (" (unjudged)" if unjudged else "")
            status["site"] = site
            # registry for the app Projects page
            projects = get_json_file(f"{ORG}/beehive", "projects.json", gh, [])
            projects = [p for p in projects if p.get("name") != dest_name]
            projects.append({"name": dest_name, "site": site,
                             "repo": f"https://github.com/{repo}",
                             "unjudged": unjudged, "issue": status.get("issue")})
            put_file(f"{ORG}/beehive", "projects.json",
                     json.dumps(projects, indent=1), gh, "beehive: registry update")
    else:
        lines.append("\nBuild did not pass. Nothing was published. Result: "
                     + status.get("result", "unknown"))
    put_file(f"{ORG}/beehive", "status.json", json.dumps(status, indent=1),
             gh, "beehive: status update")
    code, data = api("POST", f"/repos/{ORG}/beehive/issues/{issue}/comments",
                     gh, {"body": "\n".join(lines)})
    print(f"issue comment HTTP {code}")
    if not result_ok:
        sys.exit(1)

if __name__ == "__main__":
    main()
