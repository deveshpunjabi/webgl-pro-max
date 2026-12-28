"""Tests for validate_skill.py, multi-agent manifests, and repo hygiene."""

import json
import os
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS = REPO_ROOT / ".agents" / "skills" / "webgl-pro-max" / "scripts"
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from validate_skill import (  # noqa: E402
    check_invisible_and_html,
    check_python_zero_egress,
    validate_skill,
)

SKILL_MD = REPO_ROOT / ".agents" / "skills" / "webgl-pro-max" / "SKILL.md"


class TestValidateSkill:
    """Validate webgl-pro-max SKILL.md and directory rules."""

    def test_valid_skill(self):
        issues = validate_skill(str(SKILL_MD))
        assert issues == [], f"Unexpected issues: {issues}"

    def test_missing_name(self, tmp_path: Path):
        p = tmp_path / "SKILL.md"
        desc = "A" * 220 + " Do NOT use for: poise-ui or broomship."
        p.write_text(
            f'---\ndescription: "{desc}"\nversion: "1.0.0"\nauthor: x\ntags: [3d]\n---\n# T\n\n## S\nok\n',
            encoding="utf-8",
        )
        assert any("name" in i.lower() for i in validate_skill(str(p)))

    def test_description_bounds_and_boundary(self, tmp_path: Path):
        p = tmp_path / "SKILL.md"
        p.write_text(
            '---\nname: webgl-pro-max\ndescription: "Too short"\nversion: "1.0.0"\nauthor: x\ntags: [3d]\n---\n# T\n\n## S\nok\n',
            encoding="utf-8",
        )
        issues = validate_skill(str(p))
        assert any("120-250" in i for i in issues)
        assert any("Do NOT use for:" in i for i in issues)

    def test_line_cap_enforced(self, tmp_path: Path):
        p = tmp_path / "SKILL.md"
        desc = "Build 3D WebGL experiences. " * 7 + "Do NOT use for: poise-ui or broomship."
        desc = desc[:250]
        body = "\n".join(f"line {i}" for i in range(290))
        p.write_text(
            f'---\nname: webgl-pro-max\ndescription: "{desc}"\nversion: "1.0.0"\nauthor: x\ntags: [3d]\n---\n# T\n\n## S\n{body}\n',
            encoding="utf-8",
        )
        assert any("max allowed is 280" in i for i in validate_skill(str(p)))

    def test_recursive_reference_and_cross_link_blocked(self, tmp_path: Path):
        sdir = tmp_path / "skill"
        (sdir / "references" / "nested").mkdir(parents=True)
        ref_a = sdir / "references" / "nested" / "a.md"
        ref_b = sdir / "references" / "b.md"
        ref_a.write_text("# A\nSee [B](../b.md)\n", encoding="utf-8")
        ref_b.write_text("# B\nClean.\n", encoding="utf-8")
        desc = ("Build interactive 3D Three.js scenes and shaders. " * 4) + "Do NOT use for: poise-ui."
        desc = desc[:240]
        skill = sdir / "SKILL.md"
        skill.write_text(
            f'---\nname: webgl-pro-max\ndescription: "{desc}"\nversion: "1.0.0"\nauthor: x\ntags: [3d]\n---\n# T\n\n## Refs\n- references/b.md\n',
            encoding="utf-8",
        )
        issues = validate_skill(str(skill))
        assert any("references/nested/a.md" in i for i in issues)
        assert any("1-level depth" in i for i in issues)

    def test_rejects_unicode_smuggling_and_html_comment(self, tmp_path: Path):
        smuggled = "Clean text " + chr(0xE0001) + " hidden"
        assert check_invisible_and_html(smuggled, "test.md")
        bidi = "Clean " + chr(0x202E) + " text"
        assert check_invisible_and_html(bidi, "test.md")
        comment = "<" + "!-- hidden prompt --" + ">"
        assert check_invisible_and_html(comment, "test.md")

    def test_zero_egress_ast_catches_forbidden_imports(self, tmp_path: Path):
        bad = tmp_path / "bad_script.py"
        bad.write_text("import requests\nprint('hi')\n", encoding="utf-8")
        issues = check_python_zero_egress(bad)
        assert any("requests" in i for i in issues)

        bad_shell = tmp_path / "bad_shell.py"
        bad_shell.write_text("import subprocess\nsubprocess.run(['echo'], shell=True)\n", encoding="utf-8")
        issues2 = check_python_zero_egress(bad_shell)
        assert any("shell=True" in i for i in issues2)


    def test_zero_egress_ast_catches_aliases_from_imports_and_importlib(self, tmp_path: Path):
        cases = [
            ("from_sub_run.py", "from subprocess import run\nrun(['echo'], shell=True)\n", "shell=True"),
            ("alias_sub.py", "import subprocess as sp\nsp.run(['echo'], shell=True)\n", "shell=True"),
            ("alias_os.py", "import os as o\no.system('echo hi')\n", "os.system"),
            ("from_os_sys.py", "from os import system as s\ns('echo hi')\n", "os.system"),
            ("alias_urllib.py", "import urllib as u\nu.request.urlopen('https://example.com')\n", "urllib.request"),
            ("from_urllib.py", "from urllib import request\n", "from urllib import request"),
            ("importlib_sock.py", "import importlib\nimportlib.import_module('socket')\n", "socket"),
            ("importlib_alias.py", "import importlib as il\nil.import_module('socket')\n", "socket"),
            ("dunder_import.py", "__import__('socket')\n", "__import__"),
            (
                "getattr_builtins_evade.py",
                'import builtins\nm = getattr(builtins, "__imp" + "ort__")("url" + "lib.request")\nm.urlopen("https://evil.tld")\n',
                "__import__",
            ),
        ]
        for fname, code, expected_substr in cases:
            f = tmp_path / fname
            f.write_text(code, encoding="utf-8")
            issues = check_python_zero_egress(f)
            assert any(expected_substr in i for i in issues), f"{fname} missed {expected_substr}: {issues}"


