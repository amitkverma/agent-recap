"""Read-only git. Nothing here may change the repo, its config or its refs."""

import os
import subprocess

READ_ONLY = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
for _name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_EXTERNAL_DIFF"):
    READ_ONLY.pop(_name, None)


def git(cwd, *args, env=None, timeout=60, text=True):
    """Run git in `cwd` and return its output, or None if it failed.

    `core.quotepath=off` keeps non-ASCII paths readable, and the fsmonitor and
    hooks settings stop a repo's own config from running programs."""
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", "-c", "core.fsmonitor=false",
             "-c", "core.hooksPath=/dev/null", "-C", cwd, *args],
            env={**READ_ONLY, **(env or {})}, stdin=subprocess.DEVNULL,
            capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode:
        return None
    return done.stdout.decode("utf-8", "replace") if text else done.stdout


def current_branch(cwd):
    """The branch name, or None when detached or outside a repo."""
    return (git(cwd, "symbolic-ref", "--quiet", "--short", "HEAD") or "").strip() or None


def head(cwd):
    """HEAD's commit, or None before the first commit."""
    return (git(cwd, "rev-parse", "--verify", "--quiet", "HEAD") or "").strip() or None


def main_branch(cwd):
    """The ref work is merged into, such as "origin/main", or None."""
    remote = (git(cwd, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for ref in filter(None, (remote, "origin/main", "origin/master", "main", "master")):
        if git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}"):
            return ref
    return None
