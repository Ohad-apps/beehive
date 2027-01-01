# Factory reliability: how the bees are kept honest

English only. This documents the agent/factory design decisions and
the evidence behind them, so a future change can be judged against
the same standard: implement only what evidence supports.

## The hierarchy stays: designer -> engineer -> programmer -> critic

Evaluated 2027-01-01 with a free hand to dismantle it. Verdict:
**keep the four bees.** Evidence:

- Multi-agent factory research (Google Cloud, "Designing Better
  Loops", Dec 2026, 1,300+ graded runs, via secondary summaries):
  self-verification fails (agents passing their own tests failed a
  hidden answer key ~3 times in 4); near-100% fault containment
  needed structural controls: 3-4 specialized roles, a disagreeable
  second reviewer from a different model family, hidden answer keys.
  Beehive already has the role split and cross-family judging
  (Ultra bees, Super VL visual judge).
- Execution-based validation (WOA 2026 ProjectEval): multi-agent
  alone roughly doubled pass@1; adding run-it/E2E validation with
  failures fed back roughly doubled it again. The critic therefore
  executes, it does not only review.
- The sealed acceptance key needs an author who is not the
  programmer. Merging engineer into programmer would let the
  builder write and see its own tests - exactly the failure mode
  above. Merging designer into engineer removes the separate
  visual eye and the genre/layout contract the judge checks.
- What would change this verdict: a golden-task A/B (see
  `evals/golden-tasks.json`) showing a shorter chain matching the
  four-bee pass rate at lower latency. One benchmark build is not
  that evidence, so the hierarchy is not dismantled on a guess.

Ruled out by the same evidence: parallel identical bees (caught
0/12 planted faults in the study; also burns the 40/minute budget),
"double-check yourself" prompts (8x more over-claims), lessons
injected into the programmer prompt (owner rule; memory belongs in
persisted artifacts and the run ledger, not prompt folklore).

## Sealed acceptance tests

The engineer bee ends its plan with one `beehive-scenarios` JSON
block: Given/When/Then criteria as executable steps (click, fill,
press, wait, assertText, assertVisible, assertNotVisible,
assertState with gt/gte/lt/lte/equals bounds). The factory strips
that block from the plan before the programmer reads it and holds
it only in the critic (and in the run-artifact checkpoint, never
committed to the repo, never in the programmer workspace). The
critic executes the scenarios in Playwright. Repair feedback is
sanitized to criterion id + failure kind: exact steps, target
names and expected values stay sealed, so the programmer fixes
behavior instead of gaming the test. An invalid block gets one
engineer-only repair; a web build with no valid sealed acceptance
fails visibly before the programmer spends quota.

## Disagreeable critic, strict verdicts

The visual judge prompt is adversarial ("assume the build is
broken; a pass you cannot prove is a FAIL") and judges the
**initial screen** screenshot, taken before the click gate mutates
state. Verdict parsing is strict: only an exact `PASS` or `FAIL`
first line is judged. Empty, malformed or hedged replies are
UNJUDGED (published only clearly marked, mechanical gates still
mandatory), never a silent pass. A strict FAIL never publishes.
Transient judge HTTP (429/5xx) retries once, then unjudged; fatal
HTTP (401/403/400) blocks visibly instead of hiding as unjudged.

## Failure taxonomy, every path

Every failure writes `status.json` with
`failure: {category, stage, detail, retryable}` and a non-blank
detail. Categories: `transient` (429/5xx/network - retry, then
visible model fallback), `model-fixable` (gate/critic defects -
repair rounds), `fatal` (bad key, invalid destination, reserved
destination - stop at once, no retry), `infra` (Playwright/node/
emulator QA itself failed - mechanical gates did not complete, so
nothing publishes judged or unjudged). Retries are transient-only:
a 401 is never retried and never triggers a model fallback.

## Checkpoint / resume, idempotent publish

Each bee checkpoints its artifact (design, public plan, sealed
acceptance, build files, critic verdict) under `out/checkpoints/`,
uploaded as the per-issue run artifact
`beehive-out-issue-<n>`. A rerun of the same issue downloads the
previous artifact in a token-only step (the token never reaches
the bees), verifies the issue fingerprint + type + destination,
and resumes: finished designer/engineer bees are not re-run, and
programmer files are re-checked by the critic before any new
programmer run. Stale or mismatched checkpoints are ignored
visibly. Publish is idempotent: identical file content is a no-op,
repo creation verifies existence on 422, Pages enable is verified
before a site is claimed, and `projects.json` is read strictly
(a failed read refuses to overwrite the registry) and merged with
re-read on conflict, so no project entry is lost.

## Concurrency and the 40/minute limit

The NVIDIA limit is 40 requests/minute per account. The factory
workflow runs one build at a time (`concurrency: beehive-factory`,
never cancel-in-progress), and inside a run every request -
bees, retries, continuations, fallbacks, judge, programmer via
the localhost proxy - queues through one sliding-window limiter.
Queue and wait, never drop, never economize steps. The proxy is
pinned to `POST /v1/chat/completions` and holds the real key;
OpenCode sees only a dummy key, a scrubbed environment, exact
bash commands (`node --check app.js` only, no wildcards), and a
file allowlist enforced again deterministically after the run.

## Destination and publish safety

`Destination: existing:beehive` (or `new:beehive`) is refused in
preflight, before quota: the factory repo is never a build
destination. Invalid names, conflicting Type/Destination lines,
and unknown types fail in preflight; the apk-qa emulator job keys
off the parsed Type output, so a web issue mentioning
"android-apk" in prose never triggers it. The publish job (the
only job with tokens, no model calls) re-validates destination
and the per-type file allowlist, so no path traversal or workflow
file can be pushed into a target repo. APK output only on
explicit `Type: android-apk`. Only `ohadiyy` `[beehive]` issues
trigger builds. No lessons are injected to the programmer.

## Capabilities added in this upgrade, and why

- **Sealed-key quality bar**: at least 3 scenarios, unique ids,
  every scenario asserts an observable outcome, at least one
  interacts with the primary flow. A one-check hidden key proves
  nothing; coverage of primary/secondary/edge behavior is what
  makes the key evidence.
- **Run ledger + metrics**: per-bee model/seconds, repair rounds,
  acceptance count, NVIDIA requests/peak/queued wait in
  `status.json`, the issue report and the Projects registry.
  Without per-run metrics, "next level" is unmeasurable and a
  hierarchy change cannot be A/B judged.
- **Golden-task set** (`evals/golden-tasks.json`): frozen briefs
  across genres/types to rerun after platform/prompt changes,
  recording pass rate, judged/unjudged, rounds and wall time.
- **Checkpoint/resume + idempotent publish** (above): rerun costs
  the failed bee, not the whole factory; publish twice is safe.
- **Mutation spot-checks are fixtures, not a per-build tax**:
  known-bad apps (overlay-intercepted button, instant game-over,
  frozen screen, blank canvas, dead buttons) must fail the gates
  in dry tests. That proves the gate catches planted faults
  without burning model quota on every build.

Not added, deliberately: more bees, parallel identical bees,
self-review prompts, a second Ultra reviewer, lessons injected to
the programmer, phone+tablet double judging (doubles judge-503
exposure; mechanical gates already cover both viewports and the
judge sees the tablet initial screen).

Benchmark lesson (issue #5, Focus Timer, 2027-01-01): the first
sealed-acceptance build failed after 12 repair rounds because
scenarios asserted exact labels ("15 min", a heading, a status
text) that the public plan never required, and sanitized feedback
rightly could not name them. Fixes, all deterministic: a
label-contract fairness gate (every scenario target must be named
verbatim in the public plan, checked for fresh and resumed
acceptance alike, rejected back to the engineer), sanitized
locator feedback that reports match count and role without the
sealed name, defect signatures that keep acceptance ids distinct,
and an early visible stop when the identical defect set survives
three critic rounds on web builds. The hidden key hides steps and
expected values, never the label contract.

Second benchmark lesson (same issue, rerun): Playwright role-name
matching is substring by default, so button "5 min" matched
"15 min"/"25 min" too, and pre-validating scenario locators
against the initial page rejected controls that legitimately
appear later (Pause after Start, Resume after Pause) and
assertNotVisible on a hidden control. Locators now use exact
accessible names and are validated at the step that uses them.
Resume also proved itself in that rerun: checkpoint artifact
downloaded (after fixing auth forwarding on the signed-URL
redirect), designer resumed, engineer re-ran, and the
identical-defect early stop ended repair in 3 rounds instead of
12.

Third benchmark lesson (same issue): resumed designer/engineer/
programmer checkpoints worked and the critic re-checked resumed
files, but some sealed scenarios were themselves unreachable
(asserting a 25-minute timer below 900s after starting; a
finished state without a short duration + wait), so no honest
build could pass. Engineer prompt now requires reachable bounds
and prefers direction/state-transition asserts; sanitized state
feedback names the __appState field and needed direction without
values. Web repair rounds cap at 6 (APK compile repair keeps
12): gains concentrate early and each round is minutes.

Fourth benchmark lesson (issue #6, Unit Converter): the first
converter build passed 7/8 sealed scenarios, then repair rewrites
regressed it to 8 defects. Fixes: sealed scope is 3-5 primary-flow
scenarios with no invented requirements, fairness covers
assertText and assertState equals strings, and a regression guard
restores the best checkpoint and stops visibly when repair makes
defects jump. Later attempts exposed scenario-design faults that
are now rejected deterministically back to the engineer: clicking
role option (From/To selects share option labels; use the select
action on the combobox), filling non-numeric text into a
spinbutton, and CSS-selector strings as accessible names.
Selected tabs and form-value changes (swap) are not dead buttons.

Benchmark results (2027-01-01/02): Unit Converter (issue #6,
run 53212368677) published in ~10 minutes with 1 repair round,
5 sealed scenarios, 44 NVIDIA requests (peak 17/min); site
verified live, Pages built, projects.json entry present.
Tap Bee Target APK (issue #7, run 53213551949) published in
~15 minutes with 5 repair rounds, 3 sealed scenarios, 54
requests (peak 13/min); emulator screenshot captured and the
target repo released tap-bee-target.apk (apk-1). Both published
UNJUDGED because the visual judge returned HTTP 503 (content
safety screening unavailable): mechanical + sealed gates
passed, visual quality is not verified, and neither counts as a
judged quality pass.
