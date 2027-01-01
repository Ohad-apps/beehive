#!/usr/bin/env python3
"""Dry tests: issue parsing, gates, programmer isolation, continuation."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import factory, gates, programmer, ratelimit

# issue parsing
typ, kind, name = factory.parse_issue("[beehive] clock", "Type: web\nDestination: new:my-clock\n\nBuild a clock.")
assert (typ, kind, name) == ("web", "new", "my-clock")
typ, kind, name = factory.parse_issue("[beehive] x", "Destination: existing:old-app")
assert (typ, kind, name) == ("web", "existing", "old-app")
for bad in ("Type: rust\nDestination: new:x", "Type: web"):
    try:
        factory.parse_issue("[beehive] x", bad); assert False, bad
    except ValueError:
        pass

# static gates: good app passes, broken app fails with names
good = {"index.html": '<button id="go" onclick="start()">Go</button>',
        "style.css": "body{margin:0}",
        "app.js": "function start(){ document.getElementById('go').textContent = String(1+1); }"}
assert gates.static_gates(good) == [], gates.static_gates(good)
bad = {"index.html": '<div id="a"></div><div id="a"></div>',
       "style.css": "", "app.js": "missingFn();"}
problems = gates.static_gates(bad)
assert any("duplicate" in p for p in problems), problems
assert any("missingFn" in p for p in problems), problems

# programmer isolation: scrubbed env has NVIDIA key only, no GitHub
env = programmer.scrubbed_env("k", "/tmp/home", "/tmp/home/opencode.json")
assert env["NVIDIA_API_KEY"] == "k"
assert not any(k.startswith(("GITHUB", "GH_", "BEEHIVE")) for k in env)
cfg = programmer.make_config(factory.ULTRA)
assert cfg["permission"]["edit"]["index.html"] == "allow"
assert cfg["permission"]["edit"]["*"] == "deny"
assert cfg["agent"]["build"]["steps"] == programmer.DEFAULT_STEPS

# continuation: truncated output resumes instead of restarting
bee = factory.Bee("designer")
calls = []
def fake_once(messages, max_tokens):
    calls.append(messages)
    if len(calls) == 1:
        return "part one ", "thinking one", "length"
    assert messages[-1]["content"].startswith("Continue exactly")
    return "part two", "thinking two", "stop"
bee._once = fake_once
os.environ.setdefault("NVIDIA_API_KEY", "test")
assert bee.call("sys", "user") == "part one part two"
assert "thinking one" in factory.status["bees"]["designer"]["thinking"]

# rate limiter: 40/minute shared window, queue-and-wait, never drop.
# 45 requests needed -> 40 go out, the rest wait for the next minute,
# all 45 complete, peak stays 40.
assert ratelimit.MAX_PER_MINUTE == 40
assert factory.LIMITER.limit == 40
clock = {"t": 1000.0}
lim = ratelimit.RateLimiter(
    now=lambda: clock["t"],
    sleep=lambda s: clock.__setitem__("t", clock["t"] + s))
waits = [lim.acquire(f"req-{i}") for i in range(45)]
assert waits[:40] == [0.0] * 40, waits
assert waits[40] > 0 and waits[41:] == [0.0] * 4, waits
assert lim.total == 45, lim.total  # nothing dropped or economized
assert lim.peak_per_minute == 40, lim.peak_per_minute
snap = lim.snapshot()
assert snap["limit_per_minute"] == 40 and snap["requests_total"] == 45
assert snap["peak_per_minute"] == 40 and snap["queued_wait_s"] > 0
# programmer proxy config points OpenCode at the local limiter proxy
proxy_cfg = programmer.make_config(factory.ULTRA,
                                   base_url="http://127.0.0.1:9/v1")
assert proxy_cfg["provider"][programmer.PROVIDER_ID]["options"]["baseURL"] \
    == "http://127.0.0.1:9/v1"

# --- build-quality gates: layout fixtures (known-good / known-bad) ---
def rect(name, kind, x, y, w, h, ancestors=(), text=""):
    return {"name": name, "kind": kind, "x": x, "y": y, "w": w, "h": h,
            "ancestors": list(ancestors), "text": text}

# good layout: controls inside their panel (containment), no overlaps
good_rects = [
    rect("#board", "panel", 0, 0, 800, 500),
    rect("#hud", "panel", 0, 500, 800, 80),
    rect("#startBtn", "control", 20, 515, 120, 44, ancestors=[1], text="Start"),
    rect("#pauseBtn", "control", 160, 515, 120, 44, ancestors=[1], text="Pause"),
]
assert gates.overlap_problems(good_rects, "tablet 1280x800") == []
# bad: two controls stacked on each other, caught by name with a fix move
bad_rects = [
    rect("#startBtn", "control", 20, 20, 160, 48, text="Start"),
    rect("#restartBtn", "control", 30, 28, 160, 48, text="Restart"),
]
probs = gates.overlap_problems(bad_rects, "phone 390x844")
assert len(probs) == 1 and "#startBtn" in probs[0] \
    and "#restartBtn" in probs[0] and "Fix: move" in probs[0], probs
# slight touch (<=25% of smaller) is not flagged: no false positive
touch = [rect("#a", "control", 0, 0, 100, 40),
         rect("#b", "control", 90, 0, 100, 40)]
assert gates.overlap_problems(touch, "phone") == []
# control buried under an unrelated panel is flagged
buried = [rect("#goBtn", "control", 100, 100, 120, 44, text="Go"),
          rect("#overlayPanel", "panel", 90, 90, 300, 200)]
probs = gates.overlap_problems(buried, "tablet")
assert probs and "#goBtn" in probs[0], probs

# empty panels: known-bad caught, filled/media/control panels pass
probs = gates.empty_panel_problems(
    [{"name": "#sidePanel", "w": 300, "h": 400, "text_len": 0,
      "controls": 0, "media": False}], "tablet")
assert probs and "#sidePanel" in probs[0] and "empty" in probs[0], probs
assert gates.empty_panel_problems(
    [{"name": "#stats", "w": 300, "h": 400, "text_len": 120,
      "controls": 0, "media": False},
     {"name": "#board", "w": 600, "h": 400, "text_len": 0,
      "controls": 0, "media": True},
     {"name": "#tools", "w": 300, "h": 400, "text_len": 0,
      "controls": 3, "media": False}], "tablet") == []

# below fold: primary action on phone, game strictness, utility scroll ok
phone_controls = [rect("#nameInput", "control", 16, 120, 340, 44),
                  rect("#submitBtn", "control", 16, 900, 340, 48,
                       text="Submit")]
probs = gates.below_fold_problems(phone_controls, 390, 844,
                                  "phone 390x844", "utility")
assert probs and "#submitBtn" in probs[0] and "below the fold" in probs[0], probs
utility_scroll = [rect("#a", "control", 16, 100, 200, 44, text="Convert"),
                  rect("#extra", "control", 16, 1200, 200, 44, text="Details")]
assert gates.below_fold_problems(utility_scroll, 390, 844, "phone",
                                 "utility") == []
game_controls = [rect("#jumpBtn", "control", 16, 700, 120, 56, text="Jump"),
                 rect("#fireBtn", "control", 16, 900, 120, 56, text="Fire")]
probs = gates.below_fold_problems(game_controls, 390, 844, "phone", "game")
assert probs and "#fireBtn" in probs[0], probs
assert gates.below_fold_problems(game_controls[:1], 1280, 800,
                                 "tablet", "game") == []
none_visible = [rect("#late", "control", 16, 2000, 200, 44, text="Start")]
probs = gates.below_fold_problems(none_visible, 390, 844, "phone", "utility")
assert probs and "no control is visible" in probs[0], probs

# canvas pixels: blank caught, drawn/unsampled/small pass
probs = gates.canvas_problems(
    [{"name": "#gameCanvas", "w": 800, "h": 500, "sampled": True,
      "unique_colors": 1, "dominant_frac": 1.0}], "tablet")
assert probs and "#gameCanvas" in probs[0] and "blank" in probs[0], probs
assert gates.canvas_problems(
    [{"name": "#gameCanvas", "w": 800, "h": 500, "sampled": True,
      "unique_colors": 40, "dominant_frac": 0.55},
     {"name": "#gl", "w": 800, "h": 500, "sampled": False,
      "unique_colors": 0, "dominant_frac": 0},
     {"name": "#spark", "w": 60, "h": 30, "sampled": True,
      "unique_colors": 1, "dominant_frac": 1.0}], "tablet") == []
assert gates.blank_page_problem(
    {"text_len": 0, "controls": [], "drawing_canvas": False}, "phone")
assert gates.blank_page_problem(
    {"text_len": 0, "controls": [], "drawing_canvas": True}, "phone") == []

# --- genre-pack compliance ---
assert gates.detect_genre("Build a fish growth game") == "game"
assert gates.detect_genre("Genre: dashboard\nType: web") == "dashboard"
assert gates.detect_genre("A unit converter") == "utility"
good_game_design = ("Core loop: eat smaller fish, grow, avoid bigger "
                    "fish. Balance numbers: speed 220 px, damage 15 hp, "
                    "spawn every 2 seconds. Difficulty curve: faster "
                    "over time, each level adds enemies.")
good_game_code = ("<button>Restart</button> score 10 points; "
                  "if (hp<=0) show('Game over'); if (won) show('You win');")
assert gates.genre_problems("game", "fish game", good_game_design,
                            good_game_code) == []
bad_game = gates.genre_problems("game", "fish game", "A nice fish screen.",
                                "<canvas id='c'></canvas>")
joined = " ".join(bad_game)
for needle in ("core loop", "balance numbers", "difficulty curve",
               "win/lose", "restart"):
    assert needle in joined, (needle, bad_game)
dash_probs = gates.genre_problems(
    "dashboard", "metrics", "cards",
    "<canvas></canvas> cpu 72% mem 1.2 kg latency 340 ms")
assert dash_probs == [], dash_probs
assert gates.genre_problems("dashboard", "metrics", "cards",
                            "<div>42</div>")
assert gates.genre_problems(
    "utility", "converter", "input action result",
    "<input id='v'><button onclick='go()'>Convert</button>"
    "<div id='result'></div>") == []
assert gates.genre_problems("utility", "converter", "", "<div>hi</div>")

# judge prompt carries the genre checklist; publish unjudged marking
prompt = gates.judge_prompt("game", "design", "fish game")
assert "core loop" in prompt and "PASS or FAIL" in prompt
assert "disagreeable" in prompt and "Assume this build is broken" in prompt
assert "initial-screen" in prompt
import publish
assert publish.is_unjudged({"judge": "unjudged: visual judge unavailable (HTTP 503)"})
assert publish.is_unjudged({"judge": "skipped-503-unjudged: x"})
assert publish.is_unjudged({"judge": "unjudged: APK visual QA skipped: no device"})
assert not publish.is_unjudged({"judge": "PASS\nlooks good"})
assert not publish.is_unjudged({"judge": "FAIL\nblank board"})
# strict parsing: empty/malformed/hedged verdicts are UNJUDGED,
# never a silent pass (prior bug: empty judge reply counted PASS)
assert publish.is_unjudged({"judge": ""})
assert publish.is_unjudged({"judge": "Looks pretty good overall"})
assert publish.is_unjudged({"judge": "PASS looks good"})
assert gates.parse_judge_verdict("") == "unjudged"
assert gates.parse_judge_verdict("  \nFAIL\ndefects") == "fail"
assert gates.parse_judge_verdict("PASS: ok") == "pass"
assert gates.parse_judge_verdict("I think PASS") == "unjudged"
assert gates.judge_http_category(503) == "transient"
assert gates.judge_http_category(429) == "transient"
assert gates.judge_http_category(401) == "fatal"
assert gates.judge_http_category(403) == "fatal"

# APK screenshot QA: missing APK/adb is a visible skip, never a crash
qa_status, detail = gates.apk_screenshot("/nonexistent/app.apk",
                                         "/tmp/shot.png", "com.example.x",
                                         log=lambda *a: None)
assert qa_status == "skip" and detail, (qa_status, detail)

# --- click gate diagnostics: named button, cause, fix, full log tail ---
def diag(**kw):
    base = {"id": "startBtn", "text": "Start", "tag": "button",
            "disabled": False, "aria_disabled": "", "x": 20, "y": 20,
            "w": 160, "h": 48, "viewport_w": 1280, "viewport_h": 800,
            "center_in_viewport": True, "hit_name": "#startBtn",
            "hit_is_self": True, "animation_name": "none",
            "animation_duration": "0s",
            "animation_iteration_count": "1",
            "transition": "all 0s", "pointer_events": "auto",
            "visibility": "visible", "display": "inline-block",
            "opacity": "1"}
    base.update(kw)
    return base

pw_err = ("ElementHandle.click: Timeout 1500ms exceeded.\nCall log:\n"
          + "\n".join(f"  - waiting for element to be visible, enabled "
                      f"and stable, attempt {i}" for i in range(80))
          + "\n  - element is not stable")
# overlay-intercepted: named button + interceptor + concrete fix
d = gates.click_defect(diag(hit_name="#overlay", hit_is_self=False),
                       pw_err, "tablet 1280x800")
assert '#startBtn "Start"' in d and "intercepted by #overlay" in d, d
assert "pointer-events:none" in d and "center hit-test: #overlay" in d, d
assert d.endswith("element is not stable"), d[-200:]  # tail not cut mid-word
assert "attempt 0" not in d  # tail, not the whole log
# disabled / off-viewport / pointer-events causes each get their fix move
d = gates.click_defect(diag(id="saveBtn", text="Save", disabled=True),
                       pw_err, "tablet 1280x800")
assert '#saveBtn "Save"' in d and "is disabled" in d \
    and "enable the button" in d, d
d = gates.click_defect(diag(center_in_viewport=False, y=900,
                            hit_name="", hit_is_self=False),
                       pw_err, "tablet 1280x800")
assert "outside the 1280x800 viewport" in d \
    and "move the button into the viewport" in d, d
d = gates.click_defect(diag(pointer_events="none"), pw_err, "tablet")
assert "pointer-events:none" in d, d
# animated-but-clickable is force-clickable; obstructed/disabled is not
pulse = diag(animation_name="pulse", animation_duration="0.6s",
             animation_iteration_count="infinite")
assert gates.force_clickable(pulse)
assert not gates.force_clickable({**pulse, "hit_is_self": False,
                                  "hit_name": "#overlay"})
assert not gates.force_clickable({**pulse, "disabled": True})
assert not gates.force_clickable(diag())  # no animation: no force retry
d = gates.click_defect(pulse, pw_err, "tablet 1280x800",
                       force_err="force click also timed out")
assert "infinite animation 'pulse'" in d \
    and "stop the infinite animation" in d \
    and "force=True" in d, d
# defect signature is stable across rect/log changes (anti-loop key)
s1 = gates.defect_signature(gates.click_defect(
    diag(hit_name="#overlay", hit_is_self=False, x=20), pw_err, "tablet"))
s2 = gates.defect_signature(gates.click_defect(
    diag(hit_name="#overlay", hit_is_self=False, x=99, y=55),
    "totally different call log", "tablet"))
assert s1 == s2 and "#startbtn" in s1, (s1, s2)

# anti-loop escalation: silent rounds 1-2, explicit from round 3
seen = {}
defect = gates.click_defect(diag(hit_name="#overlay", hit_is_self=False),
                            pw_err, "tablet 1280x800")
assert factory.escalation_feedback([defect], seen) == ""
assert factory.escalation_feedback([defect], seen) == ""
esc = factory.escalation_feedback([defect], seen)
assert "same defect 3 rounds" in esc.lower(), esc
assert "previous fix did not change behavior" in esc, esc
assert "rewrite from scratch" in esc and "#startBtn" in esc, esc
# a different defect does not inherit the count
other = gates.click_defect(diag(id="saveBtn", text="Save", disabled=True),
                           pw_err, "tablet 1280x800")
assert factory.escalation_feedback([other], seen) == ""

# browser fixture (runs where Playwright is installed, e.g. scripts-ci;
# skipped visibly in the factory dry-test step before deps install)
try:
    import playwright  # noqa: F401
    have_playwright = True
except ImportError:
    have_playwright = False
if have_playwright:
    import tempfile
    good_app = {
        "index.html": ("<main><section class='panel'><h1>Converter</h1>"
                       "<input id='v' value='2'>"
                       "<button id='go' onclick='go()'>Convert</button>"
                       "<div id='result'>Result: -</div></section></main>"
                       "<script src='app.js'></script>"),
        "style.css": "body{margin:0;font-family:sans-serif} .panel{padding:16px}",
        "app.js": "function go(){document.getElementById('result')"
                  ".textContent='Result: '+(Number(document"
                  ".getElementById('v').value)*2);}"}
    with tempfile.TemporaryDirectory() as td:
        probs = gates.browser_gates(good_app, td + "/shot.jpg",
                                    genre="utility")
        assert probs == [], probs
        bad_app = {
            "index.html": ("<main><section class='panel' style='width:300px;"
                           "height:400px'></section>"
                           "<button id='a' style='position:absolute;left:10px;"
                           "top:10px;width:160px;height:48px'>Start</button>"
                           "<button id='b' style='position:absolute;left:20px;"
                           "top:16px;width:160px;height:48px'>Restart</button>"
                           "<canvas id='cv' width='800' height='500' "
                           "style='width:800px;height:500px'></canvas></main>"
                           "<script src='app.js'></script>"),
            "style.css": "body{margin:0}",
            "app.js": "document.getElementById('cv').getContext('2d')"
                      ".fillRect(0,0,800,500);"}
        probs = gates.browser_gates(bad_app, td + "/shot2.jpg",
                                    genre="game")
        joined = " ".join(probs)
        assert "overlaps" in joined, probs
        assert "empty" in joined, probs
        assert "blank" in joined, probs

        # click gate: overlay-intercepted button caught BY NAME with
        # the interceptor and the fix move (run 53126589572 regression)
        overlay_app = {
            "index.html": ("<main><h1>Game</h1>"
                           "<button id='startBtn' style='width:160px;"
                           "height:48px'>Start</button>"
                           "<div id='overlay' style='position:absolute;"
                           "left:0;top:0;width:400px;height:300px;"
                           "background:rgba(0,0,0,0.4);z-index:10'></div>"
                           "<div id='result'>Result: ready</div></main>"
                           "<script src='app.js'></script>"),
            "style.css": "body{margin:0;font-family:sans-serif}",
            "app.js": "document.getElementById('startBtn').onclick="
                      "function(){};"}
        probs = gates.browser_gates(overlay_app, td + "/shot3.jpg",
                                    genre="utility")
        click_probs = [p for p in probs if p.startswith("click[")]
        assert click_probs, probs
        assert '#startBtn "Start"' in click_probs[0], click_probs
        assert "intercepted by #overlay" in click_probs[0], click_probs
        assert "pointer-events:none" in click_probs[0], click_probs
        assert "Call log" in click_probs[0], click_probs

        # click gate: continuously-animated but enabled/unobstructed
        # button passes via force click, warning recorded, no defect
        animated_app = {
            "index.html": ("<link rel='stylesheet' href='style.css'>"
                           "<main><h1>Game</h1>"
                           "<button id='pulseBtn' style='width:160px;"
                           "height:48px;margin-left:40px;animation:pulse "
                           "0.4s linear infinite'>Play</button>"
                           "<div id='result'>Result: ready</div></main>"
                           "<script src='app.js'></script>"),
            "style.css": ("body{margin:0;font-family:sans-serif} "
                          "@keyframes pulse{from{transform:"
                          "translateX(-20px)}to{transform:"
                          "translateX(20px)}}"),
            "app.js": "document.getElementById('pulseBtn').onclick="
                      "function(){document.getElementById('result')"
                      ".textContent='Result: playing';};"}
        warnings = []
        probs = gates.browser_gates(animated_app, td + "/shot4.jpg",
                                    genre="utility", warnings=warnings)
        assert not [p for p in probs if p.startswith("click[")], probs
        assert warnings and '#pulseBtn "Play"' in warnings[0] \
            and "pulse" in warnings[0] \
            and "not a defect" in warnings[0], warnings

        # click gate: disabled button caught by name with enable fix
        disabled_app = {
            "index.html": ("<main><h1>Form</h1>"
                           "<button id='saveBtn' disabled style='width:"
                           "160px;height:48px'>Save</button>"
                           "<div id='result'>Result: ready</div></main>"
                           "<script src='app.js'></script>"),
            "style.css": "body{margin:0;font-family:sans-serif}",
            "app.js": "document.getElementById('saveBtn').onclick="
                      "function(){};"}
        warnings = []
        probs = gates.browser_gates(disabled_app, td + "/shot5.jpg",
                                    genre="utility",
                                    warnings=warnings)
        # Disabled-on-load is not a defect by itself (legit for
        # invalid forms); a page with ONLY a disabled button fails
        # zero-interactions and names the disabled button.
        click_probs = [p for p in probs if p.startswith("click[")]
        assert click_probs, probs
        assert "zero interactions" in click_probs[0], click_probs
        assert '#saveBtn "Save"' in click_probs[0], click_probs
        assert not any("not clickable" in p for p in probs), probs
        assert warnings and "disabled on load" in warnings[0], warnings
    print("browser layout + click-gate fixtures passed")
else:
    print("playwright not installed: browser layout fixtures skipped "
          "(scripts-ci installs it)")

print("build-quality gate fixtures passed")


# --- programmer startup-silence recovery (benchmark issue #3) ---
# Silent >180s with steps=0: kill, retry once fresh session on the
# same model, then visible fallback to Super. Mid-work silence
# (steps > 0) keeps the 600s watchdog and is never retried.
assert programmer.STARTUP_SILENCE_S == 180
assert programmer.SILENCE_S == 600
import apk_qa
import publish as publish_mod

def silent_run_factory(failures):
    """Fake run_opencode: raises StartupSilenceError `failures`
    times, then returns stats. Records (model, session_id)."""
    calls = []
    def fake(prompt, workspace, model, api_key, session_id=None,
             log=print, **kwargs):
        calls.append((model, session_id))
        if len(calls) <= failures:
            raise programmer.StartupSilenceError(
                "opencode silent 180s at startup (watchdog), steps=0")
        return {"steps": 3, "session_id": "sess-new"}
    return fake, calls

logs, fallbacks = [], []
fake, calls = silent_run_factory(2)
stats = programmer.run_opencode_resilient(
    "p", "/tmp/ws", factory.ULTRA, "k", fallback_model=factory.SUPER,
    session_id="sess-old", log=logs.append, _run=fake,
    on_fallback=lambda old, new: fallbacks.append((old, new)))
assert calls == [(factory.ULTRA, "sess-old"), (factory.ULTRA, None),
                 (factory.SUPER, None)], calls  # fresh sessions
assert stats["attempts"] == 3 and stats["model_used"] == factory.SUPER
assert fallbacks == [(factory.ULTRA, factory.SUPER)], fallbacks
joined = "\n".join(logs)
assert "STARTUP SILENCE on attempt 1/3" in joined, joined
assert "attempt 2/3 (retry, fresh session)" in joined, joined
assert "MODEL FALLBACK" in joined and factory.SUPER in joined, joined
# one silence then success: same model, no fallback recorded
logs, fallbacks = [], []
fake, calls = silent_run_factory(1)
stats = programmer.run_opencode_resilient(
    "p", "/tmp/ws", factory.ULTRA, "k", fallback_model=factory.SUPER,
    log=logs.append, _run=fake,
    on_fallback=lambda old, new: fallbacks.append((old, new)))
assert calls == [(factory.ULTRA, None), (factory.ULTRA, None)], calls
assert stats["attempts"] == 2 and not fallbacks
# silence on every attempt fails visibly after the Super attempt
fake, calls = silent_run_factory(99)
try:
    programmer.run_opencode_resilient(
        "p", "/tmp/ws", factory.ULTRA, "k",
        fallback_model=factory.SUPER, log=lambda *a: None, _run=fake)
    assert False, "expected StartupSilenceError"
except programmer.StartupSilenceError:
    pass
assert len(calls) == 3, calls
# mid-work watchdog / other errors propagate at once, no retry
def midwork_run(prompt, workspace, model, api_key, session_id=None,
                log=print, **kwargs):
    midwork_run.calls += 1
    raise TimeoutError("opencode silent 600s (watchdog), steps=5")
midwork_run.calls = 0
try:
    programmer.run_opencode_resilient(
        "p", "/tmp/ws", factory.ULTRA, "k",
        fallback_model=factory.SUPER, log=lambda *a: None,
        _run=midwork_run)
    assert False, "expected TimeoutError"
except programmer.StartupSilenceError:
    assert False, "mid-work silence must not become startup silence"
except TimeoutError:
    pass
assert midwork_run.calls == 1

# watchdog timing with a fake opencode binary: no output at all is
# startup silence (short limit); output + a finished step then
# silence is the plain mid-work watchdog, not startup recovery.
import stat, tempfile, time
from pathlib import Path as _Path
with tempfile.TemporaryDirectory() as td:
    silent_bin = _Path(td) / "opencode-silent"
    silent_bin.write_text("#!/bin/sh\nsleep 30\n")
    silent_bin.chmod(silent_bin.stat().st_mode | stat.S_IEXEC)
    t0 = time.time()
    try:
        programmer.run_opencode(
            "p", _Path(td) / "ws1", factory.ULTRA, "k",
            binary=str(silent_bin), log=lambda *a: None,
            startup_silence_s=1, silence_s=60, timeout_s=60)
        assert False, "expected StartupSilenceError"
    except programmer.StartupSilenceError as e:
        assert "steps=0" in str(e), e
    assert time.time() - t0 < 10, "startup kill must be prompt"
    stepped_bin = _Path(td) / "opencode-stepped"
    stepped_bin.write_text(
        "#!/bin/sh\n"
        "echo '{\"type\": \"step_finish\", \"part\": "
        "{\"reason\": \"stop\", \"tokens\": {\"total\": 1}}}'\n"
        "sleep 30\n")
    stepped_bin.chmod(stepped_bin.stat().st_mode | stat.S_IEXEC)
    t0 = time.time()
    try:
        programmer.run_opencode(
            "p", _Path(td) / "ws2", factory.ULTRA, "k",
            binary=str(stepped_bin), log=lambda *a: None,
            startup_silence_s=1, silence_s=2, timeout_s=60)
        assert False, "expected mid-work TimeoutError"
    except programmer.StartupSilenceError:
        assert False, "steps>0 silence is mid-work, not startup"
    except TimeoutError as e:
        assert "steps=1" in str(e), e
    assert time.time() - t0 >= 2, "mid-work watchdog not shortened"

# --- deferred APK QA: metadata, verdicts, publish merge ---
meta = factory.apk_qa_metadata(
    {"MainActivity.kt": "package com.example.game\nclass MainActivity"},
    "my-game", "game", "[beehive] game", "Type: android-apk")
assert meta["package"] == "com.example.game" and meta["genre"] == "game"
assert "android-apk" in meta["issue"]
meta = factory.apk_qa_metadata({"MainActivity.kt": "class MainActivity"},
                               "my-game", "utility", "t", "b")
assert meta["package"] == "com.ohadapps.mygame", meta
assert factory.PENDING_APK_QA.startswith("pending-apk-qa")

def qa_out(td, meta_dict=None):
    out = _Path(td)
    (out / "qa.json").write_text(json.dumps(
        meta_dict or {"package": "com.example.game", "genre": "game",
                      "issue": "fish game"}))
    (out / "design.md").write_text("design")
    return out

with tempfile.TemporaryDirectory() as td:
    out = qa_out(td)
    # emulator skip -> visible unjudged verdict file
    v = apk_qa.run_qa(out, log=lambda *a: None,
                      screenshot_fn=lambda *a, **k: ("skip", "no device"))
    assert v["qa_status"] == "skip" and not v["judged"], v
    assert v["judge"].startswith("unjudged: APK visual QA skipped"), v
    assert json.loads((out / "qa-verdict.json").read_text()) == v
    # app crash -> crash verdict (publish blocks)
    v = apk_qa.run_qa(out, log=lambda *a: None,
                      screenshot_fn=lambda *a, **k: ("crash", "exited"))
    assert v["qa_status"] == "crash" and "failed" in v["apk_visual_qa"], v
    # screenshot ok + judge PASS / FAIL / 503
    ok_shot = lambda *a, **k: ("ok", "screenshot captured (12345 bytes)")
    v = apk_qa.run_qa(out, log=lambda *a: None, screenshot_fn=ok_shot,
                      judge_fn=lambda *a, **k: ("PASS\nlooks right", True))
    assert v["qa_status"] == "pass" and v["judged"], v
    v = apk_qa.run_qa(out, log=lambda *a: None, screenshot_fn=ok_shot,
                      judge_fn=lambda *a, **k: ("FAIL\nblank board", True))
    assert v["qa_status"] == "fail" and v["judged"], v
    v = apk_qa.run_qa(
        out, log=lambda *a: None, screenshot_fn=ok_shot,
        judge_fn=lambda *a, **k: ("visual judge unavailable (HTTP 503)",
                                  False))
    assert v["qa_status"] == "skip" and not v["judged"], v
    assert v["judge"].startswith("unjudged: visual judge unavailable"), v
    # unexpected error still writes a visible skip verdict
    def boom(*a, **k):
        raise RuntimeError("adb exploded")
    v = apk_qa.run_qa(out, log=lambda *a: None, screenshot_fn=boom)
    assert v["qa_status"] == "skip" and "adb exploded" in v["judge"], v

def apk_status():
    return {"type": "android-apk", "result": "built, ready to publish",
            "judge": factory.PENDING_APK_QA, "apk_visual_qa": "deferred",
            "bees": {"critic": {"state": "done"}}}

st = publish_mod.apply_qa_verdict(apk_status(), {
    "qa_status": "pass", "judged": True, "apk_visual_qa": "shot ok",
    "judge": "PASS\nlooks right"})
assert st["result"] == "built, ready to publish"
assert not publish_mod.is_unjudged(st) and st["judge"].startswith("PASS")
st = publish_mod.apply_qa_verdict(apk_status(), {
    "qa_status": "fail", "judged": True, "apk_visual_qa": "shot ok",
    "judge": "FAIL\nblank board"})
assert st["result"].startswith("apk visual QA fail"), st
assert st["bees"]["critic"]["state"] == "failed"
st = publish_mod.apply_qa_verdict(apk_status(), {
    "qa_status": "crash", "judged": False,
    "apk_visual_qa": "failed: exited", "judge": "APK visual QA failed"})
assert st["result"].startswith("apk visual QA crash"), st
st = publish_mod.apply_qa_verdict(apk_status(), {
    "qa_status": "skip", "judged": False,
    "apk_visual_qa": "skipped: no device",
    "judge": "unjudged: APK visual QA skipped: no device"})
assert st["result"] == "built, ready to publish"
assert publish_mod.is_unjudged(st)
# missing verdict + pending judge = visible unjudged, never judged
st = publish_mod.apply_qa_verdict(apk_status(), None)
assert st["result"] == "built, ready to publish"
assert publish_mod.is_unjudged(st) and "verdict missing" in st["judge"], st
# web builds and failed builds untouched by QA merge
web = {"type": "web", "result": "built, ready to publish",
       "judge": "PASS", "bees": {}}
assert publish_mod.apply_qa_verdict(dict(web), None) == web
failed = apk_status(); failed["result"] = "critic failed: x"
assert publish_mod.apply_qa_verdict(failed, None)["judge"] == \
    factory.PENDING_APK_QA

# workflow shape: emulator only in apk-qa, never in build; publish
# needs both jobs and reads the verdict artifact
wf_path = _Path(__file__).parent.parent / ".github" / "workflows" \
    / "factory.yml"
if wf_path.exists():
    wf = wf_path.read_text()
    build_section = wf.split("  apk-qa:")[0]
    assert "android-emulator-runner" not in build_section, \
        "emulator must not run during the bees"
    assert wf.count("android-emulator-runner") == 1, wf
    assert "scripts/apk_qa.py" in wf and "beehive-qa-out" in wf
    assert "needs: [build, apk-qa]" in wf
    assert "scripts/factory.py" in build_section
    # concurrency: one factory run account-wide (40/min is per
    # account); apk-qa keyed to the parsed Type output, never to a
    # body substring a web issue could mention in prose
    assert "group: beehive-factory" in wf
    assert "cancel-in-progress: false" in wf
    assert "needs.build.outputs.type == 'android-apk'" in wf
    assert "contains(github.event.issue.body, 'android-apk')" not in wf
    assert "scripts/preflight.py" in wf
    assert "scripts/resume.py" in wf
    assert "beehive-out-issue-" in wf

print("startup-silence recovery + deferred APK QA fixtures passed")

print("all beehive dry tests passed")

# --- universal QA layers + free APIs ---
import apis
assert apis.VERIFIED == 169 and apis.CORS_OK == 158, apis.catalog_summary()
assert len(apis.catalog_text().splitlines()) == 169
cdn = {"index.html": "<script src='https://esm.sh/three'></script>",
       "style.css": "", "app.js": "fetch('https://api.open-meteo.com/v1/forecast')"}
probs = apis.external_url_problems(cdn, "web")
assert any("esm.sh" in p and "not" in p for p in probs), probs
assert any("without try/catch" in p for p in probs), probs
ok_api = {"index.html": "", "style.css": "",
          "app.js": "async function f(){try{await fetch('https://api.open-meteo.com/v1/forecast')}catch(e){showError()}}"}
assert apis.external_url_problems(ok_api, "web") == []
nocors = {"index.html": "", "style.css": "",
          "app.js": "async function f(){try{await fetch('https://www.fruityvice.com/api/fruit/apple')}catch(e){}}"}
assert any("no CORS" in p for p in apis.external_url_problems(nocors, "web"))
assert apis.external_url_problems(nocors, "android-apk") == []
sc, probs = gates.parse_scenarios(
    'plan\n```beehive-scenarios\n['
    '{"id":"AC1","criterion":"x","steps":['
    '{"action":"click","role":"button","name":"Start"},'
    '{"action":"assertText","text":"Running"}]},'
    '{"id":"AC2","criterion":"y","steps":['
    '{"action":"assertVisible","role":"button","name":"Reset"}]},'
    '{"id":"AC3","criterion":"z","steps":['
    '{"action":"assertState","path":"timer","gt":0}]}]\n```')
assert len(sc) == 3 and probs == [], (sc, probs)
# a one-check hidden key is rejected as too weak
sc, probs = gates.parse_scenarios(
    '```beehive-scenarios\n[{"id":"AC1","criterion":"x","steps":['
    '{"action":"assertText","text":"hi"}]}]\n```')
assert probs and "3-8" in probs[0], probs
sc, probs = gates.parse_scenarios(
    '```beehive-scenarios\n[{"id":"AC1","steps":[{"action":"teleport"}]}]\n```')
assert sc == [] and probs, (sc, probs)
assert gates.visible_bad_text("Score NaN undefined Infinity") == \
    ["Infinity", "NaN", "undefined"] or set(
        gates.visible_bad_text("Score NaN undefined")) == {"NaN", "undefined"}
assert gates.progress_changed({"score": 0}, {"score": 5}, "", "")
assert not gates.progress_changed({"score": 5}, {"score": 5}, "Score 5", "Score 5")
print("universal QA + free API unit fixtures passed")

if have_playwright:
    import tempfile
    # wingsuit-like: auto-start game, instant game over, every button
    # hidden, no __appState, no progress -> must FAIL with named defects
    wingsuit_like = {
        "index.html": ("<main><h1>Wingsuit</h1><canvas id='cv' width='900' "
                       "height='500' style='width:900px;height:500px'></canvas>"
                       "<div id='hud'>Distance: 0</div>"
                       "<div id='end' style='display:none'>Game Over "
                       "<button id='restart'>Restart</button></div></main>"
                       "<script src='app.js'></script>"),
        "style.css": "body{margin:0}",
        "app.js": ("const c=document.getElementById('cv').getContext('2d');"
                   "c.fillStyle='skyblue';c.fillRect(0,0,900,500);"
                   "setTimeout(()=>{document.getElementById('end')"
                   ".style.display='block';},300);")}
    good_timer = {
        "index.html": ("<main><h1>Timer</h1><div id='t'>Time: 25</div>"
                       "<button id='start'>Start</button>"
                       "<button id='reset'>Reset</button></main>"
                       "<script src='app.js'></script>"),
        "style.css": "body{margin:0;font-family:sans-serif}",
        "app.js": ("let left=25,timer=null;"
                   "window.__appState={screen:'ready',timer:left,alive:true};"
                   "function show(){document.getElementById('t')"
                   ".textContent='Time: '+left;"
                   "window.__appState.timer=left;}"
                   "document.getElementById('start').onclick=()=>{"
                   "window.__appState.screen='running';"
                   "timer=setInterval(()=>{left--;show();},500);show();};"
                   "document.getElementById('reset').onclick=()=>{"
                   "clearInterval(timer);left=25;"
                   "window.__appState.screen='ready';show();};")}
    plan = ('```beehive-scenarios\n[{"id":"AC1","criterion":'
            '"Given timer, When Start, Then timer decreases","steps":'
            '[{"action":"click","role":"button","name":"Start"},'
            '{"action":"wait","ms":1600},'
            '{"action":"assertState","path":"timer","gt":0}]},'
            '{"id":"AC2","criterion":"reset visible","steps":'
            '[{"action":"assertVisible","role":"button",'
            '"name":"Reset"}]},'
            '{"id":"AC3","criterion":"time shown","steps":'
            '[{"action":"assertText","text":"Time:"}]}]\n```')
    with tempfile.TemporaryDirectory() as td:
        probs = gates.browser_gates(wingsuit_like, td + "/w.jpg",
                                    genre="game")
        joined = " ".join(probs)
        assert "does not respond" in joined, probs
        assert "within 2" in joined, probs
        assert "__appState" in joined, probs
        probs = gates.browser_gates(good_timer, td + "/t.jpg",
                                    genre="utility", plan_text=plan)
        assert probs == [], probs
    print("universal QA browser regression fixtures passed")

# --- sealed acceptance, taxonomy, destination safety, isolation ---
# destination validation: factory repo and invalid names refused
for bad_body in (
        "Type: web\nDestination: existing:beehive",
        "Type: web\nDestination: new:beehive",
        "Type: web\nDestination: new:-bad",
        "Type: web\nDestination: new:bad..name",
        "Type: web\nDestination: new:bad.git",
        "Type: web\nDestination: new:.github",
        "Type: web\nDestination: new:ok\nDestination: new:other",
        "Type: web\nType: android-apk\nDestination: new:ok"):
    try:
        factory.parse_issue("[beehive] x", bad_body)
        assert False, bad_body
    except ValueError:
        pass
assert factory.parse_issue(
    "[beehive] x", "Type: android-apk\nDestination: new:my-app_2") \
    == ("android-apk", "new", "my-app_2")
# a web issue mentioning android-apk in prose stays web
assert factory.parse_issue(
    "[beehive] x",
    "Type: web\nDestination: new:site\n\nLike the android-apk "
    "version, but a website.")[0] == "web"

# sealed acceptance: extracted, removed from programmer plan,
# sanitized repair feedback leaks no steps/values/criterion
plan_text = (
    "Build a timer. Start button, result area.\n"
    "```beehive-scenarios\n"
    '[{"id":"AC1","criterion":"Given timer When Start Then '
    'secret-threshold reached","steps":['
    '{"action":"click","role":"button","name":"Start"},'
    '{"action":"wait","ms":1000},'
    '{"action":"assertState","path":"timer","lt":42}]},'
    '{"id":"AC2","criterion":"reset visible","steps":['
    '{"action":"assertVisible","role":"button","name":"Reset"}]},'
    '{"id":"AC3","criterion":"status shown","steps":['
    '{"action":"assertText","text":"Ready"}]}]\n```\n')
public, scenarios, probs = gates.extract_scenarios(plan_text)
assert probs == [] and len(scenarios) == 3, (scenarios, probs)
assert "beehive-scenarios" not in public
assert "secret-threshold" not in public and "42" not in public
assert "sealed" in public
public2, scenarios2, probs2 = gates.extract_scenarios("no block")
assert scenarios2 == [] and probs2, probs2
detail = ("scenario[AC1]: FAILED kind=state (__appState.timer=99 "
          "not < 42). Criterion: secret-threshold reached")
clean = gates.sanitize_scenario_problem(detail)
assert "AC1" in clean and "state" in clean
assert "42" not in clean and "secret" not in clean and "99" not in clean

# failure taxonomy classification: transient-only retry
assert factory.classify_http(429) == "transient"
assert factory.classify_http(503) == "transient"
assert factory.classify_http(401) == "fatal"
assert factory.classify_http(400) == "fatal"
assert factory.failure_detail(RuntimeError("")) != ""
assert "RuntimeError" in factory.failure_detail(RuntimeError(""))

# programmer isolation: no bash wildcard, proxy pinned
cfg = programmer.make_config(factory.ULTRA)
bash = cfg["permission"]["bash"]
assert bash["*"] == "deny"
assert not any("*" in k and v == "allow" for k, v in bash.items()), bash
assert programmer.proxy_path_allowed("POST", "/v1/chat/completions")
assert not programmer.proxy_path_allowed("GET", "/v1/models")
assert not programmer.proxy_path_allowed("POST", "/v1/files")
assert not programmer.proxy_path_allowed(
    "POST", "/v1/chat/completions/../files")
assert not programmer.proxy_path_allowed("DELETE", "/v1/chat/completions")

# publish defense in depth
assert publish.validate_publish_target(
    {"destination": "new:my-app", "type": "web"},
    {"index.html": "<h1>x</h1>", "style.css": "body{}",
     "app.js": "1"}) == ("new", "my-app")
for bad_status, bad_files in (
        ({"destination": "existing:beehive", "type": "web"},
         {"index.html": "x"}),
        ({"destination": "new:ok", "type": "web"},
         {"index.html": "x", ".github/workflows/evil.yml": "x"}),
        ({"destination": "new:ok", "type": "web"},
         {"../escape.html": "x"}),
        ({"destination": "new:ok", "type": "rust"},
         {"index.html": "x"}),
        ({"destination": "new:ok", "type": "web"},
         {"index.html": "  "})):
    try:
        publish.validate_publish_target(bad_status, bad_files)
        assert False, (bad_status, bad_files)
    except RuntimeError:
        pass
# projects.json: failed read refuses overwrite (no data loss)
_orig_api = publish.api
publish.api = lambda *a, **k: (500, {"message": "boom"})
try:
    publish.get_json_file_strict("Ohad-apps/beehive",
                                 "projects.json", "t", [])
    assert False, "expected strict read failure"
except RuntimeError as e:
    assert "refusing to overwrite" in str(e)
publish.api = lambda *a, **k: (404, {"message": "not found"})
assert publish.get_json_file_strict(
    "Ohad-apps/beehive", "projects.json", "t", []) == []
publish.api = _orig_api
# Pages verification failure is reported, not claimed published
publish.api = lambda *a, **k: (422, {"message": "no pages"})
ok, detail = publish.ensure_pages("Ohad-apps/x", "t")
assert not ok and "Pages" in detail, detail
publish.api = _orig_api
# malformed judged PASS verdict file becomes unjudged
st = publish.apply_qa_verdict(
    {"type": "android-apk", "result": "built, ready to publish",
     "judge": factory.PENDING_APK_QA, "bees": {}},
    {"qa_status": "pass", "judged": True, "apk_visual_qa": "ok",
     "judge": ""})
assert publish.is_unjudged(st), st

# checkpoint/resume fingerprint gate
import resume as resume_mod
arts = [{"name": "beehive-out-issue-9", "expired": False,
         "created_at": "2027-01-01T00:00:00Z",
         "workflow_run": {"id": 111}},
        {"name": "beehive-out-issue-9", "expired": False,
         "created_at": "2027-01-02T00:00:00Z",
         "workflow_run": {"id": 222}},
        {"name": "beehive-out-issue-9", "expired": True,
         "created_at": "2027-01-03T00:00:00Z",
         "workflow_run": {"id": 333}}]
picked = resume_mod.pick_artifact(arts, "beehive-out-issue-9", 222)
assert picked["workflow_run"]["id"] == 111, picked
with tempfile.TemporaryDirectory() as td:
    ck = _Path(td) / "checkpoints"
    ck.mkdir()
    (ck / "meta.json").write_text(json.dumps({
        "fingerprint": factory.issue_fingerprint("t", "b"),
        "type": "web", "destination": "new:app", "issue": 9}))
    (ck / "design.md").write_text("design")
    os.environ["BEEHIVE_RESUME_DIR"] = td
    got = factory.load_resume("t", "b", "web", "new", "app")
    assert got.get("design.md") == "design", got
    assert factory.load_resume("t", "CHANGED", "web", "new",
                               "app") == {}
    del os.environ["BEEHIVE_RESUME_DIR"]

# console/API false positives + SVG namespace URLs
assert gates.is_external_console_noise(
    "Failed to load resource: net::ERR_FAILED",
    "https://api.example.com/data")
assert not gates.is_external_console_noise(
    "Uncaught TypeError: x is not a function",
    "http://127.0.0.1:9/app.js")
assert apis.external_url_problems(
    {"index.html": "<svg xmlns='http://www.w3.org/2000/svg'></svg>",
     "style.css": "", "app.js": "1"}, "web") == []
print("sealed acceptance + taxonomy + isolation fixtures passed")

if have_playwright:
    with tempfile.TemporaryDirectory() as td:
        # disabled + enabled: passes, disabled skipped with warning
        mixed_app = {
            "index.html": ("<main><h1>Form</h1><input id='v'>"
                           "<button id='saveBtn' disabled>Save</button>"
                           "<button id='goBtn'>Convert</button>"
                           "<div id='result'>Result: -</div></main>"
                           "<script src='app.js'></script>"),
            "style.css": "body{margin:0;font-family:sans-serif}",
            "app.js": ("document.getElementById('goBtn').onclick="
                       "function(){document.getElementById('result')"
                       ".textContent='Result: done';};")}
        warnings = []
        probs = gates.browser_gates(mixed_app, td + "/m.jpg",
                                    genre="utility",
                                    warnings=warnings)
        assert probs == [], probs
        assert any("disabled on load" in w for w in warnings), warnings
        # judge screenshot is the INITIAL screen: clicking changes
        # the page, initial and after-clicks shots must differ
        assert _Path(td + "/m.jpg").exists()
        assert _Path(td + "/m-after-clicks.jpg").exists()
        assert _Path(td + "/m.jpg").read_bytes() != \
            _Path(td + "/m-after-clicks.jpg").read_bytes()
        # sealed scenarios execute via the scenarios parameter
        probs = gates.browser_gates(
            mixed_app, td + "/s.jpg", genre="utility",
            scenarios=[{"id": "AC1", "criterion": "convert works",
                        "steps": [
                            {"action": "click", "role": "button",
                             "name": "Convert"},
                            {"action": "assertText",
                             "text": "Result: done"}]}])
        assert probs == [], probs
        probs = gates.browser_gates(
            mixed_app, td + "/s2.jpg", genre="utility",
            scenarios=[{"id": "AC9", "criterion": "secret",
                        "steps": [
                            {"action": "assertText",
                             "text": "never-visible-text"}]}])
        assert any(p.startswith("scenario[AC9]")
                   and "kind=text" in p for p in probs), probs
    print("disabled/initial-screenshot/sealed browser fixtures passed")


# sealed-key fairness: targets must be named in the public plan
fair = [{"id": "AC1", "criterion": "x", "steps": [
    {"action": "click", "role": "button", "name": "15 min"},
    {"action": "assertText", "text": "Running"}]}]
assert gates.scenario_plan_problems(
    fair, 'Preset button "15 min" and status "Running".') == []
unfair = [{"id": "AC1", "criterion": "x", "steps": [
    {"action": "click", "role": "button", "name": "15 min"},
    {"action": "assertText", "text": "Running"}]}]
probs = gates.scenario_plan_problems(
    unfair, "Preset buttons for five, fifteen minutes.")
assert probs and "15 min" in probs[0], probs
# sanitized locator feedback: count/role hint, still no sealed name
clean = gates.sanitize_scenario_problem(
    "scenario[AC5]: FAILED kind=locator invalid locator(s): "
    "click target button Reset resolves to 4 elements (need 1)")
assert "matches 4 elements" in clean and "Reset" not in clean, clean
clean = gates.sanitize_scenario_problem(
    "scenario[AC1]: FAILED kind=locator invalid locator(s): "
    "click target button 15 min resolves to 0 elements (need 1)")
assert "No button" in clean and "15 min" not in clean, clean
# defect signatures keep acceptance ids distinct
assert gates.defect_signature(
    "acceptance[AC1]: sealed check failed (locator): x") != \
    gates.defect_signature(
        "acceptance[AC5]: sealed check failed (locator): x")
print("sealed-key fairness fixtures passed")

if have_playwright:
    with tempfile.TemporaryDirectory() as td:
        # Exact accessible names + state-dependent visibility:
        # "5 min" must not match "15 min"/"25 min" (substring
        # matching), Pause hidden until Start is assertNotVisible-
        # valid, and Resume appearing later is found at its step.
        preset_app = {
            "index.html": ("<main><h1>Timer</h1>"
                           "<button id='p5'>5 min</button>"
                           "<button id='p15'>15 min</button>"
                           "<button id='p25'>25 min</button>"
                           "<button id='start'>Start</button>"
                           "<button id='pause' style='display:none'>"
                           "Pause</button>"
                           "<div id='result'>Result: Ready</div>"
                           "</main><script src='app.js'></script>"),
            "style.css": "body{margin:0;font-family:sans-serif}",
            "app.js": ("document.getElementById('start').onclick="
                       "function(){document.getElementById('pause')"
                       ".style.display='inline-block';"
                       "document.getElementById('result')"
                       ".textContent='Result: Running';};"
                       "['p5','p15','p25','pause'].forEach(function(id){"
                       "document.getElementById(id).onclick=function(){"
                       "document.getElementById('result').textContent="
                       "'Result: '+id+' selected';};});")}
        probs = gates.browser_gates(
            preset_app, td + "/p.jpg", genre="utility",
            scenarios=[
                {"id": "AC1", "criterion": "pause hidden at load",
                 "steps": [
                     {"action": "assertNotVisible", "role": "button",
                      "name": "Pause"},
                     {"action": "click", "role": "button",
                      "name": "Start"},
                     {"action": "assertVisible", "role": "button",
                      "name": "Pause"}]},
                {"id": "AC2", "criterion": "exact preset name",
                 "steps": [
                     {"action": "click", "role": "button",
                      "name": "5 min"},
                     {"action": "assertText",
                      "text": "Result: p5 selected"}]},
                {"id": "AC3", "criterion": "heading",
                 "steps": [
                     {"action": "assertVisible", "role": "heading",
                      "name": "Timer"}]}])
        assert probs == [], probs
    print("exact-name + state-visibility scenario fixtures passed")

if have_playwright:
    with tempfile.TemporaryDirectory() as td:
        # Selected tab + swap: clicking the already-selected tab
        # changes nothing legitimately; swapping From/To changes
        # form values even when visible text is unchanged. Neither
        # is a dead button. Number input is a spinbutton.
        swap_app = {
            "index.html": ("<main><h1>Converter</h1>"
                           "<button id='tab' aria-selected='true'>"
                           "Length</button>"
                           "<label for='v'>Value to convert</label>"
                           "<input id='v' type='number' value='2'>"
                           "<label for='from'>From unit</label>"
                           "<select id='from'><option value='m'>"
                           "Meters</option><option value='km'>"
                           "Kilometers</option></select>"
                           "<button id='swap'>Swap</button>"
                           "<label for='to'>To unit</label>"
                           "<select id='to'><option value='km'>"
                           "Kilometers</option><option value='m'>"
                           "Meters</option></select>"
                           "<button id='go'>Convert</button>"
                           "<div id='result'>Result: Ready</div>"
                           "</main><script src='app.js'></script>"),
            "style.css": "body{margin:0;font-family:sans-serif}",
            "app.js": ("document.getElementById('swap').onclick="
                       "function(){var f=document.getElementById"
                       "('from'),t=document.getElementById('to'),"
                       "x=f.value;f.value=t.value;t.value=x;};"
                       "document.getElementById('go').onclick="
                       "function(){document.getElementById('result')"
                       ".textContent='Result: done';};"
                       "document.getElementById('tab').onclick="
                       "function(){};")}
        probs = gates.browser_gates(
            swap_app, td + "/sw.jpg", genre="utility",
            scenarios=[
                {"id": "AC1", "criterion": "spinbutton label",
                 "steps": [
                     {"action": "fill", "role": "spinbutton",
                      "name": "Value to convert", "value": "5"},
                     {"action": "click", "role": "button",
                      "name": "Convert"},
                     {"action": "assertText",
                      "text": "Result: done"}]},
                {"id": "AC2", "criterion": "swap visible",
                 "steps": [
                     {"action": "assertVisible", "role": "button",
                      "name": "Swap"}]},
                {"id": "AC3", "criterion": "heading",
                 "steps": [
                     {"action": "assertVisible", "role": "heading",
                      "name": "Converter"}]}])
        assert probs == [], probs
    print("selected-tab/swap/spinbutton fixtures passed")

# select action: shared From/To options are unambiguous via combobox
bad_opt, bad_probs = gates.validate_scenarios([
    {"id": "AC1", "criterion": "x", "steps": [
        {"action": "click", "role": "option", "name": "Meters"},
        {"action": "assertText", "text": "Result"}]},
    {"id": "AC2", "criterion": "y", "steps": [
        {"action": "click", "role": "button", "name": "Go"},
        {"action": "assertText", "text": "Result"}]},
    {"id": "AC3", "criterion": "z", "steps": [
        {"action": "click", "role": "button", "name": "Go"},
        {"action": "assertText", "text": "Result"}]}])
assert any("role" in p and "option" in p for p in bad_probs), bad_probs
sel_sc = [{"id": "AC1", "criterion": "x", "steps": [
    {"action": "select", "role": "combobox", "name": "From unit",
     "option": "Meters"},
    {"action": "assertText", "text": "Result"}]}]
assert gates.scenario_plan_problems(
    sel_sc, 'Select "From unit" with option "Meters", "Result".') == []
assert gates.scenario_plan_problems(sel_sc, 'Select "From unit".')
if have_playwright:
    with tempfile.TemporaryDirectory() as td:
        probs = gates.browser_gates(
            swap_app, td + "/sel.jpg", genre="utility",
            scenarios=[
                {"id": "AC1", "criterion": "select shared option",
                 "steps": [
                     {"action": "select", "role": "combobox",
                      "name": "From unit", "option": "Kilometers"},
                     {"action": "click", "role": "button",
                      "name": "Convert"},
                     {"action": "assertText",
                      "text": "Result: done"}]},
                {"id": "AC2", "criterion": "swap",
                 "steps": [{"action": "assertVisible",
                            "role": "button", "name": "Swap"}]},
                {"id": "AC3", "criterion": "heading",
                 "steps": [{"action": "assertVisible",
                            "role": "heading",
                            "name": "Converter"}]}])
        assert probs == [], probs
    print("select-action fixtures passed")

bad_fill_sc, bad_fill_probs = gates.validate_scenarios([
    {"id": "AC1", "criterion": "x", "steps": [
        {"action": "fill", "role": "spinbutton", "name": "Value",
         "value": "abc"},
        {"action": "assertText", "text": "Error"}]},
    {"id": "AC2", "criterion": "y", "steps": [
        {"action": "fill", "role": "spinbutton", "name": "Value",
         "value": "5"},
        {"action": "assertText", "text": "Result"}]},
    {"id": "AC3", "criterion": "z", "steps": [
        {"action": "assertVisible", "role": "status",
         "name": "#resultSubtext"}]}])
assert any("spinbutton" in p for p in bad_fill_probs), bad_fill_probs
assert any("CSS selector" in p for p in bad_fill_probs), bad_fill_probs
print("invalid-fill/selector-name fixtures passed")
