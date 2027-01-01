#!/usr/bin/env python3
"""OpenCode programmer bee for the beehive factory.

Isolation contract:
- Runs ONLY in the build job, in a workspace OUTSIDE the manager repo.
- Subprocess environment is a whitelist: OpenCode sees only a dummy
  key; the real NVIDIA key stays in the localhost rate-limit proxy,
  which is pinned to POST /v1/chat/completions. No GITHUB_TOKEN /
  GH_TOKEN / BEEHIVE_* ever reaches OpenCode.
- File allowlist enforced twice: OpenCode permission rules (edit only
  index.html/style.css/app.js, bash only `node --check app.js`,
  external_directory/webfetch/task denied) AND a deterministic
  post-run workspace validation before any gate reads the files.
- Budgets: agent steps cap in config (model requests), silence
  watchdog, and a per-attempt wall-clock budget. Gates, visual judge
  and publish job are unchanged and stay outside OpenCode.

OpenCode headless (docs opencode.ai/v1): `opencode run --auto
--format json --dir <ws> -m provider/model <prompt>`; custom
OpenAI-compatible provider via opencode.json `provider` +
`@ai-sdk/openai-compatible`, apiKey from `{env:NVIDIA_API_KEY}`.
"""
import http.server
import json
import os
import select
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ALLOWED_FILES = ("index.html", "style.css", "app.js")
CONTEXT_DIR = "context"
MAX_FILE_BYTES = 600_000
PROVIDER_ID = "nvidia-build"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_STEPS = 40
REPAIR_STEPS = 40
DEFAULT_TIMEOUT_S = 30 * 60
SILENCE_S = 600  # OpenCode emits events per step, not per token;
# a long Nemotron generation is silent between step events
STARTUP_SILENCE_S = 180  # steps == 0 and no output at all for this
# long: the run never started (benchmark issue #3, runs 53130889649
# and 53132806475: silent 600s, steps=0, inside the emulator session).
# Kill early and recover (fresh session, then visible Super fallback)
# instead of burning the full mid-work watchdog. Once a step has
# finished, only SILENCE_S applies: mid-work silence is not weakened.
# Owner 2026-12-29: builder thinks too (layout planning before code).
# Bounded per step so thinking cannot eat the whole output budget;
# reasoning events count as alive for the silence watchdog.
REASONING_BUDGET = 16384  # high thinking, max budget
OUTPUT_LIMIT = 32768


def make_config(model, steps=DEFAULT_STEPS, base_url=NVIDIA_BASE_URL):
    """opencode.json (V1 format) for the isolated builder."""
    edit = {"*": "deny"}
    read = {"*": "deny", "context/*": "allow",
            "*/context/*": "allow"}  # permission patterns match
    # absolute paths, so bare context/* never matched (run 52586047732)
    for name in ALLOWED_FILES:
        edit[name] = "allow"
        edit["./" + name] = "allow"
        edit["*/" + name] = "allow"
        read[name] = "allow"
        read["./" + name] = "allow"
        read["*/" + name] = "allow"
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": f"{PROVIDER_ID}/{model}",
        "provider": {
            PROVIDER_ID: {
                "npm": "@ai-sdk/openai-compatible",
                "name": "NVIDIA Beehive",
                "options": {
                    "baseURL": base_url,
                    "apiKey": "{env:NVIDIA_API_KEY}",
                },
                "models": {model: {
                    "name": model,
                    "tool_call": True,
                    "reasoning": True,
                    "interleaved": {"field": "reasoning_content"},
                    "limit": {"context": 131072,
                              "output": OUTPUT_LIMIT},
                    "options": {
                        "chat_template_kwargs": {
                            "enable_thinking": True,
                            "reasoning_budget": REASONING_BUDGET,
                        },
                        "reasoning_budget": REASONING_BUDGET,
                    },
                }},
            }
        },
        "permission": {
            "edit": edit,
            "read": read,
            # Exact commands only. A wildcard like
            # "*node --check app.js*" would also allow
            # "rm -rf .; node --check app.js".
            "bash": {"*": "deny",
                     "node --check app.js": "allow",
                     "node --check ./app.js": "allow"},
            "external_directory": "deny",
            "webfetch": "deny",
            "websearch": "deny",
            "task": "deny",
            "doom_loop": "deny",
        },
        "agent": {
            "build": {"steps": int(steps), "temperature": 0.4},
        },
        "share": "disabled",
        "autoupdate": False,
    }


