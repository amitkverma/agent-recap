"""Snapshots of a checkout, and what changed between two of them.

A snapshot is a git tree built from a private copy of the index, with its new
objects in a folder of its own:

    state/snapshots/<name>/objects/        only what the repo doesn't already have
    state/snapshots/<name>/snapshot.json   the tree, HEAD, and the files left out

Each snapshot stands alone, so deleting its folder really deletes its contents.
The repo's own .git is only read. Call everything here while holding the lock.

Time is limited, because the user waits for the hook and Claude Code kills it
after 10 seconds. A repo with very many or very big new files gets the newest
ones in full and the rest by name, size and time.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
from datetime import datetime, timezone

import gitread
from store import has_secret, make_private, read_json, write_private

LARGE = 1000000          # bytes; bigger files are recorded by name only
MANY = 1000              # changed files stored in full by one snapshot
BULK = 10000000          # and their bytes
LIMIT = 2                # seconds for taking one snapshot, or for comparing two

SECRET_NAME = re.compile(
    r"\.env.*|.*\.env"
    r"|.*\.(?:pem|key|p12|pfx|p8|jks|keystore|kdbx|ppk|gpg|asc|tfvars|tfstate)"
    r"|id_(?:rsa|dsa|ecdsa|ed25519)[^.]*"
    r"|\.(?:netrc|npmrc|pypirc|pgpass|htpasswd|git-credentials|dockercfg)|_netrc"
    r"|(?:.*[._-])?(?:credentials?|secrets?)(?:\.(?:json|ya?ml|toml|ini|cfg|conf|txt|csv|xml|properties))?"
    r"|service[-_]?account.*\.json",
    re.I)
SECRET_FOLDERS = {".ssh", ".aws", ".gnupg"}

# HEAD moves that bring in work made elsewhere, by how git words them in the
# reflog. Anything else ("commit", "commit (amend)", "revert") is work done here.
ARRIVED = re.compile(r"pull|merge|rebase|checkout|cherry-pick|am\b|reset|clone"
                     r"|commit \((?:merge|cherry-pick)\)")


_until = 0


def _start_clock():
    global _until
    _until = time.monotonic() + LIMIT


def _left():
    """Seconds left for the git command about to run."""
    return max(0.05, _until - time.monotonic())


class Failed(Exception):
    """Git could not answer, or not in time."""


def _need(output):
    if output is None:
        raise Failed()
    return output


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def is_secret(path):
    folders, _, name = path.rpartition("/")
    if name.lower().endswith((".example", ".sample", ".template")):
        return False            # made to be shared; its content is still checked for keys
    return bool(SECRET_NAME.fullmatch(name)) or not SECRET_FOLDERS.isdisjoint(folders.split("/"))


# taking one -------------------------------------------------------------


def git_folder(root):
    """This checkout's own git folder, which for a worktree is not the shared one."""
    dot_git = os.path.join(root, ".git")
    if os.path.isdir(dot_git):
        return dot_git
    with open(dot_git, encoding="utf-8", errors="replace") as handle:
        return os.path.join(root, handle.read().partition("gitdir:")[2].strip())


def branch(root):
    """The current branch or None, read from the HEAD file to save a git run."""
    with open(os.path.join(git_folder(root), "HEAD"), encoding="utf-8", errors="replace") as handle:
        ref = handle.read().strip()
    if ref == "ref: refs/heads/.invalid":       # a repo that keeps its refs in a table
        return gitread.current_branch(root)
    return ref[len("ref: refs/heads/"):] if ref.startswith("ref: refs/heads/") else None


def _feed(root, env, args, items, end=b"\0"):
    """Run git with `items` on stdin, which gitread.git can't do."""
    done = subprocess.run(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", root, *args],
        env={**gitread.READ_ONLY, **env}, input=b"".join(os.fsencode(item) + end for item in items),
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=_left())
    return None if done.returncode else done.stdout


