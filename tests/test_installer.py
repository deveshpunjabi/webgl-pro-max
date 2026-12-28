"""Tests for copy-only install.sh and install.ps1."""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SH = REPO_ROOT / "install.sh"
INSTALL_PS1 = REPO_ROOT / "install.ps1"

FORBIDDEN_NETWORK_TOKENS = (
    "curl",
    "wget",
    "invoke-webrequest",
    "invoke-restmethod",
    "iwr ",
    "irm ",
)


def test_installers_contain_zero_network_commands():
    for installer in (INSTALL_SH, INSTALL_PS1):
        assert installer.exists()
        low = installer.read_text(encoding="utf-8").lower()
        for tok in FORBIDDEN_NETWORK_TOKENS:
            assert tok not in low, f"Forbidden network command '{tok}' in {installer.name}"

    if (REPO_ROOT / ".git").exists() and shutil.which("git"):
        ls_proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "-s", "install.sh"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ls_proc.returncode == 0
        assert ls_proc.stdout.strip().startswith("100755 "), f"install.sh must be 100755 in git: {ls_proc.stdout}"
    if (REPO_ROOT / ".git").exists() and shutil.which("git"):
        ls = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-files", "-s", "install.sh"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ls.returncode == 0
        assert ls.stdout.strip().startswith("100755 "), f"install.sh must be 100755 in git: {ls.stdout}"


def test_powershell_installer_dry_run_and_copy(tmp_path: Path):
    shell_exe = shutil.which("pwsh") or shutil.which("powershell")
    if not shell_exe:
        pytest.skip("PowerShell not available in PATH")

    target = tmp_path / "dest" / "webgl-pro-max"
    dry = subprocess.run(
        [shell_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL_PS1), "--dry-run", "--target", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 0, dry.stderr
    assert "[DRY-RUN]" in dry.stdout
    assert not target.exists()

    copy_proc = subprocess.run(
        [shell_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(INSTALL_PS1), "--target", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert copy_proc.returncode == 0, copy_proc.stderr
    assert (target / "SKILL.md").exists()
    assert (target / "scripts" / "webgl_audit.py").exists()
    assert (target / "evals" / "evals.json").exists()


def _find_working_bash() -> str | None:
    candidates = []
    which_bash = shutil.which("bash")
    if which_bash:
        candidates.append(which_bash)
    which_git = shutil.which("git")
    if which_git:
        git_bash = Path(which_git).resolve().parent.parent / "bin" / "bash.exe"
        if git_bash.exists():
            candidates.append(str(git_bash))
    for cand in candidates:
        probe = subprocess.run([cand, "-c", "echo ok"], capture_output=True, text=True, check=False)
        if probe.returncode == 0 and "ok" in probe.stdout:
            return cand
    return None


def test_bash_installer_dry_run(tmp_path: Path):
    bash_exe = _find_working_bash()
    if not bash_exe:
        pytest.skip("No working bash runtime available")

    target = tmp_path / "bash-dest"
    proc = subprocess.run(
        [bash_exe, str(INSTALL_SH), "--dry-run", "--target", str(target)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "[DRY-RUN]" in proc.stdout
    assert not target.exists()
