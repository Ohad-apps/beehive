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

print("all beehive dry tests passed")
