#!/usr/bin/env python3
"""Beehive factory: designer -> engineer -> programmer -> critic.

Runs in the build job. Only NVIDIA_API_KEY is present. No GitHub token,
no lessons injected, English only. Thinking is logged visibly (capped
excerpts) and counts as alive. Output truncation resumes with
continuation calls instead of restarting.

The build job never runs an emulator. For android-apk the critic
compile gate runs here and the emulator visual QA is deferred to the
separate apk-qa job (scripts/apk_qa.py) after the build, so no bee -
above all the OpenCode programmer, which went silent for 600s with
steps=0 twice inside the emulator session (benchmark issue #3, runs
53130889649 / 53132806475) while the same-day web build worked -
competes with an idling emulator for CPU/memory. The QA job writes a
verdict file; the publish job merges it (judged / unjudged / blocked).
"""
import base64, json, os, re, sys, time, urllib.request, urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import apis, gates, programmer, ratelimit

ULTRA = "nvidia/nemotron-3-ultra-550b-a55b"
SUPER = "nvidia/nemotron-3.5-super-vl-120b-a12b"
API = "https://integrate.api.nvidia.com/v1/chat/completions"
OUT = Path(os.environ.get("BEEHIVE_OUT", "out"))
THINK_CAP = 2000  # chars of thinking kept per bee for status/comments
# status["judge"] value while the separate apk-qa job has not reported
# yet. Publish resolves it from the QA verdict file; a missing verdict
# becomes a visible unjudged skip there, never a silent pass.
PENDING_APK_QA = ("pending-apk-qa: emulator visual QA runs in the "
                  "separate apk-qa job after the build")

# Shared NVIDIA rate limiter for the whole run: 40 requests/minute,
# queue-and-wait, never drop (see ratelimit.py). Every bee, retry,
# continuation, fallback, visual-judge and programmer (proxy) call
# acquires a slot here before touching NVIDIA.
LIMITER = ratelimit.RateLimiter(log=lambda *a: print(*a, flush=True))

status = {"issue": None, "title": "", "type": "web", "destination": "",
          "bees": {b: {"state": "waiting", "seconds": 0, "thinking": ""}
                   for b in ("designer", "engineer", "programmer", "critic")},
          "result": "", "judge": "", "judge_model": SUPER, "genre": "",
          "apk_visual_qa": "", "fallbacks": [], "warnings": [],
          "started": int(time.time()),
          "rate": {"limit_per_minute": ratelimit.MAX_PER_MINUTE,
                   "requests_total": 0, "peak_per_minute": 0,
                   "queued_wait_s": 0.0}}

def log(*a): print(*a, flush=True)

def save_status():
    status["rate"] = LIMITER.snapshot()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "status.json").write_text(json.dumps(status, indent=1))

def parse_issue(title, body):
    m = re.search(r'(?im)^Type:\s*(\S+)', body or "")
    typ = (m.group(1).lower() if m else "web")
    if typ not in ("web", "android-apk"):
        raise ValueError(f"unsupported Type: {typ} (web or android-apk only)")
    m = re.search(r'(?im)^Destination:\s*(new|existing):([A-Za-z0-9_.-]+)\s*$', body or "")
    if not m:
        raise ValueError("missing 'Destination: new:<repo>' or 'Destination: existing:<repo>' line")
    return typ, m.group(1), m.group(2)

