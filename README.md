<div align="center">

<img src="docs/mark.png" alt="Beehive mark: a black and yellow bee made of honeycomb hexagons" width="150">

# beehive

### You bring the idea. The hive builds the app.

A bee-powered software factory with a landscape tablet app. Plan in a
chat, approve one drafted GitHub issue, and four AI bees design,
engineer, program and criticize your app in GitHub Actions — then
publish it to its own repo, with proof of what was checked.

[![Release apk-37](https://img.shields.io/badge/release-apk--37-FFD400?style=flat-square&labelColor=111111)](https://github.com/Ohad-apps/beehive/releases/tag/apk-37)
[![App v0.4.0](https://img.shields.io/badge/app-v0.4.0-FFD400?style=flat-square&labelColor=111111)](https://github.com/Ohad-apps/beehive/releases/download/apk-37/beehive.apk)
[![License: MIT](https://img.shields.io/badge/license-MIT-FFD400?style=flat-square&labelColor=111111)](LICENSE)
[![Template](https://img.shields.io/badge/template-use%20this%20hive-FFD400?style=flat-square&labelColor=111111)](https://github.com/Ohad-apps/beehive/generate)
[![Platform: Android tablet](https://img.shields.io/badge/platform-Android%20tablet-FFD400?style=flat-square&labelColor=111111)](#install)

**[Download beehive.apk — v0.4.0, apk-37](https://github.com/Ohad-apps/beehive/releases/download/apk-37/beehive.apk)**
&nbsp;·&nbsp;
[All releases](https://github.com/Ohad-apps/beehive/releases)
&nbsp;·&nbsp;
[Use this template](https://github.com/Ohad-apps/beehive/generate)

<img src="docs/hero.jpg" alt="A faceted black and yellow bee over a faint honeycomb grid on black" width="100%">

<img src="docs/screenshots/00-home.png" alt="Beehive home screen: dark, black and yellow, asking what should we build" width="100%">

</div>

| **Plan** | **Build** | **Prove** |
| --- | --- | --- |
| Chat with the planning bee. Answer question cards, watch a live plan fill in, approve a structured draft. Nothing is sent without your tap. | Designer, engineer and programmer bees turn the approved issue into a real web app or Android APK, in a new repo or an existing one. | A disagreeable critic runs sealed acceptance checks, mechanical gates and universal browser QA. Failures are named, not hidden. |

## Features

### The app

- **Dark-first, landscape-first (v0.4.0)** — black stage, yellow
  accent, an intent home ("What should we build?"), starter cards, one
  floating pill composer with a unified + menu (attach, voice,
  actions), send becomes Stop while streaming, chat history drawer
  with search, recent projects with status chips. Light and System
  themes remain.
- **Planning chat** talking directly to Nemotron 3 Ultra with
  streaming replies. Plan in any language; the drafted issue is always
  in English. The planning bee asks Claude-style question cards — one
  at a time, tappable options, a marked bee's pick, free-text Other,
  Skip, and Back to change an earlier answer — with a hard budget of
  5 questions per round, only about decisions that change the build.
  Switching pages never cancels a reply.
- **A memory that does not forget its own questions.** A deterministic
  rolling summary written by the app — what was asked, answered,
  rejected and left open — is sent every turn, so decisions survive
  the history cap and chat reopens.
- **Live plan** beside the chat: name, type, destination, core
  features, out-of-scope, later list, design tokens, acceptance
  criteria and assumptions fill in as you talk and stay editable. The
  draft is approval of the visible plan, not a surprise.
- **Structured draft issue**: a schema-validated spec with explicit
  never-rules and exact numbers, Given/When/Then acceptance criteria,
  out-of-scope and assumptions. It appears as soon as it is written,
  with a live stage clock (Writing draft / Critic checking /
  Auto-fixing), a Cancel button, Format locally always available as an
  instant escape hatch, and errors rendered above the title, never
  below the fold. Type and destination are your chips; the model only
  suggests.
- **Result card in the chat**: build status, critic verdict and links,
  with Works / Fix this / Next feature. Fix drafts a focused issue to
  the same repo with a must-not-break list.
- **Live page**: each bee's state, elapsed time and thinking
  excerpts, with Stop / Rerun. **Projects page**: everything the hive
  published, with clear **UNJUDGED** badges when the visual judge
  could not run.
- **Constitution** in Settings: standing preferences injected into
  the planning bee and every issue. Saved chats with status, and one
  distilled lesson line per project feeding the next planning session.
- Voice input and image references: attach a screenshot or sketch and
  the vision model extracts layout, colors and typography into the
  plan. Image-screening outages surface visibly.
- **Build-finished notifications** by polling (about every 90
  seconds), animated transitions, haptics, loading skeletons and
  empty states, long-press shortcuts (New chat, Live).

### The factory

- **Four bees, maximum thinking.** Designer, engineer, programmer and
  critic all run on Nemotron 3 Ultra with high thinking and maximum
  token budgets. If a bee runs out of tokens mid-output, it continues
  from where it stopped instead of restarting. Thinking is logged
  visibly, so a working bee never looks stuck.
- **Sealed acceptance.** The acceptance criteria are fixed before the
  build starts and checked as written. The builder cannot move the
  goalposts to match whatever it happened to produce.
- **A disagreeable critic.** The critic's job is to find reasons not
  to publish: mechanical gates (syntax, undefined functions, duplicate
  ids, overlap/layout), universal Playwright QA, and a visual judge
  comparing the result against the design spec. One focused repair
  round, resuming the same OpenCode session.
- **Universal QA, in layers.** Layer 1 invariants: console/page
  errors, NaN/undefined text, zero interactions is a failure, every
  visible button must respond, no frozen screen. Layer 2 life
  simulation: five seconds of neutral play; a game must not be over
  within two seconds, and score, distance or timer must advance, read
  from the builder's `window.__appState` contract. Layer 3 spec
  scenarios the engineer writes per acceptance criterion. Layers 4–6
  (exploration, fuzz, performance) report as warnings, with trace and
  video saved on failure.
- **Checkpoint and resume.** Long runs checkpoint their progress, so a
  failure resumes from the last good stage instead of paying for the
  whole build again.
- **A failure taxonomy.** Every failure is classified by kind, so the
  same class of bug is fixed in the platform once — not rediscovered
  build after build. No lessons file is injected into any bee; the
  taxonomy is for the maintainers, and gates are how lessons stick.
- **Golden evals.** A frozen set of representative tasks
  (`evals/golden-tasks.json`) with success criteria fixed in advance,
  rerun after pipeline changes so quality is compared, not asserted.
- **Compile before publish, for APKs.** For `Type: android-apk`
  builds the critic compile-checks with the exact packaging template
  before publishing, feeding compiler errors back for repair (up to
  12 rounds). A web build never runs the Android compiler, and a
  website never quietly becomes an APK.
- **169 verified free APIs.** The bees know a catalog of free no-key
  APIs (`scripts/free_apis.json`, 158 CORS-ok for web, the rest
  APK-only). The planning bee offers them when an idea needs live
  data; the other bees may only use catalog endpoints — never
  invented, never a key — with loading and visible error fallback.
  The critic flags unknown hosts, CDNs, key-requiring APIs and fetch
  without error handling.
- **A rate limiter that queues, never economizes.** NVIDIA requests
  are limited to 40/minute across the whole run — every bee, retry,
  continuation and judge call shares one limiter, and the app chat
  self-limits to 20/minute. When the window is full, requests wait
  for the next minute. Nothing is dropped or skipped to fit the rate.
- **Visible failures, no silent fallbacks.** Model failure falls back
  visibly to Nemotron 3.5 Super VL; quality failure never does.

## How a build flows

```mermaid
flowchart LR
    A["You, on the tablet<br/>plan in chat"] --> B["Approve the<br/>drafted issue"]
    B --> C["Designer bee<br/>design spec"]
    C --> D["Engineer bee<br/>build plan +<br/>sealed acceptance"]
    D --> E["Programmer bee<br/>OpenCode, isolated,<br/>no GitHub token"]
    E --> F{"Disagreeable critic<br/>gates + universal QA<br/>+ visual judge"}
    F -->|"named defects"| E
    F -->|"pass, or UNJUDGED<br/>if the judge is down"| G["Publish job<br/>new or existing repo,<br/>Pages / APK release"]
    G --> H["Result card<br/>in your chat"]
```

Then the publish job creates or updates the target repo, enables
GitHub Pages for web builds, and comments the result on the issue.
A new repo is a first-class destination: name it in the draft, the
factory checks availability before spending quota, creates it, builds
into its root and enables Pages.

## Benchmarks, honestly

The factory is benchmarked with real builds, and the results are
reported as they are — including the failures.

| Benchmark | Type | Result |
| --- | --- | --- |
| [bee-unit-converter](https://github.com/Ohad-apps/bee-unit-converter) — [live site](https://ohad-apps.github.io/bee-unit-converter/) | Web | Published, **UNJUDGED** (visual judge down, see below) |
| [tap-bee-target](https://github.com/Ohad-apps/tap-bee-target) | Android APK | Published, **UNJUDGED** |
| Focus timer | Web | **Failed, honestly** — the gates caught it and it was not published as a success |

An UNJUDGED publish means the mechanical gates passed but the visual
judge could not run. It is a label, not a quality signal, and a
benchmark with a skipped judge is never counted as a pass.

## Screenshots

| Chat | Live |
| --- | --- |
| ![Chat](docs/screenshots/01-chat.png) | ![Live](docs/screenshots/02-live.png) |

| Projects | Settings |
| --- | --- |
| ![Projects](docs/screenshots/03-projects.png) | ![Settings](docs/screenshots/04-settings.png) |

## Install

Download **beehive.apk v0.4.0** directly:
[apk-37/beehive.apk](https://github.com/Ohad-apps/beehive/releases/download/apk-37/beehive.apk)
(browse [all releases](https://github.com/Ohad-apps/beehive/releases))
and install it on an Android tablet. Beehive is landscape-only and
designed for the Samsung Tab S8+, but any Android tablet should work.

### Setup

You need two keys, entered once in the app's Settings page:

1. **NVIDIA API key** for the planning chat. Get one at
   [build.nvidia.com](https://build.nvidia.com). The factory itself
   uses the `NVIDIA_API_KEY` secret of your GitHub organization or
   repo.
2. **GitHub token** so the app can open issues and watch runs. Use a
   fine-grained personal access token scoped to this repo only, with
   **Issues: read/write** and **Actions: read/write**, and a short
   expiry.

One more secret, set once in this repo under
**Settings → Secrets and variables → Actions**:

3. **`BEEHIVE_GITHUB_TOKEN`**: a token that can create repositories
   and push contents/Pages under your account or organization. Only
   the publish job uses it. Without it, builds run and report, but
   publishing stops with a clear message.

## How it works, day to day

1. Open **Chat** and describe what you want to build — type, dictate,
   or attach a reference image. Answer the planning bee's question
   cards, or skip them and let it assume. Watch the **Live plan**
   panel fill in beside the chat and edit anything there.
2. Tap **Draft issue**. The bee returns a structured spec with
   acceptance criteria, shown immediately with a live stage clock
   while the critic checks it in the background. Check the type and
   destination chips, edit, then approve. The app opens a `[beehive]`
   issue here. Nothing is ever sent without your explicit approval,
   and sending happens inside the app — no GitHub app needed.
3. Watch the bees on the **Live** page, or stay in the chat: a result
   card appears there when the build finishes, with the critic
   verdict and links. Or leave the app: with build notifications on
   (Settings), it tells you when the build finishes or fails, and
   tapping the notification opens Live. Stop or rerun from Live.
   Note: GitHub's rerun reuses the original commit, so after a
   platform fix, close and reopen the issue to start a fresh run on
   the new code.
4. From the result card, tap **Works**, **Fix this** (drafts a
   focused fix issue to the same repo) or **Next feature**. The
   project also appears under **Projects** with links to its repo,
   live site or APK.

Issue format, if you prefer writing one by hand:

```text
Title: [beehive] <name>

Type: web
Destination: new:<repo-name>

<full product spec>
```

`Destination: existing:<repo-name>` builds into an existing repo
root. There is no folder option. APK output only when the issue
explicitly says `Type: android-apk`.

## Security model, honestly

- Keys in the app live only in Android Keystore-backed encrypted
  storage, are masked in the UI, can be deleted in Settings, and are
  sent only to the NVIDIA and GitHub APIs. They never appear in
  issues, logs or status files.
- Only issues authored by the repo owner (`ohadiyy` here; change the
  gate if you fork) with a `[beehive]` title trigger a build.
  Strangers cannot spend your quota.
- The programmer bee runs isolated with a scrubbed environment:
  NVIDIA key only, **no GitHub token**, edits only the app files, no
  web access. Generated code never runs with secrets.
- Only the publish job holds GitHub tokens, and it makes no model
  calls; it pushes generated code as text.
- **Limits**: `BEEHIVE_GITHUB_TOKEN` is powerful by necessity,
  because creating repos is powerful. Scope it to the smallest
  account or organization you can, give it a short expiry, and rotate
  it. The app's token is narrower (one repo, Issues + Actions) but
  still treat your tablet as holding real credentials. This is a
  personal factory, not a hardened multi-tenant service.

## Honest limits

- **The visual judge can be down.** If NVIDIA's image safety
  screening returns 503, the judge cannot run. The build then
  publishes anyway, clearly marked **UNJUDGED** in the issue, status
  and Projects. Mechanical gates are always mandatory. An unjudged
  publish is not a quality signal — expect it to look rough, and
  judge it yourself.
- **Benchmarks above are UNJUDGED**, and one benchmark (focus timer)
  failed its gates outright. That is the system working as designed:
  failures stay visible instead of being published as successes.
- You need an NVIDIA API key with access to Nemotron 3 Ultra and
  Nemotron 3.5 Super VL. Builds consume your NVIDIA quota; token
  budgets are set to maximum on purpose. The 40/minute limiter is
  per run, so parallel runs together could still hit NVIDIA 429s.
- You need a GitHub account or organization where Actions and Pages
  are enabled.
- Planning in a language Nemotron 3 Ultra does not officially
  support works in practice, but quality is not guaranteed; the
  drafted issue is always English.
- Voice input uses the tablet's built-in Android speech recognizer;
  recognition quality depends on the device. The image-reference path
  uses Nemotron 3.5 Super VL and can hit the same image-screening
  503 as the visual judge; the error is shown in the chat, never
  swallowed.
- Notifications are polling, not push, so Android battery saving can
  delay them by minutes; watching stops after 3 hours, needs the
  GitHub token saved in the app, and force-stopping the app cancels
  the watcher until you open it again.
- No home-screen widget yet.

## Self-host your own beehive

Beehive is a template: free to use, copy and modify under the MIT
license, with credit. To run your own hive:

1. **Use this template, or fork this repo**
   ([Use this template](https://github.com/Ohad-apps/beehive/generate)).
   A template/fork copy gets the **code only**: no secrets, no API
   keys, no tokens and no quota are ever copied. Everything below is
   yours to create.
2. **Point it at yourself.** Search the repo for `Ohad-apps` and
   `ohadiyy` and replace them with your own organization/account and
   GitHub login. The important spots: `REPO` in
   `app/src/main/java/com/ohadapps/beehive/Api.kt` (which repo the
   app talks to) and the author gate in
   `.github/workflows/factory.yml` (only your issues may trigger
   builds and spend your quota).
3. **Enable Actions** in your repo (Actions tab), and make sure
   GitHub Pages is available on your account/organization for
   published apps.
4. **Add your own secrets** under Settings → Secrets and variables →
   Actions (or as organization secrets):
   - `NVIDIA_API_KEY`: your NVIDIA key, used by every bee.
   - `BEEHIVE_GITHUB_TOKEN`: a token that can create repositories
     and push contents/Pages under your account/organization. Only
     the publish job uses it.
5. **Build the app.** Pushing to `main` runs the app workflow, which
   publishes `beehive.apk` as a release asset in your repo. Install
   it on your tablet. (The APK from this repo points at this repo,
   so self-hosters should build their own after step 2.)
6. **Enter your keys in the app Settings**: your NVIDIA API key for
   the planning chat, and a fine-grained GitHub token scoped to your
   beehive repo only, Issues + Actions read/write, short expiry.
7. Plan something in Chat, approve the drafted issue, and watch the
   bees on the Live page.

Your keys, your quota, your repos: a self-hosted hive never touches
the original author's accounts.

## License

MIT. Free to use, copy, modify and publish, including commercially,
as long as the copyright and permission notice stay in the copies.
See [LICENSE](LICENSE). Credit: Ohad (Ohad-apps).

<div align="center">

**beehive** — you bring the idea. The hive builds the app.

</div>