def _objects(store, *folders):
    """Where git should write new objects, and where else it should look."""
    also = [*folders[1:], os.path.join(store.git_dir, "objects")]
    return {"GIT_OBJECT_DIRECTORY": folders[0],
            "GIT_ALTERNATE_OBJECT_DIRECTORIES": ":".join(json.dumps(f, ensure_ascii=False) for f in also),
            "GIT_NO_LAZY_FETCH": "1"}        # a partial clone must not reach the network


def _settings(root):
    """(environment that makes adding files safe, whether any filter is configured).

    A clean filter is a program named by config. Running one could be slow or
    have effects, so every one is switched off. Line-ending conversion stays on:
    it runs nothing, and keeps lines equal to the ones that get committed."""
    found = gitread.git(root, "config", "-z", "--name-only", "--get-regexp", r"^filter\.", timeout=_left())
    drivers = {name.rpartition(".")[0] for name in (found or "").split("\0") if name}
    settings = [("core.safecrlf", "false"), ("core.splitIndex", "false")]
    for driver in sorted(drivers):
        settings += [(driver + ".clean", ""), (driver + ".process", ""), (driver + ".required", "false")]
    first = int(os.environ.get("GIT_CONFIG_COUNT") or 0)
    env = {"GIT_CONFIG_COUNT": str(first + len(settings))}
    for number, (key, value) in enumerate(settings, first):
        env["GIT_CONFIG_KEY_%d" % number] = key
        env["GIT_CONFIG_VALUE_%d" % number] = value
    return env, bool(drivers)


def _withhold(root, path, info):
    """Why `path` must be recorded by name only, "skip" if it can't be read, or None."""
    if not stat.S_ISREG(info.st_mode):
        return None                 # a link; git stores only where it points
    if info.st_size > LARGE:
        return "large"
    try:
        with open(os.path.join(root, path), "rb") as handle:
            content = handle.read()
    except OSError:
        return "skip"
    if b"\0" in content:
        return "binary"
    return "secret" if has_secret(content.decode("utf-8", "replace")) else None


def _lstat(root, path):
    try:
        return os.lstat(os.path.join(root, path))
    except OSError:
        return None


def _stamp(info):
    """Size and time of a file, enough to tell that it changed without reading it."""
    return [info.st_size, info.st_mtime_ns] if info and not stat.S_ISDIR(info.st_mode) else None


def _sort_out(root, changed):
    """Split {path: (tracked, lstat)} into paths to store and paths to only name."""
    add, stamps, withheld = [], {}, {}
    count = size = 0
    halfway = time.monotonic() + _left() / 2        # git still has to store them
    # When not all fit, the newest matter most: they are what this Turn made.
    for path, (tracked, info) in sorted(
            changed.items(), key=lambda item: (not item[1][0], -(item[1][1].st_ctime_ns if item[1][1] else 0))):
        if info is None:
            add.append(path)        # deleted
            continue
        if is_secret(path):
            why = "secret"
        elif info.st_size <= LARGE and (count == MANY or size + info.st_size > BULK
                                        or time.monotonic() > halfway):
            why = "skipped"
        else:
            why = _withhold(root, path, info)
        if why is None:
            add.append(path)
            stamps[path] = _stamp(info)
            count, size = count + 1, size + info.st_size
        elif why != "skip":
            withheld[path] = {"why": why, "stamp": _stamp(info), "tracked": tracked}
    return add, stamps, withheld


