# Beehive

A bee-powered software factory plus a landscape tablet app. English only.

## How it works

1. In the app, plan with the planning chat (Nemotron 3 Ultra, high thinking).
2. Tap **Draft issue**, edit the draft, approve. The app opens a
   `[beehive]` issue in this repo.
3. The factory runs in GitHub Actions:
   - **Designer bee** (Ultra, high thinking, max token budget) writes a
     design spec.
   - **Engineer bee** (Ultra, high thinking, max tokens) turns it into a
     practical build plan.
   - **Programmer bee** (OpenCode, Ultra, high thinking) builds the app
     in an isolated workspace.
   - **Critic bee** runs mechanical gates (syntax, undefined functions,
     duplicate ids, Playwright screenshot + click test + overlap/layout
     checks), then a visual judge (Nemotron 3.5 Super VL, because Ultra
     is text-only) against the design spec. One focused repair round.
4. The publish job creates or updates the target repo, enables GitHub
   Pages, and comments the result on the issue.

If a model output truncates, the bee continues from where it stopped
(continuation calls) instead of restarting. The programmer repair round
resumes the same OpenCode session. Thinking is logged visibly: capped
excerpts in the run log, `status.json`, the issue report and the app
Live page. Thinking counts as alive for the silence watchdog.

Destination is a new named repo (`Destination: new:<name>`, created under
Ohad-apps, built into its root, Pages enabled) or an existing repo root
(`Destination: existing:<name>`). No folder option. APK output only when
the issue explicitly says `Type: android-apk`.

Visual judge policy: if the judge returns 503, the build publishes anyway,
clearly marked **unjudged** in the issue, status and Projects. Mechanical
gates are always mandatory. An unjudged publish is not a quality signal.

No lessons are injected into any bee. Model failure falls back visibly to
Nemotron 3.5 Super VL; quality failure never triggers fallback.

## Security model

- Only issues authored by `ohadiyy` with a `[beehive]` title trigger a build.
- The build job has only the NVIDIA key. The programmer bee runs in an
  isolated workspace with a scrubbed environment: no GitHub token, edits
  only the app files, no web access.
- Only the publish job holds GitHub tokens. It makes no model calls and
  pushes generated code as text; generated code never runs with secrets.
- `BEEHIVE_GITHUB_TOKEN` is a repository secret used to create and push
  target repos. The workflow token only updates this repo's
  status/projects and comments on issues.
- In the app, the NVIDIA key and GitHub token live only in Android
  Keystore-backed encrypted storage. They are never logged, never put in
  issues, and sent only to the NVIDIA and GitHub APIs. Settings explains
  the recommended token: fine-grained, beehive repo only, Issues and
  Actions read/write, short expiry.
- No secrets appear in status files or issue comments.

## App

`app/` is the Android app (Kotlin/Compose, landscape, yellow/black/grey)
for the Samsung Tab S8+. CI builds the APK and publishes it as a release
asset. First use: open Settings, paste the NVIDIA API key and a GitHub
token, then plan in Chat.

## Issue format

Title: `[beehive] <name>`

Body must contain:

```
Type: web
Destination: new:<repo-name>
```

then the full product spec.
