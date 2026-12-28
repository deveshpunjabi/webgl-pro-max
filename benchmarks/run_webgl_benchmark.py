#!/usr/bin/env python3
"""
Paired Baseline vs. webgl-pro-max live WebGL & Three.js r188 static benchmark runner.
Executes webgl_audit.py against fixtures/baseline and fixtures/with_skill and writes benchmarks/results.json.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import subprocess
import sys
import threading
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WEBGL_AUDIT = REPO_ROOT / "scripts" / "webgl_audit.py"
FIXTURES_DIR = REPO_ROOT / "benchmarks" / "fixtures"
SCREENSHOTS_DIR = REPO_ROOT / "benchmarks" / "screenshots"
RESULTS_PATH = REPO_ROOT / "benchmarks" / "results.json"


def _audit_fixture(name: str, port: int) -> tuple[int, dict]:
    fdir = FIXTURES_DIR / name
    out_dir = SCREENSHOTS_DIR / name
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            sys.executable,
            str(WEBGL_AUDIT),
            "--static-dir",
            str(fdir),
            "--url",
            f"http://127.0.0.1:{port}/{name}/index.html",
            "--out-dir",
            str(out_dir),
            "--json",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    data = json.loads(proc.stdout)
    return proc.returncode, data


def main() -> int:
    parser = argparse.ArgumentParser(description="Run paired baseline vs. webgl-pro-max 3D benchmark.")
    parser.add_argument("--write", action="store_true", help="Write benchmarks/results.json")
    args = parser.parse_args()

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(FIXTURES_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base_rc, base_data = _audit_fixture("baseline", port)
        skill_rc, skill_data = _audit_fixture("with_skill", port)
    finally:
        server.shutdown()
        server.server_close()

    summary = {
        "benchmark": "webgl-pro-max-baseline-vs-treatment",
        "baseline": {
            "exit_code": base_rc,
            "status": base_data.get("status"),
            "errors": base_data.get("summary", {}).get("errors", 0),
            "warnings": base_data.get("summary", {}).get("warnings", 0),
            "unique_canvas_colors": base_data.get("checks", {}).get("url", {}).get("pixel_variance", {}).get("unique_colors"),
            "violation_rules": sorted({v.get("rule", "") for v in base_data.get("violations", [])}),
        },
        "with_skill": {
            "exit_code": skill_rc,
            "status": skill_data.get("status"),
            "errors": skill_data.get("summary", {}).get("errors", 0),
            "warnings": skill_data.get("summary", {}).get("warnings", 0),
            "unique_canvas_colors": skill_data.get("checks", {}).get("url", {}).get("pixel_variance", {}).get("unique_colors"),
            "violation_rules": sorted({v.get("rule", "") for v in skill_data.get("violations", [])}),
        },
        "verified": (base_rc == 1 and skill_rc == 0),
    }

    if args.write:
        RESULTS_PATH.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if summary["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