def _build(store, root, folder):
    git_dir = git_folder(root)
    settings, filtered = _settings(root)
    objects = os.path.join(folder, "objects")
    index = os.path.join(folder, "index")
    os.mkdir(objects, 0o700)
    env = {**settings, **_objects(store, objects), "GIT_INDEX_FILE": index}

    record = {"at": now(), "head": gitread.head(root), "branch": branch(root), "reflog": 0}
    if os.path.exists(os.path.join(git_dir, "logs", "HEAD")):
        record["reflog"] = os.path.getsize(os.path.join(git_dir, "logs", "HEAD"))
    if os.path.exists(os.path.join(git_dir, "index")):
        # The time is kept too: git uses it to spot files changed in the same
        # second the index was written.
        shutil.copy2(os.path.join(git_dir, "index"), index)

    listed = gitread.git(root, "ls-files", "-z", "-t", "-m", "-d", "-o", "--exclude-standard",
                         env=env, timeout=_left(), text=False)
    if listed is None:
        return None
    changed = {}
    for entry in listed.split(b"\0"):
        path = os.fsdecode(entry[2:])
        info = _lstat(root, path) if path else None
        # A folder here is a repo inside this one, such as a subagent's worktree.
        if path and not path.endswith("/") and not (info and stat.S_ISDIR(info.st_mode)):
            changed[path] = (entry[:1] != b"?", info)
    add, stamps, withheld = _sort_out(root, changed)
    if filtered and stamps:
        # With its filter off, a file would be stored as it is on disk: huge for
        # LFS, and readable for git-crypt.
        out = _need(_feed(root, env, ["check-attr", "-z", "--stdin", "filter"], stamps)).split(b"\0")
        for path, value in zip(map(os.fsdecode, out[::3]), out[2::3]):
            if value not in (b"unspecified", b"unset"):
                withheld[path] = {"why": "large" if value == b"lfs" else "secret",
                                  "stamp": stamps.pop(path), "tracked": changed[path][0]}
        add = [path for path in add if path not in withheld]
    record["withheld"], record["stamps"] = withheld, stamps

    # Under the first setting git writes one pack instead of a file per object,
    # which is several times faster when many files are untracked.
    update = ["-c", "core.bigFileThreshold=1", "-c", "core.compression=1", "update-index", "-z", "--add", "--remove", "--replace", "--stdin"]
    if add and _feed(root, env, update, add) is None:
        return None
    tree = gitread.git(root, "write-tree", env=env, timeout=_left())
    if tree is None:
        # Conflicts can't be written as a tree; take those files as they stand.
        rows = gitread.git(root, "ls-files", "-z", "-u", env=env, text=False, timeout=_left()) or b""
        stuck = {os.fsdecode(row.partition(b"\t")[2]) for row in rows.split(b"\0") if row}
        safe = [p for p in stuck if p in stamps]
        _feed(root, env, update, safe)
        _feed(root, env, ["update-index", "-z", "--force-remove", "--stdin"], stuck.difference(safe))
        tree = gitread.git(root, "write-tree", env=env, timeout=_left())
    if tree is None:
        return None
    if os.path.exists(index):
        os.unlink(index)
    record["tree"] = tree.strip()
    return record


def capture(store, root):
    """Snapshot the checkout at `root`. Returns its record, or None if git failed."""
    base = store.path("state", "snapshots")
    make_private(base)
    _start_clock()
    folder = tempfile.mkdtemp(dir=base)         # readable by the user alone
    record = None
    try:
        record = _build(store, root, folder)
    except (Failed, OSError, subprocess.SubprocessError):
        pass                                    # out of time, or such as a worktree deleted meanwhile
    finally:
        if record is None:
            shutil.rmtree(folder, ignore_errors=True)
    if record is not None:
        record.update({"name": os.path.basename(folder), "checkout": root})
        write_private(os.path.join(folder, "snapshot.json"), json.dumps(record))
    return record


def load(store, name):
    return read_json(store.path("state", "snapshots", name, "snapshot.json")) if name else None


def prune(store, keep):
    """Delete every snapshot not in `keep`, including halves left by a crash."""
    state = store.path("state")
    base = os.path.join(state, "snapshots")
    for name in os.listdir(base) if os.path.isdir(base) else []:
        if name not in keep:
            shutil.rmtree(os.path.join(base, name), ignore_errors=True)
    for name in os.listdir(state):
        if name.startswith("tmp"):              # an interrupted write_private
            os.unlink(os.path.join(state, name))


# comparing two ----------------------------------------------------------


def count(diff):
    """(added, removed) lines in unified diff hunks."""
    lines = diff.split("\n")
    return sum(line[:1] == "+" for line in lines), sum(line[:1] == "-" for line in lines)


