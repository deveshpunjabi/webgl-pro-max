# Security Policy

## Zero-Egress Guarantee

All bundled scripts in `webgl-pro-max` (`scripts/validate_skill.py`, `scripts/run_evals.py`, `scripts/webgl_audit.py`) use Python's standard library (plus optional Playwright restricted to loopback/`file://` fixtures) with **zero outbound network egress**, **zero telemetry**, and **zero `eval`/`exec`/`shell=True`** calls. Every push runs automated AST zero-egress and cleanliness verification in CI.

## Reporting a Vulnerability

Report suspected security issues privately via GitHub Security Advisories at `https://github.com/deveshpunjabi/webgl-pro-max/security/advisories` before public disclosure.
