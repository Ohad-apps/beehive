#!/usr/bin/env python3
"""Critic bee mechanical gates for generated apps. English only.

Layout/genre checks are pure functions over measured rectangles and text
so they are fixture-testable without a browser; browser_gates measures a
real page at phone and tablet viewports and feeds the same functions.
Every problem names the concrete layout/content move that fixes it.
Thresholds are deliberately conservative: a false positive burns a
repair round, so only clear defects are flagged.
"""
import re, subprocess, tempfile, threading, http.server, functools, json
import shutil, time, hashlib, random
from pathlib import Path

BUILTINS = set("""alert confirm prompt parseInt parseFloat isNaN isFinite Number String Boolean Array Object Math JSON Date
setTimeout setInterval clearTimeout clearInterval requestAnimationFrame cancelAnimationFrame console document window
fetch Promise Map Set WeakMap WeakSet Symbol Error TypeError RangeError RegExp encodeURIComponent decodeURIComponent
getComputedStyle addEventListener removeEventListener localStorage sessionStorage location history navigator
Audio Image URL Blob FileReader Intl Reflect Proxy BigInt queueMicrotask structuredClone btoa atob""".split())
KEYWORDS = set("if for while switch catch return function typeof new delete void in of instanceof else do".split())

VIEWPORTS = (("phone", 390, 844), ("tablet", 1280, 800))
PRIMARY_ACTION = re.compile(
    r"\b(start|play|submit|save|restart|play again|next|continue|begin|"
    r"launch|calculate|convert|search|go)\b", re.I)

def static_gates(files):
    problems = []
    html, js = files.get("index.html", ""), files.get("app.js", "")
    if not html.strip(): problems.append("index.html is empty")
    if not js.strip(): problems.append("app.js is empty")
    ids = re.findall(r'''id\s*=\s*["']([^"']+)["']''', html)
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups: problems.append(f"duplicate element ids: {dups}")
    defined = set(re.findall(r'function\s+([A-Za-z_$][\w$]*)\s*\(', js))
    defined |= set(re.findall(r'(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=', js))
    defined |= set(re.findall(r'([A-Za-z_$][\w$]*)\s*[:=]\s*(?:async\s*)?(?:function|\()', js))
    defined |= set(re.findall(r'class\s+([A-Za-z_$][\w$]*)', js))
    defined |= set(re.findall(r'(?:window|globalThis)\.([A-Za-z_$][\w$]*)\s*=', js))
    defined |= set(re.findall(r'catch\s*\(\s*([A-Za-z_$][\w$]*)', js))
    for _m in re.finditer(r'(?:const|let|var)\s*\{([^}]+)\}\s*=', js):
        for _part in _m.group(1).split(','):
            _name = _part.split(':')[-1].split('=')[0].strip()
            if re.fullmatch(r'[A-Za-z_$][\w$]*', _name):
                defined.add(_name)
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
    handlers = set(re.findall(r'''on\w+\s*=\s*["']([A-Za-z_$][\w$]*)\s*\(''', html))
    undefined = sorted(c for c in (called | handlers)
                       if c not in defined and c not in BUILTINS and c not in KEYWORDS and c not in params)
    if undefined: problems.append(f"undefined functions called: {undefined}")
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js); tmp = f.name
    try:
        r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True)
    except FileNotFoundError:
        return problems + ["qa-infra: node not installed in build job; "
                           "syntax gate did not run"]
    if r.returncode != 0:
        problems.append("app.js syntax error: " + (r.stderr or r.stdout)[:400])
    return problems

# ---------------------------------------------------------------- layout
# Rect dicts: {name, kind: control|panel, x, y, w, h, ancestors: [idx,...]}
# where idx is the rect's position in the same list. Ancestor/descendant
# pairs are containment, not overlap, and are never flagged.