def scrubbed_env(api_key, home, config_path):
    """Whitelist environment: NVIDIA key only, no GitHub anything."""
    home = Path(home)
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "NVIDIA_API_KEY": api_key or "",
        "OPENCODE_CONFIG": str(config_path),
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "CI": "true",
        "TERM": "dumb",
        "LANG": os.environ.get("LANG", "C.UTF-8"),
    }
    assert not any(k.startswith(("GITHUB", "GH_", "BEEHIVE"))
                   for k in env), "github credential leaked into env"
    return env


def validate_workspace(workspace):
    """Deterministic allowlist check. Returns (problems, files dict)."""
    ws = Path(workspace)
    problems, files = [], {}
    if not ws.is_dir():
        return [f"opencode workspace missing: {ws}"], files
    for entry in sorted(ws.iterdir()):
        if entry.name == CONTEXT_DIR and entry.is_dir() \
                and not entry.is_symlink():
            continue
        if entry.name in (".opencode",) and entry.is_dir():
            continue
        if entry.name not in ALLOWED_FILES:
            # Extra paths are never published (only allowlisted files are);
            # warn instead of failing, the rescue below finds the real file.
            print(f"critic: ignoring non-allowlisted path {entry.name}", flush=True)
            continue
        if entry.is_symlink() or not entry.is_file():
            problems.append(f"opencode output is not a plain file: "
                            f"{entry.name}")
            continue
        if entry.stat().st_size > MAX_FILE_BYTES:
            problems.append(f"{entry.name} too large "
                            f"({entry.stat().st_size} bytes)")
            continue
        files[entry.name] = entry.read_text(errors="replace")
    for name in ALLOWED_FILES:
        if name not in files and not any(name in p for p in problems):
            # Rescue: builder sometimes writes the right file in a subfolder.
            cands = [c for c in ws.rglob(name)
                     if c.is_file() and not c.is_symlink()
                     and CONTEXT_DIR not in c.parts
                     and c.stat().st_size <= MAX_FILE_BYTES]
            if cands:
                cands.sort(key=lambda c: c.stat().st_mtime, reverse=True)
                print(f"critic: rescued {name} from {cands[0].relative_to(ws)} "
                      f"({len(cands)} candidate(s), newest wins)", flush=True)
                files[name] = cands[0].read_text(errors="replace")
            else:
                listing = ", ".join(sorted(str(c.relative_to(ws)) for c in ws.rglob("*") if c.is_file())[:20])
                problems.append(f"opencode did not produce {name} (workspace files: {listing})")
    return problems, files


def parse_event(line):
    try:
        return json.loads(line)
    except Exception:
        return None


def proxy_path_allowed(method, path):
    """The proxy holds the real NVIDIA key, so it is pinned to the
    one endpoint OpenCode needs. Any other method/path (models,
    files, fine-tuning, path traversal) is refused before the key
    or the rate limiter are touched."""
    clean = (path or "").split("?", 1)[0]
    return method == "POST" and clean in (
        "/v1/chat/completions", "/chat/completions")

