# 🐝 Beehive

A bee-powered software factory with a landscape tablet app. You plan in a
chat on your tablet, approve a drafted GitHub issue, and a hive of AI
agents ("bees") designs, engineers, programs and criticizes the app in
GitHub Actions, then publishes it to its own repo with GitHub Pages.

English only, everywhere: app, repo and agents.

## Screenshots

| Chat | Live |
| --- | --- |
| ![Chat](docs/screenshots/01-chat.png) | ![Live](docs/screenshots/02-live.png) |

| Projects | Settings |
| --- | --- |
| ![Projects](docs/screenshots/03-projects.png) | ![Settings](docs/screenshots/04-settings.png) |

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
   duplicate ids, Playwright screenshot + click test + overlap/layout
   checks), then a visual judge (Nemotron 3.5 Super VL, because Ultra is
   text-only) compares the result against the design spec. One focused
   repair round, resuming the same OpenCode session.

Then the publish job creates or updates the target repo, enables GitHub
Pages, and comments the result on the issue.

## Features

- **Planning chat** on the tablet, talking directly to Nemotron 3 Ultra.
  Plan in any language; the drafted issue is always in English.
- **Draft issue** panel: type (web / Android APK), destination (new repo
  or existing repo root), fully editable. Nothing is sent until you
  approve, and sending happens inside the app, no GitHub app needed.
- **Live page**: watch each bee's state, elapsed time and thinking
  excerpts, with Stop / Rerun.
- **Projects page**: everything the hive published, with clear
  **UNJUDGED** badges when the visual judge could not run.
- **New repo as a first-class destination**: name it in the draft, the
  factory checks availability, creates it, builds into its root and
  enables Pages.
- Visible failures, no silent fallbacks. Model failure falls back
  visibly to Nemotron 3.5 Super VL; quality failure never does.

## Get the app

Download the APK from the
[latest release](https://github.com/Ohad-apps/beehive/releases/download/apk-16/beehive.apk)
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

1. Open **Chat**, start a new chat, and plan what you want to build.
2. Tap **Draft issue**. Check the type, destination and spec, edit
   anything, then approve. The app opens a `[beehive]` issue here.
3. Watch the bees on the **Live** page. Stop or rerun from there.
4. When it finishes, the issue gets a result comment and the project
   appears under **Projects** with links to its repo and live site.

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

## License

No license file yet. The code is public to read and learn from; ask
before reusing it commercially.
