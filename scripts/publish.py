#!/usr/bin/env python3
"""Publish job: the only job with GitHub tokens. No model calls, and
generated code is pushed as text, never executed here.
BEEHIVE_GITHUB_TOKEN (PAT secret) creates/pushes target repos;
GITHUB_TOKEN (workflow token) updates beehive status/projects and
comments on the issue."""
import base64, json, os, re, sys, time, urllib.request, urllib.error
from pathlib import Path

OUT = Path(os.environ.get("BEEHIVE_OUT", "out"))
QA_OUT = Path(os.environ.get("BEEHIVE_QA_OUT", "out-qa"))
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

def _is_transient(code):
    return code in (408, 425, 429) or (isinstance(code, int)
                                        and code >= 500)

def put_file(repo, path, content, token, message):
    """Idempotent push: identical content is a no-op (publish twice
    = same result), conflicts re-read the sha, transient HTTP
    retries with backoff, fatal HTTP raises at once."""
    for attempt in range(5):
        status, existing = api(
            "GET", f"/repos/{repo}/contents/{path}?ref=main", token)
        if status == 200 and isinstance(existing, dict) \
                and existing.get("content"):
            try:
                current = base64.b64decode(
                    existing["content"]).decode()
            except Exception:
                current = None
            if current == content:
                print(f"unchanged {path} -> {repo} (idempotent)")
                return
        elif status not in (200, 404):
            if _is_transient(status) and attempt < 4:
                print(f"read {path} HTTP {status} (transient), "
                      f"retrying")
                time.sleep(3 * (attempt + 1))
                continue
            raise RuntimeError(
                f"read {path} from {repo} failed HTTP {status}: "
                f"{existing.get('message') if isinstance(existing, dict) else existing}")
        body = {"message": message, "branch": "main",
                "content": base64.b64encode(content.encode()).decode()}
        if status == 200 and isinstance(existing, dict) and existing.get("sha"):
            body["sha"] = existing["sha"]
        status, data = api("PUT", f"/repos/{repo}/contents/{path}", token, body)
        if status in (200, 201):
            print(f"pushed {path} -> {repo}")
            return
        if (status in (409, 422) or _is_transient(status)) \
                and attempt < 4:
            print(f"push {path} HTTP {status}, retrying with fresh sha")
            time.sleep(2 * (attempt + 1))
            continue
        raise RuntimeError(f"push {path} to {repo} failed HTTP {status}: {data.get('message')}")

def get_json_file_strict(repo, path, token, default):
    """Registry reads must never fall back to a default on error:
    overwriting projects.json with [] after a failed read would
    erase every project. Only a real 404 means 'start empty'."""
    status, data = api("GET", f"/repos/{repo}/contents/{path}?ref=main", token)
    if status == 404:
        return default
    if status != 200 or not isinstance(data, dict) \
            or not data.get("content"):
        raise RuntimeError(
            f"read {path} from {repo} failed HTTP {status}: "
            f"{data.get('message') if isinstance(data, dict) else data}; "
            f"refusing to overwrite it from a default")
    try:
        return json.loads(base64.b64decode(data["content"]).decode())
    except Exception as e:
        raise RuntimeError(
            f"{path} in {repo} is not valid JSON ({e}); refusing "
            f"to overwrite it") from e

def update_projects(entry, token):
    """Merge one project into projects.json, re-reading and
    re-merging on conflict so a concurrent update is never lost."""
    last = None
    for attempt in range(4):
        projects = get_json_file_strict(
            f"{ORG}/beehive", "projects.json", token, [])
        if not isinstance(projects, list):
            raise RuntimeError(
                "projects.json is not a list; refusing to overwrite it")
        merged = [x for x in projects
                  if not isinstance(x, dict)
                  or x.get("name") != entry["name"]]
        merged.append(entry)
        try:
            put_file(f"{ORG}/beehive", "projects.json",
                     json.dumps(merged, indent=1), token,
                     "beehive: registry update")
            return merged
        except RuntimeError as e:
            last = e
            print(f"projects.json update attempt {attempt+1} "
                  f"failed ({e}); re-reading and re-merging")
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"projects.json update failed: {last}")

