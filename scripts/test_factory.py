#!/usr/bin/env python3
"""Dry tests: issue parsing, gates, programmer isolation, continuation."""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import factory, gates, programmer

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

print("all beehive dry tests passed")