def _entry(path, status, old_path=None, omitted=None, diff=""):
    added, removed = count(diff)
    if omitted is None and len(diff) > LARGE:
        omitted = "large"
    return {"path": path, "old_path": old_path, "status": status, "added": added, "removed": removed,
            "omitted": omitted, "diff": "" if omitted else diff}


def _tree_diff(root, env, old, new):
    """What differs between two trees or commits, as Patch files."""
    # The setting keeps git from comparing the lines of files too big to show.
    out = _need(gitread.git(root, "-c", "core.bigFileThreshold=%d" % LARGE, "diff-tree", "-r", "-z", "--raw",
                            "-p", "-M", "-U3", "--no-color", "--no-ext-diff", "--no-textconv",
                            "--ignore-submodules", old, new, env=env, timeout=_left(), text=False))
    rows, rest = [], out
    while rest.startswith(b":"):
        head, _, rest = rest.partition(b"\0")
        path, _, rest = rest.partition(b"\0")
        letter, old_path = head.rsplit(b" ", 1)[1][:1].decode(), None
        if letter in "RC":
            old_path = path
            path, _, rest = rest.partition(b"\0")
        sides = [i.decode() for i in head.split(b" ")[2:4] if set(i) != set(b"0")]
        rows.append((letter, os.fsdecode(path), old_path and os.fsdecode(old_path), sides))
    # One NUL ends the list. After it, every line of a file's contents has a mark
    # before it, so this can only match git's own header lines.
    chunks = iter(re.split(rb"(?m)^diff --git ", rest[1:])[1:])
    files, partial, unread = [], [], []
    for letter, path, old_path, sides in rows:
        text, binary = b"", False
        for _ in range(2 if letter == "T" else 1):      # file to link: removed, then added
            chunk = next(chunks, b"")
            found = re.search(rb"(?m)^@@ ", chunk)
            text += chunk[found.start():] if found else b""
            binary = binary or not found and re.search(rb"(?m)^Binary files ", chunk) is not None
        # Git ends a hunk's header with an earlier line of the file, which can be
        # part of a key. Lines of contents never start with "@@".
        text = re.sub(rb"(?m)^(@@ [^@]*@@).*", rb"\1", text)
        status = {"A": "added", "D": "deleted", "R": "renamed", "C": "added"}.get(letter, "modified")
        omitted = "binary" if binary else None
        if is_secret(path) or old_path and is_secret(old_path):
            omitted = "secret"
        files.append(_entry(path, status, old_path if letter == "R" else None, omitted,
                            text.decode("utf-8", "replace")))
        if omitted == "binary":
            unread.append((files[-1], sides))
        elif files[-1]["diff"] and len(sides) == 2:
            partial.append((files[-1], sides))
    if unread:
        ids = [i for _, sides in unread for i in sides]
        sizes = _need(_feed(root, env, ["cat-file", "--batch-check=%(objectsize)"], ids, b"\n")).splitlines()
        big = {i for i, size in zip(ids, sizes) if size.isdigit() and int(size) > LARGE}
        for entry, sides in unread:
            if big.intersection(sides):
                entry["omitted"] = "large"
    if partial:
        # A diff can show the middle of a private key without the lines that give
        # it away, so the whole file is checked, before and after.
        ids = [i for _, sides in partial for i in sides]
        contents = _contents(_need(_feed(root, env, ["cat-file", "--batch"], ids, b"\n")))
        keys = {i for i, text in zip(ids, contents) if b"PRIVATE KEY" in text
                and has_secret(text.decode("utf-8", "replace"))}
        for entry, sides in partial:
            if keys.intersection(sides):
                entry.update({"omitted": "secret", "diff": ""})
    return files


def _contents(batch):
    """The objects in the output of `git cat-file --batch`, in order."""
    at = 0
    while at < len(batch):
        end = batch.index(b"\n", at)
        about = batch[at:end].split()
        if len(about) < 3:          # "<id> missing"
            yield b""
            at = end + 1
            continue
        size = int(about[2])
        yield batch[end + 1:end + 1 + size]
        at = end + size + 2


