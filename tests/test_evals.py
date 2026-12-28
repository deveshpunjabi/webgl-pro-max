"""Tests for webgl-pro-max evals.json and run_evals.py."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
EVALS_PATH = REPO_ROOT / ".agents" / "skills" / "webgl-pro-max" / "evals" / "evals.json"
RUN_EVALS_SCRIPT = REPO_ROOT / "scripts" / "run_evals.py"


class TestEvalsStructure:
    """Validate evals.json positive and negative cases."""

    @pytest.fixture(autouse=True)
    def load_evals(self):
        self.data = json.loads(EVALS_PATH.read_text(encoding="utf-8"))

    def test_metadata(self):
        assert self.data["skill_name"] == "webgl-pro-max"
        assert self.data["version"] == "1.0.0"

    def test_positive_and_negative_counts(self):
        evals = self.data["evals"]
        pos = [e for e in evals if e.get("type") == "positive"]
        neg = [e for e in evals if e.get("type") == "negative"]
        assert len(pos) >= 5
        assert len(neg) >= 5
        for ev in pos:
            assert ev["expected_trigger"] is True
            assert ev["expected_skill"] == "webgl-pro-max"
            assert len(ev["expectations"]) >= 3
        for ev in neg:
            assert ev["expected_trigger"] is False
            assert ev["expected_skill"] != "webgl-pro-max"
            assert len(ev["expectations"]) >= 2

    def test_negative_boundaries_covered(self):
        targets = {e["expected_skill"] for e in self.data["evals"] if e["type"] == "negative"}
        assert "poise-ui" in targets
        assert "broomship" in targets
        assert "frontend-design" in targets

    def test_run_evals_cli_json(self):
        proc = subprocess.run(
            [sys.executable, str(RUN_EVALS_SCRIPT), str(EVALS_PATH), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        payload = json.loads(proc.stdout)
        assert payload["status"] == "PASS"
        assert payload["positive"] >= 5
        assert payload["negative"] >= 5


def test_run_evals_fails_when_skill_description_gutted(tmp_path: Path):
    gutted = tmp_path / "SKILL.md"
    gutted.write_text('---\nname: webgl-pro-max\ndescription: "Generic helper tool."\n---\n# Empty\n', encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(RUN_EVALS_SCRIPT), str(EVALS_PATH), "--skill-md", str(gutted), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["metrics"]["positive_recall"] < 100.0
