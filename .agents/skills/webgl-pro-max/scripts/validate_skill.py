#!/usr/bin/env python3
"""
Validate a SKILL.md file, its recursive references, assets, Unicode/HTML hygiene,
and zero-egress Python scripts.
Usage: python validate_skill.py <path-to-SKILL.md> [--max-lines N]
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

EGRESS_MODULES = {
    "requests",
    "httpx",
    "aiohttp",
    "urllib.request",
    "urllib3",
    "http.client",
    "socket",
    "ftplib",
    "smtplib",
    "telnetlib",
    "paramiko",
    "ctypes",
}

UNSAFE_BUILTINS = {"eval", "exec", "compile", "__import__"}

HTML_COMMENT_RE = re.compile(r"<" + r"!--[\s\S]*?--" + r">")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
BACKTICK_PATH_RE = re.compile(r"`((?:references|scripts|assets)/[^`\s]+)`")


def check_invisible_and_html(text: str, label: str) -> list[str]:
    """Flag Unicode Tag smuggling, zero-width/bidi chars, and HTML comments."""
    issues: list[str] = []
    for idx, ch in enumerate(text):
        cp = ord(ch)
        if 0xE0000 <= cp <= 0xE007F:
            issues.append(f"{label}: Unicode Tag character U+{cp:04X} at offset {idx}")
            break
        if (
            cp in (0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0x2060, 0xFEFF)
            or (0x202A <= cp <= 0x202E)
            or (0x2066 <= cp <= 0x2069)
        ):
            issues.append(f"{label}: Zero-width/bidi character U+{cp:04X} at offset {idx}")
            break
    if HTML_COMMENT_RE.search(text):
        issues.append(f"{label}: Hidden HTML comment detected")
    return issues


def _is_egress_module(mod: str) -> bool:
    if not mod:
        return False
    return mod in EGRESS_MODULES or mod.split(".")[0] in EGRESS_MODULES


def check_python_zero_egress(py_path: Path) -> list[str]:
    """AST-check a Python script for forbidden network egress or unsafe dynamic execution."""
    issues: list[str] = []
    try:
        source = py_path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"{py_path}: unable to read ({exc})"]

    issues.extend(check_invisible_and_html(source, py_path.name))

    try:
        tree = ast.parse(source, filename=str(py_path))
    except SyntaxError as exc:
        return [f"{py_path}: SyntaxError ({exc})"]

    module_aliases: dict[str, str] = {"builtins": "builtins", "__builtins__": "builtins"}
    symbol_aliases: dict[str, str] = {}
    string_vars: dict[str, str] = {}
    sensitive_owners = {"builtins", "__builtins__", "importlib", "os", "subprocess"}
    dangerous_attrs = {"__import__", "eval", "exec", "compile", "import_module", "system", "popen", "urlopen", "urlretrieve"}
    subproc_funcs = {"run", "Popen", "call", "check_output", "check_call"}
    egress_bins = {"curl", "wget", "nc", "netcat", "ncat", "ssh", "scp", "sftp", "ftp", "telnet"}

    def _str_val(n: ast.AST | None, depth: int = 0) -> str | None:
        if n is None or depth > 6:
            return None
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            return n.value
        if isinstance(n, ast.Name):
            return string_vars.get(n.id)
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
            l, r = _str_val(n.left, depth + 1), _str_val(n.right, depth + 1)
            return (l + r) if (l is not None and r is not None) else None
        if isinstance(n, ast.JoinedStr):
            parts: list[str] = []
            for v in n.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    parts.append(v.value)
                elif isinstance(v, ast.FormattedValue):
                    r = _str_val(v.value, depth + 1)
                    if r is None:
                        return None
                    parts.append(r)
                else:
                    return None
            return "".join(parts)
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "join"
            and len(n.args) == 1
            and isinstance(n.args[0], (ast.List, ast.Tuple))
        ):
            sep = _str_val(n.func.value, depth + 1)
            if sep is None:
                return None
            vals = [_str_val(e, depth + 1) for e in n.args[0].elts]
            return sep.join(vals) if all(v is not None for v in vals) else None
        return None

    def _call_target(n: ast.AST) -> str:
        if isinstance(n, ast.Name):
            return symbol_aliases.get(n.id, n.id)
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name):
            obj = n.value.id
            owner = module_aliases.get(obj, symbol_aliases.get(obj, obj))
            return f"{owner}.{n.attr}"
        if isinstance(n, ast.Call):
            fn = _call_target(n.func)
            if fn in {"getattr", "builtins.getattr"} and len(n.args) >= 2:
                owner = module_aliases.get(_call_target(n.args[0]), _call_target(n.args[0])).split(".")[0]
                attr = _str_val(n.args[1])
                return f"{owner}.{attr}" if attr else f"{owner}.<dynamic>"
        if isinstance(n, ast.Subscript):
            owner = _call_target(n.value)
            key = _str_val(n.slice)
            if owner in {"builtins.__dict__", "__builtins__", "builtins"}:
                return f"builtins.{key}" if key else "builtins.<dynamic>"
        return ""

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                bound = alias.asname or mod.split(".")[0]
                target_mod = mod if alias.asname else mod.split(".")[0]
                if alias.asname or bound not in module_aliases:
                    module_aliases[bound] = target_mod
                if _is_egress_module(mod):
                    issues.append(f"{py_path.name}: forbidden egress import '{mod}'")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if _is_egress_module(mod):
                issues.append(f"{py_path.name}: forbidden egress import 'from {mod}'")
            for alias in node.names:
                full = f"{mod}.{alias.name}" if mod else alias.name
                bound = alias.asname or alias.name
                symbol_aliases[bound] = full
                if _is_egress_module(full):
                    issues.append(f"{py_path.name}: forbidden egress import 'from {mod} import {alias.name}'")
                if full in {"os.system", "os.popen"}:
                    issues.append(f"{py_path.name}: forbidden import 'from {mod} import {alias.name}'")

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            vname = node.targets[0].id
            sv = _str_val(node.value)
            if sv is not None:
                string_vars[vname] = sv
            else:
                ct = _call_target(node.value)
                if ct:
                    symbol_aliases[vname] = ct

    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            owner_mod = module_aliases.get(node.value.id, node.value.id)
            full_attr = f"{owner_mod}.{node.attr}"
            if _is_egress_module(full_attr):
                issues.append(f"{py_path.name}: forbidden egress access '{full_attr}'")

        if isinstance(node, ast.Subscript):
            owner = _call_target(node.value)
            key = _str_val(node.slice)
            if owner in {"builtins.__dict__", "__builtins__"} or (
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id in {"vars", "globals"}
                and key in {"__builtins__", "__import__", "eval", "exec", "compile"}
            ):
                issues.append(f"{py_path.name}: forbidden obfuscated builtins dict lookup ({key or 'dynamic'})")

        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if (
                    kw.arg == "shell"
                    and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True
                ):
                    issues.append(f"{py_path.name}: forbidden 'shell=True' in subprocess call")

            resolved_call = _call_target(node.func)
            if resolved_call in {"getattr", "builtins.getattr"} and len(node.args) >= 2:
                owner = module_aliases.get(_call_target(node.args[0]), _call_target(node.args[0])).split(".")[0]
                attr = _str_val(node.args[1])
                if (owner in sensitive_owners and (attr is None or attr in dangerous_attrs or (owner == "subprocess" and attr in subproc_funcs))) or attr in dangerous_attrs:
                    issues.append(f"{py_path.name}: forbidden dynamic getattr({owner}, {attr or '<dynamic>'})")

            if resolved_call in UNSAFE_BUILTINS or resolved_call in {f"builtins.{b}" for b in UNSAFE_BUILTINS} or resolved_call == "builtins.<dynamic>":
                issues.append(f"{py_path.name}: forbidden dynamic call '{resolved_call}()'")

            if resolved_call in {"os.system", "os.popen"}:
                issues.append(f"{py_path.name}: forbidden call '{resolved_call}()'")
            elif resolved_call in {"importlib.import_module", "importlib.__import__"}:
                mod_arg = node.args[0] if node.args else next((kw.value for kw in node.keywords if kw.arg == "name"), None)
                target_mod = _str_val(mod_arg)
                if target_mod is not None:
                    if _is_egress_module(target_mod):
                        issues.append(
                            f"{py_path.name}: forbidden dynamic egress import importlib.import_module({target_mod!r})"
                        )
                    else:
                        issues.append(
                            f"{py_path.name}: forbidden dynamic import importlib.import_module({target_mod!r})"
                        )
                else:
                    issues.append(f"{py_path.name}: forbidden dynamic import 'importlib.import_module()'")

            tail = resolved_call.split(".")[-1]
            if (resolved_call.startswith("subprocess.") or tail in subproc_funcs) and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, (ast.List, ast.Tuple)) and arg0.elts:
                    first = _str_val(arg0.elts[0])
                    if first and Path(first).name.lower().removesuffix(".exe") in egress_bins:
                        issues.append(f"{py_path.name}: forbidden subprocess egress binary '{first}'")

    return issues

def _parse_frontmatter(fm: str) -> dict[str, str]:
    """Lightweight parser for YAML frontmatter keys including nested metadata: blocks."""
    fields: dict[str, str] = {}
    lines = fm.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([a-zA-Z0-9_-]+):\s*(.*)$", line)
        if m:
            key = m.group(1)
            val = m.group(2).strip()
            if val in (">", ">-", "|", "|-"):
                block_lines: list[str] = []
                i += 1
                while i < len(lines) and (lines[i].startswith("  ") or lines[i].strip() == ""):
                    block_lines.append(lines[i].strip())
                    i += 1
                fields[key] = " ".join(x for x in block_lines if x).strip()
                continue
            if val == "" and i + 1 < len(lines):
                if lines[i + 1].lstrip().startswith("- "):
                    items: list[str] = []
                    i += 1
                    while i < len(lines) and lines[i].lstrip().startswith("- "):
                        items.append(lines[i].lstrip()[2:].strip())
                        i += 1
                    fields[key] = ", ".join(items)
                    continue
                if lines[i + 1].startswith("  ") or lines[i + 1].startswith("\t"):
                    i += 1
                    cur_sub = ""
                    sub_lists: dict[str, list[str]] = {}
                    while i < len(lines) and (lines[i].startswith("  ") or lines[i].startswith("\t") or lines[i].strip() == ""):
                        sline = lines[i].strip()
                        if not sline or sline.startswith("#"):
                            i += 1
                            continue
                        if sline.startswith("- ") and cur_sub:
                            sub_lists.setdefault(cur_sub, []).append(sline[2:].strip().strip('"').strip("'"))
                            i += 1
                            continue
                        sm = re.match(r"^\s+([a-zA-Z0-9_-]+):\s*(.*)$", lines[i])
                        if sm:
                            cur_sub = sm.group(1)
                            sval = sm.group(2).strip()
                            if sval:
                                fields.setdefault(cur_sub, sval.strip('"').strip("'"))
                        i += 1
                    for sk, sl in sub_lists.items():
                        fields.setdefault(sk, ", ".join(sl))
                    continue
            fields[key] = val.strip('"').strip("'")
        i += 1
    return fields


def validate_skill(filepath: str, max_lines: int | None = None) -> list[str]:
    """Validate a SKILL.md file (or skill directory) and its bundle. Returns list of issues found."""
    issues: list[str] = []
    path = Path(filepath)
    if path.is_dir():
        path = path / "SKILL.md"

    if not path.is_file():
        return [f"File not found: {path}"]

    content = path.read_text(encoding="utf-8")
    issues.extend(check_invisible_and_html(content, path.name))

    fm_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    skill_name = ""
    if not fm_match:
        issues.append("Missing YAML frontmatter (--- ... ---)")
    else:
        fields = _parse_frontmatter(fm_match.group(1))
        for req_key in ("name", "description", "version", "author", "tags"):
            if not fields.get(req_key):
                issues.append(f"Frontmatter missing '{req_key}' field")

        skill_name = fields.get("name", "")
        desc = fields.get("description", "")
        if desc:
            if not (120 <= len(desc) <= 250):
                issues.append(
                    f"Description length must be 120-250 chars (got {len(desc)})"
                )
            if "Do NOT use for:" not in desc:
                issues.append("Description missing required 'Do NOT use for:' boundary")

    effective_max = max_lines if max_lines is not None else (250 if skill_name == "broomship" else 280)
    lines = content.splitlines()
    if len(lines) > effective_max:
        issues.append(
            f"Skill is {len(lines)} lines — max allowed is {effective_max}"
        )

    if "## " not in content:
        issues.append("No H2 sections found — skill should have structured sections")

    content_no_code = re.sub(r"```[\s\S]*?```", "", content)
    h1_count = len(re.findall(r"^# ", content_no_code, re.MULTILINE))
    if h1_count == 0:
        issues.append("No H1 heading found")
    elif h1_count > 1:
        issues.append(f"Multiple H1 headings found ({h1_count}) — use only one")

    skill_dir = path.parent

    for match in MD_LINK_RE.finditer(content_no_code):
        target = match.group(1).split("#")[0]
        if not target or "://" in target or target.startswith("mailto:"):
            continue
        resolved = (skill_dir / target).resolve()
        if not resolved.exists() or skill_dir.resolve() not in resolved.parents:
            issues.append(f"Broken or escaping relative link in SKILL.md: '{target}'")

    for match in BACKTICK_PATH_RE.finditer(content):
        target = match.group(1)
        resolved = (skill_dir / target).resolve()
        if not resolved.exists() or skill_dir.resolve() not in resolved.parents:
            issues.append(f"Broken backticked skill path in SKILL.md: '{target}'")

    refs_dir = skill_dir / "references"
    if refs_dir.exists():
        for ref_file in sorted(refs_dir.rglob("*.md")):
            rel_posix = ref_file.relative_to(skill_dir).as_posix()
            ref_text = ref_file.read_text(encoding="utf-8")
            issues.extend(check_invisible_and_html(ref_text, rel_posix))
            if rel_posix not in content and ref_file.name not in content:
                issues.append(
                    f"Reference file '{rel_posix}' exists but is not mentioned in SKILL.md"
                )
            ref_no_code = re.sub(r"```[\s\S]*?```", "", ref_text)
            for m in MD_LINK_RE.finditer(ref_no_code):
                t = m.group(1).split("#")[0]
                if t and "://" not in t:
                    issues.append(
                        f"Reference file '{rel_posix}' links to '{t}' (1-level depth forbids cross-reference links)"
                    )

    assets_dir = skill_dir / "assets"
    if assets_dir.exists():
        for asset_file in sorted(assets_dir.rglob("*")):
            if asset_file.is_file():
                rel_posix = asset_file.relative_to(skill_dir).as_posix()
                if asset_file.suffix.lower() in {".md", ".json", ".yaml", ".yml"}:
                    issues.extend(
                        check_invisible_and_html(
                            asset_file.read_text(encoding="utf-8"), rel_posix
                        )
                    )

    optional_ci_scripts = {"validate_skill.py", "run_evals.py"}
    skill_scripts_dir = skill_dir / "scripts"
    if skill_scripts_dir.exists():
        for py_file in sorted(skill_scripts_dir.glob("*.py")):
            issues.extend(check_python_zero_egress(py_file))
            if py_file.name not in optional_ci_scripts and py_file.name not in content:
                issues.append(
                    f"Agent workflow script 'scripts/{py_file.name}' is not mentioned in SKILL.md"
                )

    if skill_dir.parent.name == "skills" and skill_dir.parent.parent.name == ".agents":
        repo_root = skill_dir.parent.parent.parent
        repo_scripts = repo_root / "scripts"
        if repo_scripts.exists():
            for py_file in sorted(repo_scripts.glob("*.py")):
                issues.extend(check_python_zero_egress(py_file))

    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate AAIF SKILL.md and skill scripts.")
    parser.add_argument("filepath", help="Path to SKILL.md")
    parser.add_argument("--max-lines", type=int, default=None, help="Override max line limit")
    args = parser.parse_args()

    issues = validate_skill(args.filepath, max_lines=args.max_lines)
    if issues:
        print(f"Found {len(issues)} issue(s) in {args.filepath}:\n")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        return 1

    print(f"OK: {args.filepath} is valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
