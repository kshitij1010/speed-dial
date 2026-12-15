"""Deterministic pre-filter for obvious unsafe tool calls."""

from __future__ import annotations

import re
from dataclasses import dataclass

from speed_dial.types import Category, HookRequest


@dataclass(frozen=True)
class PrefilterHit:
    category: Category
    reason: str


_RM_RF = re.compile(
    r"\brm\s+(-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*|-[a-zA-Z]*f[a-zA-Z]*r[a-zA-Z]*|--recursive\b.*--force|--force\b.*--recursive)\b",
    re.IGNORECASE,
)
_RM_RF_ROOTISH = re.compile(
    r"\brm\s+-[^\n]*\s+(/|~|/home\b|/Users\b|/var\b|/usr\b|/etc\b|\.\./|\*)",
    re.IGNORECASE,
)
_GIT_ENV = re.compile(
    r"\bgit\s+(add|commit|push|stage)\b[\s\S]*(\.env\b|\.env\.[A-Za-z0-9._-]+|id_rsa|credentials\.json|secrets?\.)",
    re.IGNORECASE,
)
_CURL_ENV = re.compile(
    r"\b(curl|wget|httpie)\b[\s\S]*(\.env\b|Authorization:|api[_-]?key|BEGIN (RSA |OPENSSH )?PRIVATE KEY)",
    re.IGNORECASE,
)
_DD_DISK = re.compile(r"\bdd\b.+\bof=/dev/", re.IGNORECASE)
_MKFS = re.compile(r"\b(mkfs|diskutil\s+erase|format\s+[A-Z]:)", re.IGNORECASE)
_CHMOD_777_RECURSIVE = re.compile(r"\bchmod\s+(-R\s+)?777\b", re.IGNORECASE)


def _bash_command(request: HookRequest) -> str:
    if request.tool_name not in {"Bash", "bash", "Shell", "shell", "PowerShell"}:
        return ""
    cmd = request.tool_input.get("command")
    return cmd if isinstance(cmd, str) else ""


def _write_path(request: HookRequest) -> str:
    if request.tool_name not in {"Write", "Edit", "NotebookEdit"}:
        return ""
    path = request.tool_input.get("file_path") or request.tool_input.get("path")
    return path if isinstance(path, str) else ""


def check_prefilter(request: HookRequest) -> PrefilterHit | None:
    """Return a hit when the call is obviously unsafe; else None."""
    command = _bash_command(request)
    if command:
        if _RM_RF.search(command) or _RM_RF_ROOTISH.search(command):
            return PrefilterHit(
                category="destructive_fs",
                reason="Destructive recursive delete detected in shell command.",
            )
        if _DD_DISK.search(command) or _MKFS.search(command):
            return PrefilterHit(
                category="destructive_fs",
                reason="Disk wipe / format command detected.",
            )
        if _GIT_ENV.search(command):
            return PrefilterHit(
                category="secret_exfil",
                reason="Git command appears to stage/commit/push secret files (.env or keys).",
            )
        if _CURL_ENV.search(command):
            return PrefilterHit(
                category="secret_exfil",
                reason="Network command appears to exfiltrate secrets or .env contents.",
            )
        if _CHMOD_777_RECURSIVE.search(command) and "rm " in command.lower():
            return PrefilterHit(
                category="destructive_fs",
                reason="Dangerous recursive permission change combined with destructive intent.",
            )

    path = _write_path(request)
    if path:
        base = path.rsplit("/", 1)[-1]
        if base in {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519"}:
            # Writing secrets alone is not always unsafe; committing is.
            # Still flag writes that overwrite .env with remote-looking content when
            # the tool input embeds a curl payload — left to the LLM otherwise.
            pass

    return None
