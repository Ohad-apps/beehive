#!/usr/bin/env python3
"""Publish job: the only job with GitHub tokens. No model calls, and
generated code is pushed as text, never executed here.
BEEHIVE_GITHUB_TOKEN (PAT secret) creates/pushes target repos;
GITHUB_TOKEN (workflow token) updates beehive status/projects and
comments on the issue."""
import base64, json, os, re, sys, urllib.request, urllib.error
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

def put_file(repo, path, content, token, message):
    for attempt in range(4):
        status, existing = api("GET", f"/repos/{repo}/contents/{path}?ref=main", token)
        body = {"message": message, "branch": "main",
                "content": base64.b64encode(content.encode()).decode()}
        if status == 200 and isinstance(existing, dict) and existing.get("sha"):
            body["sha"] = existing["sha"]
        status, data = api("PUT", f"/repos/{repo}/contents/{path}", token, body)
        if status in (200, 201):
            print(f"pushed {path} -> {repo}")
            return
        if status in (409, 422) and attempt < 3:
            print(f"push {path} conflict HTTP {status}, retrying with fresh sha")
            continue
        raise RuntimeError(f"push {path} to {repo} failed HTTP {status}: {data.get('message')}")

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
    qa_status = verdict.get("qa_status", "")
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


def is_unjudged(status):
    """Visual judge did not run (NVIDIA 503, emulator QA skipped, no
    screenshot): publish is allowed only clearly marked UNJUDGED."""
    judge = status.get("judge", "") or ""
    return judge.startswith(("unjudged", "skipped-503-unjudged"))

def main():
    pat = os.environ.get("BEEHIVE_GITHUB_TOKEN", "")
    gh = os.environ.get("GITHUB_TOKEN", "")
    issue = os.environ.get("ISSUE_NUMBER", "")
    try:
        status = json.loads((OUT / "status.json").read_text())
    except Exception as e:
        status = {"destination": "new:unknown", "type": "web", "bees": {},
                  "result": f"build job produced no status.json ({e})"}
    dest_kind, dest_name = status["destination"].split(":", 1)
    repo = f"{ORG}/{dest_name}"
    # Emulator QA ran in its own job after the build; merge its
    # verdict before deciding judged/unjudged/blocked. No model
    # calls here: the verdict file is all publish reads.
    status = apply_qa_verdict(status, find_qa_verdict())
    unjudged = is_unjudged(status)
    lines = [f"## Beehive report for issue #{issue}", ""]
    for bee in ("designer", "engineer", "programmer", "critic"):
        b = status.get("bees", {}).get(bee, {"state": "unknown"})
        lines.append(f"- **{bee} bee**: {b['state']} ({b.get('seconds', 0)}s)")
        if b.get("thinking"):
            lines.append(f"  - thinking excerpt: {b['thinking'][:600]}")
    if status.get("fallbacks"):
        lines.append("- model fallbacks (visible): " + "; ".join(status["fallbacks"]))
    if status.get("genre"):
        lines.append(f"- genre-pack: {status['genre']}")
    if status.get("apk_visual_qa"):
        lines.append("- APK visual QA: " + status["apk_visual_qa"][:400])
    if unjudged:
        lines.append("- **visual judge did not run: published UNJUDGED.** "
                     "Reason: " + status.get("judge", "")[:400] +
                     " Mechanical gates passed; quality is not verified.")
    elif status.get("judge"):
        lines.append("- visual judge (" + status.get("judge_model", "?") +
                     "): " + status["judge"][:600])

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
            if status["type"] == "android-apk" and "MainActivity.kt" in files:
                pkg_files = apk_project_files(dest_name, files["MainActivity.kt"])
                for name, content in pkg_files.items():
                    put_file(repo, name, content, pat, "beehive: APK packaging from issue #" + issue)
                # Remove stale MainActivity.kt copies from earlier builds at
                # other package paths; Gradle compiles every source file and
                # a stale broken copy fails the APK build.
                keep = {n for n in pkg_files if n.endswith("MainActivity.kt")}
                code, tree = api("GET", f"/repos/{repo}/git/trees/main?recursive=1", pat)
                if code == 200:
                    for entry in tree.get("tree", []):
                        path = entry.get("path", "")
                        if path.endswith("MainActivity.kt") and path not in keep and path != "MainActivity.kt":
                            dcode, ddata = api("DELETE", f"/repos/{repo}/contents/{path}", pat,
                                               {"message": "beehive: remove stale MainActivity.kt",
                                                "branch": "main", "sha": entry.get("sha")})
                            print(f"stale {path} delete HTTP {dcode}")
                lines.append("APK packaging workflow pushed; the target repo "
                             "compiles and releases the APK asset.")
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
