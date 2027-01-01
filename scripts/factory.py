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
import base64, hashlib, json, os, re, sys, time, urllib.request, urllib.error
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
          "failure": None, "ledger": [], "checkpoints": {},
          "acceptance": {"sealed": True, "count": 0, "ids": []},
          "resumed_from": "", "repair_rounds": 0,
          "started": int(time.time()),
          "rate": {"limit_per_minute": ratelimit.MAX_PER_MINUTE,
                   "requests_total": 0, "peak_per_minute": 0,
                   "queued_wait_s": 0.0}}

def log(*a): print(*a, flush=True)

def save_status():
    status["rate"] = LIMITER.snapshot()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "status.json").write_text(json.dumps(status, indent=1))

def failure_detail(e):
    """Never a blank failure reason."""
    text = str(e).strip()
    return text[:600] if text else f"{type(e).__name__} (no detail)"

def classify_http(code):
    """Transient (429/5xx/timeout class) may retry; auth/client
    errors are fatal and retrying/falling back only hides them."""
    if code in (408, 425, 429) or (isinstance(code, int) and code >= 500):
        return "transient"
    return "fatal"

def classify_exception(e):
    if isinstance(e, urllib.error.HTTPError):
        return classify_http(e.code)
    if isinstance(e, (urllib.error.URLError, TimeoutError,
                      ConnectionError)):
        return "transient"
    if isinstance(e, QaInfraError):
        return "infra"
    if isinstance(e, ValueError):
        return "fatal"
    return "model-fixable"

class QaInfraError(RuntimeError):
    """Mechanical QA itself failed (Playwright/node infra). The
    programmer cannot repair this, and the build must not publish
    judged or unjudged without its mandatory gates."""

def set_failure(category, stage, detail, retryable=False):
    status["failure"] = {"category": category, "stage": stage,
                         "detail": str(detail)[:600] or "unknown failure",
                         "retryable": bool(retryable)}
    log(f"failure taxonomy: category={category} stage={stage} "
        f"retryable={retryable}: {str(detail)[:300]}")
    save_status()

def ledger(event, **fields):
    entry = {"event": event, "at": int(time.time())}
    entry.update(fields)
    status["ledger"] = (status.get("ledger", []) + [entry])[-80:]

def checkpoint(name, text):
    """Persist a bee artifact under out/checkpoints/ (uploaded as a
    run artifact, never committed to the repo and never placed in
    the programmer workspace). A rerun of the same issue resumes
    from these instead of redoing finished bees."""
    path = OUT / "checkpoints" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    status["checkpoints"][name] = hashlib.sha256(
        text.encode()).hexdigest()[:12]
    ledger("checkpoint", name=name,
           sha=status["checkpoints"][name])
    save_status()

def issue_fingerprint(title, body):
    return hashlib.sha256(
        f"{title}\n{body}".encode()).hexdigest()[:16]

def load_resume(title, body, typ, dest_kind, dest_name):
    """Previous run checkpoints for THIS issue, if the workflow
    downloaded them (BEEHIVE_RESUME_DIR). Fingerprint + type +
    destination must all match; anything else is ignored visibly,
    never silently reused for a different build."""
    resume_dir = Path(os.environ.get("BEEHIVE_RESUME_DIR",
                                     "out-resume"))
    meta_path = resume_dir / "checkpoints" / "meta.json"
    if not meta_path.exists():
        return {}
    try:
        meta = json.loads(meta_path.read_text())
    except Exception as e:
        log(f"resume: checkpoint meta unreadable ({e}); fresh run")
        return {}
    expected = {"fingerprint": issue_fingerprint(title, body),
                "type": typ,
                "destination": f"{dest_kind}:{dest_name}"}
    if any(meta.get(k) != v for k, v in expected.items()):
        log(f"resume: checkpoint mismatch {meta} != {expected}; "
            f"ignoring stale checkpoints, fresh run")
        return {}
    out = {}
    for name in ("design.md", "plan.md", "acceptance.json",
                 "files.json", "critic.json"):
        path = resume_dir / "checkpoints" / name
        if path.exists():
            out[name] = path.read_text()
    if out:
        status["resumed_from"] = (
            f"checkpoints {sorted(out)} from a previous run of "
            f"this issue (fingerprint {expected['fingerprint']})")
        ledger("resume", artifacts=sorted(out))
        log("resume: " + status["resumed_from"])
    return out

