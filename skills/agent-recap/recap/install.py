"""Turning recording on and off.

One hook is installed per machine, in the user's own Claude Code settings. It
runs a copy of this package from the private folder, so moving or updating the
skill never leaves the hook pointing at nothing.
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile

from gitread import git
from store import find_repo, home, read_json

EVENTS = ("UserPromptSubmit", "PostToolUse", "PostToolUseFailure",
          "SubagentStart", "SubagentStop", "Interrupt", "Stop", "StopFailure", "SessionEnd")

# Python exits with 2 when its script is missing, and Claude Code reads 2 from
# UserPromptSubmit as "block this prompt". Without the check, deleting
# ~/.agent-recap by hand would stop every prompt in every repo.
# Some versions of Python can't start in a folder that has been deleted. The
# recorder takes the folder from the event, so where it runs doesn't matter.
RUN = '[ ! -f "$0/__main__.py" ] || { [ -d "$PWD" ] || cd /; exec python3 "$0" record; }'

OLD_HOOK = ".claude/hooks/session-log.py"
OLD_HOOK_SHA256 = "c074490024886c84a0a5649e715cac2c017789d8680e3981cc27af372688debc"


class Stop(Exception):
    """The install can't go on. The message says why."""


def installed_copy():
    return os.path.join(home(), "bin", "recap")


def user_settings():
    folder = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return os.path.join(folder, "settings.json")


# settings files -------------------------------------------------------

class Settings:
    """One settings file: read once, changed in memory, written back in one step."""

    def __init__(self, path):
        self.path = path
        self.real = os.path.realpath(path)      # write through a symlink, not over it
        self.before = self._read()
        try:
            self.text = (self.before or b"").decode("utf-8")
            self.data = json.loads(self.text) if self.text.strip() else {}
        except ValueError as error:
            raise Stop("%s is not valid JSON (%s). Fix it, then run this again." % (path, error))
        hooks = self.data.get("hooks", {}) if isinstance(self.data, dict) else None
        if not isinstance(hooks, dict) or not all(isinstance(e, list) for e in hooks.values()):
            raise Stop("%s doesn't have the shape Claude Code expects. "
                       "Fix it, then run this again." % path)
        self.original = json.dumps(self.data)

    def _read(self):
        try:
            with open(self.real, "rb") as handle:
                return handle.read()
        except FileNotFoundError:
            return None

    def drop(self, event, wanted):
        """Remove the handlers `wanted` picks out, and any group or event that empties."""
        hooks = self.data.get("hooks", {})
        kept = []
        for group in hooks.get(event, []):
            handlers = group.get("hooks") if isinstance(group, dict) else None
            if isinstance(handlers, list) and any(map(wanted, handlers)):
                rest = [h for h in handlers if not wanted(h)]
                if not rest:
                    continue
                group = {**group, "hooks": rest}
            kept.append(group)
        if kept == hooks.get(event, []):
            return False
        hooks[event] = kept
        if not kept:
            del hooks[event]
        if not hooks:
            del self.data["hooks"]
        return True

    @property
    def changed(self):
        return json.dumps(self.data) != self.original

    def render(self):
        """The new contents, in the file's own indentation."""
        indent = re.search(r"\n([ \t]+)\S", self.text)
        text = json.dumps(self.data, indent=indent.group(1) if indent else 2,
                          ensure_ascii=self.text.isascii())
        return (text + ("" if self.text and not self.text.endswith("\n") else "\n")).encode("utf-8")

    def save(self, backup=False):
        contents = self.render()
        if self._read() != self.before:
            raise Stop("%s changed while this was running. Run it again." % self.path)
        os.makedirs(os.path.dirname(self.real), exist_ok=True)
        if backup and self.before is not None and not os.path.lexists(self.backup):
            shutil.copy2(self.real, self.backup)
        handle, temporary = tempfile.mkstemp(dir=os.path.dirname(self.real))
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(contents)
            if self.before is not None:
                shutil.copymode(self.real, temporary)
            os.replace(temporary, self.real)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise

    @property
    def backup(self):
        return self.path + ".before-agent-recap"


def mentions(handler, text):
    if not isinstance(handler, dict):
        return False
    args = handler.get("args")
    words = [handler.get("command")] + (args if isinstance(args, list) else [])
    return any(isinstance(word, str) and text in word for word in words)


def add_hooks(settings):
    """Point every event at the installed copy. Returns the events that changed."""
    copy = installed_copy()
    handler = {"type": "command", "command": "/bin/sh", "args": ["-c", RUN, copy], "timeout": 10}
    group = {"hooks": [handler]}

    def ours(found):
        return mentions(found, copy)

    changed = []
    for event in sorted(set(settings.data.get("hooks", {})) - set(EVENTS)):
        if settings.drop(event, ours):
            changed.append(event)
    for event in EVENTS:
        groups = settings.data.get("hooks", {}).get(event, [])
        present = [g for g in groups if isinstance(g, dict) and isinstance(g.get("hooks"), list)
                   and any(map(ours, g["hooks"]))]
        if present == [group]:
            continue
        settings.drop(event, ours)
        settings.data.setdefault("hooks", {}).setdefault(event, []).append(group)
        changed.append(event)
    return changed


# the installed copy ---------------------------------------------------

def package_files(folder):
    """{name: contents} of the Python files in `folder`."""
    found = {}
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), "rb") as handle:
                    found[name] = handle.read()
    return found


