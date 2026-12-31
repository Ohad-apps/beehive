#!/usr/bin/env python3
"""Critic bee mechanical gates for generated web apps. English only."""
import re, subprocess, tempfile, threading, http.server, functools, json
from pathlib import Path

BUILTINS = set("""alert confirm prompt parseInt parseFloat isNaN isFinite Number String Boolean Array Object Math JSON Date
setTimeout setInterval clearTimeout clearInterval requestAnimationFrame cancelAnimationFrame console document window
fetch Promise Map Set WeakMap WeakSet Symbol Error TypeError RangeError RegExp encodeURIComponent decodeURIComponent
getComputedStyle addEventListener removeEventListener localStorage sessionStorage location history navigator
Audio Image URL Blob FileReader Intl Reflect Proxy BigInt queueMicrotask structuredClone btoa atob""".split())
KEYWORDS = set("if for while switch catch return function typeof new delete void in of instanceof else do".split())

def static_gates(files):
    problems = []
    html, js = files.get("index.html", ""), files.get("app.js", "")
    if not html.strip(): problems.append("index.html is empty")
    if not js.strip(): problems.append("app.js is empty")
    ids = re.findall(r'id\s*=\s*"([^"]+)"', html)
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups: problems.append(f"duplicate element ids: {dups}")
    defined = set(re.findall(r'function\s+([A-Za-z_$][\w$]*)\s*\(', js))
    defined |= set(re.findall(r'(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=', js))
    defined |= set(re.findall(r'([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s*)?(?:function|\()', js))
    params = set()
    for m in re.finditer(r'function\s*\w*\s*\(([^)]*)\)', js):
        params |= {p.strip().split("=")[0].strip() for p in m.group(1).split(",") if p.strip()}
    for m in re.finditer(r'\(([^()]*)\)\s*=>', js):
        params |= {p.strip().split("=")[0].strip() for p in m.group(1).split(",") if p.strip() and re.fullmatch(r'[A-Za-z_$][\w$]*', p.strip().split("=")[0].strip())}
    clean = re.sub(r'//.*', '', js)
    clean = re.sub(r'/\*.*?\*/', '', clean, flags=re.S)
    clean = re.sub(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`(?:[^`\\]|\\.)*`', '""', clean)
    called = set()
    for m in re.finditer(r'(?<![\w$.])([A-Za-z_$][\w$]*)\s*\(', clean):
        called.add(m.group(1))
    handlers = set(re.findall(r'on\w+\s*=\s*"([A-Za-z_$][\w$]*)\s*\(', html))
    undefined = sorted(c for c in (called | handlers)
                       if c not in defined and c not in BUILTINS and c not in KEYWORDS and c not in params)
    if undefined: problems.append(f"undefined functions called: {undefined}")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js); tmp = f.name
    r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    if r.returncode != 0:
        problems.append("app.js syntax error: " + (r.stderr or r.stdout)[:400])
    return problems

LAYOUT_JS = """() => {
  const vw = innerWidth, vh = innerHeight, out = {overlaps: [], clipped: [], text: document.body.innerText.slice(0, 4000)};
  const els = [...document.querySelectorAll('button, input, select, textarea, a, [onclick]')].filter(e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  });
  for (const e of els) {
    const r = e.getBoundingClientRect();
    if (r.right > vw + 2 || r.left < -2) out.clipped.push((e.id || e.tagName) + ' horizontally clipped');
  }
  for (let i = 0; i < els.length; i++) for (let j = i + 1; j < els.length; j++) {
    const a = els[i].getBoundingClientRect(), b = els[j].getBoundingClientRect();
    const ox = Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left));
    const oy = Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));
    if (ox * oy > 0.5 * Math.min(a.width * a.height, b.width * b.height))
      out.overlaps.push((els[i].id || els[i].tagName) + ' overlaps ' + (els[j].id || els[j].tagName));
  }
  out.scrollWidth = document.documentElement.scrollWidth;
  return out;
}"""

def browser_gates(files, shot_path):
    """Playwright: load, screenshot, click controls, layout checks."""
    problems = []
    with tempfile.TemporaryDirectory() as d:
        for name, content in files.items():
            (Path(d) / name).write_text(content)
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=d)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width": 1280, "height": 800})
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)[:300]))
                page.on("console", lambda m: errors.append(m.text[:300]) if m.type == "error" else None)
                page.goto(f"http://127.0.0.1:{srv.server_port}/index.html", wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(800)
                layout = page.evaluate(LAYOUT_JS)
                if layout["scrollWidth"] > 1282: problems.append(f"horizontal scrolling: scrollWidth {layout['scrollWidth']}")
                problems += layout["clipped"][:5] + layout["overlaps"][:5]
                if re.search(r'\b(NaN|undefined)\b', layout["text"]):
                    problems.append("visible NaN/undefined text on page")
                buttons = page.query_selector_all("button")
                for b in buttons[:12]:
                    try:
                        if b.is_visible(): b.click(timeout=1500); page.wait_for_timeout(250)
                    except Exception as e:
                        problems.append(f"button not clickable: {str(e)[:160]}")
                page.screenshot(path=str(shot_path), type="jpeg", quality=70)
                if errors: problems.append("runtime errors: " + " | ".join(errors[:4]))
                browser.close()
        except ImportError:
            problems.append("playwright not installed in build job")
        finally:
            srv.shutdown()
    return problems

def apk_compile_gate(dest_name, main_activity):
    """Critic gate for android-apk: compile the bee's MainActivity.kt with
    the exact factory packaging template. Returns compiler errors as
    problems so the repair round can fix them. Never publishes on failure."""
    import publish as publish_mod
    problems = []
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for name, content in publish_mod.apk_project_files(dest_name, main_activity).items():
            if name.startswith(".github/"):
                continue
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        try:
            r = subprocess.run(["gradle", "assembleDebug", "--console=plain"],
                               cwd=root / "app", capture_output=True, text=True,
                               timeout=900)
        except FileNotFoundError:
            return ["gradle not installed in build job; cannot compile-check APK"]
        except subprocess.TimeoutExpired:
            return ["APK compile gate timed out after 900s"]
        if r.returncode != 0:
            out = r.stdout + r.stderr
            errs = [l.strip() for l in out.splitlines() if l.strip().startswith("e: ")]
            if errs:
                problems.append("MainActivity.kt does not compile. Fix every error "
                                "(usually missing/wrong imports): " + " | ".join(errs[:60]))
            else:
                tail = [l for l in out.splitlines() if l.strip()][-15:]
                problems.append("APK compile failed: " + " | ".join(tail)[:1500])
    return problems