class _RateLimitProxy:
    """Localhost proxy between OpenCode and NVIDIA.

    OpenCode makes its own model requests, so the shared run limiter
    cannot wrap them from outside. Every request OpenCode sends goes
    through here first: acquire() queues it when the 40/minute window
    is full (wait, never drop), then it is forwarded with the real key.
    OpenCode itself only ever sees a dummy key and a localhost URL.
    """

    def __init__(self, api_key, limiter, log=print):
        self.api_key, self.limiter, self.log = api_key, limiter, log
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"  # close per request, stream body

            def log_message(self, *a):
                pass

            def _forward(self):
                if not proxy_path_allowed(self.command, self.path):
                    outer.log(f"programmer proxy: REFUSED "
                              f"{self.command} {self.path} "
                              f"(pinned to POST "
                              f"/v1/chat/completions)")
                    payload = json.dumps(
                        {"error": "beehive proxy: only POST "
                                  "/v1/chat/completions is allowed"}
                    ).encode()
                    self.send_response(403)
                    self.send_header("Content-Type",
                                     "application/json")
                    self.send_header("Content-Length",
                                     str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                outer.log(f"programmer proxy: {self.command} {self.path} "
                          f"({length} bytes) from OpenCode, forwarding "
                          f"to NVIDIA")
                t0 = time.time()
                outer.limiter.acquire("programmer bee")  # queue, never drop
                path = self.path
                if path.startswith("/v1/"):
                    path = path[3:]
                req = urllib.request.Request(
                    NVIDIA_BASE_URL + path, data=body, method=self.command,
                    headers={"Authorization": "Bearer " + outer.api_key,
                             "Content-Type": self.headers.get(
                                 "Content-Type", "application/json"),
                             "Accept": self.headers.get("Accept", "*/*")})
                try:
                    resp = urllib.request.urlopen(req, timeout=900)
                    code, headers, stream = resp.status, resp.headers, resp
                    outer.log(f"programmer proxy: NVIDIA answered HTTP "
                              f"{code} after {time.time() - t0:.1f}s, "
                              f"streaming body to OpenCode")
                except urllib.error.HTTPError as e:
                    code, headers, stream = e.code, e.headers, e
                    outer.log(f"programmer proxy: NVIDIA HTTP {code} "
                              f"after {time.time() - t0:.1f}s")
                except Exception as e:
                    outer.log(f"programmer proxy: NVIDIA upstream "
                              f"failed after {time.time() - t0:.1f}s: {e}")
                    payload = json.dumps(
                        {"error": f"proxy upstream failed: {e}"}).encode()
                    self.send_response(502)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_response(code)
                ctype = headers.get("Content-Type") if headers else None
                if ctype:
                    self.send_header("Content-Type", ctype)
                self.end_headers()
                first = True
                while True:
                    chunk = stream.read(8192)
                    if not chunk:
                        break
                    if first:
                        first = False
                        outer.log(f"programmer proxy: first NVIDIA "
                                  f"body chunk after "
                                  f"{time.time() - t0:.1f}s")
                    try:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        outer.log("programmer proxy: OpenCode closed "
                                  "the connection (killed or exited); "
                                  "dropping upstream stream")
                        break

            do_GET = _forward
            do_POST = _forward

        class Server(http.server.ThreadingHTTPServer):
            # A handler thread blocked on a silent NVIDIA upstream must
            # never block proxy shutdown (and with it the watchdog kill
            # + retry): daemon threads, close does not join them.
            daemon_threads = True
            block_on_close = False
        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)

    @property
    def base_url(self):
        return f"http://127.0.0.1:{self.port}/v1"

    def __enter__(self):
        self.thread.start()
        self.log(f"programmer bee: NVIDIA calls via rate-limit proxy "
                 f"{self.base_url} (shared 40/min, queue never drop)")
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        return False


class StartupSilenceError(TimeoutError):
    """OpenCode produced no finished step and no output for
    STARTUP_SILENCE_S: it never really started. Distinct from the
    mid-work silence watchdog so the caller can kill + retry fresh
    instead of failing the whole build after 600s."""