def ensure_pages(repo, token):
    """Enable GitHub Pages and VERIFY it. A failed enable must not
    be reported as a published site. Returns (ok, detail)."""
    code, data = api("GET", f"/repos/{repo}/pages", token)
    if code == 200:
        source = (data.get("source") or {}) if isinstance(data, dict) else {}
        return True, (f"Pages already enabled "
                      f"(branch={source.get('branch')}, "
                      f"path={source.get('path')})")
    code, data = api("POST", f"/repos/{repo}/pages", token,
                     {"source": {"branch": "main", "path": "/"}})
    print(f"pages enable HTTP {code}: "
          f"{data.get('message', 'ok') if isinstance(data, dict) else data}")
    if code in (201, 409):
        code2, _ = api("GET", f"/repos/{repo}/pages", token)
        if code2 == 200:
            return True, "Pages enabled and verified"
    return False, (f"Pages enable failed HTTP {code}: "
                   f"{data.get('message') if isinstance(data, dict) else data}")

RESERVED_DESTINATIONS = {"beehive", ".github"}
ALLOWED_PUBLISH_FILES = {
    "web": {"index.html", "style.css", "app.js"},
    "android-apk": {"MainActivity.kt"},
}

def validate_publish_target(status, files):
    """Defense in depth in the only job with tokens: destination
    and file allowlist are re-validated here, whatever the build
    job produced. No path traversal, no workflow injection into
    the target repo, never the factory repo itself."""
    dest = status.get("destination", "")
    if ":" not in dest:
        raise RuntimeError(f"invalid destination in status: {dest!r}")
    kind, name = dest.split(":", 1)
    if kind not in ("new", "existing") or not name \
            or len(name) > 100 \
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) \
            or ".." in name or name.endswith(".") \
            or name.lower().endswith(".git") \
            or name.lower() in RESERVED_DESTINATIONS:
        raise RuntimeError(
            f"refusing to publish to destination {dest!r} "
            f"(invalid or reserved; the factory repo is never a "
            f"destination)")
    typ = status.get("type", "web")
    if typ not in ALLOWED_PUBLISH_FILES:
        raise RuntimeError(f"refusing to publish unknown type {typ!r}")
    if not isinstance(files, dict) or not files:
        raise RuntimeError("no build files to publish")
    extra = sorted(set(files) - ALLOWED_PUBLISH_FILES[typ])
    if extra:
        raise RuntimeError(
            f"refusing to publish non-allowlisted files for "
            f"{typ}: {extra}")
    for fname, content in files.items():
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(f"build file {fname} is empty")
        if len(content.encode()) > 600_000:
            raise RuntimeError(f"build file {fname} too large")
    return kind, name

def get_json_file(repo, path, token, default):
    status, data = api("GET", f"/repos/{repo}/contents/{path}?ref=main", token)
    if status == 200 and data.get("content"):
        return json.loads(base64.b64decode(data["content"]).decode())
    return default

def apk_project_files(dest_name, main_activity):
    """Deterministic Android project + APK workflow for android-apk builds.
    The programmer bee writes MainActivity.kt; the factory packages it.
    The target repo workflow compiles and releases the APK."""
    m = re.search(r'(?m)^package\s+([\w.]+)', main_activity)
    pkg = m.group(1) if m else f"com.ohadapps.{dest_name.replace('-', '')}"
    pkg_path = pkg.replace(".", "/")
    settings = """pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { google(); mavenCentral() }
}
rootProject.name = "%s"
""" % dest_name
    build = """plugins {
    id("com.android.application") version "8.5.2"
    id("org.jetbrains.kotlin.android") version "2.0.20"
    id("org.jetbrains.kotlin.plugin.compose") version "2.0.20"
}
android {
    namespace = "%s"
    compileSdk = 34
    defaultConfig {
        applicationId = "%s"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "0.1.0"
    }
    buildTypes { release { isMinifyEnabled = false } }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    packaging { resources { excludes += "/META-INF/{AL2.0,LGPL2.1}" } }
}
dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.2")
    implementation("com.google.android.material:material:1.12.0")
    implementation(platform("androidx.compose:compose-bom:2024.09.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.9.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
}
""" % (pkg, pkg)
    manifest = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET" />
    <application
        android:allowBackup="false"
        android:label="%s"
        android:supportsRtl="true"
        android:theme="@style/Theme.AppCompat.NoActionBar"
        android:usesCleartextTraffic="true">
        <activity
            android:name=".MainActivity"
            android:configChanges="orientation|screenSize|keyboardHidden"
            android:exported="true"
            android:screenOrientation="landscape">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
