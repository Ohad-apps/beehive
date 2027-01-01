# 🐝 Beehive

A bee-powered software factory with a landscape tablet app. You plan in a
chat on your tablet, approve a drafted GitHub issue, and a hive of AI
agents ("bees") designs, engineers, programs and criticizes the app in
GitHub Actions, then publishes it to its own repo with GitHub Pages.

English only, everywhere: app, repo and agents.

**Current version: 0.4.0** —
[download beehive.apk (apk-37)](https://github.com/Ohad-apps/beehive/releases/download/apk-37/beehive.apk)

## Screenshots

| Home | Chat |
| --- | --- |
| ![Home](docs/screenshots/00-home.png) | ![Chat](docs/screenshots/01-chat.png) |

| Live | Projects |
| --- | --- |
| ![Live](docs/screenshots/02-live.png) | ![Projects](docs/screenshots/03-projects.png) |

| Settings | Draft stage clock |
| --- | --- |
| ![Settings](docs/screenshots/04-settings.png) | ![Draft stage](docs/screenshots/05-draft-stage.png) |

| Draft error above the title | |
| --- | --- |
| ![Draft error](docs/screenshots/06-draft-error.png) | |

## The hive

Every build runs through four bees, all on Nemotron 3 Ultra with high
thinking and maximum token budgets. If a bee runs out of tokens
mid-output, it continues from where it stopped instead of restarting.
Each bee's thinking is logged visibly, so you can watch it work.

1. **Designer bee** turns your issue into a design spec: layout, visual
   language, screens, interactions.
2. **Engineer bee** turns the design into a practical build plan: files,
   structure, implementation steps, acceptance checks.
3. **Programmer bee** builds it inside [OpenCode](https://opencode.ai),
   isolated, with no GitHub token.
4. **Critic bee** runs mechanical gates (syntax, undefined functions,
   duplicate ids, overlap/layout) plus universal Playwright QA:
   layer 1 invariants (console/page errors, NaN/undefined text, zero
   interactions fails, every visible button must respond, frozen
   screen), layer 2 life simulation (5s neutral play; a game must not
   be over within 2s and score/distance/timer must advance, read from
   the builder's `window.__appState` contract), layer 3 spec scenarios
   the engineer writes per acceptance criterion (structured steps,
   locators validated pre-run), layers 4-6 exploration/fuzz/perf as
   warnings, trace+video saved on failure. Then a visual judge (Nemotron 3.5 Super VL, because Ultra is
   text-only) compares the result against the design spec. One focused
   repair round, resuming the same OpenCode session. For
   `Type: android-apk` builds the critic also compile-checks the code
   with the exact packaging template before publishing, feeding
   compiler errors back for repair (up to 12 rounds); a web build
   never runs the Android compiler.

Then the publish job creates or updates the target repo, enables GitHub
Pages, and comments the result on the issue.

## Free live-data APIs

The bees know a catalog of **169 verified free no-key APIs**
(`scripts/free_apis.json`, 158 CORS-ok for web, the rest APK-only).
The planning bee offers them when an idea needs live data; designer,
engineer and programmer may only use catalog endpoints (never
invented, never a key, web = CORS-ok only) with loading and visible
error fallback. The critic gate flags unknown hosts, CDNs,
key-requiring APIs and fetch without error handling.

## Features

- **Planning chat** on the tablet, talking directly to Nemotron 3 Ultra
  with streaming replies. Plan in any language; the drafted issue is
  always in English. The planning bee asks Claude-style question cards
  (one at a time, tappable options, a marked bee's pick, free-text
  Other, Skip, and Back to change an earlier answer) instead of a form,
  with a hard budget of 5 questions per round and only about decisions
  that change the build. Switching pages never cancels a reply. A
  deterministic rolling memory written by the app (what was asked,
  answered, rejected and left open) is sent every turn, so the bee
  remembers decisions past the history cap and across chat reopens.
- **Live plan** panel beside the chat: name, type, destination, core
  features, out-of-scope, later list, design tokens, acceptance criteria
  and assumptions fill in as you talk and stay editable. The draft is
  approval of the visible plan.
- **Structured draft issue**: the bee returns a schema-validated spec
  (requirements with explicit never-rules and exact numbers,
  Given/When/Then acceptance criteria, out-of-scope, assumptions).
  The draft appears as soon as it is written, with a live stage clock
  (Writing draft / Critic checking / Auto-fixing), a Cancel button, and
  Format locally always available as an instant escape hatch; errors
  render above the title, never below the fold. A non-blocking critic
  pass then checks it against the conversation (severe issues auto-fix
  once, softer gaps wait for your Fix with bee tap), and mechanical
  validation (enums, repo name, English only, existing-repo check) runs
  before sending. The whole chain caps at 4 minutes with a visible
  error, and switching tabs never kills a draft in progress. Type and destination are your chips; the
  model only suggests. Nothing is sent until you approve, and sending
  happens inside the app, no GitHub app needed.
- **Result card in the chat** after sending: build status, critic
  verdict, links, and Works / Fix this / Next feature. Fix drafts a
  focused issue to the same repo with a must-not-break list.
- **Constitution** in Settings: standing preferences injected into the
  planning bee and every issue. Saved chats with status, one distilled
  lesson line per project feeding the next planning session.
- Voice input (Hebrew or English) and image references: attach a
  screenshot or sketch and the vision model extracts layout, colors and
  typography into the plan. Image screening outages surface visibly.
- **Live page**: watch each bee's state, elapsed time and thinking
  excerpts, with Stop / Rerun.
- **Light and dark themes**: follows the tablet by default, with a
  System / Light / Dark choice in Settings. Light mode keeps the
  black rail and yellow identity on a warm off-white hive (the yellow
  deepens to amber so text stays readable).
- **Build-finished notifications**: when you send an issue or watch a
  running build, the app polls in the background (about every 90
  seconds) and notifies you when the build finishes or fails; tapping
  opens Live. Turn it on/off and grant the notification permission in
  Settings. Honest limits: this is polling, not push, so Android
  battery saving can delay it by minutes; watching stops after 3
  hours, needs the GitHub token saved in the app, and force-stopping
  the app cancels the watcher until you open it again.
- **Dark-first redesign (v0.4.0)**: black stage, yellow accent, intent
  home ("What should we build?"), starter cards that fill the composer,
  one floating pill composer with a unified + menu (attach, voice,
  actions), send becomes Stop while streaming, chat history drawer with
  search, recent projects with status chips. Light/System themes remain.
- **Polish**: animated page transitions and question cards, haptics on
  key actions, loading skeletons and empty states on Live/Projects,
  48dp touch targets with screen-reader labels, and long-press app
  shortcuts (New chat, Live). No home-screen widget yet.
- **Projects page**: everything the hive published, with clear
  **UNJUDGED** badges when the visual judge could not run.
- **New repo as a first-class destination**: name it in the draft, the
  factory checks availability, creates it, builds into its root and
  enables Pages.
- Visible failures, no silent fallbacks. Model failure falls back
  visibly to Nemotron 3.5 Super VL; quality failure never does.

## Get the app

Download **beehive.apk v0.4.0** directly:
[apk-37/beehive.apk](https://github.com/Ohad-apps/beehive/releases/download/apk-37/beehive.apk)
(browse [all releases](https://github.com/Ohad-apps/beehive/releases))
and install it on an Android tablet. Beehive is landscape-only and
designed for the Samsung Tab S8+, but any Android tablet should work.

## Setup

You need two keys, entered once in the app's Settings page:

1. **NVIDIA API key** for the planning chat. Get one at
   [build.nvidia.com](https://build.nvidia.com). The factory itself uses
   the `NVIDIA_API_KEY` secret of your GitHub organization or repo.
2. **GitHub token** so the app can open issues and watch runs. Use a
   fine-grained personal access token scoped to this repo only, with
   **Issues: read/write** and **Actions: read/write**, and a short
   expiry.

One more secret, set once in this repo under
**Settings → Secrets and variables → Actions**:

3. **`BEEHIVE_GITHUB_TOKEN`**: a token that can create repositories and
   push contents/Pages under your account or organization. Only the
   publish job uses it. Without it, builds run and report, but
   publishing stops with a clear message.

## How to use

1. Open **Chat** and describe what you want to build (type, dictate in
   Hebrew or English, or attach a reference image). Answer the planning
   bee's question cards, or skip them and let it assume. Watch the
   **Live plan** panel fill in beside the chat and edit anything there.
2. Tap **Draft issue**. The bee returns a structured spec with
   acceptance criteria, shown immediately with a live stage clock while
   the critic checks it in the background. Check the type and
   destination chips, edit, then
   approve. The app opens a `[beehive]` issue here. Nothing is ever
   sent without your explicit approval.
3. Watch the bees on the **Live** page, or stay in the chat: a result
   card appears there when the build finishes, with the critic verdict
   and links. You can also leave the app: with build notifications on
   (Settings), it tells you when the build finishes or fails, and
   tapping the notification opens Live. Stop or rerun from Live. Note: GitHub's rerun reuses the
   original commit, so after a platform fix, close and reopen the
   issue to start a fresh run on the new code.
4. From the result card, tap **Works**, **Fix this** (drafts a focused
   fix issue to the same repo) or **Next feature**. The project also
   appears under **Projects** with links to its repo, live site or APK.

Issue format, if you prefer writing one by hand:

```text
Title: [beehive] <name>

Type: web
Destination: new:<repo-name>

<full product spec>
```

`Destination: existing:<repo-name>` builds into an existing repo root.
There is no folder option. APK output only when the issue explicitly
says `Type: android-apk`.

## Self-host your own beehive

Beehive is free to use, copy and modify under the MIT license (keep the
credit). To run your own hive:

1. **Fork this repo, or use it as a template** ("Use this template" if
   shown, otherwise Fork). A fork/template copy gets the **code only**:
   no secrets, no API keys, no tokens and no quota are ever copied.
   Everything below is yours to create.
2. **Point it at yourself.** Search the repo for `Ohad-apps` and
   `ohadiyy` and replace them with your own organization/account and
   GitHub login. The important spots: `REPO` in
   `app/src/main/java/com/ohadapps/beehive/Api.kt` (which repo the app
   talks to) and the author gate in `.github/workflows/factory.yml`
   (only your issues may trigger builds and spend your quota).
3. **Enable Actions** in your repo (Actions tab), and make sure GitHub
   Pages is available on your account/organization for published apps.
4. **Add your own secrets** under Settings -> Secrets and variables ->
   Actions (or as organization secrets):
   - `NVIDIA_API_KEY`: your NVIDIA key, used by every bee.
   - `BEEHIVE_GITHUB_TOKEN`: a token that can create repositories and
     push contents/Pages under your account/organization. Only the
     publish job uses it.
5. **Build the app.** Pushing to `main` runs the app workflow, which
   publishes `beehive.apk` as a release asset in your repo. Install it
   on your tablet. (The APK from this repo points at this repo, so
   self-hosters should build their own after step 2.)
6. **Enter your keys in the app Settings**: your NVIDIA API key for
   the planning chat, and a fine-grained GitHub token scoped to your
   beehive repo only, Issues + Actions read/write, short expiry.
7. Plan something in Chat, approve the drafted issue, and watch the
   bees on the Live page.

Your keys, your quota, your repos: a self-hosted hive never touches
the original author's accounts.

## Security model, honestly

- Keys in the app live only in Android Keystore-backed encrypted
  storage, are masked in the UI, can be deleted in Settings, and are
  sent only to the NVIDIA and GitHub APIs. They never appear in issues,
  logs or status files.
- Only issues authored by the repo owner (`ohadiyy` here; change the
  gate if you fork) with a `[beehive]` title trigger a build. Strangers
  cannot spend your quota.
- The programmer bee runs isolated with a scrubbed environment: NVIDIA
  key only, **no GitHub token**, edits only the app files, no web
  access. Generated code never runs with secrets.
- Only the publish job holds GitHub tokens, and it makes no model
  calls; it pushes generated code as text.
- **Limits**: `BEEHIVE_GITHUB_TOKEN` is powerful by necessity, because
  creating repos is powerful. Scope it to the smallest account or
  organization you can, give it a short expiry, and rotate it. The
  app's token is narrower (one repo, Issues + Actions) but still treat
  your tablet as holding real credentials. This is a personal factory,
  not a hardened multi-tenant service.

## Requirements and limits

- An NVIDIA API key with access to Nemotron 3 Ultra and Nemotron 3.5
  Super VL. Builds consume your NVIDIA quota; token budgets are set to
  maximum on purpose.
- A GitHub account or organization where Actions and Pages are enabled.
- If NVIDIA's image safety screening is down, the visual judge returns
  503. The build then publishes anyway, clearly marked **unjudged** in
  the issue, status and Projects. Mechanical gates are always
  mandatory. An unjudged publish is not a quality signal.
- No lessons are injected into any bee; the issue spec is the plan.
  The one distilled lesson line per project feeds only the next
  planning chat, never the builder.
- Hebrew is not among Nemotron 3 Ultra's officially supported
  languages. Planning in Hebrew works in practice, but quality is not
  guaranteed; the drafted issue is always English.
- Voice input uses the tablet's built-in Android speech recognizer
  (usually Google's); recognition quality depends on the device.
- The image-reference path uses Nemotron 3.5 Super VL and can hit the
  same image-screening 503 as the visual judge; the error is shown in
  the chat, never swallowed.
- NVIDIA requests are rate-limited to 40/minute across the whole run
  (every bee, retry, continuation and judge call shares one limiter;
  the app chat self-limits to 20/minute). When the window is full,
  requests queue and wait for the next minute: nothing is dropped,
  skipped or economized to fit the rate. Peak rate is logged in
  `status.json`.

## License

MIT. Free to use, copy, modify and publish, including commercially,
as long as the copyright and permission notice stay in the copies.
See [LICENSE](LICENSE). Credit: Ohad (Ohad-apps).
