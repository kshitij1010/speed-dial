"""End-to-end installer regression tests with disposable project + HOME.

Runs the *unmodified* ``scripts/install-hook.sh`` (copied into a throwaway
project) with ``HOME`` pointed at a throwaway directory, exercising the real
``.claude/settings.json`` paths for both scopes.

Safety / isolation:
- The real user HOME is never referenced: the subprocess gets a fresh env with
  ``HOME=<tmp>/home`` and a minimal ``PATH`` (a temp bin dir containing only a
  ``python3`` symlink, so no real ``speed-dial`` on PATH).
- No network, no credentials, no ``.env``; the script is only run against
  disposable settings files under pytest's ``tmp_path``.

If the sandbox denies creating a directory named ``.claude`` even inside
``tmp_path``, every test here skips explicitly (``pytest.skip``) rather than
reporting a false pass. Run outside the sandbox to execute them for real.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install-hook.sh"
SNIPPET = ROOT / "config" / "claude-settings.snippet.json"
BASH = shutil.which("bash")

# External system utilities the installer invokes (`dirname` and `mkdir` are
# external; `cd`, `pwd` and `command` are bash builtins). We resolve them now
# and expose them to the subprocess via a stub bin directory (one symlink per
# utility), so the test PATH never contains the full real PATH — in particular
# no real `speed-dial` can leak in, and HOME is a disposable temp dir.
REQUIRED_UTILS = ["dirname", "mkdir", "python3"]

OTHER_HOOK = {"type": "command", "command": "/usr/local/bin/other-hook"}
OLD_SD_HOOK = {"type": "command", "command": "/old/path/speed-dial"}
FRESH_CMD_PY = "python -m speed_dial"


# --- fixtures ----------------------------------------------------------------


def _make_executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


@pytest.fixture
def sandbox(tmp_path: Path) -> dict[str, Path]:
    """Disposable project root, HOME, and bin dir; skip if .claude is blocked."""
    if BASH is None:
        pytest.skip("bash not available")

    # Probe whether the sandbox permits creating a .claude directory in tmp.
    probe = tmp_path / ".claude-probe" / ".claude"
    try:
        probe.mkdir(parents=True, exist_ok=True)
    except OSError as exc:  # PermissionError etc.
        pytest.skip(
            "sandbox policy blocks creating a disposable .claude path "
            f"({exc}); run these tests outside the sandbox"
        )
    finally:
        shutil.rmtree(tmp_path / ".claude-probe", ignore_errors=True)

    proj = tmp_path / "proj"
    home = tmp_path / "home"
    bindir = tmp_path / "bin"
    (proj / "scripts").mkdir(parents=True)
    (proj / "config").mkdir(parents=True)
    home.mkdir(parents=True)
    bindir.mkdir(parents=True)
    shutil.copy2(SCRIPT, proj / "scripts" / "install-hook.sh")
    shutil.copy2(SNIPPET, proj / "config" / "claude-settings.snippet.json")
    # Minimal PATH: only the installer's required system utilities, so
    # `command -v speed-dial` is false unless a test intentionally puts a stub
    # there. Symlink each resolved utility into the stub bin dir; fail loudly
    # (not silently) if a required utility is missing.
    for util in REQUIRED_UTILS:
        resolved = shutil.which(util)
        if resolved is None:
            pytest.fail(f"required system utility not found on PATH: {util}")
        os.symlink(resolved, bindir / util)
    return {"tmp": tmp_path, "proj": proj, "home": home, "bindir": bindir}


def _env(sb: dict[str, Path], *, home: Path | None = None, bindir: Path | None = None) -> dict[str, str]:
    return {
        "HOME": str(home or sb["home"]),
        "PATH": str(bindir or sb["bindir"]),
        "LC_ALL": "C",
    }


def _run(
    sb: dict[str, Path],
    scope: str,
    *,
    home: Path | None = None,
    bindir: Path | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [BASH, str(sb["proj"] / "scripts" / "install-hook.sh"), scope],
        cwd=str(sb["proj"]),
        env=_env(sb, home=home, bindir=bindir),
        capture_output=True,
        text=True,
        timeout=30,
    )


def _settings(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _is_sd_hook(h: object) -> bool:
    if not isinstance(h, dict) or h.get("type") != "command":
        return False
    cmd = str(h.get("command", ""))
    return cmd in {"speed-dial", FRESH_CMD_PY} or cmd.endswith("/speed-dial")


def _sd_entries(data: dict) -> list[dict]:
    return [
        e
        for e in data["hooks"]["PreToolUse"]
        if isinstance(e, dict)
        and isinstance(e.get("hooks"), list)
        and any(_is_sd_hook(h) for h in e["hooks"])
    ]


# --- project scope -----------------------------------------------------------


def test_project_scope_writes_disposable_project_settings(sandbox):
    proj, home = sandbox["proj"], sandbox["home"]
    proc = _run(sandbox, "project")
    assert proc.returncode == 0, proc.stderr
    assert "Wrote PreToolUse hook" in proc.stdout

    target = proj / ".claude" / "settings.json"
    assert target.is_file()
    # Path normalization: the path printed by the script resolves to the
    # disposable project target (macOS /private/var vs /var symlink safe).
    printed = [line for line in proc.stdout.splitlines() if line.startswith("Wrote PreToolUse hook")]
    assert printed, proc.stdout
    assert Path(printed[0].split("→", 1)[1].strip()).resolve() == target.resolve()

    data = _settings(target)
    assert data["hooks"]["PreToolUse"] == [
        {"matcher": "", "hooks": [{"type": "command", "command": FRESH_CMD_PY}]}
    ]
    # Project scope must not write into the disposable HOME.
    assert not (home / ".claude" / "settings.json").exists()


# --- user scope --------------------------------------------------------------


def test_user_scope_writes_disposable_home_settings(sandbox):
    proj, home = sandbox["proj"], sandbox["home"]
    proc = _run(sandbox, "user")
    assert proc.returncode == 0, proc.stderr

    target = home / ".claude" / "settings.json"
    assert target.is_file()
    assert not (proj / ".claude" / "settings.json").exists()
    data = _settings(target)
    assert data["hooks"]["PreToolUse"][0]["hooks"] == [
        {"type": "command", "command": FRESH_CMD_PY}
    ]


# --- seeded unrelated-hook preservation --------------------------------------


def _seed_mixed(proj: Path) -> None:
    settings = proj / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "Bash",
                            "timeout": 30,
                            "hooks": [
                                OTHER_HOOK,
                                OLD_SD_HOOK,
                                {"type": "command", "command": "python3 -m speed_dial && echo done"},
                            ],
                        },
                        {"matcher": "Edit", "hooks": [OTHER_HOOK]},
                    ],
                    "PostToolUse": [{"matcher": "Write", "hooks": [OTHER_HOOK]}],
                },
                "model": "keep-me",
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def test_seeded_unrelated_hooks_and_metadata_preserved(sandbox):
    proj = sandbox["proj"]
    _seed_mixed(proj)
    proc = _run(sandbox, "project")
    assert proc.returncode == 0, proc.stderr

    data = _settings(proj / ".claude" / "settings.json")
    pre = data["hooks"]["PreToolUse"]
    bash = [e for e in pre if isinstance(e, dict) and e.get("matcher") == "Bash"]
    assert len(bash) == 1
    assert bash[0]["timeout"] == 30  # metadata preserved
    cmds = [h["command"] for h in bash[0]["hooks"]]
    assert OTHER_HOOK["command"] in cmds
    assert "python3 -m speed_dial && echo done" in cmds  # composite preserved
    assert OLD_SD_HOOK["command"] not in cmds  # stale Speed Dial hook replaced
    edit = [e for e in pre if isinstance(e, dict) and e.get("matcher") == "Edit"]
    assert edit == [{"matcher": "Edit", "hooks": [OTHER_HOOK]}]
    assert data["hooks"]["PostToolUse"] == [{"matcher": "Write", "hooks": [OTHER_HOOK]}]
    assert data["model"] == "keep-me"
    assert len(_sd_entries(data)) == 1
    assert _sd_entries(data)[0]["hooks"] == [{"type": "command", "command": FRESH_CMD_PY}]


# --- idempotence -------------------------------------------------------------


def test_reinstall_is_byte_identical(sandbox):
    proj = sandbox["proj"]
    _seed_mixed(proj)
    assert _run(sandbox, "project").returncode == 0
    first = (proj / ".claude" / "settings.json").read_bytes()
    assert _run(sandbox, "project").returncode == 0
    second = (proj / ".claude" / "settings.json").read_bytes()
    assert second == first


# --- command selection -------------------------------------------------------


def test_fake_venv_executable_selected_when_not_on_path(sandbox):
    proj = sandbox["proj"]
    fake = proj / ".venv" / "bin" / "speed-dial"
    _make_executable(fake, "#!/bin/sh\nexit 0\n")
    proc = _run(sandbox, "project")
    assert proc.returncode == 0, proc.stderr
    data = _settings(proj / ".claude" / "settings.json")
    cmd = data["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    assert Path(cmd).resolve() == fake.resolve()


def test_speed_dial_on_path_is_selected_first(sandbox):
    bindir = sandbox["bindir"]
    _make_executable(bindir / "speed-dial", "#!/bin/sh\nexit 0\n")
    proc = _run(sandbox, "project")
    assert proc.returncode == 0, proc.stderr
    data = _settings(sandbox["proj"] / ".claude" / "settings.json")
    assert data["hooks"]["PreToolUse"][0]["hooks"][0]["command"] == "speed-dial"


# --- explicit null refusal (no write) ----------------------------------------


def test_null_top_level_hooks_refused_without_writing(sandbox):
    proj = sandbox["proj"]
    settings = proj / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    original = json.dumps({"hooks": None, "model": "keep-me"})
    settings.write_text(original, encoding="utf-8")

    proc = _run(sandbox, "project")
    assert proc.returncode != 0
    assert "hooks key in" in proc.stderr and "is null" in proc.stderr
    assert settings.read_text(encoding="utf-8") == original  # untouched


def test_null_pretooluse_refused_without_writing(sandbox):
    proj = sandbox["proj"]
    settings = proj / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    original = json.dumps({"hooks": {"PreToolUse": None, "PostToolUse": []}})
    settings.write_text(original, encoding="utf-8")

    proc = _run(sandbox, "project")
    assert proc.returncode != 0
    assert "hooks.PreToolUse in" in proc.stderr and "is null" in proc.stderr
    assert settings.read_text(encoding="utf-8") == original
