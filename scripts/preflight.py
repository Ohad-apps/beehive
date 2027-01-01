#!/usr/bin/env python3
"""Deterministic issue preflight for the factory workflow.

Runs before any bee (and before model quota is spent): parses and
validates Type/Destination with the exact factory rules and writes
type/destination to $GITHUB_OUTPUT. The apk-qa job keys off this
output, so a web issue that merely mentions "android-apk" in prose
never triggers the emulator job, and an APK issue always does.
"""
import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import factory


def main():
    title = os.environ.get("ISSUE_TITLE", "")
    body = os.environ.get("ISSUE_BODY", "")
    try:
        typ, kind, name = factory.parse_issue(title, body)
    except ValueError as e:
        print(f"preflight failed (fatal, no quota spent): {e}",
              flush=True)
        return 1
    print(f"preflight ok: type={typ} destination={kind}:{name}",
          flush=True)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"type={typ}\n")
            f.write(f"destination={kind}:{name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