def install_copy(files):
    """Swap in the whole package at once, so no hook runs a mix of versions."""
    target = installed_copy()
    parent = os.path.dirname(target)
    os.makedirs(home(), mode=0o700, exist_ok=True)
    os.makedirs(parent, mode=0o700, exist_ok=True)
    fresh = tempfile.mkdtemp(prefix="new-", dir=parent)
    try:
        for name, contents in files.items():
            with open(os.path.join(fresh, name), "wb") as handle:
                handle.write(contents)
        if os.path.lexists(target):
            os.rename(target, os.path.join(fresh, "old"))
        os.rename(fresh, target)
    except BaseException:
        shutil.rmtree(fresh, ignore_errors=True)
        raise
    shutil.rmtree(os.path.join(target, "old"), ignore_errors=True)


# on and off -----------------------------------------------------------

def checkouts(store, cwd):
    """This checkout, and the main one if this is a worktree."""
    roots = [find_repo(cwd)[0]]
    if os.path.basename(store.git_dir) == ".git":
        main = os.path.dirname(store.git_dir)
        if main not in roots:
            roots.append(main)
    return roots


def turn_on(store, cwd, yes):
    try:
        return _turn_on(store, cwd, yes)
    except Stop as error:
        print("Stopped: %s" % error, file=sys.stderr)
    except OSError as error:
        print("Stopped: %s. Fix that and run this again; it picks up where it left off." % error,
              file=sys.stderr)
    return 1


def _turn_on(store, cwd, yes):
    # Read and check everything before changing anything.
    files = package_files(os.path.dirname(os.path.realpath(__file__)))
    copy_differs = files != package_files(installed_copy())

    user = Settings(user_settings())
    events = add_hooks(user)
    every = {user.real: user}
    old_scripts, old_settings = [], []
    for root in checkouts(store, cwd):
        for name in ("settings.json", "settings.local.json"):
            path = os.path.join(root, ".claude", name)
            # A repo kept in the home folder shares its settings file with the user's.
            settings = every.get(os.path.realpath(path)) or Settings(path)
            every[settings.real] = settings
            gone = [event for event in list(settings.data.get("hooks", {}))
                    if settings.drop(event, lambda handler: mentions(handler, OLD_HOOK))]
            if gone:
                old_settings.append((settings, gone))
        script = os.path.join(root, *OLD_HOOK.split("/"))
        if os.path.lexists(script):
            old_scripts.append(script)
    for settings in every.values():
        settings.render()       # fails here, if at all, rather than halfway through

    plan = []
    if copy_differs:
        plan.append("Copy the recorder to %s" % installed_copy())
    if events:
        plan.append("Add or update %d hook entries in %s\n    (%s)"
                    % (len(events), user.path, ", ".join(events)))
        if user.before is not None and not os.path.lexists(user.backup):
            plan.append("Keep a copy of that file as it is now at %s" % user.backup)
    if not store.is_on():
        plan.append("Record this repo, %s, in %s\n"
                    "    Prompts, replies and code changes are kept there as plain files that\n"
                    "    only your account can read. Known key patterns are hidden first."
                    % (store.name, store.root))
    for settings, gone in old_settings:
        plan.append("Remove the old agent-recap hook from %s\n    (%s)%s"
                    % (settings.path, ", ".join(gone), tracked(settings.path)))
    for script in old_scripts:
        plan.append("Delete the old hook, %s%s%s" % (script, edited(script), tracked(script)))

    if plan:
        print("This will:" if not yes else "Changes:")
        for step in plan:
            print("  - " + step)
        print("Other hooks and settings, old logs and .gitignore are left alone.")
    if not yes:
        if plan:
            print("It will also copy in this repo's past sessions from Claude Code's transcripts.")
            print("\nNothing has changed yet. To go ahead, run the same command with --yes.")
        else:
            print("%s is already on. Nothing to change." % store.name)
        return 0

    if copy_differs:
        install_copy(files)
    # Entries go before the script they run: a missing script would block prompts.
    for settings in every.values():
        if settings.changed:
            settings.save(backup=settings is user)
    store.turn_on()
    for script in old_scripts:
        os.unlink(script)
    print("%s is on." % store.name)
    if user.data.get("disableAllHooks"):
        print("But %s sets disableAllHooks, so nothing is recorded until that is removed."
              % user.path)
    elif events:
        print("If a Claude Code session is already open, restart it to be sure it is recorded.")
    recover(store, cwd)
    return 0


def recover(store, cwd):
    """Recovery is a bonus: the transcript format can change under us at any time."""
    try:
        import transcripts
        print("Recovered %d past sessions." % transcripts.recover(store, cwd))
    except Exception as error:
        print("Past sessions could not be recovered (%s). New ones will still be recorded."
              % " ".join(("%s: %s" % (type(error).__name__, error)).split()))


def edited(script):
    try:
        with open(script, "rb") as handle:
            same = hashlib.sha256(handle.read()).hexdigest() == OLD_HOOK_SHA256
    except OSError:
        same = False
    return "" if same else ("\n    It differs from the version agent-recap shipped, so it may hold "
                            "your own edits.\n    Copy it somewhere first if you want to keep them.")


def tracked(path):
    folder, name = os.path.split(path)
    if git(folder, "ls-files", "--error-unmatch", "--", name) is None:
        return ""
    return "\n    This file is in git, so the change will show up for you to commit."


def turn_off(store):
    if not store.is_on():
        print("%s is already off." % store.name)
    else:
        store.turn_on(False)
        print("%s is off. Its recordings are kept in %s." % (store.name, store.root))
    if not any_on():
        print("No repo is being recorded now. The hook still runs, but does nothing. To remove it,\n"
              "delete the entries that mention %s\nfrom \"hooks\" in %s."
              % (installed_copy(), user_settings()))
    return 0


def any_on():
    try:
        names = os.listdir(home())
    except FileNotFoundError:
        return False
    return any((read_json(os.path.join(home(), name, "repo.json")) or {}).get("on")
               for name in names)
