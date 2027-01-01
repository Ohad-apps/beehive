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
import publish
assert publish.is_unjudged({"judge": "unjudged: visual judge unavailable (HTTP 503)"})
assert publish.is_unjudged({"judge": "skipped-503-unjudged: x"})
assert publish.is_unjudged({"judge": "unjudged: APK visual QA skipped: no device"})
assert not publish.is_unjudged({"judge": "PASS looks good"})
assert not publish.is_unjudged({"judge": ""})

# APK screenshot QA: missing APK/adb is a visible skip, never a crash
qa_status, detail = gates.apk_screenshot("/nonexistent/app.apk",
                                         "/tmp/shot.png", "com.example.x",
                                         log=lambda *a: None)
assert qa_status == "skip" and detail, (qa_status, detail)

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
    print("browser layout fixtures passed")
else:
    print("playwright not installed: browser layout fixtures skipped "
          "(scripts-ci installs it)")

print("build-quality gate fixtures passed")

print("all beehive dry tests passed")