def _names(root, env, old, new):
    out = _need(gitread.git(root, "diff-tree", "-r", "-z", "--name-only", "--no-renames", old, new,
                            env=env, timeout=_left(), text=False))
    return {os.fsdecode(p) for p in out.split(b"\0") if p}


def _empty_tree(like):
    return "4b825dc642cb6eb9a060e54bf8d69288fbee4904" if len(like) == 40 else \
        "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9b939dd74decc5321"


def _moves(root, before, after):
    """[(old commit, new commit, git's words for it)] for each time HEAD moved."""
    empty = _empty_tree(after["tree"])
    moves = []
    if after["reflog"] > before["reflog"]:
        with open(os.path.join(git_folder(root), "logs", "HEAD"), "rb") as handle:
            handle.seek(before["reflog"])
            text = handle.read(after["reflog"] - before["reflog"]).decode("utf-8", "replace")
        for line in text.split("\n"):
            ids, _, message = line.partition("\t")
            if len(ids.split()) > 1:
                start, end = (empty if set(i) == {"0"} else i for i in ids.split()[:2])
                moves.append((start, end, message))
    return moves


def branches(before, after):
    """(branches the checkout was on between two snapshots, those committed to), in order."""
    seen, worked, committed = [before["branch"]], [], False
    for _, _, message in _moves(after["checkout"], before, after):
        left = re.match(r"checkout: moving from (\S+) to ", message)
        if left:
            name = None if re.fullmatch(r"[0-9a-f]{7,64}", left.group(1)) else left.group(1)
            seen.append(name)
            worked += [name] if committed else []
            committed = False
        else:
            committed = committed or message.startswith(("commit", "revert")) and not ARRIVED.match(message)
    seen.append(after["branch"])
    worked += [after["branch"]] if committed else []
    return [list(dict.fromkeys(filter(None, names))) for names in (seen, worked)]