def run_opencode(prompt, workspace, model, api_key,
                 steps=DEFAULT_STEPS, timeout_s=DEFAULT_TIMEOUT_S,
                 silence_s=SILENCE_S, session_id=None,
                 binary="opencode", log=print, limiter=None,
                 startup_silence_s=STARTUP_SILENCE_S):
    """One bounded OpenCode run. Returns stats dict; raises on
    timeout/silence/nonzero exit with the tail of the log."""
    ws = Path(workspace).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    home = ws.parent / "opencode-home"
    home.mkdir(parents=True, exist_ok=True)
    config_path = home / "opencode.json"
    proxy = _RateLimitProxy(api_key, limiter, log=log) if limiter else None
    if proxy:
        proxy.__enter__()
        # OpenCode gets a dummy key; the proxy holds the real one.
        config_path.write_text(json.dumps(
            make_config(model, steps, base_url=proxy.base_url), indent=1))
        env = scrubbed_env("beehive-proxy-dummy", home, config_path)
    else:
        config_path.write_text(json.dumps(make_config(model, steps), indent=1))
        env = scrubbed_env(api_key, home, config_path)
    cmd = [binary, "run", "--auto", "--format", "json",
           "--dir", str(ws), "-m", f"{PROVIDER_ID}/{model}",
           "--agent", "build"]
    if session_id:
        cmd += ["--session", session_id]
    cmd.append(prompt)
    log(f"programmer bee: steps<={steps} timeout={timeout_s}s "
        f"silence={silence_s}s startup_silence={startup_silence_s}s "
        f"thinking=on "
        f"reasoning_budget={REASONING_BUDGET}/step model={model} "
        f"env_keys={sorted(env)} (no github token)")
    proc = subprocess.Popen(
        cmd, cwd=str(ws), env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, bufsize=1,
        start_new_session=True)
    stats = {"steps": 0, "tokens": 0, "session_id": session_id,
             "tool_calls": 0, "errors": [], "reasoning_chars": 0,
             "thinking": True, "reasoning_budget": REASONING_BUDGET}
    tail, start, last_out = [], time.time(), time.time()
    saw_output = False
    log(f"programmer bee: opencode pid={proc.pid} started, waiting "
        f"for first event (startup silence limit "
        f"{startup_silence_s}s while steps=0)")
    try:
        while True:
            if proc.poll() is not None:
                for line in proc.stdout or []:
                    _consume(line, stats, tail, log)
                break
            ready, _, _ = select.select([proc.stdout], [], [], 1)  # 1s tick: watchdog precision
            if ready:
                line = proc.stdout.readline()
                if line:
                    last_out = time.time()
                    if not saw_output:
                        saw_output = True
                        log(f"programmer bee: first opencode output "
                            f"after {last_out - start:.1f}s")
                    _consume(line, stats, tail, log)
                    continue
            now = time.time()
            if (stats["steps"] == 0 and startup_silence_s
                    and now - last_out > startup_silence_s):
                raise StartupSilenceError(
                    f"opencode silent {startup_silence_s}s at startup "
                    f"(watchdog), steps=0, "
                    f"output_seen={saw_output}")
            if now - last_out > silence_s:
                raise TimeoutError(
                    f"opencode silent {silence_s}s (watchdog), "
                    f"steps={stats['steps']}")
            if now - start > timeout_s:
                raise TimeoutError(
                    f"opencode exceeded time budget {timeout_s}s, "
                    f"steps={stats['steps']}")
    except BaseException as e:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except Exception:
            pass
        if proxy:
            proxy.__exit__()
        e.stats = stats  # caller counts steps + may visibly fall back
        raise
    if proxy:
        proxy.__exit__()
    stats["seconds"] = round(time.time() - start, 1)
    stats["returncode"] = proc.returncode
    if proc.returncode != 0:
        err = RuntimeError(
            f"opencode exited {proc.returncode}: "
            + " | ".join(tail[-6:])[:600])
        err.stats = stats
        raise err
    if stats["errors"]:
        err = RuntimeError("opencode error event: "
                           + "; ".join(stats["errors"])[:400])
        err.stats = stats
        raise err
    return stats