def repo_exists(name):
    req = urllib.request.Request(f"https://api.github.com/repos/Ohad-apps/{name}",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": "beehive-factory"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status == 200
    except urllib.error.HTTPError as e:
        if e.code == 404: return False
        if e.code in (403, 429):
            # Unauthenticated check hit GitHub rate limit: unknown, not fatal.
            # Publish job re-checks with a token and fails visibly there.
            print(f"warning: repo existence check rate-limited (HTTP {e.code}); continuing", flush=True)
            return None
        raise

class Bee:
    """One model bee with continuation-on-truncation and visible fallback."""
    def __init__(self, name):
        self.name, self.model = name, ULTRA
    def call(self, system, user, max_tokens=32768):
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": user}]
        text, thinking = "", ""
        for part in range(5):  # initial + up to 4 continuations
            chunk, think, finish = self._once(messages, max_tokens)
            text += chunk; thinking += think
            if finish != "length":
                break
            log(f"{self.name} bee: output truncated at part {part+1}, "
                f"continuing from where it stopped ({len(text)} chars so far)")
            messages += [{"role": "assistant", "content": chunk},
                         {"role": "user", "content":
                          "Continue exactly where you stopped. Do not repeat "
                          "anything, do not restart, just continue."}]
        else:
            log(f"{self.name} bee: WARNING still truncated after continuations")
        excerpt = thinking.strip()[:THINK_CAP]
        if excerpt:
            log(f"{self.name} thinking (excerpt): {excerpt[:500]}")
        status["bees"][self.name]["thinking"] = excerpt
        return text
    def _once(self, messages, max_tokens):
        last = None
        for attempt in range(3):
            LIMITER.acquire(f"{self.name} bee")  # queues, never drops
            try:
                body = {"model": self.model, "messages": messages,
                        "max_tokens": max_tokens, "temperature": 0.4,
                        "chat_template_kwargs": {"enable_thinking": True,
                                                 "reasoning_budget": 16384},
                        "reasoning_budget": 16384}
                req = urllib.request.Request(API, data=json.dumps(body).encode(),
                    headers={"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"],
                             "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=900) as r:
                    data = json.load(r)
                choice = data["choices"][0]
                msg = choice["message"]
                return (msg.get("content") or "",
                        msg.get("reasoning_content") or msg.get("reasoning") or "",
                        choice.get("finish_reason") or "")
            except Exception as e:
                last = e
                log(f"{self.name} bee: model call failed ({type(e).__name__}: "
                    f"{str(e)[:200]}), attempt {attempt+1}/3")
                time.sleep(10 * (attempt + 1))
        if self.model != SUPER:
            log(f"{self.name} bee: MODEL FALLBACK {self.model} -> {SUPER} (visible)")
            status["fallbacks"].append(f"{self.name}: {self.model} -> {SUPER}")
            self.model = SUPER
            return self._once(messages, max_tokens)
        raise RuntimeError(f"{self.name} bee model failed: {last}")

def run_bee(name, fn):
    bee_status = status["bees"][name]
    bee_status["state"] = "working"; save_status()
    t0 = time.time()
    log(f"=== {name} bee started ===")
    try:
        result = fn()
        bee_status["state"] = "done"
        return result
    except Exception as e:
        bee_status["state"] = "failed"
        bee_status["error"] = str(e)[:500]
        raise
    finally:
        bee_status["seconds"] = round(time.time() - t0, 1)
        save_status()
        log(f"=== {name} bee {bee_status['state']} in {bee_status['seconds']}s ===")

DESIGNER_SYS = """You are the designer bee in the beehive software factory.
You receive a product request. Output a concrete design spec in English:
screens, layout (exact regions and hierarchy), visual language (colors as
hex, typography, spacing), every control and what it does, interactions,
empty/loading/error states, and what must be visible without scrolling.
Classify the genre-pack (game, utility, or dashboard) and include its
mandatory sections: game = "Core loop:", "Balance numbers:" (at least 3
numbers with units, e.g. speed 220 px, damage 15 hp, spawn every
2 seconds), "Difficulty curve:", "Win/lose:" reachable end conditions;
dashboard = metric list with units; utility = input -> action -> result.
Layout must fit phone 390x844 and tablet 1280x800 with no overlapping
controls or panels and no empty panels. Be specific enough that an
engineer can plan the build without guessing. No code.
FREE LIVE DATA: the factory has a catalog of 169 verified free
no-key APIs (158 CORS-ok for web; context/free-apis.md). When the
product needs live/real data (weather, prices, trivia, images,
geography...), design around a catalog API by name with loading and
visible error/empty states; never invent an endpoint or fake data
presented as real. Web designs may only use CORS-ok entries."""
ENGINEER_SYS = """You are the engineer bee in the beehive software factory.
You receive a product request and a design spec. Output a practical build
plan in English: file structure, element ids, functions and their contracts,
data model, implementation order, edge cases, and acceptance checks that can
be verified by clicking and measuring. For web apps the files are exactly
index.html, style.css, app.js. For android-apk the file is exactly one
MainActivity.kt with programmatic UI, no Compose, no AndroidX.
Acceptance checks must include the genre checklist (game: core loop,
balance numbers with units, difficulty curve, reachable win/lose,
restart; dashboard: values with units, chart/table; utility: input,
action, result) and layout at 390x844 and 1280x800: no overlapping
controls/panels, no empty panels, primary control above the fold,
canvas/scene drawn immediately on load. No code, only the plan.
QA CONTRACT (web): plan a readable window.__appState object updated
on every state change (screen, score/distance/timer/alive as
relevant); the critic's universal Playwright QA reads it, clicks
every visible button, simulates 5s of neutral play (a game must not
be over within 2s and progress must advance), and fails on console
errors, NaN/undefined text, dead buttons or zero interactions.
End the plan with exactly one fenced block:
```beehive-scenarios
[{"id":"AC1","criterion":"Given/When/Then text","steps":[{"action":"click","role":"button","name":"Start"},{"action":"wait","ms":1000},{"action":"assertState","path":"score","gt":0}]}]
```
One scenario per acceptance criterion. Step actions: click, fill,
press, wait, assertText, assertVisible, assertNotVisible,
assertState. Targets use role+name (accessible name) or text or
selector, and must resolve to exactly one element in the built app.
FREE APIS: only catalog endpoints from context/free-apis.md, never
invented; web = CORS-ok only, APK = any catalog entry; plan loading
and visible error fallback for every fetch."""
PROGRAMMER_PROMPT = """You are the programmer bee in the beehive factory.
Build the app described in context/issue.md, following context/design.md
and context/plan.md exactly.
Rules: English only in UI and code. Web: write only index.html, style.css,
app.js. Every id and function named in the plan must exist with that exact
name; never call a function you did not define. No external libraries or
CDNs. The whole app must fit phone 390x844 and tablet 1280x800 without
horizontal scrolling, overlapping controls/panels, empty panels, or the
primary control below the fold; a game fits one screen at both sizes.
Draw the canvas/scene immediately on load. Games: show balance numbers
with units in the HUD, a difficulty curve, reachable win/lose, restart.
Android: write only MainActivity.kt in the workspace root (no app/ folder, no gradle files, no manifest; the factory packages the APK and compile-checks it, feeding compiler errors back for repair). Use plain android.app.Activity + custom android.view.View with Canvas drawing and programmatic UI. Do NOT use Compose. Every import must be exact; use Float literals (1f) where Float is expected. Landscape.
Run node --check app.js before finishing (web). Do not stop until the
acceptance checks in the plan pass.
QA CONTRACT (web): expose window.__appState (plain object, updated
every frame/state change: screen, score, distance, timer, alive as
relevant). Every visible enabled button must visibly respond when
clicked. No console errors, no NaN/undefined/Infinity in visible
text. A game must survive 5s of neutral input without game-over in
the first 2s, and score/distance/timer must actually advance.
FREE APIS: you may fetch only endpoints listed in
context/free-apis.md (web: CORS-ok entries only; APK: any entry).
Never invent an endpoint, never use a CDN/library URL, never an API
key. Every fetch needs a loading state and a visible error/empty
fallback; never present fake data as real."""

def apk_qa_metadata(files, dest_name, genre, title, body):
    """Everything the separate apk-qa job needs, written to
    out/qa.json by the build job: which package to launch, the genre
    checklist, and the issue text for the judge prompt. The design
    spec itself travels as out/design.md, the compiled APK as
    out/app-debug.apk."""
    m = re.search(r"(?m)^package\s+([\w.]+)",
                  files.get("MainActivity.kt", ""))
    package = m.group(1) if m else \
        f"com.ohadapps.{dest_name.replace('-', '')}"
    return {"package": package, "genre": genre,
            "issue": f"{title}\n{body}"}


def escalation_feedback(problems, seen):
    """Anti-loop: track defect signatures across repair rounds in
    `seen` (signature -> rounds presented). A defect presented for
    the 3rd round or later means the previous fixes did not change
    behavior, so the repair prompt escalates explicitly and demands
    a fresh rewrite of the implicated section instead of another
    tweak. Returns "" when nothing has repeated 3 rounds."""
    repeated = []
    for p in problems:
        sig = gates.defect_signature(p)
        seen[sig] = seen.get(sig, 0) + 1
        if seen[sig] >= 3:
            repeated.append((seen[sig], p))
    if not repeated:
        return ""
    lines = ["", "ESCALATION - SAME DEFECT REPEATED, CHANGE APPROACH:"]
    for rounds, p in repeated:
        lines.append(
            f"- Same defect {rounds} rounds; your previous fix did "
            f"not change behavior: {p.splitlines()[0][:300]}")
    lines.append(
        "Do NOT tweak the same CSS/JS again. Delete and rewrite from "
        "scratch the implicated section: the named control and "
        "everything that covers, disables, hides or animates it, "
        "across index.html, style.css and app.js, then re-check it "
        "against the diagnosis above. Concretely: if an overlay "
        "intercepts the center, remove that overlay or give it "
        "pointer-events:none; if the button is disabled, remove the "
        "code that disables it; if it sits outside the viewport, "
        "restructure the layout so it fits; if an infinite animation "
        "runs on the control, remove that animation from the control. "
        "A small edit that leaves the same element covering/"
        "disabling/animating the button will fail this gate again.")
    return "\n".join(lines)

def visual_judge(shot, design, genre="utility", issue=""):
    """Returns (verdict_text, judged_bool). Judge model is SUPER (vision);
    a 503 is retried once after a short wait, then the build publishes
    clearly marked unjudged. No fallback vision model is wired: live
    probes on 2027-01-01 found no alternative NVIDIA vision model that
    answers an image request (see status/report), so a labelled route
    to a dead model would only add latency."""
    raw = Path(shot).read_bytes()
    mime = "image/png" if raw[:8] == b"\x89PNG\r\n\x1a\n" else "image/jpeg"
    img = base64.b64encode(raw).decode()
    body = {"model": SUPER, "max_tokens": 4096, "temperature": 0.2,
            "messages": [{"role": "user", "content": [
                {"type": "text",
                 "text": gates.judge_prompt(genre, design, issue)},
                {"type": "image_url",
                 "image_url": {"url": f"data:{mime};base64," + img}}]}]}
    last = ""
    for attempt in (1, 2):
        req = urllib.request.Request(API, data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + os.environ["NVIDIA_API_KEY"],
                     "Content-Type": "application/json"})
        LIMITER.acquire("critic bee visual judge")  # queues, never drops
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                data = json.load(r)
            log(f"critic bee: visual judge answered (model {SUPER}, "
                f"attempt {attempt})")
            return data["choices"][0]["message"].get("content") or "", True
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            log(f"critic bee: visual judge HTTP {e.code} "
                f"(attempt {attempt}/2): {detail}")
            last = f"visual judge unavailable (HTTP {e.code}): {detail}"
            if e.code != 503:
                break
        except Exception as e:
            log(f"critic bee: visual judge failed (attempt {attempt}/2): {e}")
            last = f"visual judge failed: {e}"
            break
        if attempt == 1:
            time.sleep(15)
    return last, False

def main():
    title = os.environ.get("ISSUE_TITLE", "")
    body = os.environ.get("ISSUE_BODY", "")
    status["issue"] = int(os.environ.get("ISSUE_NUMBER", "0") or 0)
    status["title"] = title
    typ, dest_kind, dest_name = parse_issue(title, body)
    genre = gates.detect_genre(f"{title}\n{body}")
    status["type"], status["destination"] = typ, f"{dest_kind}:{dest_name}"
    status["genre"] = genre
    save_status()
    exists = repo_exists(dest_name)
    if dest_kind == "new" and exists is True:
        # Rerun of an already-published build: upgrade in place instead of
        # failing, so the fix-and-rerun loop can converge.
        log(f"warning: destination Ohad-apps/{dest_name} already exists; upgrading in place")
    if dest_kind == "existing" and exists is False:
        raise SystemExit(f"destination repo Ohad-apps/{dest_name} does not exist")
    log(f"beehive build: type={typ} genre={genre} destination={dest_kind}:{dest_name} issue=#{status['issue']}")
    save_status()

    design = run_bee("designer", lambda: Bee("designer").call(
        DESIGNER_SYS, f"Product request:\n{title}\n\n{body}"))
    plan = run_bee("engineer", lambda: Bee("engineer").call(
        ENGINEER_SYS, f"Product request:\n{title}\n\n{body}\n\nDesign spec:\n{design}"))

    ws = OUT / "workspace"; ctx = ws / "context"
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / "issue.md").write_text(f"# {title}\n\n{body}")
    (ctx / "design.md").write_text(design)
    (ctx / "plan.md").write_text(plan)
    (ctx / "free-apis.md").write_text(
        "# Verified free no-key APIs (" + apis.catalog_summary() + ")\n"
        "Web: CORS-ok entries only. APK: any entry. Never invent an "
        "endpoint.\n\n" + apis.catalog_text())
    if typ == "android-apk":
        programmer.ALLOWED_FILES = ("MainActivity.kt",)

    def program(prompt=PROGRAMMER_PROMPT, steps=programmer.DEFAULT_STEPS, session=None):
        def on_fallback(old, new):
            status["fallbacks"].append(
                f"programmer: {old} -> {new} "
                f"(repeated startup silence)")
            save_status()
        # Startup-silence recovery: silent >180s with steps=0 kills
        # the attempt, retries once in a fresh session, then falls
        # back visibly to Super. Mid-work silence keeps the 600s
        # watchdog and is never retried.
        stats = programmer.run_opencode_resilient(
            prompt, ws, ULTRA, os.environ["NVIDIA_API_KEY"],
            fallback_model=SUPER, steps=steps, session_id=session,
            log=log, limiter=LIMITER, on_fallback=on_fallback)
        status["bees"]["programmer"]["thinking"] = (
            f"reasoning chars: {stats.get('reasoning_chars', 0)}, "
            f"steps: {stats.get('steps', 0)}")
        return stats

    def critic_round():
        problems, files = programmer.validate_workspace(ws)
        validate_ok = not problems
        if validate_ok:
            code_text = "\n".join(files.values())
            problems += gates.genre_problems(
                genre, body, design + "\n" + plan, code_text)
            problems += apis.external_url_problems(files, typ)
        if typ == "android-apk" and validate_ok \
                and "MainActivity.kt" in files:
            # Compile even when genre defects exist, so one repair round
            # gets the full defect list.
            log("critic bee: compiling APK with factory packaging template...")
            compile_problems = gates.apk_compile_gate(
                dest_name, files["MainActivity.kt"],
                apk_out=OUT / "app-debug.apk")
            problems += compile_problems
            log("critic bee: APK compile "
                + ("passed" if not compile_problems else "FAILED"))
        if typ == "web" and validate_ok and files.get("index.html"):
            static_problems = gates.static_gates(files)
            problems += static_problems
            if not static_problems:
                warnings = []
                problems += gates.browser_gates(
                    files, OUT / "screenshot.jpg", genre=genre,
                    warnings=warnings, plan_text=plan)
                for w in warnings:
                    log("critic bee: warning (not a defect):", w)
                if warnings:
                    status["warnings"] = list(dict.fromkeys(
                        status.get("warnings", []) + warnings))
                    save_status()
        return list(dict.fromkeys(problems)), files

    def maybe_judge(files):
        """Visual QA once mechanical gates pass. Returns problems (empty
        when judged PASS or visibly unjudged). Web: Playwright tablet
        screenshot judged here. APK: deferred - the emulator runs only
        in the separate apk-qa job after this build (never while the
        bees work), which screenshots the compiled APK, runs the same
        visual judge and writes out/qa-verdict.json for the publish
        job. A judge FAIL / app crash there blocks publish visibly;
        an emulator skip or judge 503 publishes marked unjudged."""
        if typ == "android-apk":
            (OUT / "qa.json").write_text(json.dumps(
                apk_qa_metadata(files, dest_name, genre, title, body),
                indent=1))
            status["apk_visual_qa"] = (
                "deferred: emulator QA in separate apk-qa job "
                "after build (no emulator during the bees)")
            status["judge"] = PENDING_APK_QA
            log("critic bee: APK mechanical gates passed; emulator "
                "visual QA deferred to the apk-qa job")
            save_status()
            return []
        shot = OUT / "screenshot.jpg"
        if not shot.exists():
            status["judge"] = "unjudged: no web screenshot was captured"
            save_status()
            return []
        verdict, judged = visual_judge(shot, design, genre=genre,
                                       issue=f"{title}\n{body}")
        if judged:
            status["judge"] = verdict[:1000]
            save_status()
            if verdict.strip().upper().startswith("FAIL"):
                return ["visual judge FAIL: " + verdict[:800]]
            return []
        status["judge"] = "unjudged: " + verdict[:500]
        save_status()
        return []

    def build_and_critic():
        stats = program()
        problems, files = critic_round()
        judge_fails = 0
        last_judge_problems = []
        if not problems:
            problems = maybe_judge(files)
            last_judge_problems = problems
            judge_fails += bool(problems)
        seen_defects = {}  # signature -> rounds presented (anti-loop)
        for repair_round in range(12):
            if not problems:
                break
            log(f"critic bee: defects found, focused repair round {repair_round + 1}/12:")
            for p in problems: log("  -", p)
            escalation = escalation_feedback(problems, seen_defects)
            if escalation:
                log("critic bee: anti-loop escalation (same defect "
                    "3+ rounds, demanding a fresh rewrite):" + escalation)
            repair = (PROGRAMMER_PROMPT + "\n\nThe critic bee found these "
                      "defects. Fix exactly these, keep everything else:\n- "
                      + "\n- ".join(problems) + escalation)
            # Resume the same OpenCode session when possible: continue,
            # do not restart from scratch.
            try:
                program(prompt=repair, steps=programmer.REPAIR_STEPS,
                        session=stats.get("session_id"))
            except Exception as e:
                log(f"critic bee: repair round errored ({str(e)[:200]}), re-checking workspace")
            problems, files = critic_round()
            if not problems and judge_fails < 3:
                problems = maybe_judge(files)
                last_judge_problems = problems
                judge_fails += bool(problems)
            elif not problems and judge_fails >= 3:
                # Judge failed the build 3 times: fail visibly instead
                # of publishing a judged-bad app or burning more rounds.
                problems = last_judge_problems
                break
        return problems, files

    # programmer + critic share the repair loop; mark both bees
    status["bees"]["programmer"]["state"] = "working"
    status["bees"]["critic"]["state"] = "working"; save_status()
    t0 = time.time()
    try:
        problems, files = build_and_critic()
    except Exception as e:
        status["bees"]["programmer"]["state"] = "failed"
        status["bees"]["critic"]["state"] = "failed"
        status["result"] = f"failed: {str(e)[:500]}"; save_status()
        raise
    secs = round(time.time() - t0, 1)
    status["bees"]["programmer"].update(state="done", seconds=secs)
    status["bees"]["critic"].update(
        state="done" if not problems else "failed", seconds=secs)
    if typ == "android-apk" and not (OUT / "qa.json").exists():
        # Defensive: maybe_judge normally wrote this; the apk-qa job
        # must never be left without its metadata on a good build.
        (OUT / "qa.json").write_text(json.dumps(
            apk_qa_metadata(files, dest_name, genre, title, body),
            indent=1))
        if not status["judge"]:
            status["judge"] = PENDING_APK_QA
            status["apk_visual_qa"] = (
                "deferred: emulator QA in separate apk-qa job "
                "after build (no emulator during the bees)")
    (OUT / "files.json").write_text(json.dumps(files))
    (OUT / "design.md").write_text(design)
    (OUT / "plan.md").write_text(plan)
    if problems:
        status["result"] = "critic failed: " + "; ".join(problems)[:800]
        save_status()
        raise SystemExit("critic bee failed the build: " + "; ".join(problems))
    status["result"] = "built, ready to publish"
    save_status()
    log(f"beehive build OK, ready for publish job "
        f"(NVIDIA requests: {status['rate']['requests_total']}, "
        f"peak {status['rate']['peak_per_minute']}/min, "
        f"queued wait {status['rate']['queued_wait_s']}s)")

if __name__ == "__main__":
    main()
