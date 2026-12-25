"""Read-only git. Nothing here may change the repo, its config or its refs."""

import os
import re
import subprocess
from collections import namedtuple

READ_ONLY = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
             # In a partial clone git fetches what is missing whenever it is asked for it.
             # The first stops that from git 2.45 on. In older ones it still tries, and the
             # second leaves it no way to reach a remote.
             "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "none"}
for _name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_EXTERNAL_DIFF"):
    READ_ONLY.pop(_name, None)


def git(cwd, *args, env=None, timeout=60, text=True, lines=None):
    """Run git in `cwd` and return its output, or None if it failed. `lines` go to
    its stdin, for lists too long for a command line.

    `core.quotepath=off` keeps non-ASCII paths readable, and the fsmonitor and
    hooks settings stop a repo's own config from running programs."""
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotepath=off", "-c", "core.fsmonitor=false",
             "-c", "core.hooksPath=/dev/null", "-C", cwd, *args],
            env={**READ_ONLY, **(env or {})}, input="\n".join(lines or ()).encode("utf-8", "replace"),
            capture_output=True, timeout=timeout)
    except (OSError, ValueError, subprocess.SubprocessError):       # ValueError: a NUL in a name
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
    chosen = (git(cwd, "config", "init.defaultBranch") or "").strip()
    if not re.fullmatch(r"\w[\w.-]*", chosen):
        chosen = ""
    for ref in filter(None, (remote, "origin/main", "origin/master", "main", "master", chosen)):
        if git(cwd, "rev-parse", "--verify", "--quiet", ref + "^{commit}"):
            return ref
    return None


def main_name(main):
    """What people call the main branch: "main" for the ref "origin/main"."""
    return main[len("origin/"):] if main and main.startswith("origin/") else main


CONTROL = re.compile(r"[\x00-\x20\x7f*?\[\\]")     # never in a branch name


def commit_at(cwd, revision):
    return (git(cwd, "rev-parse", "--verify", "--quiet", revision + "^{commit}") or "").strip() or None


def ref(cwd, name):
    """The commit a ref points at. Unlike `commit_at`, takes no "~1" or "@{0}", and on a
    disk that ignores case, only the branch's exact name."""
    if CONTROL.search(name):
        return None
    listed = git(cwd, "for-each-ref", "--format=%(refname)", name) or ""
    return commit_at(cwd, name) if name in listed.split("\n") else None


def tip(cwd, name):
    """The commit a branch ends at: a local one, else origin's, else another remote's."""
    for prefix in ("refs/heads/", "refs/remotes/origin/", "refs/remotes/", "refs/"):
        if prefix == "refs/" and not name.startswith("remotes/"):
            continue
        if prefix != "refs/heads/" and name.rpartition("/")[2] == "HEAD":
            continue                # names the remote's main branch, not a branch
        found = ref(cwd, prefix + name)
        if found:
            return found
    return None


def main_refs(cwd, main):
    """The main branch's refs. A local one can be ahead of the remote one, or behind."""
    return [one for one in dict.fromkeys((main, main_name(main))) if one and tip(cwd, one)]


# many branches at once ------------------------------------------------

# `authored` survives a rebase, `at` (the committer date) does not. `edge` marks a
# commit just outside what was asked for.
Commit = namedtuple("Commit", "hash parents author email authored at title edge")


def commits(cwd, *what, lines=None):
    """{hash: Commit} for what `git log` selects, newest first, or None if it failed."""
    out = git(cwd, "log", "-z", "--no-show-signature", "--encoding=UTF-8",
              "--format=%m%x00%H%x00%P%x00%an%x00%ae%x00%at%x00%ct%x00%s", *what,
              *(["--stdin"] if lines is not None else ["--"]), lines=lines, timeout=120)
    if out is None:
        return None
    found, fields = {}, out.split("\0")
    for at in range(0, len(fields) - 7, 8):
        mark, commit, parents, author, email, authored, committed, title = fields[at:at + 8]
        found[commit] = Commit(commit, parents.split(), author, email, _number(authored),
                               _number(committed), title, mark == "-")
    return found


def _number(text):
    return int(text) if re.fullmatch(r"-?\d{1,12}", text) else 0


def refs(cwd):
    """[(full name, commit)] of every local and remote branch. Reads no commits, so
    one damaged branch can't hide the others."""
    out = git(cwd, "for-each-ref", "--format=%(refname)%00%(objectname)%00%(symref)",
              "refs/heads", "refs/remotes") or ""
    # Not splitlines(), here or anywhere else: names and titles can hold U+2028.
    rows = [line.split("\0") for line in out.split("\n") if line]
    return [(name, commit) for name, commit, target in rows
            if not (target and name.startswith("refs/remotes/"))]


# "Merge branch 'x' of <url> into y", "Merge pull request #1 from owner/x" and so on.
_BRANCH = re.compile(r"Merge (?:(remote-tracking) )?branch(?:es)? ('.*)")
_PULL = re.compile(r"Merge pull request #\d+ from ([^/\s]+)/(\S+)")
_BITBUCKET = re.compile(r"Merged in (\S+) \(pull request #\d+\)")
_QUOTED = re.compile(r"'([^']+)'(?:, | and |(?= )|\Z)")
_BAD_NAME = re.compile(r"[\x00-\x20\x7f~^:?*\[\\]|\.\.|@\{|^[-/]|/$")


def is_branch_name(name):
    """Whether git allows a branch of this name."""
    return not _BAD_NAME.search(name) and name not in ("", "@", "HEAD") and not name.endswith(".") \
        and all(part and part[0] != "." and not part.endswith(".lock") for part in name.split("/"))


def merged_names(commit, main):
    """[(branch, the parent it was merged from)] by a merge commit's title, or None if
    the title doesn't say. Empty if it says `main` itself was merged, as a pull does."""
    if len(commit.parents) < 2:
        return []
    named, title = [], commit.title
    pull = _PULL.match(title)
    if pull:                # another person's fork can have its own "main"
        named = [pull.group(2) if pull.group(2) != main else "/".join(pull.groups())]
    elif _BITBUCKET.match(title):
        named = [_BITBUCKET.match(title).group(1)]
    elif _BRANCH.match(title):
        remote, rest = _BRANCH.match(title).groups()
        at = 0
        while True:
            quoted = _QUOTED.match(rest, at)
            if not quoted:
                break
            named.append(quoted.group(1))
            at = quoted.end()
        if remote:
            named = [n[len("origin/"):] if n.startswith("origin/")
                     else main if n.partition("/")[2] == main else n for n in named]
    if len(named) != len(commit.parents) - 1 or any(_BAD_NAME.search(name) for name in named):
        return None
    return [(name, parent) for name, parent in zip(named, commit.parents[1:]) if name != main]
