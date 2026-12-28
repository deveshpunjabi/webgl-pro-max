#!/usr/bin/env python3
"""Thin delegation shim to .agents/skills/webgl-pro-max/scripts/validate_skill.py."""

import importlib.util
import sys
from pathlib import Path

_TARGET = (
    Path(__file__).resolve().parent.parent
    / ".agents"
    / "skills"
    / "webgl-pro-max"
    / "scripts"
    / "validate_skill.py"
)
_SPEC = importlib.util.spec_from_file_location("_delegated_validate_skill", _TARGET)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"Cannot load delegated module from {_TARGET}")
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

for _attr in dir(_MOD):
    if not _attr.startswith("_"):
        globals()[_attr] = getattr(_MOD, _attr)

if __name__ == "__main__":
    sys.exit(_MOD.main())
