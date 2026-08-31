#!/usr/bin/env python3
"""Wire the session-log hook into a project, so the recap has something to read.

The recap is built from two sources: git, which every repo already has, and a
per-branch session log, which only exists if this hook runs. The hook is not
something the skill can call for itself -- Claude Code has to invoke it on
every turn -- so installing the skill is only half the setup, and this script
is the other half.

It does three things to <project>, all idempotent:

    .claude/hooks/session-log.py   copied from this skill, overwritten when older
    .claude/settings.json          eight hook entries merged in, kept if present
    .gitignore                     session-logs excluded, since a log holds the
                                   prompt and response text of every turn

Existing settings are preserved: the file is read, the entries are added to
whatever hooks are already configured, and everything else is written back
untouched. Run it twice and the second run reports nothing to do.

Usage:
    python3 scripts/install_hooks.py                 # into the current repo
    python3 scripts/install_hooks.py --project-dir ~/code/api
    python3 scripts/install_hooks.py --check         # report, change nothing
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HOOK_FILENAME = "session-log.py"
HOOK_COMMAND_PATH = "${CLAUDE_PROJECT_DIR}/.claude/hooks/session-log.py"
LOG_DIRECTORY_PATH = "${CLAUDE_PROJECT_DIR}/.claude/session-logs"
COMMIT_MATCHER = "Bash(git commit:*)"
GITIGNORE_RULE = ".claude/session-logs/"
GITIGNORE_COMMENT = "# Claude Code session logs — hold prompt and response text"
HOOK_TIMEOUT_SECONDS = 10

# event -> the matcher and condition that event needs, if any. Every turn is
# recorded; the two tool events are narrowed so the hook is not run for tool
# calls that cannot move HEAD.
HOOK_EVENTS = {
    "SessionStart": {},
    "UserPromptSubmit": {},
    "PreToolUse": {"matcher": "*"},
    "SubagentStart": {},
    "PostToolUse": {"matcher": "Bash", "if": COMMIT_MATCHER},
    "Stop": {},
    "StopFailure": {},
    "SessionEnd": {},
}


class InstallError(RuntimeError):
    """The project directory or its settings file cannot be used."""


def resolve_project_directory(requested: str | None) -> Path:
    """The project to install into: the one asked for, else the repo we are in."""
    if requested:
        directory = Path(requested).expanduser().resolve()
        if not directory.is_dir():
            raise InstallError(f"no such directory: {directory}")
        return directory

    completed = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise InstallError(
            "not inside a git repository -- pass --project-dir to say where to install"
        )
    return Path(completed.stdout.strip()).resolve()


def read_settings(settings_path: Path) -> dict:
    """The project's settings, or an empty set when the file does not exist yet."""
    if not settings_path.exists():
        return {}
    try:
        settings = json.loads(settings_path.read_text())
    except json.JSONDecodeError as error:
        raise InstallError(f"{settings_path} is not valid JSON: {error}") from error
    if not isinstance(settings, dict):
        raise InstallError(f"{settings_path} does not hold a JSON object")
    return settings


def build_hook_entry(event_options: dict) -> dict:
    """One settings entry: the matcher, if the event takes one, and the command."""
    hook = {
        "type": "command",
        "command": "python3",
        "args": [HOOK_COMMAND_PATH, LOG_DIRECTORY_PATH],
        "timeout": HOOK_TIMEOUT_SECONDS,
    }
    if "if" in event_options:
        hook["if"] = event_options["if"]

    entry: dict = {}
    if "matcher" in event_options:
        entry["matcher"] = event_options["matcher"]
    entry["hooks"] = [hook]
    return entry


def is_already_installed(entries: list, event_options: dict) -> bool:
    """True when some entry for this event already runs our hook script."""
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("matcher") != event_options.get("matcher"):
            continue
        for hook in entry.get("hooks", []):
            if isinstance(hook, dict) and HOOK_COMMAND_PATH in hook.get("args", []):
                return True
    return False


def merge_hooks(settings: dict) -> list[str]:
    """Add every missing hook entry to settings. Returns the events added."""
    configured = settings.setdefault("hooks", {})
    if not isinstance(configured, dict):
        raise InstallError("the settings file's \"hooks\" key does not hold an object")

    added = []
    for event, event_options in HOOK_EVENTS.items():
        entries = configured.setdefault(event, [])
        if not isinstance(entries, list):
            raise InstallError(f"the settings file's \"{event}\" hook is not a list")
        if is_already_installed(entries, event_options):
            continue
        entries.append(build_hook_entry(event_options))
        added.append(event)
    return added


def ignore_session_logs(project_directory: Path) -> bool:
    """Keep the logs out of git. Returns True when the rule was added.

    A session log is a transcript: every prompt and every reply on that branch.
    Repos that commit their .claude/ directory would otherwise offer the logs
    up with everything else, so the rule goes in whether or not .gitignore
    exists yet.
    """
    gitignore_path = project_directory / ".gitignore"
    existing = gitignore_path.read_text() if gitignore_path.exists() else ""

    for line in existing.splitlines():
        if line.strip().rstrip("/") == GITIGNORE_RULE.rstrip("/"):
            return False

    # A blank line separates the rule from whatever is already there; a file
    # we are creating outright starts at the comment instead.
    if not existing:
        preamble = ""
    elif existing.endswith("\n"):
        preamble = "\n"
    else:
        preamble = "\n\n"
    gitignore_path.write_text(
        f"{existing}{preamble}{GITIGNORE_COMMENT}\n{GITIGNORE_RULE}\n"
    )
    return True


def copy_hook_script(skill_directory: Path, project_directory: Path) -> Path:
    """Put the hook where the settings entries expect to find it."""
    source = skill_directory / "hooks" / HOOK_FILENAME
    if not source.exists():
        raise InstallError(f"the skill is missing its hook: {source}")

    destination = project_directory / ".claude" / "hooks" / HOOK_FILENAME
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    destination.chmod(0o755)
    return destination


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--project-dir",
        help="the repo to install into (default: the repo the command runs in)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report what would change and write nothing",
    )
    return parser.parse_args()


def main() -> int:
    arguments = parse_arguments()
    skill_directory = Path(__file__).resolve().parent.parent

    try:
        project_directory = resolve_project_directory(arguments.project_dir)
        settings_path = project_directory / ".claude" / "settings.json"
        settings = read_settings(settings_path)
        added = merge_hooks(settings)

        if arguments.check:
            gitignore_path = project_directory / ".gitignore"
            rules = gitignore_path.read_text() if gitignore_path.exists() else ""
            if GITIGNORE_RULE not in rules:
                print(f"would add {GITIGNORE_RULE} to {gitignore_path}")
            if added:
                print(f"would add {len(added)} hook(s) to {settings_path}: {', '.join(added)}")
            else:
                print(f"session-log hooks already installed in {settings_path}")
            return 0

        hook_path = copy_hook_script(skill_directory, project_directory)
        ignored = ignore_session_logs(project_directory)
        if added:
            settings_path.parent.mkdir(parents=True, exist_ok=True)
            settings_path.write_text(json.dumps(settings, indent=2) + "\n")

        (project_directory / ".claude" / "session-logs").mkdir(parents=True, exist_ok=True)
    except InstallError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"hook:     {hook_path}")
    print(f"settings: {settings_path}" + ("" if added else " (already wired)"))
    if ignored:
        print(f"gitignore: {GITIGNORE_RULE} added — a session log holds your prompts")
    if added:
        print(f"added:    {', '.join(added)}")
        print("\nStart a new Claude Code session for the hooks to take effect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