def run_opencode_resilient(prompt, workspace, model, api_key,
                           fallback_model=None, log=print,
                           on_fallback=None, _run=None, **kwargs):
    """Programmer run with startup-silence recovery.

    Attempt 1: requested model (resuming session_id when given).
    Startup silence (steps=0, no output for STARTUP_SILENCE_S) kills
    that attempt inside run_opencode; attempt 2 retries the same
    model in a fresh session. A second startup silence falls back
    visibly to fallback_model (Super) in a fresh session, per the
    factory fallback policy. Any other failure - including the
    mid-work silence watchdog once steps > 0 - propagates at once:
    recovery never weakens or retries mid-work hangs.
    """
    run = _run or run_opencode
    session_id = kwargs.pop("session_id", None)
    attempts = [(model, session_id, "initial")]
    attempts.append((model, None, "retry, fresh session"))
    if fallback_model and fallback_model != model:
        attempts.append((fallback_model, None, "fallback, fresh session"))
    for i, (attempt_model, attempt_session, label) in enumerate(attempts):
        if i:
            log(f"programmer bee: attempt {i + 1}/{len(attempts)} "
                f"({label}) model={attempt_model}")
        try:
            stats = run(prompt, workspace, attempt_model, api_key,
                        session_id=attempt_session, log=log, **kwargs)
            stats["attempts"] = i + 1
            stats["model_used"] = attempt_model
            return stats
        except StartupSilenceError as e:
            log(f"programmer bee: STARTUP SILENCE on attempt "
                f"{i + 1}/{len(attempts)} ({label}, "
                f"model={attempt_model}): {e}; process killed")
            if i == len(attempts) - 1:
                log("programmer bee: startup silence on every attempt "
                    "(initial, fresh-session retry, fallback); "
                    "failing visibly")
                raise
            next_model, _, next_label = attempts[i + 1]
            if next_model != attempt_model:
                log(f"programmer bee: MODEL FALLBACK {attempt_model} "
                    f"-> {next_model} after repeated startup silence "
                    f"(visible)")
                if on_fallback:
                    on_fallback(attempt_model, next_model)


def _consume(line, stats, tail, log):
    line = (line or "").rstrip("\n")
    if not line.strip():
        return
    tail.append(line[:300])
    ev = parse_event(line)
    if not ev:
        log("opencode:", line[:300])
        return
    if ev.get("sessionID"):
        stats["session_id"] = ev["sessionID"]
    kind = ev.get("type")
    part = ev.get("part") or {}
    if kind == "step_finish":
        stats["steps"] += 1
        toks = (part.get("tokens") or {}).get("total") or 0
        stats["tokens"] += int(toks)
        log(f"opencode step {stats['steps']} finish "
            f"reason={part.get('reason')} tokens={toks}")
    elif kind == "tool_use":
        stats["tool_calls"] += 1
        state = part.get("state") or {}
        log(f"opencode tool {part.get('tool')} "
            f"status={state.get('status')} "
            f"{str(state.get('error') or '')[:160]}")
    elif kind == "error":
        err = ev.get("error") or {}
        msg = ((err.get("data") or {}).get("message")
               or err.get("name") or str(err))[:200]
        stats["errors"].append(str(msg))
        log("opencode ERROR:", msg)
    elif kind == "text":
        text = (part.get("text") or "").strip()
        if text:
            log("opencode text:", text[:300])
    elif kind == "reasoning":
        # Thinking output = alive (watchdog resets on any line);
        # stream a bounded preview so long thinking is visible.
        text = part.get("text") or ""
        stats["reasoning_chars"] = stats.get("reasoning_chars", 0) \
            + len(text)
        if text.strip():
            log("programmer thinking:", text.strip()[:500])