RESERVED_DESTINATIONS = {"beehive", ".github"}

def validate_destination(kind, name):
    """Destination safety, checked before any model quota is spent.
    The factory repo itself is never a destination: publishing a
    build into beehive would overwrite the factory."""
    if kind not in ("new", "existing"):
        raise ValueError(f"unsupported destination kind: {kind}")
    if not name or len(name) > 100 or \
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or \
            ".." in name or name.endswith(".") or \
            name.lower().endswith(".git"):
        raise ValueError(
            f"invalid destination repo name: {name!r} (letters, "
            f"digits, '-', '_' and '.' only, starting with a letter "
            f"or digit, no '..', no trailing '.' or '.git')")
    if name.lower() in RESERVED_DESTINATIONS:
        raise ValueError(
            f"destination {kind}:{name} is reserved: the beehive "
            f"factory repo can never be a build destination")

def parse_issue(title, body):
    types = [t.lower() for t in
             re.findall(r'(?im)^Type:\s*(\S+)\s*$', body or "")]
    if len(set(types)) > 1:
        raise ValueError(f"conflicting Type lines: {types}")
    typ = types[0] if types else "web"
    if typ not in ("web", "android-apk"):
        raise ValueError(f"unsupported Type: {typ} (web or android-apk only)")
    dests = re.findall(
        r'(?im)^Destination:\s*(new|existing):([^\s]+)\s*$',
        body or "")
    if not dests:
        raise ValueError("missing 'Destination: new:<repo>' or 'Destination: existing:<repo>' line")
    if len(set(dests)) > 1:
        raise ValueError(f"conflicting Destination lines: {dests}")
    kind, name = dests[0]
    validate_destination(kind, name)
    return typ, kind, name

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
        status["bees"][self.name]["model"] = self.model
        ledger("bee-call", bee=self.name, model=self.model,
               chars=len(text))
        return text
    def _once(self, messages, max_tokens):
        """Transient failures (429/5xx/network/empty/malformed) retry
        then fall back visibly to Super. Fatal failures (401/403/
        400/404) raise at once: retrying or switching model cannot
        fix a bad key or request and would only hide it."""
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
                content = msg.get("content") or ""
                thinking = (msg.get("reasoning_content")
                            or msg.get("reasoning") or "")
                if not content.strip() and not thinking.strip():
                    raise RuntimeError(
                        "model returned empty content and thinking")
                return (content, thinking,
                        choice.get("finish_reason") or "")
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:300]
                category = classify_http(e.code)
                log(f"{self.name} bee: model HTTP {e.code} "
                    f"({category}, attempt {attempt+1}/3): {detail}")
                if category == "fatal":
                    raise RuntimeError(
                        f"{self.name} bee model request rejected "
                        f"(HTTP {e.code}, fatal, not retried): "
                        f"{detail}") from e
                last = e
                time.sleep(10 * (attempt + 1))
            except Exception as e:
                last = e
                log(f"{self.name} bee: model call failed "
                    f"({type(e).__name__}: {failure_detail(e)[:200]}), "
                    f"attempt {attempt+1}/3")
                time.sleep(10 * (attempt + 1))
        if self.model != SUPER:
            log(f"{self.name} bee: MODEL FALLBACK {self.model} -> {SUPER} (visible)")
            status["fallbacks"].append(f"{self.name}: {self.model} -> {SUPER}")
            ledger("model-fallback", bee=self.name,
                   **{"from": self.model, "to": SUPER})
            self.model = SUPER
            return self._once(messages, max_tokens)
        raise RuntimeError(
            f"{self.name} bee model failed after transient "
            f"retries: {failure_detail(last)}")

