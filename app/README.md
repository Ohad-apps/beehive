# beehive Android app

Landscape-only tablet app (built for the Samsung Tab S8+) for the beehive
software factory. Yellow (#FFC400) on black / dark grey, English only.
The agents are called bees: Designer, Engineer, Programmer, Critic.

## Layout of this folder

`app/` is the Android project root **and** the single module (there is no
nested `app/app`). Gradle files live here; sources are under
`src/main/java/com/ohadapps/beehive/`.

- `MainActivity.kt` - entry point, landscape, edge-to-edge not used.
- `BeehiveApp.kt` - theme, left rail navigation (Chat / Live / Projects /
  Settings), shared widgets and helpers.
- `ChatPage.kt` - planning-mode chat with the planning bee, plus the
  editable issue-draft panel.
- `Pages.kt` - Live, Projects and Settings pages.
- `Api.kt` - all network access: NVIDIA chat completions + GitHub API,
  plain `HttpURLConnection` + `org.json`, coroutines for IO.
- `SecureStore.kt` - encrypted on-device storage for the two keys
  (EncryptedSharedPreferences, Android Keystore master key).

Pinned versions: AGP 8.5.2, Kotlin 2.0.20 (with the Compose compiler
plugin), Compose BOM 2024.09.00, activity-compose 1.9.2,
security-crypto 1.1.0-alpha06, coroutines-android 1.8.1,
core-ktx 1.13.1. minSdk 26, targetSdk 34, compileSdk 34, JDK 17.
Application id: `com.ohadapps.beehive`.

## Building (CI)

**There is no Gradle wrapper jar in this repo.** It could not be generated
on the authoring machine (no Java, no Gradle installed). Only
`gradle/wrapper/gradle-wrapper.properties` is present, pinning Gradle 8.9.

CI should therefore install Gradle explicitly, for example:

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

The APK lands in `app/build/outputs/apk/debug/` (debug-signed, installable
directly on the tablet). For a release build use `assembleRelease`; release
signing is not configured yet and minification is disabled.

To generate the real wrapper later (once, with Gradle 8.9 + JDK 17):

```sh
cd app && gradle wrapper --gradle-version 8.9
```

then commit `gradlew`, `gradlew.bat` and `gradle/wrapper/gradle-wrapper.jar`.

## What the app does

- **Chat** - planning-mode conversation with Nemotron 3 Ultra
  (`nvidia/nemotron-3-ultra-550b-a55b`) via
  `https://integrate.api.nvidia.com/v1/chat/completions`, high thinking
  (`chat_template_kwargs.enable_thinking` + `reasoning_budget: 8192`,
  `max_tokens: 16384`, non-streaming with a loading/elapsed state and a
  Cancel button). If the response carries `reasoning_content`, it is shown
  as a collapsible "Thinking summary", capped at 3000 characters.
  New chat clears the conversation.
- **Draft issue** - choose Type (Web / Android APK; APK only when the user
  picks it), Destination (new / existing repo) and repo name, then either
  "Generate with bee" (the model writes the issue from the conversation)
  or "Format locally" (template built on-device). The draft is fully
  editable and normalized to the exact format:

  ```
  Title: [beehive] <name>
  Body:
  Type: web            (or Type: android-apk)
  Destination: new:<repo-name>   (or existing:<repo-name>)

  <full spec>
  ```

  Nothing is sent until the user presses **Send issue**, which validates
  the exact Type/Destination lines and POSTs to
  `https://api.github.com/repos/Ohad-apps/beehive/issues` with the saved
  GitHub token. The created issue number and link are shown; errors are
  shown verbatim.
- **Live** - polls every 15 seconds: latest workflow run from
  `GET /repos/Ohad-apps/beehive/actions/runs?per_page=1` and `status.json`
  from the repo root on `main` (raw). Shows the four bees with state,
  elapsed time, detail and a collapsible thinking-log excerpt, plus result
  links. **Stop** (with confirmation) cancels the run and **Rerun**
  re-runs it via the GitHub API with the saved token.
- **Projects** - lists `projects.json` from the repo root on `main`:
  name, site link, repo link, and a yellow UNJUDGED badge when marked.
- **Settings** - NVIDIA API key and GitHub token, stored encrypted on the
  device only, masked display (last 4 characters), save + delete per key.
  Keys are never logged and are sent only as Authorization headers to
  NVIDIA / GitHub. Recommended GitHub token: fine-grained, scoped to
  `Ohad-apps/beehive`, Issues + Actions read/write.

## Data files the app reads

`status.json` as written by `scripts/factory.py` (repo root, `main` branch):

```json
{
  "issue": 12, "title": "[beehive] my-app", "type": "web",
  "destination": "new:my-app",
  "bees": {
    "designer": {"state": "working", "seconds": 42.0, "thinking": "excerpt..."},
    "engineer": {"state": "waiting", "seconds": 0, "thinking": ""},
    "programmer": {"state": "waiting", "seconds": 0, "thinking": ""},
    "critic": {"state": "waiting", "seconds": 0, "thinking": ""}
  },
  "result": "published", "judge": "PASS ...", "fallbacks": [],
  "started": 1767000000, "site": "https://ohad-apps.github.io/my-app/"
}
```

Live shows the title, result, critic verdict, any fallbacks (in red), each
bee's state / seconds / thinking excerpt / error, and site + issue links.
The parser also tolerates a `bees` array and a few field-name variants.
A missing file (404) is shown as "not published yet", not as an error.

Canonical `projects.json`:

```json
[
  {"name": "my-app", "site": "https://example.github.io/my-app/",
   "repo": "https://github.com/Ohad-apps/my-app", "unjudged": false}
]
```

An object with a `projects` array, and field variants such as `site_url` /
`repo_url` / `judged: false`, are also accepted.

## Notes / risks

- The app was written without a local compile (no Java on the authoring
  machine), using conservative, pinned APIs. First CI build is the real
  compile check.
- Chat is non-streaming: with an 8192 reasoning budget a reply can take a
  while; the UI shows elapsed time and Cancel discards the reply (the
  underlying HTTP request may still finish in the background).
- `security-crypto:1.1.0-alpha06` marks EncryptedSharedPreferences as
  deprecated in favor of newer storage APIs; it still works and keeps keys
  Keystore-backed. Revisit if it is removed in a future version.
