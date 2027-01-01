#!/usr/bin/env python3
"""APK emulator visual QA: the apk-qa job, after the build job.

The emulator runs ONLY here, never while the bees work. Inside the
build job it idled through designer/engineer/programmer/critic, and
the OpenCode programmer went silent for 600s with steps=0 twice
(benchmark issue #3, runs 53130889649 / 53132806475) while the
same-day web build, with no emulator, worked. So the build job now
compiles the APK, passes the mechanical gates, and hands over
out/app-debug.apk + out/qa.json + out/design.md; this job installs
the APK in the emulator, launches it, screenshots it, runs the same
visual judge as the web path, and writes out/qa-verdict.json.

The publish job merges the verdict: judged PASS publishes judged,
judge FAIL or an app crash/blank screen blocks publish visibly, an
emulator skip or judge 503 publishes clearly marked UNJUDGED
(mechanical gates already passed in the build job). This script
always writes a verdict and exits 0; if the emulator itself dies
before it runs, publish treats the missing verdict as a visible
unjudged skip. Only NVIDIA_API_KEY is present here; no GitHub token.
"""
import json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import gates

OUT = Path(os.environ.get("BEEHIVE_OUT", "out"))


def log(*a):
    print(*a, flush=True)


def write_verdict(out_dir, verdict):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "qa-verdict.json").write_text(json.dumps(verdict, indent=1))
    log(f"apk-qa verdict: {json.dumps(verdict)[:500]}")
    return verdict


def run_qa(out_dir=OUT, screenshot_fn=None, judge_fn=None, log=log):
    """Install + launch + screenshot + judge. Returns the verdict
    dict and writes out/qa-verdict.json. Never raises: every infra
    failure becomes a visible skip verdict (publish unjudged)."""
    out_dir = Path(out_dir)
    try:
        meta = {}
        qa_json = out_dir / "qa.json"
        if qa_json.exists():
            meta = json.loads(qa_json.read_text())
        package = meta.get("package", "")
        genre = meta.get("genre", "utility")
        issue = meta.get("issue", "")
        design = ""
        if (out_dir / "design.md").exists():
            design = (out_dir / "design.md").read_text()
        shot = out_dir / "screenshot.png"
        take = screenshot_fn or gates.apk_screenshot
        qa_status, detail = take(out_dir / "app-debug.apk", shot,
                                 package, log=log)
        if qa_status == "skip":
            log(f"apk-qa: emulator visual QA SKIPPED (visible): {detail}")
            return write_verdict(out_dir, {
                "qa_status": "skip", "judged": False,
                "failure": {"category": "infra", "stage": "apk-qa",
                            "detail": detail[:400],
                            "retryable": True},
                "apk_visual_qa": f"skipped: {detail}",
                "judge": f"unjudged: APK visual QA skipped: {detail}"})
        if qa_status == "crash":
            log(f"apk-qa: app FAILED in emulator (visible): {detail}")
            return write_verdict(out_dir, {
                "qa_status": "crash", "judged": False,
                "failure": {"category": "model-fixable",
                            "stage": "apk-qa",
                            "detail": detail[:400],
                            "retryable": False},
                "apk_visual_qa": f"failed: {detail}",
                "judge": f"APK visual QA failed: {detail}"})
        # Screenshot captured: same visual judge as the web path
        # (Super vision, 503 retried once, then marked unjudged).
        if judge_fn is None:
            import factory
            judge_fn = factory.visual_judge
        verdict, judged = judge_fn(shot, design, genre=genre,
                                   issue=issue)
        if verdict.startswith("judge-fatal:"):
            log(f"apk-qa: visual judge FATAL (visible): {verdict}")
            return write_verdict(out_dir, {
                "qa_status": "fail", "judged": False,
                "failure": {"category": "fatal", "stage": "apk-qa",
                            "detail": verdict[:400],
                            "retryable": False},
                "apk_visual_qa": detail,
                "judge": verdict[:1000]})
        parsed = gates.parse_judge_verdict(verdict) if judged \
            else "unjudged"
        if judged and parsed in ("pass", "fail"):
            failed = parsed == "fail"
            log(f"apk-qa: visual judge {'FAIL' if failed else 'PASS'}")
            return write_verdict(out_dir, {
                "qa_status": "fail" if failed else "pass",
                "judged": True,
                "apk_visual_qa": detail,
                "judge": verdict[:1000]})
        if judged:
            # Empty/malformed verdict: unjudged, never a pass.
            verdict = ("unjudged: visual judge reply was empty or "
                       "malformed (no exact PASS/FAIL first line)")
        log(f"apk-qa: visual judge unavailable (visible): {verdict}")
        return write_verdict(out_dir, {
            "qa_status": "skip", "judged": False,
            "failure": {"category": "transient", "stage": "apk-qa",
                        "detail": verdict[:400], "retryable": True},
            "apk_visual_qa": detail,
            "judge": verdict[:600] if verdict.startswith("unjudged:")
                     else "unjudged: " + verdict[:500]})
    except Exception as e:
        detail = f"apk-qa error ({type(e).__name__}: {str(e)[:300]})"
        log(f"apk-qa: SKIPPED (visible): {detail}")
        return write_verdict(out_dir, {
            "qa_status": "skip", "judged": False,
            "failure": {"category": "infra", "stage": "apk-qa",
                        "detail": detail[:400], "retryable": True},
            "apk_visual_qa": f"skipped: {detail}",
            "judge": f"unjudged: APK visual QA skipped: {detail}"})


def main():
    run_qa()
    return 0


if __name__ == "__main__":
    sys.exit(main())