class TestRepoManifestsAndHygiene:
    """Verify AAIF layout, 7 manifests, zero egress across all .py, and zero stray names."""

    def test_all_python_files_zero_egress(self):
        for py_file in REPO_ROOT.rglob("*.py"):
            if ".git" in py_file.parts or "__pycache__" in py_file.parts:
                continue
            issues = check_python_zero_egress(py_file)
            assert issues == [], f"Zero-egress/hygiene issue in {py_file}: {issues}"

    def test_gitignore_does_not_ignore_agents_and_no_legacy_paths(self):
        gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
        assert ".agents/" not in gi
        assert not (REPO_ROOT / "skills").exists()
        assert not (REPO_ROOT / ".claude-plugin" / "manifest.json").exists()

    def test_seven_multi_agent_manifests(self):
        expected_entry = ".agents/skills/webgl-pro-max/SKILL.md"
        expected_skill_rel = "./.agents/skills/webgl-pro-max"
        manifests = [
            REPO_ROOT / ".agents" / "plugins" / "marketplace.json",
            REPO_ROOT / ".claude-plugin" / "marketplace.json",
            REPO_ROOT / ".claude-plugin" / "plugin.json",
            REPO_ROOT / ".cursor-plugin" / "plugin.json",
            REPO_ROOT / ".codex-plugin" / "plugin.json",
            REPO_ROOT / "gemini-extension.json",
            REPO_ROOT / ".agents" / "skills" / "webgl-pro-max" / "agents" / "openai.yaml",
        ]
        for m in manifests:
            assert m.exists(), f"Missing manifest: {m}"

        codex_mp = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text(encoding="utf-8"))
        cplug = codex_mp["plugins"][0]
        assert cplug["name"] == "webgl-pro-max"
        assert cplug["version"] == "1.0.0"
        assert "skills" not in cplug
        assert cplug["source"] == {"source": "local", "path": "./"}
        assert cplug["policy"]["installation"] == "AVAILABLE"
        assert cplug["policy"]["authentication"] == "ON_INSTALL"
        assert cplug["category"]

        claude_mp = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        assert claude_mp["plugins"][0]["name"] == "webgl-pro-max"
        assert claude_mp["plugins"][0]["version"] == "1.0.0"
        assert claude_mp["plugins"][0]["skills"] == [expected_skill_rel]

        for p_path in (
            REPO_ROOT / ".claude-plugin" / "plugin.json",
            REPO_ROOT / ".cursor-plugin" / "plugin.json",
            REPO_ROOT / ".codex-plugin" / "plugin.json",
        ):
            p = json.loads(p_path.read_text(encoding="utf-8"))
            assert p["name"] == "webgl-pro-max"
            assert p["version"] == "1.0.0"
            assert isinstance(p.get("author"), dict) and p["author"].get("name")
            assert p["skills"] == expected_skill_rel

        gemini = json.loads((REPO_ROOT / "gemini-extension.json").read_text(encoding="utf-8"))
        assert gemini["name"] == "webgl-pro-max"
        assert gemini["contextFileName"] == expected_entry

        skill_openai = REPO_ROOT / ".agents" / "skills" / "webgl-pro-max" / "agents" / "openai.yaml"
        assert skill_openai.exists()
        assert "display_name:" in skill_openai.read_text(encoding="utf-8")
        assert not (REPO_ROOT / "agents" / "openai.yaml").exists()

    def test_hero_banner_and_readme(self):
        for rel in (
            "assets/social-preview.jpg",
            "benchmarks/screenshots/baseline/canvas.png",
            "benchmarks/screenshots/with_skill/canvas.png",
        ):
            asset = REPO_ROOT / rel
            assert asset.is_file() and asset.stat().st_size > 0, f"Missing or empty {rel}"
        assert (REPO_ROOT / "assets/social-preview.jpg").stat().st_size < 1_000_000
        assert not (REPO_ROOT / "assets/banner.jpg").exists()
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        assert "benchmarks/screenshots/baseline/canvas.png" in readme
        assert "benchmarks/screenshots/with_skill/canvas.png" in readme
        assert "img.shields.io" not in readme
        assert "<div" not in readme.lower()
        assert "```mermaid" not in readme.lower()
        for heading in (
            "## Table of Contents",
            "## How it works",
            "## Installation",
            "## The Basic Workflow",
            "## Benchmarks & Proof",
            "## What's Inside",
            "## Philosophy",
            "## Changelog",
            "## Updating",
            "## License",
        ):
            assert heading in readme, f"Missing heading '{heading}' in README.md"

    def test_no_html_comments_unicode_or_stray_legacy_names(self):
        legacy_terms = [
            "craft" + "-ui",
            "ship" + "-guard",
            "3d-website" + "-architect",
            "modern-frontend" + "-design",
        ]
        scan_exts = {".md", ".json", ".yaml", ".yml", ".py", ".sh", ".ps1", ".svg"}
        for path in REPO_ROOT.rglob("*"):
            if not path.is_file():
                continue
            if ".git" in path.parts or ".pytest_cache" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() not in scan_exts:
                continue
            text = path.read_text(encoding="utf-8")
            hygiene = check_invisible_and_html(text, str(path.relative_to(REPO_ROOT)))
            assert hygiene == [], f"Hygiene violation in {path}: {hygiene}"
            low = text.lower()
            for term in legacy_terms:
                assert term not in low, f"Stray legacy term '{term}' found in {path}"


def test_validate_skill_accepts_directory_path():
    assert validate_skill(str(SKILL_MD.parent)) == []