def run_bee(name, fn):
    bee_status = status["bees"][name]
    bee_status["state"] = "working"; save_status()
    t0 = time.time()
    log(f"=== {name} bee started ===")
    try:
        result = fn()
        bee_status["state"] = "done"
        ledger("bee-done", bee=name)
        return result
    except Exception as e:
        bee_status["state"] = "failed"
        bee_status["error"] = failure_detail(e)
        set_failure(classify_exception(e), f"{name} bee",
                    failure_detail(e),
                    retryable=classify_exception(e) == "transient")
        ledger("bee-failed", bee=name,
               category=classify_exception(e))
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
SEALED ACCEPTANCE: end the plan with exactly one fenced block.
This block is removed before the programmer sees the plan and is
executed only by the critic, so write checks that prove the real
behavior (3-8 scenarios, numeric bounds with gt/gte/lt/lte where
relevant). Do not restate the exact steps, target names or expected
values in the plan prose; describe the behavior generically there.
LABEL CONTRACT: every role+name or text target in the scenarios
must be a label, heading or status text you specify verbatim in
the plan prose as required exact text (e.g. button "15 min",
heading "Focus Timer", status "Ready"). The programmer builds to
the plan prose, so a scenario target the plan never names is an
unfair, unfixable test and will be rejected back to you.
REACHABILITY: every assertState bound must be reachable from the
initial state given your own steps and waits. Example faults:
starting a 25-minute timer and asserting timer < 900 after 2
seconds; asserting a finished state without setting a short
duration and waiting long enough. Prefer asserting direction and
state transitions (timer decreased, screen changed) over exact
end values that need long waits.
ROLES: use the real accessibility role for the planned element:
number input = spinbutton (not textbox), text input = textbox,
select = combobox, checkbox = checkbox, range = slider, button =
button, heading = heading, status line = status. State each
input's type and its exact label text in the plan; the label is
the accessible name.
SCOPE: 3-5 scenarios, primary flow only, behaviors explicitly in
the product request/design. Never invent extra requirements
(special validation, disabling rules, exact error sentences,
absolute-zero style edge cases) the request did not ask for.
Exact assertText strings and assertState equals values must be
named verbatim in the plan prose. Invalid-input scenarios only
when the planned input type can actually hold that input.
DROPDOWNS: never click role option (From/To selects share option
labels, so it resolves to 2 elements). Use {"action":"select",
"role":"combobox","name":"<exact select label>","option":"<exact
option label>"}; name select labels and option labels verbatim
in the plan prose.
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
Run node --check app.js before finishing (web). The critic exercises sealed acceptance checks you cannot see;
build the full behavior in the plan, never special-case a test.
Use the exact control labels, headings and status text named in
the plan verbatim as accessible names; make each label unique so
no other control's label contains it. Every input/select needs
a real <label for="id"> or aria-label with that exact text (a
placeholder alone is not an accessible name). Number inputs have
role spinbutton; text inputs textbox; selects combobox.
Do not stop until the app works end to end.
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
    """Returns (verdict_text, judged_bool). Judge model is SUPER
    (vision, a different family from the Ultra bees) with a
    disagreeable prompt. Strict parsing: only an exact PASS/FAIL
    first line is judged; empty/malformed replies are UNJUDGED,
    never a silent pass. Transient HTTP (429/5xx) retries once,
    then publishes marked unjudged; fatal HTTP (401/403/400) is a
    config failure that must not hide as unjudged. No fallback
    vision model is wired: live probes on 2027-01-01 found no
    alternative NVIDIA vision model that answers an image request."""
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
            text = data["choices"][0]["message"].get("content") or ""
            verdict = gates.parse_judge_verdict(text)
            log(f"critic bee: visual judge answered (model {SUPER}, "
                f"attempt {attempt}, parsed verdict: {verdict})")
            ledger("judge", verdict=verdict, attempt=attempt)
            if verdict == "unjudged":
                return ("unjudged: visual judge reply was empty or "
                        "malformed (no exact PASS/FAIL first line): "
                        + (text.strip()[:200] or "<empty>")), False
            return text, True
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            category = gates.judge_http_category(e.code)
            log(f"critic bee: visual judge HTTP {e.code} "
                f"({category}, attempt {attempt}/2): {detail}")
            ledger("judge-http", code=e.code, category=category,
                   attempt=attempt)
            if category == "fatal":
                return (f"judge-fatal: visual judge rejected "
                        f"(HTTP {e.code}): {detail}"), False
            last = f"visual judge unavailable (HTTP {e.code}): {detail}"
        except Exception as e:
            log(f"critic bee: visual judge failed "
                f"(attempt {attempt}/2): {failure_detail(e)}")
            last = f"visual judge failed: {failure_detail(e)}"
        if attempt == 1:
            time.sleep(15)
    return last, False

def main_inner():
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
    checkpoint("meta.json", json.dumps({
        "fingerprint": issue_fingerprint(title, body),
        "type": typ, "destination": f"{dest_kind}:{dest_name}",
        "issue": status["issue"]}, indent=1))
    resumed = load_resume(title, body, typ, dest_kind, dest_name)

    def resumed_bee(name, artifact):
        status["bees"][name].update(
            state="done", seconds=0,
            thinking="resumed from checkpoint; bee not re-run")
        ledger("bee-resumed", bee=name, artifact=artifact)
        save_status()
        log(f"{name} bee: resumed from checkpoint {artifact}")

    if resumed.get("design.md"):
        design = resumed["design.md"]
        resumed_bee("designer", "design.md")
    else:
        design = run_bee("designer", lambda: Bee("designer").call(
            DESIGNER_SYS, f"Product request:\n{title}\n\n{body}"))
    checkpoint("design.md", design)

    acceptance = []
    if resumed.get("plan.md") and resumed.get("acceptance.json"):
        try:
            acceptance = json.loads(resumed["acceptance.json"])
            acceptance, acc_problems = gates.validate_scenarios(
                acceptance)
        except Exception:
            acceptance, acc_problems = [], ["unreadable"]
        if acceptance and not acc_problems:
            acc_problems = gates.scenario_plan_problems(
                acceptance, resumed["plan.md"])
            if acc_problems:
                log("resume: checkpoint acceptance fails the "
                    "label-contract fairness gate; engineer "
                    "re-runs: " + "; ".join(acc_problems)[:400])
                acceptance = []
        if acceptance and not acc_problems:
            plan = resumed["plan.md"]
            resumed_bee("engineer", "plan.md+acceptance.json")
        else:
            acceptance = []
    if not acceptance:
        raw_plan = run_bee("engineer", lambda: Bee("engineer").call(
            ENGINEER_SYS, f"Product request:\n{title}\n\n{body}\n\nDesign spec:\n{design}"))
        plan, acceptance, acc_problems = gates.extract_scenarios(
            raw_plan)
        if not acc_problems:
            acc_problems = gates.scenario_plan_problems(
                acceptance, plan)
        for repair_attempt in range(2):
            if not acc_problems:
                break
            # Engineer-only repair: full revised plan, because a
            # label-contract fault can only be fixed by amending
            # the plan prose (or the targets), not by re-emitting
            # scenarios alone. The programmer never sees either.
            log("engineer bee: sealed acceptance invalid "
                f"(repair {repair_attempt + 1}/2): "
                + "; ".join(acc_problems))
            raw_plan = run_bee("engineer", lambda: Bee("engineer").call(
                ENGINEER_SYS,
                "Your previous plan's sealed acceptance was "
                "invalid: " + "; ".join(acc_problems)
                + "\nReply with the FULL revised build plan "
                  "ending with exactly one fenced "
                  "beehive-scenarios JSON array (3-8 scenarios, "
                  "valid JSON). Every scenario target label must "
                  "appear verbatim in the plan prose as required "
                  "exact text.\n"
                + f"Product request:\n{title}\n\n{body}\n\n"
                  f"Design spec:\n{design}\n\n"
                  f"Previous plan:\n{plan}"))
            plan, acceptance, acc_problems = \
                gates.extract_scenarios(raw_plan)
            if not acc_problems:
                acc_problems = gates.scenario_plan_problems(
                    acceptance, plan)
        if acc_problems and typ == "web":
            set_failure("model-fixable", "engineer bee",
                        "sealed acceptance invalid after repair: "
                        + "; ".join(acc_problems))
            raise SystemExit(
                "engineer bee sealed acceptance invalid: "
                + "; ".join(acc_problems))
        if acc_problems:
            status["warnings"].append(
                "sealed acceptance invalid for android-apk ("
                + "; ".join(acc_problems)
                + "); compile + emulator gates still mandatory")
            acceptance = []
    # plan is the PUBLIC plan from here on: sealed scenarios removed.
    checkpoint("plan.md", plan)
    checkpoint("acceptance.json", json.dumps(acceptance, indent=1))
    status["acceptance"] = {
        "sealed": True, "count": len(acceptance),
        "ids": [str(sc.get("id", "?")) for sc in acceptance]}
    ledger("acceptance-sealed", count=len(acceptance))
    save_status()
    log(f"critic bee: {len(acceptance)} sealed acceptance "
        f"scenario(s) held by the critic; programmer plan has "
        f"them removed")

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
        status["bees"]["programmer"]["model"] = stats.get(
            "model_used", ULTRA)
        ledger("programmer-run", steps=stats.get("steps", 0),
               attempts=stats.get("attempts", 1),
               model=stats.get("model_used", ULTRA))
        save_status()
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
                    warnings=warnings, scenarios=acceptance)
                for w in warnings:
                    log("critic bee: warning (not a defect):", w)
                if warnings:
                    status["warnings"] = list(dict.fromkeys(
                        status.get("warnings", []) + warnings))
                    save_status()
        problems = list(dict.fromkeys(problems))
        # Sealed acceptance detail stays in the run log; repair
        # feedback to the programmer is sanitized (id + kind only).
        sanitized = []
        for prob in problems:
            if prob.startswith("scenario["):
                log("critic bee: sealed acceptance detail "
                    "(not sent to programmer): " + prob[:500])
                sanitized.append(
                    gates.sanitize_scenario_problem(prob))
            else:
                sanitized.append(prob)
        checkpoint("files.json", json.dumps(files))
        checkpoint("critic.json", json.dumps(
            {"problems": sanitized}, indent=1))
        ledger("critic-round", problems=len(sanitized))
        return sanitized, files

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
            ledger("judge-unjudged", reason=status["judge"])
            save_status()
            return []
        verdict, judged = visual_judge(shot, design, genre=genre,
                                       issue=f"{title}\n{body}")
        if verdict.startswith("judge-fatal:"):
            set_failure("fatal", "critic bee visual judge", verdict)
            raise RuntimeError(verdict)
        if judged:
            parsed = gates.parse_judge_verdict(verdict)
            status["judge"] = verdict[:1000]
            save_status()
            if parsed == "fail":
                return ["visual judge FAIL: " + verdict[:800]]
            if parsed == "pass":
                return []
            # Defense in depth: judged=True with a malformed
            # verdict is unjudged, never a pass.
            status["judge"] = ("unjudged: visual judge reply was "
                               "empty or malformed")
            save_status()
            return []
        status["judge"] = ("unjudged: " + verdict[:500]
                           if not verdict.startswith("unjudged:")
                           else verdict[:600])
        ledger("judge-unjudged", reason=status["judge"][:200])
        save_status()
        return []

    def check_qa_infra(problems):
        infra = [x for x in problems if x.startswith("qa-infra:")]
        if infra:
            raise QaInfraError("; ".join(infra))

    def build_and_critic():
        stats = {}
        resumed_files = {}
        if resumed.get("files.json"):
            try:
                resumed_files = json.loads(resumed["files.json"])
            except Exception:
                resumed_files = {}
        allowed = (("MainActivity.kt",) if typ == "android-apk"
                   else ("index.html", "style.css", "app.js"))
        if resumed_files and all(
                isinstance(resumed_files.get(n), str)
                for n in allowed):
            # Resume from the programmer checkpoint: restore the
            # files and let the critic re-check them first. A
            # platform fix + rerun then costs no programmer run
            # when the build was already good.
            for name in allowed:
                (ws / name).write_text(resumed_files[name])
            ledger("programmer-resumed", files=list(allowed))
            log("programmer bee: resumed from checkpoint files; "
                "critic re-checks before any new programmer run")
            problems, files = critic_round()
            check_qa_infra(problems)
        else:
            stats = program()
            problems, files = critic_round()
            check_qa_infra(problems)
        judge_fails = 0
        last_judge_problems = []
        if not problems:
            problems = maybe_judge(files)
            last_judge_problems = problems
            judge_fails += bool(problems)
        seen_defects = {}  # signature -> rounds presented (anti-loop)
        identical_rounds = 0
        previous_problems = None
        best_problems, best_files = list(problems), dict(files)
        # Web repair gains concentrate in early rounds and each
        # round is minutes of model time; APK compile repair
        # keeps the larger budget (new compiler errors per round).
        max_rounds = 12 if typ == "android-apk" else 6
        for repair_round in range(max_rounds):
            if not problems:
                break
            status["repair_rounds"] = repair_round + 1
            save_status()
            log(f"critic bee: defects found, focused repair round {repair_round + 1}/{max_rounds}:")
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
                log(f"critic bee: repair round errored ({failure_detail(e)[:200]}), re-checking workspace")
                ledger("repair-error", round=repair_round + 1,
                       detail=failure_detail(e)[:200])
            problems, files = critic_round()
            check_qa_infra(problems)
            if len(problems) < len(best_problems):
                best_problems, best_files = list(problems), dict(files)
            elif problems and len(problems) >= len(best_problems) + 3 \
                    and best_problems:
                # Repair regressed the build (benchmark issue #6:
                # 1 defect -> 8 after rewrites). Restore the best
                # files and stop visibly instead of compounding.
                log(f"critic bee: repair regressed defects "
                    f"{len(best_problems)} -> {len(problems)}; "
                    f"restoring best checkpoint and stopping")
                for fname, content in best_files.items():
                    (ws / fname).write_text(content)
                checkpoint("files.json", json.dumps(best_files))
                ledger("repair-regression-stop",
                       best=len(best_problems),
                       now=len(problems))
                return best_problems, best_files
            if problems and problems == previous_problems:
                identical_rounds += 1
            else:
                identical_rounds = 0
            previous_problems = list(problems)
            if problems and identical_rounds >= 2 \
                    and typ == "web":
                # Same defect set three critic rounds in a row:
                # repairs are not changing behavior. Stop visibly
                # instead of burning all 12 rounds (benchmark
                # issue #5 burned 20 minutes this way). Compile
                # repair for APK keeps its larger budget.
                log("critic bee: identical defect set for 3 "
                    "rounds; stopping repair early (visible)")
                ledger("repair-early-stop",
                       round=repair_round + 1)
                break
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
        status["result"] = f"failed: {failure_detail(e)}"
        if not status.get("failure"):
            set_failure(classify_exception(e),
                        "programmer/critic bees",
                        failure_detail(e),
                        retryable=classify_exception(e)
                        in ("transient", "infra"))
        save_status()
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
        set_failure("model-fixable", "critic bee",
                    "; ".join(problems)[:600])
        save_status()
        raise SystemExit("critic bee failed the build: " + "; ".join(problems))
    status["result"] = "built, ready to publish"
    ledger("ready-to-publish", repair_rounds=status["repair_rounds"],
           judge=(status["judge"] or "")[:80])
    save_status()
    log(f"beehive build OK, ready for publish job "
        f"(NVIDIA requests: {status['rate']['requests_total']}, "
        f"peak {status['rate']['peak_per_minute']}/min, "
        f"queued wait {status['rate']['queued_wait_s']}s)")

def main():
    """Every exit path writes status.json with a result and a
    failure taxonomy; publish never has to guess why a build died."""
    try:
        main_inner()
    except SystemExit as e:
        detail = failure_detail(e) if str(e).strip() else \
            "build stopped (no detail)"
        if not status.get("result"):
            status["result"] = f"failed: {detail}"
        if not status.get("failure") and \
                status["result"] != "built, ready to publish":
            set_failure("fatal", "factory", detail)
        save_status()
        raise
    except Exception as e:
        if not status.get("result"):
            status["result"] = f"failed: {failure_detail(e)}"
        if not status.get("failure"):
            set_failure(classify_exception(e), "factory",
                        failure_detail(e),
                        retryable=classify_exception(e)
                        in ("transient", "infra"))
        save_status()
        raise

if __name__ == "__main__":
    main()
