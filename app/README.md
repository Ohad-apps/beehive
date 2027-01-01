# beehive Android app

Landscape-only tablet app (built for the Samsung Tab S8+) for the beehive
software factory. Yellow (#FFC400) on black / dark grey, English only,
with a light theme that keeps the black rail and deepens the yellow to
amber on warm off-white. The agents are called bees: Designer,
Engineer, Programmer, Critic.
Current version: **0.3.2** (versionCode 5), released as an `apk-*`
asset on the [releases page](https://github.com/Ohad-apps/beehive/releases).

## Layout of this folder

`app/` is the Android project root **and** the single module (there is no
nested `app/app`). Gradle files live here; sources are under
`src/main/java/com/ohadapps/beehive/`.

- `MainActivity.kt` - entry point, landscape.
- `BeehiveApp.kt` - dark/light palettes (theme-aware `Bee*` color
  tokens swapped at theme level), left rail navigation (Chat / Live /
  Projects / Settings) with animated page transitions, shared widgets
  (48dp targets, haptics, skeletons, empty states) and helpers.
- `Notify.kt` - build-finished notifications: a JobScheduler watcher
  (platform API, no WorkManager dependency) polls the watched workflow
  run about every 90 seconds and posts a notification that opens Live.
- `ChatPage.kt` - planning chat: streaming replies, Claude-style question
  cards, live plan panel, structured draft with critique + validation,
  result card with Works / Fix this / Next feature, voice input, image
  references, saved chats.
- `Plan.kt` - plan state, question/draft JSON parsing, deterministic
  issue rendering in factory format, mechanical validation. Unit-tested
  (`PlanTest`).
- `Markdown.kt` - lightweight in-app Markdown renderer (headings, bold,
  italic, code, lists); deliberately no Markwon/compose-markdown
  dependency. Streaming-safe.
- `Pages.kt` - Live, Projects and Settings pages (keys, constitution,
  lessons).
- `Api.kt` - all network access: NVIDIA chat completions (streaming SSE)
  + GitHub API, plain `HttpURLConnection` + `org.json`, coroutines for IO.
- `SecureStore.kt` - encrypted on-device storage for the two keys
  (EncryptedSharedPreferences, Android Keystore master key).
- `LocalStore.kt` - local storage for saved chats, constitution and
  per-project lesson lines.

Pinned versions: AGP 8.5.2, Kotlin 2.0.20 (with the Compose compiler
plugin), Compose BOM 2024.09.00, activity-compose 1.9.2,
security-crypto 1.1.0-alpha06, coroutines-android 1.8.1,
core-ktx 1.13.1. minSdk 26, targetSdk 34, compileSdk 34, JDK 17.
Application id: `com.ohadapps.beehive`.

## Building (CI)

**There is no Gradle wrapper jar in this repo.** Only
`gradle/wrapper/gradle-wrapper.properties` is present, pinning Gradle 8.9.
CI installs Gradle explicitly (`.github/workflows/app.yml`):

```yaml
- uses: actions/setup-java@v4
  with:
    distribution: temurin
    java-version: "17"
- uses: gradle/actions/setup-gradle@v4
  with:
    gradle-version: "8.9"
- name: Build debug APK
  run: gradle -p app assembleDebug
```

CI also runs the unit tests. The APK lands in
`app/build/outputs/apk/debug/` (debug-signed, installable directly on the
tablet) and is published as a release asset. Release signing is not
configured and minification is disabled.

## What the app does

- **Chat** - planning conversation with Nemotron 3 Ultra
  (`nvidia/nemotron-3-ultra-550b-a55b`) via
  `https://integrate.api.nvidia.com/v1/chat/completions`, streaming SSE
  with the reasoning shown in a collapsed "Thinking" block and a Stop
  button that keeps the partial reply. The user may plan in Hebrew; the
  bee answers in the user's language and the drafted issue is always
  English. Temperatures by stage: chat 0.8, draft 0.3, critique 0.1.
  429/5xx retry with backoff and a visible "waiting for quota" state;
  the chat self-limits to 20 requests/minute. Drafting uses a smaller
  budget (max_tokens 6144, reasoning 4096; critique reasoning
  1024, max_tokens 4096 - low_effort does not cap reasoning, probed),
  one retry, a 4-minute chain cap, a live stage clock, Cancel, and
  Format locally always enabled. The draft renders before the
  non-blocking critique finishes; severe critic findings auto-fix
  once, softer ones offer Fix with bee. Draft state and its coroutine
  scope live at app level, so tab/page switches never kill it, and
  errors render above the title with auto-scroll.
- **Question cards** - the bee returns up to 5 structured questions in one
  call (fenced `beehive-questions` JSON, tolerant parser, plain-text
  fallback); the app renders them one at a time: 2-4 tappable options
  with one-line consequences, recommended option marked "Bee's pick",
  free-text Other, Skip (skip records the bee's pick as an assumption).
  Answers return in one call.
- **Live plan** - split view: chat left, plan right (Plan / Draft tabs).
  Name, genre/scope, type and destination chips, repo, summary, core
  features, out-of-scope, later list, design tokens, acceptance
  criteria, assumptions and open questions fill in from plan-state JSON
  each turn and stay editable.
- **Draft issue** - structured output via `response_format: json_schema`
  (probed live on the hosted NVIDIA API; `guided_json` is rejected there
  with 400). The app renders the issue deterministically in factory
  format; Type/Destination chips in the UI win over the model.
  Mechanical validation (required fields, enums, repo-name regex,
  English only, acceptance criteria present, existing-repo check against
  the org repo list) plus one critique call with one auto-fix run before
  approval. Nothing is sent until the user approves; sending POSTs to
  `https://api.github.com/repos/Ohad-apps/beehive/issues` with the saved
  GitHub token, inside the app.
- **Result card** - after sending, the chat polls run/status every 15
  seconds and shows verdict and links with **Works / Fix this / Next
  feature**. Fix drafts a focused issue to the same repo with a
  must-not-break list from the acceptance criteria. Next feature seeds a
  new chat with project context.
- **Voice** - Android `RecognizerIntent` with `he-IL` (the tablet's
  built-in recognizer, usually Google's), `RECORD_AUDIO` permission flow.
  Fills the input field; never auto-sends.
- **Image references** - attach a screenshot or sketch, pick a focus
  (Layout / Colors / Typography / All); Nemotron 3.5 Super VL returns a
  structured description injected into the plan. Screening 503s surface
  as a visible error, never silently.
- **Saved chats** - auto title + status (draft / building / live /
  failed); reopening shows where you left off and two continuation
  suggestions. One distilled lesson line per project, editable/deletable,
  feeds the next planning session only, never the builder.
- **Live** - polls every 15 seconds: latest workflow run and
  `status.json`. Shows the four bees with state, elapsed time and
  thinking excerpts, plus result links. **Stop** (with confirmation)
  cancels the run; **Rerun** re-runs it via the GitHub API. Note:
  GitHub rerun reuses the original commit; after a platform fix, close
  and reopen the issue for a fresh run on new code.
- **Projects** - lists `projects.json`: name, site/APK link, repo link,
  yellow UNJUDGED badge when marked, lesson line.
- **Appearance** - System / Light / Dark in Settings, persisted in
  `LocalStore`; System follows the tablet. The left rail stays black
  with bright yellow in both themes.
- **Build notifications** - on/off plus the Android 13+
  `POST_NOTIFICATIONS` permission flow in Settings. Sending an issue
  or viewing an active run starts a watch; a persisted JobScheduler
  job polls the run (by id once known; before that it adopts the next
  factory run) and notifies on completion/failure, opening Live on
  tap. Limits: polling not push, Doze/battery saver can delay it,
  3-hour cap, needs the saved GitHub token, force-stop cancels it
  until the app is reopened. Long-press shortcuts: New chat, Live.
  No home-screen widget yet.
- **Settings** - NVIDIA API key and GitHub token, stored encrypted on the
  device only, masked, save + delete per key; the editable
  **constitution** (standing preferences injected into the planning bee
  and every issue) with a reset button; lesson lines. Keys are never
  logged and are sent only as Authorization headers to NVIDIA / GitHub.
  Recommended GitHub token: fine-grained, scoped to
  `Ohad-apps/beehive`, Issues + Actions read/write, short expiry.

## Data files the app reads

`status.json` and `projects.json` from the repo root on `main`, as
written by the factory (`scripts/factory.py`, `scripts/publish.py`).
A missing file (404) is shown as "not published yet", not as an error.

## Notes / risks

- `low_effort` / `thinking_token_budget` are accepted by the hosted
  NVIDIA API but showed no measurable reasoning-token change in probes;
  they are sent anyway, effect unknown.
- Hebrew is not among Nemotron 3 Ultra's officially supported languages;
  it works in practice, quality not guaranteed.
- Voice recognition quality depends on the tablet's recognizer; unproven
  on the real Tab S8+ until tested there.
- `security-crypto:1.1.0-alpha06` marks EncryptedSharedPreferences as
  deprecated in favor of newer storage APIs; it still works and keeps keys
  Keystore-backed. Revisit if it is removed in a future version.