def _arrivals(root, before, after):
    """[(old commit, new commit)] for each time HEAD moved to work made elsewhere."""
    old, new = before["head"], after["head"]
    if old == new and before["reflog"] == after["reflog"]:
        return []
    empty = _empty_tree(after["tree"])
    moves = _moves(root, before, after)
    if not moves or moves[0][0] != (old or empty) or moves[-1][1] != new:
        # No usable reflog. Commits older than the first snapshot can't be new work.
        if old == new or new is None:
            return []
        times = gitread.git(root, "log", "--format=%ct", new, *(["^" + old] if old else [])) or ""
        start = datetime.strptime(before["at"][:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()
        return [(old or empty, new)] if any(int(t) < start for t in times.split()) else []
    jumps, joined = [], False
    for start, end, message in moves:
        arrived = ARRIVED.match(message) is not None
        if message.startswith("reset"):
            # Stepping back over commits undoes work; it brings nothing in.
            arrived = gitread.git(root, "merge-base", "--is-ancestor", end, start) is None
        # A rebase is many moves; only where it began and ended matters.
        if arrived and joined:
            jumps[-1] = (jumps[-1][0], end)
        elif arrived:
            jumps.append((start, end))
        joined = arrived
    return [jump for jump in jumps if jump[0] != jump[1]]


def merge_files(first, then):
    """One list of Patch files from two made one after the other."""
    merged = {f["path"]: f for f in first}
    for new in then:
        old = merged.pop(new["old_path"] or new["path"], None)
        if old is None:
            merged[new["path"]] = new
            continue
        states = (old["status"], new["status"])
        if states == ("added", "deleted"):
            continue
        status = {("added", "added"): "added", ("added", "modified"): "added", ("added", "renamed"): "added",
                  ("deleted", "added"): "modified", ("renamed", "modified"): "renamed"}.get(states, states[1])
        # The same change can be seen twice, as when a worktree's file is copied over.
        diff = old["diff"] if new["diff"] in old["diff"] else \
            (old["diff"].rstrip("\n") + "\n" + new["diff"]).lstrip("\n")
        both = _entry(new["path"], status, omitted=new["omitted"] or old["omitted"], diff=diff,
                      old_path=(old["old_path"] or new["old_path"]) if status == "renamed" else None)
        if "credit" in new:
            both["credit"] = next(c for c in ("shared", "prompt", "agent")
                                  if c in (old["credit"], new["credit"]))
        merged[new["path"]] = both
    return list(merged.values())


def _touches(entry, paths):
    return entry["path"] in paths or entry["old_path"] in paths


def compare(store, before, after):
    """(Patch files, whether nothing is missing) for what was done between two
    snapshots of one checkout. `after` must have just been taken. The files have
    no credit yet. Work that only arrived, from a pull, checkout, merge or
    rebase, is left out."""
    _start_clock()
    try:
        files = _compare(store, before, after)
    except (Failed, OSError, subprocess.SubprocessError):
        return [], False
    return files, not any(f["omitted"] == "skipped" for f in files)


def _compare(store, before, after):
    root = after["checkout"]
    env = _objects(store, *(store.path("state", "snapshots", s["name"], "objects") for s in (after, before)))
    files = [] if before["tree"] == after["tree"] else _tree_diff(root, env, before["tree"], after["tree"])

    arrived = set()
    jumps = _arrivals(root, before, after)
    for jump in jumps:
        arrived |= _names(root, env, *jump)
    if arrived and before["head"]:
        # Git won't bring in a file that has uncommitted edits, except when
        # finishing a merge that was already on disk. Then disk is the truth.
        dirty = _names(root, env, before["head"], before["tree"])
        arrived -= dirty - _names(root, env, before["head"], jumps[0][0])
    if arrived:
        # These files matched HEAD whenever new work came in, so what was done
        # here is what changed between those moments.
        files = [f for f in files if not _touches(f, arrived)]
        starts = [before["tree"], *(new for _, new in jumps)]
        ends = [*(old for old, _ in jumps), after["tree"]]
        own = []
        for start, end in zip(starts, ends):
            own = merge_files(own, [f for f in _tree_diff(root, env, start, end) if _touches(f, arrived)])
        files += own
    merging = os.path.join(git_folder(root), "MERGE_HEAD")
    if files and after["head"] and os.path.exists(merging):
        with open(merging, encoding="ascii") as handle:
            theirs = handle.read().split()[0]
        same = _names(root, env, after["head"], theirs) - _names(root, env, theirs, after["tree"])
        files = [f for f in files if f["path"] not in same]

    # Files left out of the trees are compared by size and time instead.
    old, new = before["withheld"], after["withheld"]
    named = {*old, *new}
    existed = {f["old_path"] or f["path"] for f in files if f["status"] != "added"}
    kept = []
    for entry in files:
        if entry["path"] in named or entry["old_path"] in named:
            if entry["old_path"] and entry["path"] not in named:
                kept.append({**entry, "old_path": None, "status": "added"})
            continue
        # Still on disk but no longer listed means it is now ignored, not deleted.
        if entry["status"] == "deleted" and _stamp(_lstat(root, entry["path"])):
            continue
        kept.append(entry)
    for path in sorted(named):
        mark = new[path]["stamp"] if path in new else _stamp(_lstat(root, path))
        was = old[path]["stamp"] if path in old else before["stamps"].get(path)
        if was and mark == was or path in arrived and path not in new:
            continue
        status = "deleted" if mark is None else \
            "modified" if path in old or path in existed or new[path]["tracked"] else "added"
        kept.append(_entry(path, status, omitted=(new.get(path) or old[path])["why"]))
    for entry in kept:          # a name that isn't valid text can't be saved as it is
        for key in ("path", "old_path"):
            if entry[key]:
                entry[key] = os.fsencode(entry[key]).decode("utf-8", "replace")
    return sorted(kept, key=lambda f: f["path"])
