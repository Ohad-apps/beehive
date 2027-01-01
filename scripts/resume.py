#!/usr/bin/env python3
"""Download the previous run's checkpoint artifact for this issue.

Runs as its own workflow step with the workflow token; the token
never reaches the factory/bees (factory env has no GitHub token and
OpenCode's env is scrubbed regardless). Checkpoints live only in
run artifacts (auth-required download), never committed to the
repo, so sealed acceptance scenarios stay sealed. The factory
verifies the issue fingerprint before reusing anything; a missing
or stale artifact is a visible fresh run, never a failure.
"""
import io, json, os, sys, urllib.request, urllib.error, zipfile
from pathlib import Path

API = "https://api.github.com"


def pick_artifact(artifacts, name, current_run_id=None):
    """Newest non-expired artifact with this exact name, excluding
    the current run's own artifact."""
    cands = [a for a in artifacts or []
             if a.get("name") == name and not a.get("expired")
             and str((a.get("workflow_run") or {}).get("id", ""))
             != str(current_run_id or "")]
    if not cands:
        return None
    return sorted(cands, key=lambda a: a.get("created_at", ""),
                  reverse=True)[0]


def api_get(path, token):
    req = urllib.request.Request(
        API + path,
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "beehive-factory"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"{}")


def main():
    token = os.environ.get("GH_TOKEN", "")
    repo = os.environ.get("GITHUB_REPOSITORY", "Ohad-apps/beehive")
    issue = os.environ.get("ISSUE_NUMBER", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    dest = Path(os.environ.get("BEEHIVE_RESUME_DIR", "out-resume"))
    if not token or not issue:
        print("resume: no token/issue; fresh run", flush=True)
        return 0
    name = f"beehive-out-issue-{issue}"
    try:
        data = api_get(
            f"/repos/{repo}/actions/artifacts"
            f"?name={name}&per_page=20", token)
        art = pick_artifact(data.get("artifacts"), name, run_id)
        if not art:
            print(f"resume: no previous checkpoint artifact "
                  f"{name}; fresh run", flush=True)
            return 0
        req = urllib.request.Request(
            art["archive_download_url"],
            headers={"Authorization": "Bearer " + token,
                     "Accept": "application/vnd.github+json",
                     "User-Agent": "beehive-factory"})
        # GitHub redirects to a signed URL. urllib would forward
        # the Authorization header cross-host and the signed host
        # rejects it (401, benchmark issue #5 rerun), so capture
        # the redirect and fetch the signed URL without auth.
        class Grab(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg,
                                 headers, newurl):
                raise RuntimeError(newurl)
        try:
            with urllib.request.build_opener(Grab()).open(
                    req, timeout=120) as r:
                blob = r.read()
        except RuntimeError as e:
            with urllib.request.urlopen(str(e), timeout=120) as r:
                blob = r.read()
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for member in z.namelist():
                # Only checkpoint files, no path traversal.
                if member.startswith("checkpoints/") and \
                        ".." not in member.split("/"):
                    z.extract(member, dest)
        print(f"resume: downloaded checkpoint artifact {name} "
              f"(id {art.get('id')}, created "
              f"{art.get('created_at')}); factory verifies the "
              f"issue fingerprint before reuse", flush=True)
    except Exception as e:
        print(f"resume: checkpoint download failed ({e}); "
              f"fresh run (visible, not fatal)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
