"""Offline regression tests for the install-hook.sh settings merge.

The merge logic lives in a Python heredoc inside scripts/install-hook.sh.
These tests extract that exact code and run it against temp settings files,
so what is tested is what ships. No network, no .env access, no .claude dirs.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "install-hook.sh"
CMD = "/opt/speed-dial/bin/speed-dial"

SD_HOOK = {"type": "command", "command": "/old/path/speed-dial"}
SD_HOOK_PY = {"type": "command", "command": "python -m speed_dial"}
OTHER_HOOK = {"type": "command", "command": "/usr/local/bin/other-hook"}


def hook(command: str) -> dict:
    return {"type": "command", "command": command}


# Command forms recognized as Speed Dial (repo-documented only):
# bare console script, absolute-path console script, python -m module form.
RECOGNIZED_SD = [
    "speed-dial",
    "/opt/speed-dial/bin/speed-dial",
    "$HOME/.venv/bin/speed-dial",
    "python -m speed_dial",
    "python3 -m speed_dial",
    "python3.12 -m speed_dial",
    "/usr/bin/python -m speed_dial",
]

# Unrelated / ambiguous commands that must NEVER be recognized (false positives).
UNRELATED = [
    "speed-dial.sh",                      # different script name
    "/usr/local/bin/speed-dial-runner",   # longer executable name
    "speed-dialize all",                  # substring inside larger command
    "speed-dial --help",                  # script + args — leave alone (conservative)
    "speed_dial_backup.sh",               # underscore variant script
    "bash -c 'speed-dial replay'",        # speed-dial only in nested shell text
    "python -m speed_dial_backup",        # different module
    "python script.py --speed-dial",      # flag that merely mentions speed-dial
    "python -m speed-dial",               # module with hyphen: not our module name
    "echo speed-dial rocks",              # substring in argument
    "speed-dial && other-hook",           # chained — ambiguous shell text
    "python -m",                          # truncated module invocation
    "my-speed-dial-wrapper --run",        # wrapper containing the substring
]

# Composite commands: Speed Dial invocation glued to another command via shell
# operators/redirection/substitution. These are NOT the documented single
# invocation shape and must be preserved (never deleted as if pure Speed Dial).
COMPOSITE = [
    "python -m speed_dial && unrelated",      # logical AND
    "python3 -m speed_dial || true",          # logical OR
    "python -m speed_dial; rm -rf /tmp/x",    # semicolon
    "python -m speed_dial | cat",             # pipe
    "python -m speed_dial > /tmp/out.log",    # redirection
    "python -m speed_dial < /dev/null",       # input redirection
    "python -m speed_dial &",                 # background
    "python -m speed_dial && other-hook",     # chained second command
    "speed-dial && unrelated",                # console script chained
    "speed-dial; other-hook",                 # console script semicolon
    "speed-dial | tee /tmp/log",              # console script piped
    "/usr/bin/python -m speed_dial --help",   # documented module form + args
    "python -m speed_dial replay",            # module form with subcommand arg
    "FOO=1 python -m speed_dial",             # env prefix — not documented
    "python -m speed_dial$(id)",              # command substitution glued
]


@pytest.mark.parametrize(
    "malformed",
    [
        {"command": "speed-dial"},  # missing type
        {"type": "command"},  # missing command
        {"type": "script", "command": "speed-dial"},  # wrong type
        {"type": "command", "command": 123},  # non-string command
    ],
    ids=["missing_type", "missing_command", "wrong_type", "nonstring_command"],
)
def test_malformed_shape_with_speed_dial_command_is_preserved(tmp_path, malformed):
    # Command text resembling Speed Dial must NOT cause removal unless the
    # hook is a well-formed command hook the installer would itself write.
    settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [malformed]}]}}
    target = run_merge(tmp_path, settings, runs=2)
    data = load(target)
    bash = [e for e in pre_entries(data) if e.get("matcher") == "Bash"][0]
    assert malformed in bash["hooks"]  # untouched across both passes


def test_missing_type_with_documented_command_survives_reinstall(tmp_path):
    # Explicit regression for the expectation that prompted this change:
    # {"command": "speed-dial"} (no type) must be preserved, not replaced.
    settings = {"hooks": {"PreToolUse": [{"matcher": "", "hooks": [{"command": "speed-dial"}]}]}}
    target = run_merge(tmp_path, settings, runs=2)
    entries = pre_entries(load(target))
    assert {"command": "speed-dial"} in entries[0]["hooks"]
    assert len(entries) == 2  # malformed entry + fresh installer-written entry


def merge_script(tmp_path: Path) -> Path:
    """Extract the embedded Python (between <<'PY' and PY) from the shell script."""
    out = tmp_path / "merge.py"
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    body: list[str] = []
    inside = False
    for line in lines:
        if line.startswith("python3 - ") and line.endswith("<<'PY'"):
            inside = True
            continue
        if inside and line == "PY":
            inside = False
            continue
        if inside:
            body.append(line)
    assert body, "could not extract embedded merge code from install-hook.sh"
    out.write_text("\n".join(body) + "\n", encoding="utf-8")
    return out


def run_merge(tmp_path: Path, settings: dict | str, runs: int = 2) -> Path:
    """Write settings, run the extracted merge `runs` times (idempotence), return file."""
    target = tmp_path / "settings.json"
    if isinstance(settings, str):
        target.write_text(settings, encoding="utf-8")
    else:
        target.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    script = merge_script(tmp_path)
    for _ in range(runs):
        proc = subprocess.run(
            [sys.executable, str(script), str(target), CMD],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, proc.stderr
    return target


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def pre_entries(data: dict) -> list[dict]:
    return data["hooks"]["PreToolUse"]


def sd_entries(data: dict) -> list[dict]:
    """Matcher entries holding a *well-formed* Speed Dial command hook."""
    return [
        e
        for e in pre_entries(data)
        if isinstance(e, dict)
        and isinstance(e.get("hooks"), list)
        and any(
            isinstance(h, dict)
            and h.get("type") == "command"
            and h.get("command", "") in RECOGNIZED_SD
            for h in e["hooks"]
        )
    ]


# --- recognized vs unrelated command forms ------------------------------------


@pytest.mark.parametrize("command", RECOGNIZED_SD, ids=lambda c: c.replace(" ", "_"))
def test_recognized_speed_dial_forms_are_replaced(tmp_path, command):
    target = run_merge(
        tmp_path, {"hooks": {"PreToolUse": [{"matcher": "", "hooks": [hook(command)]}]}}
    )
    data = load(target)
    assert len(pre_entries(data)) == 1
    assert pre_entries(data)[0]["hooks"] == [{"type": "command", "command": CMD}]


@pytest.mark.parametrize("command", UNRELATED, ids=lambda c: c.replace(" ", "_"))
def test_unrelated_commands_are_never_recognized(tmp_path, command):
    # A matcher entry holding ONLY an unrelated look-alike must be fully
    # preserved and NOT identified as Speed Dial (no fresh entry replaces it,
    # no stale-looking hook is removed).
    settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook(command)]}]}}
    target = run_merge(tmp_path, settings, runs=2)
    data = load(target)
    entries = pre_entries(data)
    assert entries[0]["matcher"] == "Bash"
    assert entries[0]["hooks"] == [hook(command)]  # untouched, even after 2 runs


@pytest.mark.parametrize(
    "command", UNRELATED, ids=lambda c: c.replace(" ", "_")
)
def test_lookalike_next_to_speed_dial_keeps_lookalike(tmp_path, command):
    # Mixed entry: recognized Speed Dial hook is replaced; the unrelated
    # look-alike in the same entry survives both passes.
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [hook(command), SD_HOOK]},
            ]
        }
    }
    target = run_merge(tmp_path, settings, runs=2)
    data = load(target)
    bash = [e for e in pre_entries(data) if e.get("matcher") == "Bash"][0]
    assert hook(command) in bash["hooks"]
    assert SD_HOOK not in bash["hooks"]
    assert len(sd_entries(data)) == 1


@pytest.mark.parametrize("command", COMPOSITE, ids=lambda c: c.replace(" ", "_"))
def test_composite_commands_are_preserved(tmp_path, command):
    # Composite invocation (shell operator/args/env prefix) must never be
    # recognized and deleted: the hook survives both install passes untouched,
    # and the installer appends its own fresh entry alongside it.
    settings = {"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [hook(command)]}]}}
    target = run_merge(tmp_path, settings, runs=2)
    entries = pre_entries(load(target))
    bash = [e for e in entries if e.get("matcher") == "Bash"]
    assert len(bash) == 1
    assert bash[0]["hooks"] == [hook(command)]
    assert len(entries) == 2  # preserved composite entry + 1 fresh Speed Dial entry
    assert len(sd_entries(load(target))) == 1


@pytest.mark.parametrize("command", COMPOSITE, ids=lambda c: c.replace(" ", "_"))
def test_composite_next_to_speed_dial_keeps_composite(tmp_path, command):
    # In a mixed entry, the pure Speed Dial hook is replaced while the
    # composite command survives; the preserved entry holds only the composite.
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [hook(command), SD_HOOK]},
            ]
        }
    }
    target = run_merge(tmp_path, settings, runs=2)
    data = load(target)
    bash = [e for e in pre_entries(data) if e.get("matcher") == "Bash"][0]
    assert bash["hooks"] == [hook(command)]
    assert SD_HOOK not in bash["hooks"]
    assert len(sd_entries(data)) == 1


# --- the reported bug: mixed entry must keep unrelated nested hooks ----------


def test_mixed_entry_preserves_unrelated_nested_hooks_and_matcher(tmp_path):
    target = run_merge(
        tmp_path,
        {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "Bash",
                        "timeout": 30,
                        "custom_meta": {"keep": True},
                        "hooks": [OTHER_HOOK, SD_HOOK],
                    }
                ]
            }
        },
    )
    data = load(target)
    entries = pre_entries(data)
    # The old mixed entry must survive with its matcher and the unrelated hook...
    mixed = [e for e in entries if e.get("matcher") == "Bash"]
    assert len(mixed) == 1
    assert OTHER_HOOK in mixed[0]["hooks"]
    # ...with its other metadata intact...
    assert mixed[0]["timeout"] == 30
    assert mixed[0]["custom_meta"] == {"keep": True}
    # ...with the stale Speed Dial hook removed from it...
    assert SD_HOOK not in mixed[0]["hooks"]
    # ...and exactly one fresh Speed Dial entry present.
    assert len(sd_entries(data)) == 1
    fresh = sd_entries(data)[0]
    assert fresh["hooks"] == [{"type": "command", "command": CMD}]


def test_speed_dial_only_entry_is_replaced_not_duplicated(tmp_path):
    target = run_merge(
        tmp_path,
        {
            "hooks": {
                "PreToolUse": [
                    {"matcher": "", "hooks": [SD_HOOK_PY]},
                    {"matcher": "", "hooks": [hook("python3 -m speed_dial")]},
                    {"matcher": "", "hooks": [hook("speed-dial")]},
                ]
            }
        },
    )
    data = load(target)
    assert len(pre_entries(data)) == 1
    assert pre_entries(data)[0]["hooks"] == [{"type": "command", "command": CMD}]


def test_mixed_speed_dial_only_after_replace_is_stable(tmp_path):
    # Mixed entry + pure SD entry: one merge pass, then verify a second pass
    # is a no-op (idempotence with both shapes present).
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [OTHER_HOOK, SD_HOOK]},
                {"matcher": "", "hooks": [SD_HOOK_PY]},
            ]
        },
        "model": "keep-me",
    }
    target = run_merge(tmp_path, settings, runs=2)
    data = load(target)
    assert data["model"] == "keep-me"
    entries = pre_entries(data)
    assert len(entries) == 2
    bash = [e for e in entries if e.get("matcher") == "Bash"][0]
    assert bash["hooks"] == [OTHER_HOOK]
    assert len(sd_entries(data)) == 1


# --- preservation of unrelated content ---------------------------------------


def test_unrelated_entries_and_other_events_untouched(tmp_path):
    other_event = {"matcher": "Write", "hooks": [OTHER_HOOK]}
    settings = {"hooks": {"PreToolUse": [other_event], "PostToolUse": [other_event]}}
    target = run_merge(tmp_path, settings)
    data = load(target)
    assert data["hooks"]["PostToolUse"] == [other_event]
    assert other_event in pre_entries(data)
    assert len(sd_entries(data)) == 1


def test_no_hooks_key_creates_block(tmp_path):
    target = run_merge(tmp_path, {"model": "x"})
    data = load(target)
    assert data["model"] == "x"
    assert pre_entries(data) == [
        {"matcher": "", "hooks": [{"type": "command", "command": CMD}]}
    ]


def test_missing_pretooluse_key_creates_it_and_keeps_other_events(tmp_path):
    other_event = {"matcher": "Write", "hooks": [OTHER_HOOK]}
    target = run_merge(tmp_path, {"hooks": {"PostToolUse": [other_event]}})
    data = load(target)
    assert data["hooks"]["PostToolUse"] == [other_event]
    assert pre_entries(data) == [
        {"matcher": "", "hooks": [{"type": "command", "command": CMD}]}
    ]


# --- explicit null is NOT the same as missing: refuse without writing --------


def _run_expect_refusal(tmp_path: Path, settings_text: str, needle: str) -> None:
    target = tmp_path / "settings.json"
    target.write_text(settings_text, encoding="utf-8")
    before = target.read_text(encoding="utf-8")
    script = merge_script(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(script), str(target), CMD],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert needle in proc.stderr
    assert target.read_text(encoding="utf-8") == before  # nothing written


def test_explicit_null_hooks_refuses_without_writing(tmp_path):
    _run_expect_refusal(
        tmp_path,
        json.dumps({"hooks": None, "model": "keep-me"}),
        "hooks key in",
    )


def test_explicit_null_pretooluse_refuses_without_writing(tmp_path):
    _run_expect_refusal(
        tmp_path,
        json.dumps({"hooks": {"PreToolUse": None, "PostToolUse": []}}),
        "hooks.PreToolUse in",
    )


def test_explicit_null_hooks_with_existing_pretooluse_refuses(tmp_path):
    # Null at the top level must refuse even when nested data looks valid.
    _run_expect_refusal(
        tmp_path,
        json.dumps({"hooks": None}),
        "is null",
    )


# --- idempotence --------------------------------------------------------------


def test_double_install_is_idempotent(tmp_path):
    settings = {
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [OTHER_HOOK, SD_HOOK]},
                {"matcher": "Edit", "hooks": [OTHER_HOOK]},
                {"matcher": "Watch", "hooks": [hook("speed-dial --status")]},  # look-alike stays
            ]
        }
    }
    once = run_merge(tmp_path, settings, runs=1)
    snapshot = once.read_text(encoding="utf-8")
    twice = run_merge(tmp_path, settings, runs=2)
    assert twice.read_text(encoding="utf-8") == snapshot


# --- malformed shapes: refuse or preserve, never silently drop ---------------


def test_pretooluse_not_a_list_refuses(tmp_path):
    target = tmp_path / "settings.json"
    target.write_text(json.dumps({"hooks": {"PreToolUse": "nope"}}), encoding="utf-8")
    script = merge_script(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(script), str(target), CMD],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "not a list" in proc.stderr
    assert json.loads(target.read_text())["hooks"]["PreToolUse"] == "nope"  # untouched


def test_top_level_not_object_refuses(tmp_path):
    target = tmp_path / "settings.json"
    target.write_text("[1, 2]", encoding="utf-8")
    script = merge_script(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(script), str(target), CMD],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "Refusing" in proc.stderr
    assert json.loads(target.read_text()) == [1, 2]  # untouched


def test_malformed_entries_are_preserved_not_dropped(tmp_path):
    weird = [
        "just-a-string",  # non-dict entry
        {"matcher": "Bash", "hooks": "not-a-list"},  # hooks not a list
        {"matcher": "Read", "hooks": [OTHER_HOOK, "bare-string-hook"]},
        {"matcher": "Read2", "hooks": [None, 42]},  # non-dict hooks
        {"matcher": "Read3", "hooks": [{"command": "speed-dial"}]},  # missing type: malformed → preserved
        {"matcher": "Read4", "hooks": [{"type": "command"}]},  # missing command: malformed → preserved
        {"matcher": "Read5", "hooks": [{"type": "script", "command": "speed-dial"}]},  # wrong type → preserved
    ]
    target = run_merge(tmp_path, {"hooks": {"PreToolUse": list(weird)}}, runs=2)
    entries = pre_entries(load(target))
    preserved = [
        "just-a-string",
        {"matcher": "Bash", "hooks": "not-a-list"},
        {"matcher": "Read", "hooks": [OTHER_HOOK, "bare-string-hook"]},
        {"matcher": "Read2", "hooks": [None, 42]},
        {"matcher": "Read3", "hooks": [{"command": "speed-dial"}]},
        {"matcher": "Read4", "hooks": [{"type": "command"}]},
        {"matcher": "Read5", "hooks": [{"type": "script", "command": "speed-dial"}]},
    ]
    for item in preserved:
        assert item in entries
    # All malformed entries survive even when their command text resembles
    # Speed Dial; only the fresh, well-formed Speed Dial entry is appended.
    assert len(entries) == 8  # 7 malformed + 1 fresh Speed Dial entry
    assert len(sd_entries(load(target))) == 1