def _overlap_area(a, b):
    ox = max(0.0, min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"]))
    oy = max(0.0, min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"]))
    return ox * oy

def overlap_problems(rects, label):
    problems = []
    for i, a in enumerate(rects):
        for j in range(i + 1, len(rects)):
            b = rects[j]
            if i in b.get("ancestors", []) or j in a.get("ancestors", []):
                continue
            area = _overlap_area(a, b)
            if area <= 0:
                continue
            smaller = min(a["w"] * a["h"], b["w"] * b["h"])
            if smaller <= 0:
                continue
            frac = area / smaller
            kinds = {a["kind"], b["kind"]}
            if kinds == {"control"}:
                bad = frac > 0.25 and area > 300
            elif kinds == {"panel"}:
                bad = frac > 0.50 and area > 2000
            else:  # control buried under an unrelated panel
                ctrl = a if a["kind"] == "control" else b
                bad = area > 0.60 * (ctrl["w"] * ctrl["h"]) and area > 300
            if bad:
                problems.append(
                    f"layout[{label}]: '{a['name']}' overlaps '{b['name']}' "
                    f"by {round(frac * 100)}% of the smaller element "
                    f"({int(area)}px2). Fix: move '{b['name']}' below or "
                    f"beside '{a['name']}' in normal flow (flex/grid with "
                    f"gap); do not absolutely-position both into the same "
                    f"region.")
                if len(problems) >= 6:
                    return problems
    return problems

def empty_panel_problems(panels, label):
    """Panels: {name, w, h, text_len, controls, media} measured in page."""
    problems = []
    for p in panels:
        area = p["w"] * p["h"]
        if p.get("media") or p.get("controls"):
            continue
        if area >= 10000 and p.get("text_len", 0) == 0:
            problems.append(
                f"layout[{label}]: panel '{p['name']}' is empty "
                f"({int(p['w'])}x{int(p['h'])}px, no text, controls or "
                f"media). Fix: fill it with its planned content, or "
                f"remove/shrink it so the space goes to real content.")
        elif area >= 80000 and p.get("text_len", 0) < 10:
            problems.append(
                f"layout[{label}]: panel '{p['name']}' is mostly empty "
                f"({int(p['w'])}x{int(p['h'])}px with almost no content). "
                f"Fix: put the planned content in it or shrink it to fit "
                f"its content.")
        if len(problems) >= 5:
            break
    return problems

def below_fold_problems(controls, vw, vh, label, genre="utility"):
    """Controls: {name, text, x, y, w, h}. Games must fit the viewport;
    utilities may scroll, but the primary action and at least one
    control must be reachable without scrolling."""
    problems = []
    if not controls:
        return problems
    def below(c):
        return c["y"] >= vh - 4
    visible = [c for c in controls if not below(c) and c["y"] + c["h"] > 0]
    if not visible:
        problems.append(
            f"layout[{label}]: no control is visible in the first "
            f"{vw}x{vh} viewport; all {len(controls)} controls start "
            f"below the fold. Fix: compact the header/panels and move "
            f"the main controls up so they fit {vw}x{vh} without "
            f"scrolling.")
        return problems
    for c in controls:
        if below(c) and PRIMARY_ACTION.search(c.get("text", "") or c["name"]):
            problems.append(
                f"layout[{label}]: primary control '{c['name']}' "
                f"(\"{(c.get('text') or '')[:30]}\") is below the fold "
                f"at y={int(c['y'])} in a {vw}x{vh} viewport. Fix: move "
                f"it above the fold (stack panels vertically, shrink "
                f"panel heights) so it is tappable without scrolling.")
    if genre == "game":
        rest = [c for c in controls if below(c)
                and not PRIMARY_ACTION.search(c.get("text", "") or c["name"])]
        for c in rest[:4]:
            problems.append(
                f"layout[{label}]: game control '{c['name']}' is below "
                f"the fold at y={int(c['y'])} in a {vw}x{vh} viewport; "
                f"a game must fit one screen. Fix: shrink the board/"
                f"canvas and place controls in the remaining space "
                f"inside {vw}x{vh}.")
    elif genre == "dashboard" and len(controls) >= 4:
        n_below = sum(1 for c in controls if below(c))
        if n_below > len(controls) / 2:
            problems.append(
                f"layout[{label}]: {n_below} of {len(controls)} dashboard "
                f"controls are below the fold at {vw}x{vh}. Fix: use a "
                f"denser grid so the main controls and metrics fit the "
                f"first screen.")
    return problems[:6]

def canvas_problems(canvases, label):
    """Canvases: {name, w, h, sampled, unique_colors, dominant_frac}.
    Unsampled canvases (WebGL/tainted) are skipped, never flagged."""
    problems = []
    for c in canvases:
        if not c.get("sampled") or c["w"] * c["h"] < 20000:
            continue
        if c.get("unique_colors", 99) <= 2 or c.get("dominant_frac", 0) >= 0.99:
            problems.append(
                f"layout[{label}]: canvas '{c['name']}' is blank/"
                f"near-blank ({c.get('unique_colors')} colors, "
                f"{round(c.get('dominant_frac', 0) * 100)}% one color). "
                f"Fix: draw the scene immediately on load (background, "
                f"entities, HUD), not only after the first input, and "
                f"check the draw loop actually runs.")
    return problems

def blank_page_problem(stats, label):
    if (stats.get("text_len", 0) < 3 and not stats.get("controls")
            and not stats.get("drawing_canvas")):
        return [f"layout[{label}]: page renders blank (no visible text, "
                f"no controls, no drawn canvas). Fix: render the main "
                f"content on load and check for an early script error."]
    return []

# ----------------------------------------------------------------- genre
UNIT_NUMBER = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:(?:px|ms|seconds?|secs?|points?|pts|hp|"
    r"health|lives|coins?|km/h|mph|kg|minutes?|mins?|hours?|levels?|"
    r"waves?|damage|units?|meters?|metres?|dollars?)\b|%|°c|°f)"
    r"|\$\s?\d", re.I)

def detect_genre(text):
    t = (text or "").lower()
    m = re.search(r"genre\s*:\s*(game|utility|dashboard)", t)
    if m:
        return m.group(1)
    if re.search(r"\b(dashboard|analytics|kpi|metrics panel|monitoring)\b", t):
        return "dashboard"
    if re.search(r"\b(game|gameplay|platformer|puzzle game|arcade|"
                 r"enemies|boss fight|high score|level \d)\b", t):
        return "game"
    return "utility"

def genre_problems(genre, issue, design, code):
    """Mechanical genre-pack compliance. Only clear absences are flagged;
    the visual judge carries the rest of the checklist."""
    problems = []
    design_l, code_l = (design or "").lower(), (code or "").lower()
    combined = design_l + "\n" + code_l
    unit_numbers = len(UNIT_NUMBER.findall(combined))
    if genre == "game":
        if not re.search(r"core loop|gameplay loop", combined):
            problems.append(
                "genre[game]: core loop is not stated anywhere. Fix: "
                "state the repeating core loop (what the player does, "
                "what responds, what is earned) in a visible help/HUD "
                "line and make sure the code implements that cycle.")
        if unit_numbers < 3:
            problems.append(
                f"genre[game]: only {unit_numbers} balance numbers with "
                f"units found (need at least 3, e.g. 'speed 220 px', "
                f"'damage 15 hp', 'spawn every 2 seconds'). Fix: define "
                f"the balance numbers with units in code constants and "
                f"show the key ones in the HUD.")
        if not re.search(r"difficulty|harder|faster over|speed increases|"
                         r"spawn rate|scaling|level up|next wave|"
                         r"each level|per level", combined):
            problems.append(
                "genre[game]: no difficulty curve found. Fix: make the "
                "game measurably harder over time/levels (speed, spawn "
                "rate, enemy count) and say so in the help/HUD.")
        if not re.search(r"game over|you win|victory|you lose|defeat|"
                         r"level complete|you died|win condition|"
                         r"lose condition", code_l):
            problems.append(
                "genre[game]: no win/lose end condition in the code, so "
                "the game may never end. Fix: implement a reachable "
                "win and/or lose state with an on-screen message.")
        if not re.search(r"restart|play again|reset", code_l):
            problems.append(
                "genre[game]: no restart/reset path in the code. Fix: "
                "add a restart control that resets score, lives and "
                "entities to the starting state.")
    elif genre == "dashboard":
        if unit_numbers < 3:
            problems.append(
                f"genre[dashboard]: only {unit_numbers} values with "
                f"units found (need at least 3, e.g. '72%', '1.2 kg', "
                f"'340 ms'). Fix: show metric values with their units, "
                f"not bare numbers.")
        if not re.search(r"<canvas|<svg|<table|<li|chart|graph", code_l):
            problems.append(
                "genre[dashboard]: no chart/table/list rendering found. "
                "Fix: render the metrics as a chart, table or list, "
                "not only as isolated numbers.")
    else:  # utility
        if not re.search(r"<input|<select|<textarea|textfield|edittext",
                         code_l):
            problems.append(
                "genre[utility]: no input control found. Fix: add the "
                "input the user provides (field, select or slider).")
        if not re.search(r"<button|onclick|button|setonclicklistener",
                         code_l):
            problems.append(
                "genre[utility]: no action control found. Fix: add the "
                "button/action that performs the utility's job.")
        if not re.search(r"result|output|status|answer|converted|total",
                         combined):
            problems.append(
                "genre[utility]: no output/result area found. Fix: add "
                "a clearly labelled result area that updates after the "
                "action runs.")
    return problems

JUDGE_CHECKLISTS = {
    "game": ("Genre checklist (game): core loop is obvious from the "
             "screen; balance numbers with units are visible (score, "
             "lives/health, speed or timer); difficulty progression is "
             "indicated (level/wave); win/lose state or its goal is "
             "communicated; controls fit the screen without overlap."),
    "dashboard": ("Genre checklist (dashboard): metric values carry "
                  "units; labels are readable; chart/table/list is "
                  "present and not blank; main metrics fit the first "
                  "screen; no overlapping panels."),
    "utility": ("Genre checklist (utility): input, action and result "
                "areas are all visible and labelled; primary action is "
                "above the fold; result area is not an empty panel; no "
                "overlapping controls."),
}

def parse_judge_verdict(text):
    """Strict verdict parsing: only a first non-empty line that is
    exactly PASS or FAIL (optionally followed by ':' or '-' and a
    short note) counts as judged. Empty, malformed, hedged or
    prose-first replies are UNJUDGED, never a silent pass."""
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.fullmatch(r"(PASS|FAIL)(?:\s*[:\-]\s*.*)?", line, re.I)
        return m.group(1).lower() if m else "unjudged"
    return "unjudged"

def judge_http_category(code):
    """Failure taxonomy for judge HTTP errors: 429/5xx are transient
    (retry once, then publish marked UNJUDGED); auth/client errors
    are fatal config failures and must never become an unjudged
    publish that hides a broken key."""
    if code in (408, 425, 429) or (isinstance(code, int) and code >= 500):
        return "transient"
    return "fatal"

def judge_prompt(genre, design, issue=""):
    return ("You are the critic bee, and you are disagreeable by "
            "design. Assume this build is broken and hunt for the "
            "failure: a pass you cannot prove from the screenshot is "
            "a FAIL. Do not give the benefit of the doubt, do not "
            "praise effort, and do not invent defects you cannot "
            "see. Judge this initial-screen screenshot (before any "
            "clicks) against the design spec and the genre "
            "checklist. Reply with exactly PASS or FAIL alone on "
            "the first line, then list concrete defects (overlap, "
            "clipping, blank/empty areas, hierarchy, unreadable "
            "text, missing checklist items), each with the layout "
            "move that fixes it. If you are unsure whether a "
            "checklist item is present, it is missing: FAIL.\n"
            + JUDGE_CHECKLISTS.get(genre, JUDGE_CHECKLISTS["utility"])
            + "\nProduct request:\n" + (issue or "")[:2000]
            + "\nDesign spec:\n" + (design or "")[:6000])

# --------------------------------------------------------------- browser
LAYOUT_JS = """() => {
  const nameOf = e => {
    if (e.id) return '#' + e.id;
    const cls = (e.className && e.className.baseVal !== undefined)
      ? e.className.baseVal : (e.className || '');
    const first = String(cls).trim().split(/\\s+/)[0];
    const txt = (e.innerText || e.value || '').trim().slice(0, 24);
    return e.tagName.toLowerCase() + (first ? '.' + first : '') +
           (txt ? ' "' + txt + '"' : '');
  };
  const visible = e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' &&
           s.display !== 'none' && Number(s.opacity) > 0;
  };
  const controlSel = 'button, input, select, textarea, a, [onclick], [role="button"]';
  const panelSel = 'section, article, aside, main, header, footer, nav,' +
    ' [class*="panel"], [class*="card"], [class*="sidebar"],' +
    ' [class*="hud"], [class*="toolbar"], [class*="board"]';
  const controls = [...document.querySelectorAll(controlSel)].filter(visible);
  let panels = [...document.querySelectorAll(panelSel)].filter(e => {
    const r = e.getBoundingClientRect();
    return visible(e) && r.width >= 40 && r.height >= 30;
  });
  panels = panels.filter(p => !panels.some(q => q !== p && p.contains(q) &&
    Math.abs(p.getBoundingClientRect().x - q.getBoundingClientRect().x) < 3 &&
    Math.abs(p.getBoundingClientRect().y - q.getBoundingClientRect().y) < 3 &&
    Math.abs(p.getBoundingClientRect().width - q.getBoundingClientRect().width) < 3 &&
    Math.abs(p.getBoundingClientRect().height - q.getBoundingClientRect().height) < 3));
  const all = [...controls.map(e => [e, 'control']),
               ...panels.map(e => [e, 'panel'])];
  const idx = new Map(all.map(([e], i) => [e, i]));
  const rects = all.map(([e, kind]) => {
    const r = e.getBoundingClientRect(), ancestors = [];
    for (let p = e.parentElement; p; p = p.parentElement)
      if (idx.has(p)) ancestors.push(idx.get(p));
    return {name: nameOf(e), kind, x: r.x, y: r.y, w: r.width,
            h: r.height, ancestors,
            text: (e.innerText || e.value || '').trim().slice(0, 60)};
  });
  const panelStats = panels.map(e => {
    const r = e.getBoundingClientRect();
    return {name: nameOf(e), w: r.width, h: r.height,
            text_len: (e.innerText || '').trim().length,
            controls: e.querySelectorAll(controlSel).length,
            media: !!e.querySelector('canvas, img, video, svg')};
  });
  const canvases = [...document.querySelectorAll('canvas')].map(c => {
    const out = {name: nameOf(c), w: c.clientWidth, h: c.clientHeight,
                 sampled: false, unique_colors: 0, dominant_frac: 0};
    try {
      const ctx = c.getContext('2d');
      if (ctx && c.width > 0 && c.height > 0) {
        const data = ctx.getImageData(0, 0, c.width, c.height).data;
        const counts = new Map(); let n = 0;
        const step = Math.max(1, Math.floor(Math.min(c.width, c.height) / 60));
        for (let y = 0; y < c.height; y += step)
          for (let x = 0; x < c.width; x += step) {
            const o = (y * c.width + x) * 4;
            const key = data[o] + ',' + data[o+1] + ',' + data[o+2] + ',' + data[o+3];
            counts.set(key, (counts.get(key) || 0) + 1); n++;
          }
        out.sampled = n > 0;
        out.unique_colors = counts.size;
        out.dominant_frac = n ? Math.max(...counts.values()) / n : 0;
      }
    } catch (err) { /* tainted/WebGL canvas: leave unsampled */ }
    return out;
  });
  return {rects, panels: panelStats, canvases,
          text: document.body.innerText.slice(0, 4000),
          text_len: document.body.innerText.trim().length,
          scrollWidth: document.documentElement.scrollWidth};
}"""

def _layout_problems(layout, vw, vh, label, genre):
    problems = []
    if layout["scrollWidth"] > vw + 2:
        problems.append(
            f"layout[{label}]: horizontal scrolling (scrollWidth "
            f"{layout['scrollWidth']} > {vw}). Fix: make widths fluid "
            f"(max-width:100%, box-sizing:border-box) so nothing "
            f"exceeds the {vw}px viewport.")
    rects = layout["rects"]
    problems += overlap_problems(rects, label)
    problems += empty_panel_problems(layout["panels"], label)
    controls = [r for r in rects if r["kind"] == "control"]
    problems += below_fold_problems(controls, vw, vh, label, genre)
    problems += canvas_problems(layout["canvases"], label)
    drawing = any(c.get("sampled") and c.get("unique_colors", 0) > 2
                  for c in layout["canvases"])
    problems += blank_page_problem(
        {"text_len": layout["text_len"], "controls": controls,
         "drawing_canvas": drawing}, label)
    return problems

# ------------------------------------------------------------ click gate
# A click timeout alone tells the programmer nothing (benchmark run
# 53126589572: 12 repair rounds against a truncated, unnamed defect).
# Every click defect therefore names the button (id + visible text),
# carries an in-page diagnosis (disabled? rect? what elementFromPoint
# hits at the center? computed animation/transition?), the concrete
# fix move for that cause, and the full Playwright call-log tail.
CLICK_DIAG_JS = """(e) => {
  const nameOf = el => {
    if (!el) return '';
    if (el.id) return '#' + el.id;
    const cls = (el.className && el.className.baseVal !== undefined)
      ? el.className.baseVal : (el.className || '');
    const first = String(cls).trim().split(/\\s+/)[0];
    const txt = (el.innerText || el.value || '').trim().slice(0, 24);
    return el.tagName.toLowerCase() + (first ? '.' + first : '') +
           (txt ? ' "' + txt + '"' : '');
  };
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
  const centerIn = cx >= 0 && cy >= 0 && cx < innerWidth && cy < innerHeight;
  const hit = centerIn ? document.elementFromPoint(cx, cy) : null;
  return {id: e.id || '', text: (e.innerText || e.value || '').trim().slice(0, 60),
          tag: e.tagName.toLowerCase(), disabled: !!e.disabled,
          aria_disabled: e.getAttribute('aria-disabled') || '',
          aria_selected: e.getAttribute('aria-selected') || '',
          aria_pressed: e.getAttribute('aria-pressed') || '',
          x: r.x, y: r.y, w: r.width, h: r.height,
          viewport_w: innerWidth, viewport_h: innerHeight,
          center_in_viewport: centerIn,
          hit_name: nameOf(hit),
          hit_is_self: !!hit && (hit === e || e.contains(hit)),
          animation_name: s.animationName,
          animation_duration: s.animationDuration,
          animation_iteration_count: s.animationIterationCount,
          transition: s.transitionProperty + ' ' + s.transitionDuration,
          pointer_events: s.pointerEvents, visibility: s.visibility,
          display: s.display, opacity: s.opacity};
}"""

def button_label(diag):
    """'#startBtn "Start"' -- id plus visible text, never anonymous."""
    diag = diag or {}
    label = f"#{diag['id']}" if diag.get("id") else (diag.get("tag") or "button")
    text = (diag.get("text") or "").strip()
    return f"{label} \"{text}\"" if text else label

def _animation(diag):
    names = [n.strip() for n in (diag.get("animation_name") or "").split(",")
             if n.strip() and n.strip() != "none"]
    return names

def _continuously_animated(diag):
    return bool(_animation(diag)) and \
        "infinite" in (diag.get("animation_iteration_count") or "")

def force_clickable(diag):
    """True only for the Playwright 'stable' false positive: a
    continuously-animated button that is enabled, visible, in the
    viewport and unobstructed at its center -- a real user can click
    it, so a force click (plus a warning) is the right verdict."""
    diag = diag or {}
    return (_continuously_animated(diag)
            and not diag.get("disabled")
            and diag.get("aria_disabled") != "true"
            and diag.get("w", 0) > 0 and diag.get("h", 0) > 0
            and diag.get("center_in_viewport")
            and diag.get("hit_is_self")
            and diag.get("pointer_events") != "none"
            and diag.get("visibility") != "hidden"
            and diag.get("display") != "none")

def _click_cause(diag):
    """(cause, concrete fix move) from the in-page diagnosis."""
    label = button_label(diag)
    if diag.get("disabled") or diag.get("aria_disabled") == "true":
        return (f"{label} is disabled",
                "enable the button: remove the disabled attribute / "
                "aria-disabled=\"true\" (or the JS that sets it on load) "
                "so it is clickable in its initial state; gate the "
                "action inside the click handler instead.")
    if diag.get("display") == "none" or diag.get("visibility") == "hidden" \
            or diag.get("w", 0) <= 0 or diag.get("h", 0) <= 0:
        return (f"{label} is not rendered visibly "
                f"(display={diag.get('display')}, "
                f"visibility={diag.get('visibility')}, "
                f"size={diag.get('w', 0):.0f}x{diag.get('h', 0):.0f}px)",
                "render the button visibly on load with a real size; "
                "do not hide the primary control behind display:none/"
                "visibility:hidden or a zero-size container.")
    if diag.get("pointer_events") == "none":
        return (f"{label} has pointer-events:none",
                "remove pointer-events:none from the button (and any "
                "parent that sets it) so taps reach it.")
    if not diag.get("center_in_viewport"):
        return (f"{label} center is outside the "
                f"{diag.get('viewport_w')}x{diag.get('viewport_h')} viewport",
                "move the button into the viewport (stack/shrink the "
                "panels above it) so its center is tappable without "
                "scrolling.")
    if not diag.get("hit_is_self"):
        hit = diag.get("hit_name") or "nothing"
        return (f"{label} is intercepted by {hit} at its center",
                f"remove the intercepting element {hit}, move it so it "
                f"does not cover {label}, or give it "
                f"pointer-events:none if it is purely decorative; "
                f"raising the button's z-index alone is not enough if "
                f"the overlay still covers its center.")
    if _continuously_animated(diag):
        return (f"{label} never becomes stable: infinite animation "
                f"'{', '.join(_animation(diag))}' "
                f"({diag.get('animation_duration')}) keeps it moving",
                "stop the infinite animation on the control itself "
                "(animate a wrapper/decoration instead, or run the "
                "pulse a finite number of times) so the button can "
                "settle and be clicked.")
    return (f"{label} did not become clickable",
            "inspect the diagnosis and call log below: make the "
            "button enabled, visible, inside the viewport and "
            "unobstructed at its center, with no infinite animation "
            "on the control.")

def call_log_tail(err, limit=1600):
    """Playwright call-log tail, cut at a line boundary so it never
    ends (or starts) mid-word like the old 160-char truncation."""
    text = str(err).strip()
    if len(text) <= limit:
        return text
    tail = text[-limit:]
    nl = tail.find("\n")
    if nl >= 0:
        tail = tail[nl + 1:]
    return "...\n" + tail

def click_defect(diag, err, viewport_label, force_err=None):
    diag = diag or {}
    cause, fix = _click_cause(diag)
    anim = (f"{', '.join(_animation(diag))} "
            f"{diag.get('animation_duration', '')} "
            f"x{diag.get('animation_iteration_count', '')}"
            if _animation(diag) else "none")
    defect = (
        f"click[{viewport_label}]: button {button_label(diag)} not "
        f"clickable: {cause}. Diagnosis: disabled="
        f"{bool(diag.get('disabled'))}"
        f"{' aria-disabled=true' if diag.get('aria_disabled') == 'true' else ''}; "
        f"rect x={diag.get('x', 0):.0f} y={diag.get('y', 0):.0f} "
        f"{diag.get('w', 0):.0f}x{diag.get('h', 0):.0f}px in "
        f"{diag.get('viewport_w')}x{diag.get('viewport_h')} viewport; "
        f"center hit-test: {diag.get('hit_name') or 'nothing'} "
        f"({'the button itself' if diag.get('hit_is_self') else 'NOT the button'}); "
        f"animation: {anim}; transition: {diag.get('transition', 'none')}; "
        f"pointer-events: {diag.get('pointer_events', 'auto')}; "
        f"visibility: {diag.get('visibility', 'visible')}. "
        f"Fix: {fix} Playwright call log (tail): {call_log_tail(err)}")
    if force_err is not None:
        defect += ("\nForce click (force=True) was also tried because "
                   "the button looked animated-but-clickable, and it "
                   "failed too. Force-click call log (tail): "
                   + call_log_tail(force_err))
    return defect

def defect_signature(problem):
    """Stable identity of a defect across repair rounds: the named
    element + cause, with rects/numbers/call logs stripped, so the
    factory can detect the same defect repeating round after round."""
    text = str(problem)
    for marker in (" Diagnosis:", " Playwright call log", "\nForce click"):
        text = text.split(marker)[0]
    # Keep the acceptance/scenario id: stripping its digits made
    # AC1/AC5/AC6/AC8 one signature, so the anti-loop counter
    # claimed "same defect 30 rounds" after 8 rounds.
    idm = re.match(r"\s*((?:acceptance|scenario)\[[^\]]+\])", text)
    prefix = idm.group(1).lower() + " " if idm else ""
    text = re.sub(r"\d+(?:\.\d+)?", "#", text.lower())
    text = prefix + text
    return re.sub(r"\s+", " ", text).strip()[:200]


# ------------------------------------------------- universal QA (layers 1-3)
# Layer 1 invariants, layer 2 time/life simulation, layer 3 spec
# scenarios. Pure helpers are fixture-testable; browser_gates runs
# them against the real page. Layers 4-6 (state exploration, fuzz,
# perf) run as warnings only, never defects, until proven stable.
GAME_OVER_RE = re.compile(
    r"game over|you (?:win|lose|died)|victory|defeat|level complete|"
    r"run (?:over|ended)|crashed|you crashed", re.I)
PROGRESS_KEYS = ("score", "distance", "timer", "time", "elapsed",
                 "progress", "points", "coins", "level", "speed",
                 "altitude", "health", "lives", "remaining", "count")

def visible_bad_text(text):
    return sorted(set(re.findall(r"\b(NaN|undefined|Infinity)\b", text or "")))

def numeric_state(state):
    """Flatten numeric leaves of window.__appState (depth-limited)."""
    out = {}
    def walk(v, path, depth):
        if depth > 3 or len(out) > 60:
            return
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            out[path] = float(v)
        elif isinstance(v, dict):
            for k, val in list(v.items())[:40]:
                walk(val, f"{path}.{k}" if path else str(k), depth + 1)
    walk(state, "", 0)
    return out

def progress_changed(before_state, after_state, before_text, after_text):
    """True when a progress-like number moved, in __appState or HUD."""
    b, a = numeric_state(before_state), numeric_state(after_state)
    for k in set(b) & set(a):
        if any(w in k.lower() for w in PROGRESS_KEYS) and b[k] != a[k]:
            return True
    def hud_numbers(t):
        return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", t or "")]
    return hud_numbers(before_text) != hud_numbers(after_text)

SCENARIO_ACTIONS = {"click", "fill", "select", "press", "wait", "assertText",
                    "assertVisible", "assertNotVisible", "assertState"}

def _is_number(v):
    try:
        float(str(v).strip())
        return True
    except Exception:
        return False

def validate_scenarios(data):
    """Schema-check a sealed acceptance list. Returns
    (scenarios, problems); problems name the schema fault only."""
    problems, scenarios = [], []
    if not isinstance(data, list) or len(data) < 3:
        return [], ["scenario: acceptance list needs 3-8 "
                    "scenarios (a one-check hidden key proves "
                    "nothing). Fix: engineer must emit 3-8 "
                    "scenarios, each {id, criterion, steps}, "
                    "covering the primary flow, a secondary "
                    "control/state, and an edge or end state."]
    for i, sc in enumerate(data):
        if not isinstance(sc, dict) or not isinstance(sc.get("steps"), list) \
                or not sc["steps"]:
            problems.append(f"scenario[{i}]: missing steps list. Fix: "
                            f"each scenario needs id, criterion, steps.")
            continue
        bad = [st for st in sc["steps"]
               if not isinstance(st, dict)
               or st.get("action") not in SCENARIO_ACTIONS]
        if bad:
            problems.append(
                f"scenario[{sc.get('id', i)}]: unknown step action(s) "
                f"{[b.get('action') for b in bad]}. Fix: use only "
                f"{sorted(SCENARIO_ACTIONS)}.")
            continue
        if not any(st.get("action", "").startswith("assert")
                   for st in sc["steps"]):
            problems.append(
                f"scenario[{sc.get('id', i)}]: no assert step. "
                f"Fix: every scenario must assert an observable "
                f"outcome (assertText/assertVisible/"
                f"assertNotVisible/assertState).")
            continue
        bad_fill = [st for st in sc["steps"]
                    if st.get("action") == "fill"
                    and st.get("role") == "spinbutton"
                    and not _is_number(st.get("value"))]
        if bad_fill:
            problems.append(
                f"scenario[{sc.get('id', i)}]: fill with "
                f"non-numeric value into a spinbutton (number "
                f"input) is impossible in a browser. Fix: invalid-"
                f"input scenarios need a planned text input "
                f"(role textbox), or drop the scenario.")
            continue
        bad_name = [st for st in sc["steps"]
                    if st.get("role")
                    and str(st.get("name") or "")[:1] in ("#", ".")]
        if bad_name:
            problems.append(
                f"scenario[{sc.get('id', i)}]: role target name "
                f"looks like a CSS selector. Fix: name is the "
                f"exact accessible label text, never an id/class.")
            continue
        if any(st.get("action") == "click"
               and st.get("role") == "option" for st in sc["steps"]):
            problems.append(
                f"scenario[{sc.get('id', i)}]: click on role "
                f"option is ambiguous when several selects share "
                f"options. Fix: use action select on the combobox "
                f"(role combobox, name = its label, option = exact "
                f"option label).")
            continue
        scenarios.append(sc)
    ids = [str(sc.get("id", "")) for sc in scenarios]
    if len(ids) != len(set(ids)) or not all(ids):
        problems.append("scenario: ids must be present and unique. "
                        "Fix: give each scenario a distinct id "
                        "(AC1, AC2, ...).")
    actions = [st.get("action") for sc in scenarios
               for st in sc["steps"]]
    if scenarios and not any(a in ("click", "fill", "select", "press")
                             for a in actions):
        problems.append("scenario: no interaction step in the "
                        "whole set. Fix: at least one scenario "
                        "must click/fill/press the primary flow.")
    return scenarios[:12], problems

def extract_scenarios(plan_text):
    """Split the engineer plan into (public_plan, scenarios,
    problems). The beehive-scenarios block is the sealed acceptance
    key: it is removed from the plan the programmer reads and kept
    only for the critic. A missing block is a named problem, never
    a silent skip."""
    m = re.search(r"```beehive-scenarios\s*(\[.*?\])\s*```",
                  plan_text or "", re.S)
    if not m:
        return (plan_text or ""), [], [
            "scenario: engineer plan has no beehive-scenarios block. "
            "Fix: engineer must end the plan with one fenced "
            "beehive-scenarios JSON array of acceptance scenarios."]
    public = ((plan_text[:m.start()] + plan_text[m.end():]).strip()
              + "\n\nAcceptance scenarios are sealed with the "
                "critic bee and are not shown to the programmer. "
                "Build the full behavior described above; the "
                "critic will exercise it.\n")
    try:
        data = json.loads(m.group(1))
    except Exception as e:
        return public, [], [f"scenario: beehive-scenarios block is "
                            f"not valid JSON ({e}). Fix: engineer "
                            f"must emit a JSON array of "
                            f"{{id, criterion, steps}} objects."]
    scenarios, problems = validate_scenarios(data)
    return public, scenarios, problems

def scenario_plan_problems(scenarios, public_plan):
    """Fairness gate for the sealed key: every exact accessible
    name / text a scenario looks for must be specified verbatim in
    the public plan the programmer reads. A hidden key may hide
    steps and expected values, but never the label contract --
    otherwise the failure is unfixable from sanitized feedback
    (benchmark issue #5: scenarios asserted '15 min' and a
    'Focus Bee Timer' heading the plan never required, and 12
    repair rounds could not guess them)."""
    problems = []
    plan_l = (public_plan or "").lower()
    for sc in scenarios or []:
        for st in sc.get("steps", []):
            target = st.get("name") or (
                st.get("text") if st.get("action") in
                ("click", "fill", "assertVisible",
                 "assertNotVisible", "assertText") else None)
            if st.get("action") == "assertState" and \
                    isinstance(st.get("equals"), str):
                target = st["equals"]
            if st.get("action") == "select" and st.get("option"):
                opt = str(st["option"])
                if opt.lower() not in plan_l:
                    problems.append(
                        f"scenario[{sc.get('id', '?')}]: option "
                        f"{opt!r} is not specified verbatim in the "
                        f"public plan. Fix: name every required "
                        f"option label exactly in the plan prose.")
            if target and str(target).lower() not in plan_l:
                problems.append(
                    f"scenario[{sc.get('id', '?')}]: target "
                    f"{target!r} is not specified verbatim in the "
                    f"public plan. Fix: engineer must name every "
                    f"required accessible label/heading/status "
                    f"text exactly in the plan prose, or change "
                    f"the scenario to a label the plan requires.")
    return list(dict.fromkeys(problems))

def sanitize_scenario_problem(problem):
    """Repair feedback for a sealed acceptance failure: criterion id
    and failure kind only. Step sequence, target names, expected
    values and criterion text stay sealed, so the programmer fixes
    the behavior instead of gaming the test."""
    m = re.search(r"scenario\[([^\]]+)\]", problem or "")
    sid = m.group(1) if m else "?"
    km = re.search(r"kind=([a-z-]+)", problem or "")
    kind = km.group(1) if km else "behavior"
    # Locator detail that helps without leaking the sealed name:
    # how many elements matched, and the role being looked for.
    locator_hint = ""
    cm = re.search(r"resolves to (\d+) elements", problem or "")
    rm = re.search(r"target (\w+) ", problem or "")
    if kind == "locator" and cm:
        count = int(cm.group(1))
        role = rm.group(1) if rm else "element"
        if count == 0:
            locator_hint = (
                f" No {role} with the planned accessible name "
                f"exists; use the exact labels/headings/status "
                f"text named in the plan, verbatim.")
        else:
            locator_hint = (
                f" The planned {role} name matches {count} "
                f"elements; make that accessible name unique "
                f"(rename the other controls so no label "
                f"contains it).")
    state_hint = ""
    sm = re.search(r"__appState\.([\w.]+)=.*not (<=|>=|<|>)",
                   problem or "")
    if kind == "state" and sm:
        direction = "lower" if sm.group(2) in ("<", "<=") else "higher"
        state_hint = (f" The checked field is __appState."
                      f"{sm.group(1)} and it needed to move "
                      f"{direction}; check that the interaction "
                      f"actually changes that field.")
    guidance = {
        "locator": "a control the acceptance checks look for does "
                   "not exist exactly once with a clear accessible "
                   "name; give every planned control a unique, "
                   "visible label" + locator_hint,
        "click": "a planned interaction could not be performed; "
                 "make the primary controls visible, enabled and "
                 "clickable in the initial state",
        "fill": "a planned input could not be filled; make inputs "
                "visible, enabled and labelled",
        "text": "expected visible text/state feedback was missing "
                "after an interaction; show clear result/status "
                "text for every action",
        "visibility": "an element that should appear or disappear "
                      "did not; check show/hide state transitions",
        "state": "window.__appState did not reach the expected "
                 "state; keep __appState accurate and updated on "
                 "every state change" + state_hint,
    }.get(kind, "the exercised behavior did not match the plan; "
                "re-check the full flow end to end")
    return (f"acceptance[{sid}]: sealed acceptance check failed "
            f"({kind}): {guidance}. The exact steps and expected "
            f"values are sealed with the critic; fix the underlying "
            f"behavior described in the plan, do not special-case "
            f"the test.")

def parse_scenarios(plan_text):
    """Engineer bee writes acceptance scenarios as one fenced
    ```beehive-scenarios JSON block: [{id, criterion, steps:[...]}].
    Returns (scenarios, problems). Invalid JSON/schema is a named
    problem, never a silent skip."""
    m = re.search(r"```beehive-scenarios\s*(\[.*?\])\s*```",
                  plan_text or "", re.S)
    if not m:
        return [], []
    try:
        data = json.loads(m.group(1))
    except Exception as e:
        return [], [f"scenario: beehive-scenarios block is not valid "
                    f"JSON ({e}). Fix: engineer must emit a JSON array "
                    f"of {{id, criterion, steps}} objects."]
    return validate_scenarios(data)
STATE_JS = """() => {
  let state = null;
  try { state = window.__appState ?? null;
        if (typeof state === 'function') state = state();
        state = JSON.parse(JSON.stringify(state)); } catch (e) {}
  const form = {};
  document.querySelectorAll('input, select, textarea').forEach(
    (e, i) => { form[e.id || e.name || i] = e.value; });
  return {state, text: document.body.innerText.slice(0, 3000),
          url: location.href, form,
          longTasks: (window.__beehiveLongTasks || []).length};
}"""

INIT_JS = """() => { window.__beehiveLongTasks = [];
  try { new PerformanceObserver(l => { for (const e of l.getEntries())
    if (e.duration > 200) window.__beehiveLongTasks.push(e.duration);
  }).observe({entryTypes: ['longtask']}); } catch (e) {} }"""

def _locator(page, step):
    """Resolve a scenario step target anchored to the real page:
    role+name first (accessibility tree), then text, then selector."""
    if step.get("role"):
        # exact=True: Playwright name matching is substring by
        # default, so button "5 min" also matched "15 min" and
        # "25 min" (benchmark issue #5). Accessible names in the
        # label contract are exact.
        return page.get_by_role(step["role"],
                                name=step.get("name") or None,
                                exact=True)
    if step.get("text"):
        return page.get_by_text(step["text"], exact=False)
    if step.get("selector"):
        return page.locator(step["selector"])
    return None

def _run_scenarios(page, scenarios, url):
    """Layer 3: validate every locator resolves to exactly one
    element BEFORE running; then run each scenario on a fresh load.
    Failures name the criterion and the concrete fix move."""
    problems = []
    for sc in scenarios:
        sid = sc.get("id", "?")
        crit = (sc.get("criterion") or "")[:160]
        try:
            page.goto(url, wait_until="load", timeout=30000)
        except Exception as e:
            problems.append(
                f"scenario[{sid}]: FAILED kind=behavior "
                f"({str(e)[:220]}). Criterion: {crit}. Fix: the "
                f"page must load cleanly for acceptance checks.")
            continue
        page.wait_for_timeout(400)
        # No pre-run locator validation against the initial page:
        # targets legitimately appear/disappear as the scenario
        # runs (Pause hidden until Start, Resume after Pause,
        # assertNotVisible on a hidden control). Locators are
        # validated at the step that uses them, below.
        current = {}
        try:
            for st in sc["steps"]:
                current = st
                act = st["action"]
                if act in ("click", "fill", "select",
                           "assertVisible"):
                    loc = _locator(page, st)
                    if loc is None:
                        raise AssertionError(
                            f"{act} step has no role/text/selector "
                            f"target; resolves to 0 elements")
                    if loc.count() != 1:
                        raise AssertionError(
                            f"{act} target "
                            f"{st.get('role') or ''} "
                            f"{st.get('name') or st.get('text') or st.get('selector') or ''} "
                            f"resolves to {loc.count()} elements "
                            f"(need 1)")
                if act == "click":
                    _locator(page, st).click(timeout=3000)
                elif act == "fill":
                    _locator(page, st).fill(str(st.get("value", "")),
                                            timeout=3000)
                elif act == "select":
                    _locator(page, st).select_option(
                        label=str(st.get("option")
                                  or st.get("value", "")),
                        timeout=3000)
                elif act == "press":
                    page.keyboard.press(st.get("key", "Enter"))
                elif act == "wait":
                    page.wait_for_timeout(min(int(st.get("ms", 500)), 8000))
                elif act == "assertText":
                    body = page.evaluate("() => document.body.innerText")
                    assert st.get("text", "") in body, \
                        f"text '{st.get('text')}' not visible"
                elif act == "assertVisible":
                    assert _locator(page, st).is_visible(), "not visible"
                elif act == "assertNotVisible":
                    loc = _locator(page, st)
                    assert loc.count() == 0 or not loc.first.is_visible(), \
                        "still visible"
                elif act == "assertState":
                    snap = page.evaluate(STATE_JS)
                    assert snap["state"] is not None, \
                        "window.__appState missing"
                    val = snap["state"]
                    for part in str(st.get("path", "")).split("."):
                        if part:
                            val = val[part]
                    if "equals" in st:
                        assert val == st["equals"], \
                            f"__appState.{st.get('path')}={val!r} != {st['equals']!r}"
                    if "gt" in st:
                        assert float(val) > float(st["gt"]), \
                            f"__appState.{st.get('path')}={val!r} not > {st['gt']}"
                    if "gte" in st:
                        assert float(val) >= float(st["gte"]), \
                            f"__appState.{st.get('path')}={val!r} not >= {st['gte']}"
                    if "lt" in st:
                        assert float(val) < float(st["lt"]), \
                            f"__appState.{st.get('path')}={val!r} not < {st['lt']}"
                    if "lte" in st:
                        assert float(val) <= float(st["lte"]), \
                            f"__appState.{st.get('path')}={val!r} not <= {st['lte']}"
                page.wait_for_timeout(150)
        except Exception as e:
            kind = "locator" if "resolves to" in str(e) else {
                    "click": "click", "fill": "fill",
                    "select": "fill",
                    "press": "click", "assertText": "text",
                    "assertVisible": "visibility",
                    "assertNotVisible": "visibility",
                    "assertState": "state"}.get(
                        current.get("action"), "behavior")
            problems.append(
                f"scenario[{sid}]: FAILED kind={kind} "
                f"({str(e)[:220]}). Criterion: {crit}. Fix: make "
                f"this acceptance criterion actually pass in the "
                f"app behavior, not only in the plan text.")
    return problems

def _life_simulation(page, url, genre, warnings):
    """Layer 2: start the app, feed neutral input, watch it live.
    Games must not be over within 2s and progress must advance;
    timers/utilities must expose state or visibly change."""
    problems = []
    page.goto(url, wait_until="load", timeout=30000)
    page.wait_for_timeout(150)
    start = page.evaluate(STATE_JS)
    shot0 = page.screenshot(type="png")
    clicked_primary = False
    for b in page.query_selector_all("button"):
        try:
            if b.is_visible() and PRIMARY_ACTION.search(
                    b.inner_text() or ""):
                b.click(timeout=2000)
                clicked_primary = True
                break
        except Exception:
            continue
    page.wait_for_timeout(2000)
    early = page.evaluate(STATE_JS)
    # Game-over visible ~2s after load/start, auto-start included:
    # an untouched run must not already be over.
    if genre == "game" and GAME_OVER_RE.search(early["text"]):
        problems.append(
            "life[game]: game-over/fail screen appeared within 2 "
            "seconds of starting, with neutral input. Fix: the player "
            "must survive the opening seconds -- check spawn position, "
            "collision boxes, physics scale/dt and neutral-input "
            "defaults so an untouched run does not instantly fail.")
    # neutral/synthetic input: arrows + a canvas tap, seeded fuzz keys
    rng = random.Random(42)
    for key in ("ArrowUp", "ArrowRight", "ArrowDown", "ArrowLeft"):
        try:
            page.keyboard.press(key)
        except Exception:
            pass
        page.wait_for_timeout(250)
    canvas = page.query_selector("canvas")
    if canvas:
        try:
            box = canvas.bounding_box()
            if box:
                page.mouse.click(box["x"] + box["width"] / 2,
                                 box["y"] + box["height"] / 2)
        except Exception:
            pass
    page.wait_for_timeout(2500)
    later = page.evaluate(STATE_JS)
    shot1 = page.screenshot(type="png")
    frozen = hashlib.sha256(shot0).hexdigest() == \
        hashlib.sha256(shot1).hexdigest()
    if genre == "game":
        if later["state"] is None:
            problems.append(
                "life[game]: window.__appState is not exposed, so the "
                "critic cannot verify score/distance/alive. Fix: "
                "expose a readable window.__appState object updated "
                "every frame (screen, score, distance, alive).")
        if frozen:
            problems.append(
                "life[game]: screen is frozen -- identical screenshot "
                "before start and ~5s later. Fix: the game loop must "
                "run and visibly advance (entities/HUD) after start.")
        if not progress_changed(early["state"], later["state"],
                                early["text"], later["text"]):
            problems.append(
                "life[game]: no progress advanced during 5s of "
                "neutral play (score/distance/timer unchanged in "
                "__appState and HUD). Fix: movement/scoring must "
                "advance on the same axis the HUD measures; check "
                "velocity direction vs distance/score accumulation.")
    if later.get("longTasks", 0) > 3 and warnings is not None:
        warnings.append(
            f"perf: {later['longTasks']} long tasks >200ms during "
            f"life simulation (warning only). Prefer a lighter frame "
            f"loop.")
    # Layer 4/5 cheap warnings: seeded random keys must not crash
    for _ in range(6):
        try:
            page.keyboard.press(rng.choice(
                ["Tab", "Enter", "Space", "ArrowUp", "Escape"]))
        except Exception:
            break
        page.wait_for_timeout(120)
    return problems, clicked_primary

def is_external_console_noise(text, location_url=""):
    """Console errors caused by an external API/network failure are
    already reported as network warnings; counting them again as
    runtime defects punishes apps for an outage they handled. Local
    errors and real script errors still fail."""
    t = (text or "").lower()
    loc = (location_url or "").lower()
    external = bool(loc) and "127.0.0.1" not in loc \
        and "localhost" not in loc
    resource_noise = any(k in t for k in (
        "failed to load resource", "net::err", "cors policy",
        "blocked by cors", "err_failed", "err_name_not_resolved",
        "err_connection", "err_internet_disconnected"))
    return resource_noise and (external or "http" in t)

def browser_gates(files, shot_path, genre="utility", warnings=None,
                  plan_text="", scenarios=None):
    """Universal Playwright QA. Layer 1 invariants (console/page
    errors, NaN/undefined/Infinity text, zero interactions = fail,
    every visible enabled button responds, frozen screen), layer 2
    life simulation, layer 3 sealed acceptance scenarios,
    layers 4-6 as warnings. Layout gates at phone + tablet, tablet
    initial-screen screenshot for the judge, trace+video beside the
    screenshot on failure. Non-defect warnings go to `warnings`."""
    problems, errors = [], []
    interactions = 0
    disabled_buttons = []
    network_failures = []
    def on_console(m):
        if m.type != "error":
            return
        loc = ""
        try:
            loc = (m.location or {}).get("url", "")
        except Exception:
            pass
        if is_external_console_noise(m.text, loc):
            if warnings is not None:
                warnings.append(
                    "console: external resource error during QA "
                    "(visible, not a runtime defect): "
                    + m.text[:200])
            return
        errors.append(m.text[:300])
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
                qa_dir = Path(shot_path).parent
                qa_dir.mkdir(parents=True, exist_ok=True)
                context = browser.new_context(
                    record_video_dir=str(qa_dir / "qa-video"))
                context.tracing.start(screenshots=True, snapshots=True)
                for vname, vw, vh in VIEWPORTS:
                    label = f"{vname} {vw}x{vh}"
                    page = context.new_page()
                    page.set_viewport_size({"width": vw, "height": vh})
                    page.add_init_script(INIT_JS)
                    page.on("pageerror", lambda e: errors.append(str(e)[:300]))
                    page.on("console", on_console)
                    page.on("requestfailed", lambda r: network_failures.append(
                        f"{r.url[:110]} ({r.failure})"))
                    page.on("response", lambda r: network_failures.append(
                        f"{r.url[:110]} HTTP {r.status}")
                        if r.status >= 400 else None)
                    page.goto(f"http://127.0.0.1:{srv.server_port}/index.html",
                              wait_until="load", timeout=30000)
                    page.wait_for_timeout(800)
                    layout = page.evaluate(LAYOUT_JS)
                    problems += _layout_problems(layout, vw, vh, label, genre)
                    if visible_bad_text(layout["text"]):
                        problems.append(
                            f"layout[{label}]: visible "
                            f"{'/'.join(visible_bad_text(layout['text']))} text "
                            f"on page. Fix: guard the value before "
                            f"rendering it.")
                    if vname == "tablet":
                        # Judge screenshot: the INITIAL screen, before
                        # the click gate mutates state. A post-click
                        # screenshot can hide a broken first screen
                        # (or show a game-over screen as the design).
                        page.screenshot(path=str(shot_path),
                                        type="jpeg", quality=70)
                        for b in page.query_selector_all("button")[:12]:
                            diag = None
                            try:
                                if not b.is_visible():
                                    continue
                                diag = b.evaluate(CLICK_DIAG_JS)
                                if diag.get("disabled") or \
                                        diag.get("aria_disabled") == "true":
                                    # A disabled control on load is
                                    # often legitimate (form not yet
                                    # valid). Skip it; only a page
                                    # with NO enabled interaction
                                    # fails, via zero-interactions.
                                    disabled_buttons.append(
                                        button_label(diag))
                                    if warnings is not None:
                                        warnings.append(
                                            f"click[{label}]: button "
                                            f"{button_label(diag)} is "
                                            f"disabled on load; skipped "
                                            f"(not a defect by itself).")
                                    continue
                                before = page.evaluate(STATE_JS)
                                b.click(timeout=1500)
                                interactions += 1
                                page.wait_for_timeout(250)
                                after = page.evaluate(STATE_JS)
                                if (before["text"] == after["text"]
                                        and before["state"] == after["state"]
                                        and before["url"] == after["url"]
                                        and before.get("form") == after.get("form")
                                        and diag.get("aria_selected") != "true"
                                        and diag.get("aria_pressed") != "true"
                                        and not diag.get("disabled")):
                                    problems.append(
                                        f"click[{label}]: button "
                                        f"{button_label(diag)} does not "
                                        f"respond -- clicking it changed "
                                        f"nothing visible, no "
                                        f"__appState change, no "
                                        f"navigation. Fix: wire its "
                                        f"handler to a real action with "
                                        f"visible feedback.")
                            except Exception as e:
                                # Re-diagnose in-page: what actually
                                # blocks this named button right now?
                                try:
                                    diag = b.evaluate(CLICK_DIAG_JS)
                                except Exception:
                                    pass  # keep the pre-click diagnosis
                                if force_clickable(diag):
                                    # Infinite pulse animation defeats
                                    # Playwright's "stable" check, but
                                    # the button is enabled, in view
                                    # and unobstructed: real users can
                                    # click it. Force-click; warn only.
                                    try:
                                        b.click(timeout=1500, force=True)
                                        interactions += 1
                                        page.wait_for_timeout(250)
                                        note = (
                                            f"click[{label}]: warning: "
                                            f"button {button_label(diag)} "
                                            f"is continuously animated "
                                            f"('{', '.join(_animation(diag))}' "
                                            f"{diag.get('animation_duration')} "
                                            f"infinite) so it never "
                                            f"settles; it is enabled, in "
                                            f"the viewport and unobstructed "
                                            f"at its center, and a force "
                                            f"click succeeded, so this is "
                                            f"not a defect. Prefer "
                                            f"animating a wrapper instead "
                                            f"of the control itself.")
                                        if warnings is not None:
                                            warnings.append(note)
                                        continue
                                    except Exception as fe:
                                        problems.append(click_defect(
                                            diag, e, label, force_err=fe))
                                        continue
                                problems.append(click_defect(diag, e, label))
                        after_shot = str(shot_path).rsplit(".", 1)[0] \
                            + "-after-clicks.jpg"
                        try:
                            page.screenshot(path=after_shot,
                                            type="jpeg", quality=70)
                        except Exception:
                            pass  # evidence only; judge uses initial
                    else:
                        phone_shot = str(shot_path).rsplit(".", 1)[0] + "-phone.jpg"
                        page.screenshot(path=phone_shot, type="jpeg", quality=70)
                    page.close()
                # Layers 2+3 on a fresh tablet page
                page = context.new_page()
                page.set_viewport_size({"width": 1280, "height": 800})
                page.add_init_script(INIT_JS)
                page.on("pageerror", lambda e: errors.append(str(e)[:300]))
                page.on("console", on_console)
                url = f"http://127.0.0.1:{srv.server_port}/index.html"
                try:
                    life_problems, clicked_primary = _life_simulation(
                        page, url, genre, warnings)
                except Exception as e:
                    life_problems, clicked_primary = [
                        f"qa-infra: life simulation failed "
                        f"({type(e).__name__}: {str(e)[:220]}); "
                        f"mechanical gates did not complete"], False
                problems += life_problems
                interactions += int(clicked_primary)
                if scenarios is None:
                    scenarios, scenario_problems = \
                        parse_scenarios(plan_text)
                else:
                    scenario_problems = []
                problems += scenario_problems
                if scenarios:
                    try:
                        problems += _run_scenarios(page, scenarios, url)
                    except Exception as e:
                        problems.append(
                            f"qa-infra: acceptance scenario runner "
                            f"failed ({type(e).__name__}: "
                            f"{str(e)[:220]}); mechanical gates "
                            f"did not complete")
                    interactions += sum(
                        1 for sc in scenarios for st in sc["steps"]
                        if st["action"] in ("click", "fill", "press"))
                elif warnings is not None:
                    warnings.append(
                        "scenario: engineer plan has no "
                        "beehive-scenarios block; spec scenarios "
                        "skipped (warning).")
                page.close()
                if interactions == 0:
                    problems.append(
                        "click[tablet 1280x800]: zero interactions "
                        "were performed -- no visible enabled button "
                        + (f"(disabled on load: "
                           f"{', '.join(disabled_buttons[:6])}) "
                           if disabled_buttons else "")
                        + "could be clicked and no primary action "
                        "exists. This is a failure, not a pass. Fix: "
                        "show a visible, enabled primary control "
                        "(Start/Play/Submit) on load; do not hide "
                        "every control in overlays that never open.")
                local_failures = [f for f in network_failures
                                  if "127.0.0.1" in f
                                  and "favicon.ico" not in f]
                external_failures = [f for f in network_failures
                                     if "127.0.0.1" not in f]
                if local_failures:
                    problems.append(
                        "network: local asset request(s) failed: "
                        + " | ".join(dict.fromkeys(local_failures))[:400]
                        + ". Fix: every referenced local file must "
                        "exist in index.html/style.css/app.js.")
                if external_failures and warnings is not None:
                    warnings.append(
                        "network: external request(s) failed during "
                        "QA (visible, not silent): "
                        + " | ".join(dict.fromkeys(external_failures))[:400]
                        + ". The app must show a loading/error state "
                        "for this, never a blank or fake data.")
                try:
                    if problems or errors:
                        context.tracing.stop(
                            path=str(qa_dir / "qa-trace.zip"))
                    else:
                        context.tracing.stop()
                except Exception:
                    pass
                context.close()
                browser.close()
        except ImportError:
            problems.append("qa-infra: playwright not installed in "
                            "build job; mechanical gates did not run")
        except Exception as e:
            problems.append(
                f"qa-infra: browser QA infrastructure failed "
                f"({type(e).__name__}: {str(e)[:300] or 'no detail'}); "
                f"mechanical gates did not complete, so this build "
                f"cannot publish judged or unjudged")
        finally:
            srv.shutdown()
    if errors:
        problems.append("runtime errors: " + " | ".join(dict.fromkeys(errors))[:600])
    return list(dict.fromkeys(problems))[:14]

# ------------------------------------------------------------------- apk
def apk_compile_gate(dest_name, main_activity, apk_out=None):
    """Critic gate for android-apk: compile the bee's MainActivity.kt with
    the exact factory packaging template. Returns compiler errors as
    problems so the repair round can fix them. Never publishes on
    failure. On success, copies the built APK to apk_out (if given) so
    the emulator visual QA installs exactly what compiled."""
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
        elif apk_out:
            apks = sorted((root / "app").rglob("*.apk"))
            if apks:
                Path(apk_out).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(apks[0], apk_out)
    return problems

def _adb(args, timeout=60):
    return subprocess.run(["adb"] + args, capture_output=True, text=True,
                          timeout=timeout)

def apk_screenshot(apk_path, shot_path, package, log=print):
    """Best-effort emulator visual QA. Returns (status, detail):
    'ok' screenshot saved; 'skip' emulator/infra unavailable (visible
    reason, publish stays marked unjudged); 'crash' the app itself
    failed to run or rendered blank (a real defect for repair).
    Never raises."""
    try:
        if not apk_path or not Path(apk_path).exists():
            return "skip", "compiled APK file not available for emulator QA"
        if not shutil.which("adb"):
            return "skip", "adb not available in build job (emulator step did not run)"
        r = _adb(["devices"], timeout=30)
        devices = [l.split("\t")[0] for l in r.stdout.splitlines()
                   if "\tdevice" in l]
        if not devices:
            return "skip", ("no emulator device online (adb devices: "
                            + (r.stdout.strip().replace("\n", "; ")[:200]
                               or "empty") + ")")
        log(f"critic bee: emulator QA on {devices[0]}, installing APK...")
        r = _adb(["install", "-r", str(apk_path)], timeout=240)
        if r.returncode != 0 or "Success" not in r.stdout:
            tail = (r.stdout + r.stderr).strip()[-300:]
            return "skip", f"adb install failed (infra; compile gate had passed): {tail}"
        _adb(["logcat", "-c"], timeout=30)
        _adb(["shell", "am", "start", "-n", f"{package}/.MainActivity"],
             timeout=60)
        alive = ""
        for wait in (6, 5):
            time.sleep(wait)
            alive = _adb(["shell", "pidof", package], timeout=30).stdout.strip()
            if alive:
                break
        if not alive:
            logcat = _adb(["logcat", "-d"], timeout=60).stdout
            fatal = [l.strip() for l in logcat.splitlines()
                     if "FATAL EXCEPTION" in l or "AndroidRuntime" in l]
            detail = " | ".join(fatal[:6])[:600] or "no logcat fatal found"
            return "crash", (f"app process exited after launch "
                             f"({package}). Logcat: {detail}")
        shot = subprocess.run(["adb", "exec-out", "screencap", "-p"],
                              capture_output=True, timeout=60)
        if shot.returncode != 0 or len(shot.stdout) < 1000:
            return "skip", (f"screencap failed or empty "
                            f"({len(shot.stdout)} bytes, rc={shot.returncode})")
        Path(shot_path).parent.mkdir(parents=True, exist_ok=True)
        Path(shot_path).write_bytes(shot.stdout)
        if len(shot.stdout) < 6000:
            return "crash", (f"emulator screenshot is near-blank "
                             f"({len(shot.stdout)} bytes PNG). The app "
                             f"likely drew nothing or a solid screen.")
        log(f"critic bee: emulator screenshot saved ({len(shot.stdout)} bytes)")
        return "ok", f"screenshot captured in emulator ({len(shot.stdout)} bytes)"
    except subprocess.TimeoutExpired as e:
        return "skip", f"emulator QA timed out ({e.timeout}s step)"
    except Exception as e:
        return "skip", f"emulator QA error ({type(e).__name__}: {str(e)[:200]})"