""" % dest_name
    workflow = """name: APK
on:
  push:
    branches: [main]
    paths: ['app/**', '.github/workflows/apk.yml']
  workflow_dispatch:
permissions:
  contents: write
concurrency:
  group: apk
  cancel-in-progress: true
jobs:
  apk:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: '17'
      - uses: gradle/actions/setup-gradle@v4
        with:
          gradle-version: '8.9'
      - name: build debug APK
        working-directory: app
        run: gradle assembleDebug --stacktrace
      - name: publish release asset
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          APK=$(find app -name '*.apk' | head -1)
          cp "$APK" %s.apk
          gh release create "apk-${{ github.run_number }}" %s.apk \
            --title "%s APK ${{ github.run_number }}" \
            --notes "Built by the beehive factory." || \
          gh release upload "apk-${{ github.run_number }}" %s.apk --clobber
""" % (dest_name, dest_name, dest_name, dest_name)
    return {
        "app/settings.gradle.kts": settings,
        "app/gradle.properties": "android.useAndroidX=true\nandroid.nonTransitiveRClass=true\norg.gradle.jvmargs=-Xmx2g\n",
        "app/build.gradle.kts": build,
        "app/src/main/AndroidManifest.xml": manifest,
        f"app/src/main/java/{pkg_path}/MainActivity.kt": main_activity,
        ".github/workflows/apk.yml": workflow,
    }


def find_qa_verdict():
    """The apk-qa job verdict, wherever the artifact download put it.
    None when the QA job was skipped (web), failed before writing a
    verdict (emulator boot death), or produced no artifact."""
    for cand in (QA_OUT / "qa-verdict.json",
                 QA_OUT / "out" / "qa-verdict.json",
                 OUT / "qa-verdict.json"):
        if cand.exists():
            try:
                return json.loads(cand.read_text())
            except Exception as e:
                print(f"qa verdict at {cand} unreadable: {e}")
                return None
    return None


def apply_qa_verdict(status, verdict):
    """Merge the apk-qa verdict into the build status before the
    report / unjudged marking / publish decision.

    - judged PASS: publish judged, verdict text in the report.
    - judge FAIL or app crash/blank: block publish visibly (result
      no longer "built, ready to publish"); nothing is published.
      There is no auto-repair round for APK visual defects any more:
      the emulator no longer runs during the bees (it starved the
      programmer), so a visual failure fails the build and the issue
      is rerun for a fresh build.
    - emulator skip / judge 503: publish marked UNJUDGED, visible
      reason. Mechanical gates already passed in the build job.
    - verdict missing while the build left judge pending: visible
      unjudged skip, never a silent judged pass.
    Web builds and already-failed builds are untouched.
    """
    if status.get("type") != "android-apk":
        return status
    if status.get("result") != "built, ready to publish":
        return status
    if verdict is None:
        if (status.get("judge", "") or "").startswith("pending-apk-qa"):
            detail = ("APK emulator QA verdict missing (apk-qa job "
                      "skipped, failed, or artifact missing)")
            status["apk_visual_qa"] = f"skipped: {detail}"
            status["judge"] = f"unjudged: {detail}"
            print(f"publish: {detail}; publishing UNJUDGED")
        return status
    status["apk_visual_qa"] = verdict.get("apk_visual_qa", "")
    status["judge"] = verdict.get("judge", "")
    if verdict.get("failure"):
        status["failure"] = verdict["failure"]
    qa_status = verdict.get("qa_status", "")
    # Strict verdict parsing, defense in depth: a verdict file
    # claiming judged PASS with an empty/malformed judge text is
    # unjudged, never a judged pass.
    if verdict.get("judged") and qa_status == "pass" and \
            judge_verdict(status) != "pass":
        detail = ("APK visual judge verdict was empty or "
                  "malformed (no exact PASS first line)")
        status["apk_visual_qa"] = f"skipped: {detail}"
        status["judge"] = f"unjudged: {detail}"
        print(f"publish: {detail}; publishing UNJUDGED")
        return status
    if qa_status in ("fail", "crash"):
        status["result"] = (
            f"apk visual QA {qa_status}: "
            + (verdict.get("judge", "") or verdict.get("apk_visual_qa", ""))[:600])
        if status.get("bees", {}).get("critic"):
            status["bees"]["critic"]["state"] = "failed"
        print(f"publish: APK visual QA {qa_status}; NOT publishing")
    elif verdict.get("judged"):
        print("publish: APK visual judge PASS; publishing judged")
    else:
        print("publish: APK visual QA skipped/unjudged; "
              "publishing UNJUDGED")
    return status


def judge_verdict(status):
    """Strict: only an exact PASS/FAIL first line counts."""
    for line in (status.get("judge", "") or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.fullmatch(r"(PASS|FAIL)(?:\s*[:\-]\s*.*)?", line, re.I)
        return m.group(1).lower() if m else "unjudged"
    return "unjudged"

def is_unjudged(status):
    """Visual judge did not produce a strict PASS/FAIL (NVIDIA 503,
    emulator QA skipped, empty/malformed reply, no screenshot):
    publish is allowed only clearly marked UNJUDGED. A strict FAIL
    is judged-bad and blocks publish separately."""
    return judge_verdict(status) == "unjudged"

def _failure(status, category, stage, detail, retryable=False):
    status["failure"] = {"category": category, "stage": stage,
                         "detail": str(detail)[:600]
                         or "unknown failure",
                         "retryable": bool(retryable)}
    print(f"publish failure taxonomy: category={category} "
          f"stage={stage}: {str(detail)[:300]}")

def main():
    pat = os.environ.get("BEEHIVE_GITHUB_TOKEN", "")
    gh = os.environ.get("GITHUB_TOKEN", "")
    issue = os.environ.get("ISSUE_NUMBER", "")
    try:
        status = json.loads((OUT / "status.json").read_text())
    except Exception as e:
        status = {"destination": "new:unknown", "type": "web",
                  "bees": {},
                  "result": f"build job produced no status.json ({e})"}
        _failure(status, "infra", "publish",
                 f"build job produced no readable status.json: {e}",
                 retryable=True)
    # Emulator QA ran in its own job after the build; merge its
    # verdict before deciding judged/unjudged/blocked. No model
    # calls here: the verdict file is all publish reads.
    status = apply_qa_verdict(status, find_qa_verdict())
    unjudged = is_unjudged(status)
    verdict = judge_verdict(status)
    lines = [f"## Beehive report for issue #{issue}", ""]
    for bee in ("designer", "engineer", "programmer", "critic"):
        b = status.get("bees", {}).get(bee, {"state": "unknown"})
        lines.append(f"- **{bee} bee**: {b['state']} ({b.get('seconds', 0)}s)")
        if b.get("thinking"):
            lines.append(f"  - thinking excerpt: {b['thinking'][:600]}")
    if status.get("fallbacks"):
        lines.append("- model fallbacks (visible): "
                     + "; ".join(status["fallbacks"]))
    if status.get("genre"):
        lines.append(f"- genre-pack: {status['genre']}")
    acc = status.get("acceptance") or {}
    if acc.get("count"):
        lines.append(f"- sealed acceptance: {acc['count']} "
                     f"scenario(s) executed by the critic, never "
                     f"shown to the programmer")
    if status.get("repair_rounds"):
        lines.append(f"- repair rounds: {status['repair_rounds']}")
    rate = status.get("rate") or {}
    if rate.get("requests_total"):
        lines.append(
            f"- NVIDIA requests: {rate['requests_total']} "
            f"(peak {rate.get('peak_per_minute', 0)}/min, queued "
            f"wait {rate.get('queued_wait_s', 0)}s; limit "
            f"{rate.get('limit_per_minute', 40)}/min, queued "
            f"never dropped)")
    bee_secs = {b: (status.get("bees", {}).get(b) or {}).get(
        "seconds", 0) for b in
        ("designer", "engineer", "programmer", "critic")}
    if any(bee_secs.values()):
        lines.append("- bee seconds: " + ", ".join(
            f"{b} {bee_secs[b]}" for b in bee_secs))
    if status.get("resumed_from"):
        lines.append("- resumed: " + status["resumed_from"][:300])
    if status.get("apk_visual_qa"):
        lines.append("- APK visual QA: "
                     + status["apk_visual_qa"][:400])
    if verdict == "fail":
        lines.append("- **visual judge FAIL.** "
                     + status.get("judge", "")[:600])
    elif unjudged and status.get("result") == "built, ready to publish":
        lines.append("- **visual judge did not produce a verdict: "
                     "published UNJUDGED.** Reason: "
                     + (status.get("judge", "") or "no verdict")[:400]
                     + " Mechanical gates passed; quality is not "
                       "verified.")
    elif status.get("judge"):
        lines.append("- visual judge ("
                     + status.get("judge_model", "?") + "): "
                     + status["judge"][:600])

    result_ok = status.get("result") == "built, ready to publish"
    if result_ok and verdict == "fail":
        # Defense in depth: a judged FAIL never publishes, whatever
        # the build job claimed.
        result_ok = False
        status["result"] = ("blocked: visual judge FAIL: "
                            + status.get("judge", "")[:400])
        _failure(status, "model-fixable", "publish",
                 status["result"])
    publish_error = None
    if result_ok:
        try:
            if not pat:
                raise RuntimeError(
                    "BEEHIVE_GITHUB_TOKEN secret is not set, so "
                    "the publish job cannot create/push the "
                    "target repo. Add the secret and rerun.")
            files = json.loads((OUT / "files.json").read_text())
            dest_kind, dest_name = validate_publish_target(
                status, files)
            repo = f"{ORG}/{dest_name}"
            # Registry must be readable BEFORE anything is pushed:
            # a failed read must never become an erased registry
            # or a half-published build reported as success.
            projects = get_json_file_strict(
                f"{ORG}/beehive", "projects.json", gh, [])
            if not isinstance(projects, list):
                raise RuntimeError(
                    "projects.json is not a list; refusing to "
                    "publish over it")
            if dest_kind == "new":
                code, data = api(
                    "POST", f"/orgs/{ORG}/repos", pat,
                    {"name": dest_name, "private": False,
                     "auto_init": True,
                     "description": "Built by the beehive factory"
                     + (" (unjudged)" if unjudged else "")})
                if code == 422:
                    # Already exists (rerun): verify, then upgrade
                    # in place idempotently.
                    code2, _ = api("GET", f"/repos/{repo}", pat)
                    if code2 != 200:
                        raise RuntimeError(
                            f"create repo {repo} HTTP 422 but "
                            f"repo not readable (HTTP {code2})")
                    print(f"repo {repo} already exists; upgrading "
                          f"in place")
                elif code != 201:
                    raise RuntimeError(
                        f"create repo failed HTTP {code}: "
                        f"{data.get('message') if isinstance(data, dict) else data}")
                else:
                    print(f"repo {repo} created")
            else:
                code, data = api("GET", f"/repos/{repo}", pat)
                if code != 200:
                    raise RuntimeError(
                        f"destination repo {repo} not readable "
                        f"(HTTP {code}); nothing published")
            for name, content in files.items():
                put_file(repo, name, content, pat,
                         "beehive: build from issue #" + issue)
            if status["type"] == "android-apk":
                pkg_files = apk_project_files(
                    dest_name, files["MainActivity.kt"])
                for name, content in pkg_files.items():
                    put_file(repo, name, content, pat,
                             "beehive: APK packaging from issue #"
                             + issue)
                # Remove stale MainActivity.kt copies from earlier
                # builds at other package paths; Gradle compiles
                # every source file and a stale broken copy fails
                # the APK build.
                keep = {n for n in pkg_files
                        if n.endswith("MainActivity.kt")}
                code, tree = api(
                    "GET",
                    f"/repos/{repo}/git/trees/main?recursive=1", pat)
                if code == 200:
                    for entry in tree.get("tree", []):
                        path = entry.get("path", "")
                        if path.endswith("MainActivity.kt") \
                                and path not in keep \
                                and path != "MainActivity.kt":
                            dcode, _ = api(
                                "DELETE",
                                f"/repos/{repo}/contents/{path}",
                                pat,
                                {"message": "beehive: remove stale MainActivity.kt",
                                 "branch": "main",
                                 "sha": entry.get("sha")})
                            print(f"stale {path} delete HTTP {dcode}")
                lines.append(
                    "APK packaging workflow pushed; the target repo "
                    "compiles and releases the APK asset.")
                site = f"https://github.com/{repo}"
            else:
                ok, detail = ensure_pages(repo, pat)
                lines.append("- GitHub Pages: " + detail)
                if not ok:
                    raise RuntimeError(
                        detail + "; files were pushed to "
                        + repo + " but no site is live, so this "
                        "is NOT reported as published")
                site = f"https://{ORG.lower()}.github.io/{dest_name}/"
            update_projects(
                {"name": dest_name, "site": site,
                 "repo": f"https://github.com/{repo}",
                 "unjudged": unjudged,
                 "issue": status.get("issue"),
                 "repair_rounds": status.get("repair_rounds", 0),
                 "acceptance_scenarios":
                     (status.get("acceptance") or {}).get("count", 0),
                 "nvidia_requests":
                     (status.get("rate") or {}).get(
                         "requests_total", 0)}, gh)
            lines.append(f"\nPublished: {site}\n"
                         f"Repo: https://github.com/{repo}")
            status["result"] = ("published"
                                + (" (unjudged)" if unjudged else ""))
            status["site"] = site
            status["failure"] = None
        except Exception as e:
            publish_error = e
            result_ok = False
            detail = str(e).strip() or type(e).__name__
            status["result"] = f"publish failed: {detail[:500]}"
            _failure(status, "fatal", "publish", detail)
            lines.append("\nPublish failed. Result: " + detail[:600])
    else:
        if not status.get("failure"):
            _failure(status, "model-fixable", "build",
                     status.get("result") or "build did not pass")
        lines.append("\nBuild did not pass. Nothing was published. "
                     "Result: "
                     + (status.get("result") or "unknown"))
    if status.get("failure"):
        f = status["failure"]
        lines.append(f"- failure taxonomy: category="
                     f"{f.get('category')} stage={f.get('stage')} "
                     f"retryable={f.get('retryable')}: "
                     f"{str(f.get('detail', ''))[:400]}")
    # Status + report on every path, including publish failure.
    try:
        put_file(f"{ORG}/beehive", "status.json",
                 json.dumps(status, indent=1), gh,
                 "beehive: status update")
    except Exception as e:
        print(f"status.json update failed (visible): {e}")
        result_ok = False
    code, data = api(
        "POST", f"/repos/{ORG}/beehive/issues/{issue}/comments",
        gh, {"body": "\n".join(lines)})
    print(f"issue comment HTTP {code}")
    if code not in (200, 201):
        print(f"issue comment failed HTTP {code}: "
              f"{data.get('message') if isinstance(data, dict) else data}")
        result_ok = False
    if not result_ok:
        sys.exit(1)

if __name__ == "__main__":
    main()
