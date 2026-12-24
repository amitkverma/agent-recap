"""Turn one branch's commits and recordings into the file the page reads."""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import gitread
import writing
from gitread import git
from linker import branches_of, link, seconds
from snapshot import is_secret
from store import find_repo, hide_secrets, safe_id, write_private

MAIN_DAYS = 30                          # how far back the main branch's own page goes
LARGE_LINES, LARGE_CHARS = 2000, 200_000    # one file's diff in one commit
COMMIT_CHARS = 500_000                  # all the diffs of one commit or Turn
PAGE_BYTES = 19_000_000                 # the whole file, so that a browser can still load it
MANY_PATHS = 500                        # more than this may not fit on a command line
HIDDEN_TURN_FIELDS = ("branches", "checkout", "head_before", "head_after")

# Settings in a user's git config must not change what the parser reads.
PLAIN_DIFF = ("-M", "-U3", "--no-color", "--no-ext-diff", "--no-textconv", "--no-relative",
              "--submodule=short", "--src-prefix=a/", "--dst-prefix=b/")
MARK = "\x01"       # starts a commit; every line of a diff starts with something else


def build(store, cwd, branch=None):
    """Write the page data for `branch` (default: the current one). Returns its path."""
    cwd = find_repo(cwd)[0]         # git reads paths from the folder it runs in
    with store.lock():              # so that no deletion is half done
        deletions = store.deletions()
    sessions = store.sessions()
    recorded = recorded_turns(sessions)
    view = _View(cwd, branch, [turn for _, turn in recorded])
    patches = {turn["id"]: store.patch(turn["id"]) for turn in view.turns}
    if (view.gone or view.landed) and not view.commits:
        view.commits = _find_landed(cwd, view, patches)

    last = max((seconds(c["committed"]) for c in view.commits), default=0)
    paths = {p for c in view.commits for f in c["files"] for p in (f["path"], f["old_path"])}
    own, others = {turn["id"] for turn in view.turns}, []
    for _, turn in recorded:
        if turn["id"] not in own and seconds(turn.get("started_at")) <= last:
            patch = store.patch(turn["id"])
            if any(f["path"] in paths or f.get("old_path") in paths for f in patch["files"]):
                patches[turn["id"]] = patch
                others.append(turn)
    session_of = {turn["id"]: session["id"] for session, turn in recorded}
    links = link([{**turn, "session": session_of[turn["id"]]} for turn in view.turns + others],
                 patches, view.commits, view.name)
    shown = own | {turn["id"] for turn in others if links[turn["id"]]["commits"]}

    _fill_gaps(store, [s for s in sessions if any(t["id"] in shown for t in s["turns"])])
    turns = [_page_turn(session, turn, patches[turn["id"]], links[turn["id"]])
             for session, turn in recorded if turn["id"] in shown]
    for number, turn in enumerate(turns, 1):
        turn["number"] = number

    commits = [_page_commit(c, [t["id"] for t in turns if c["hash"] in t["commits"]])
               for c in view.commits]
    outside = [{"from": c.get("from"), "to": c.get("to"), "files": c["files"]}
               for c in store.outside() if view.name and c.get("branch") == view.name
               and seconds(c.get("to")) >= view.since]
    times = [c["at"] for c in commits] + [
        t for turn in turns for t in (turn["started_at"], turn["ended_at"]) if t]
    with store.lock():
        text = writing.stored(store, view.label)
    data = {
        "version": 2,
        "generated_at": _utc(datetime.now(timezone.utc)),
        "repo": {"name": store.name},
        "branch": {"name": view.label, "base": view.base,
                   "owner": _owner(cwd, view.commits, view.recorded),
                   "recorded": view.recorded or bool(turns),
                   "recovered": any(turn["source"] == "recovered" for turn in turns),
                   "since": _utc(datetime.fromtimestamp(view.since, timezone.utc)) if view.since else None,
                   "started_at": min(times, key=seconds, default=None),
                   "ended_at": max(times, key=seconds, default=None)},
        **writing.for_page(text, turns),
        "commits": commits, "turns": turns, "outside": outside,
    }
    path = store.path("page", safe_id(view.label) + ".json")
    shown = _fit(hide_secrets(data))
    with store.lock():
        if store.deletions() != deletions:      # what was read above may be gone
            raise SystemExit("Recordings were deleted just now. Run this again.")
        write_private(path, shown)
    return path


def page_name(cwd, branch=None):
    """The name `build` gives the page for `branch`, without building it."""
    cwd = find_repo(cwd)[0]
    name = branch or gitread.current_branch(cwd)
    return _own_name(cwd, name) if name else _detached(gitread.head(cwd))


# which commits and Turns ----------------------------------------------

class _View:
    """What the page is about: a branch, its commits and its own Turns."""

    def __init__(self, cwd, branch, turns):
        current = gitread.current_branch(cwd)
        self.name = branch or current
        self.label = self.name
        self.since = 0              # the start of the period shown, or 0 for all of it
        self.landed = False         # nothing on it is missing from the base
        self.gone = False           # recorded, but git no longer has the branch
        self.commits = []
        self.tip = None
        main = gitread.main_branch(cwd)
        tip = _tip(cwd, self.name) if self.name else gitread.head(cwd)
        if tip and self.name:
            self.name = self.label = _own_name(cwd, self.name)
        self.turns = [t for t in turns if self.name and self.name in branches_of(t)]
        self.recorded = bool(self.turns)
        if self.name and not tip and self.name != current:
            if not self.turns:
                raise SystemExit('No branch called "%s" in this repo.' % self.name)
            self.gone = True

        on_main = bool(self.name and main and self.name in (main, main.partition("/")[2]))
        self.base = None if on_main else main
        # A local main can be ahead of the remote one. Its commits are not the branch's.
        local = (main or "").partition("/")[2]
        self.bases = [ref for ref in (main, local) if ref and _tip(cwd, ref)] if self.base else []

        if self.gone:
            self.tip = next((t["head_after"] for t in reversed(self.turns) if t.get("head_after")
                             and _commit(cwd, t["head_after"])), None)
            for ref in self.bases if self.tip else ():
                merge = _merge_of(cwd, self.tip, ref)
                if merge:       # the merge also brought in what came after the last Turn
                    self.commits = [c for c in _log(cwd, merge, "^%s^1" % merge) if c["hash"] != merge]
                    break
        elif tip and self.base:
            self.commits = _log(cwd, tip, *["^" + _tip(cwd, ref) for ref in self.bases])
            if not self.commits:
                self.landed = True
                self.commits = _landed_commits(cwd, self.name, tip, self.bases)
        elif tip:
            # The main branch, or a repo where no main branch can be found.
            start = datetime.now(timezone.utc) - timedelta(days=MAIN_DAYS)
            self.since = int(start.timestamp())
            self.commits = _log(cwd, tip, "--first-parent", "--no-merges", "--since=%d" % self.since)
            self.turns = [t for t in self.turns if (
                seconds(t.get("started_at")) or seconds(t.get("ended_at"))) >= self.since]

        if not self.name:
            self.label = _detached(tip)
            known = {c["hash"] for c in self.commits} | {tip}
            self.turns = [t for t in turns if not t.get("branch") and t.get("head_after") in known]
            self.recorded = bool(self.turns)


def _own_name(cwd, name):
    """`name`, or "x" when it was given as "origin/x"."""
    remote = not _ref(cwd, "refs/heads/" + name) and _ref(cwd, "refs/remotes/" + name)
    return name.partition("/")[2] if remote else name


def _detached(tip):
    return "%s (detached)" % (tip or "")[:7]


def _commit(cwd, revision):
    return (git(cwd, "rev-parse", "--verify", "--quiet", revision + "^{commit}") or "").strip() or None


def _ref(cwd, name):
    """The commit a ref points at. Unlike `_commit`, takes no "~1" or "@{0}"."""
    return _commit(cwd, name) if git(cwd, "show-ref", "--verify", "--quiet", name) is not None else None


def _tip(cwd, name):
    for prefix in ("refs/heads/", "refs/remotes/", "refs/remotes/origin/"):
        if prefix != "refs/heads/" and name.rpartition("/")[2] == "HEAD":
            continue                # names the remote's main branch, not a branch
        found = _ref(cwd, prefix + name)
        if found:
            return found
    return None


def _merge_of(cwd, tip, base):
    """The merge commit that brought `tip` into `base`, or None if there is none."""
    line = set((git(cwd, "rev-list", "--first-parent", base, "--") or "").split())
    if tip in line:
        return None
    after = git(cwd, "rev-list", "--ancestry-path", "--merges", "--topo-order", "--reverse",
                base, "^" + tip, "--") or ""
    return next((commit for commit in after.split() if commit in line), None)


def _landed_commits(cwd, name, tip, bases):
    """The commits of a branch that is already in the base, if git still shows where it began."""
    for ref in bases:
        merge = _merge_of(cwd, tip, ref)
        if merge:
            return _log(cwd, tip, "^%s^1" % merge)
    # Fast-forwarded, or nothing committed yet. Only the branch's own reflog can tell.
    entries = git(cwd, "log", "-g", "--format=%H %gs", "refs/heads/%s" % name, "--") if name else None
    start = None
    for entry in (entries or "").splitlines():
        commit, _, action = entry.partition(" ")
        onto = re.search(r"\(finish\).* onto ([0-9a-f]{7,})$", action)
        if onto or action.startswith("branch: ") or any(
                action in ("merge %s: Fast-forward" % ref, "reset: moving to %s" % ref) for ref in bases):
            start = onto.group(1) if onto else commit
            break
    if start is None or git(cwd, "merge-base", "--is-ancestor", start, tip) is None:
        return []
    return _log(cwd, tip, "^" + start, "--first-parent")


def _find_landed(cwd, view, patches):
    """Commits in the base that hold the branch's recorded lines, as after a squash.

    With no trace there, a deleted branch falls back to its last recorded commit,
    which git keeps for a while."""
    paths = sorted({p for patch in patches.values() for f in patch["files"]
                    for p in (f["path"], f.get("old_path")) if p})
    if view.base and paths:
        since = "--since=%d" % min(seconds(t.get("started_at")) for t in view.turns)
        few = len(paths) <= MANY_PATHS
        found = _log(cwd, *[_tip(cwd, ref) for ref in view.bases], "--no-merges", since,
                     paths=paths if few else ())
        links = link(view.turns, patches, found)
        landed = {commit for one in links.values() for commit in one["commits"]}
        if landed and not few:
            return [c for c in found if c["hash"] in landed]
        hashes = [c["hash"] for c in found if c["hash"] in landed]
        if hashes:          # read again, because `paths` hid their other files
            return _log(cwd, *hashes, "--no-walk=unsorted", reverse=False)
    if view.gone and view.tip:
        return _log(cwd, view.tip, *["^" + _tip(cwd, ref) for ref in view.bases]) if view.bases else []
    return []


# reading commits ------------------------------------------------------

def _log(cwd, *what, paths=(), reverse=True):
    """The commits `what` selects, oldest first, with their files and full diffs."""
    order = ["--topo-order", "--reverse"] if reverse else []
    scope = ["--encoding=UTF-8", "--no-show-signature", *order, *what, "--", *paths]
    literal = {"GIT_LITERAL_PATHSPECS": "1"}
    about = git(cwd, "log", "-z", "--format=%H%x00%P%x00%an%x00%aI%x00%cI%x00%s%x00%b", *scope,
                env=literal, timeout=120)
    diffs = git(cwd, "-c", "log.showRoot=true", "-c", "diff.suppressBlankEmpty=false", "log",
                "--format=%x01%H", "--cc", "-p", *PLAIN_DIFF, *scope, env=literal, timeout=120)
    if about is None or diffs is None:
        raise SystemExit("git could not read this branch's commits.")
    files = {}
    for part in ("\n" + diffs).split("\n" + MARK)[1:]:
        commit, _, text = part.partition("\n")
        files[commit] = _files(text)
    fields = about.split("\0")
    commits = []
    for at in range(0, len(fields) - 6, 7):
        commit, parents, author, authored, committed, title, body = fields[at:at + 7]
        commits.append({
            "hash": commit, "short": commit[:7], "title": hide_secrets(title),
            "body": hide_secrets(body.strip()), "author": author,
            "at": _utc(datetime.fromtimestamp(seconds(authored), timezone.utc)),
            "committed": _utc(datetime.fromtimestamp(seconds(committed), timezone.utc)),
            "merge": " " in parents, "files": files.get(commit, [])})
    return commits


def _files(text):
    """The files in git's diff output. Secrets are hidden here, as they are in saved
    patches, so that lines holding one still match."""
    files, header, body = [], [], []

    def close():
        if header:
            file = _file(header, body)
            if file:
                files.append(file)

    for line in text.split("\n"):
        if line.startswith(("diff --git ", "diff --cc ")):
            close()
            header, body = [line], []
        elif line.startswith("@@"):
            # After the numbers git repeats a line from above, which may be part of a key.
            body.append(re.match(r"@+[^@]*@+", line).group())
        elif body:
            if line:
                body.append(line)
        elif header:
            header.append(line)
    close()
    return files


def _file(header, body):
    merged = header[0].startswith("diff --cc ")
    old, new, status, omitted = None, None, "modified", None
    for line in header[1:]:
        if line.startswith("rename from "):
            old, status = _path(line[12:]), "renamed"
        elif line.startswith("rename to "):
            new = _path(line[10:])
        elif line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("Binary files "):
            omitted = "binary"
    if merged:
        new = _path(header[0][10:])
        body = _resolved(body)
        if not body and not omitted:
            return None             # the merge took this file from its parents
    elif new is None:
        # Both names are the same here, so each is half of "a/x b/x".
        names = header[0][11:]
        new = _path(names[:len(names) // 2])[2:]
    return {"path": new, "old_path": old, "status": status,
            "added": sum(line.startswith("+") for line in body),
            "removed": sum(line.startswith("-") for line in body),
            "omitted": omitted, "diff": hide_secrets("\n".join(body))}


def _path(name):
    """A path as git prints it, which is quoted if it holds a quote or control character."""
    if not name.startswith('"'):
        return name
    plain = {"a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r"}
    return re.sub(r"\\([0-7]{3}|.)", lambda m: chr(int(m.group(1), 8)) if len(m.group(1)) == 3
                  else plain.get(m.group(1), m.group(1)), name[1:-1])


def _resolved(body):
    """A merge's diff against all parents as an ordinary one, keeping only the lines
    the merge itself wrote or dropped. What it took from a parent becomes context."""
    hunks, parents = [], 2
    for line in body:
        if line.startswith("@@"):
            parents = len(line) - len(line.lstrip("@")) - 1
            starts = re.findall(r"[-+](\d+)", line.split("@" * (parents + 1))[1])
            hunks.append([starts[0], starts[-1], []])
        elif not line.startswith("\\"):
            signs, text = set(line[:parents]), line[parents:]
            if signs == {"+"} or signs == {"-"}:
                hunks[-1][2].append(signs.pop() + text)
            elif "-" not in signs:
                hunks[-1][2].append(" " + text)
    lines = []
    for old, new, kept in hunks:
        if any(line[0] != " " for line in kept):
            lines.append("@@ -%s,%d +%s,%d @@" % (old, sum(k[0] != "+" for k in kept),
                                                  new, sum(k[0] != "-" for k in kept)))
            lines += kept
    return lines


# recordings -----------------------------------------------------------

def recorded_turns(sessions):
    """Every (Session, Turn), oldest first. A live copy of a Turn beats a recovered one."""
    found = {}
    for session in sorted(sessions, key=lambda s: s.get("source") == "live"):
        for turn in session.get("turns") or ():
            if turn["id"] not in found or turn.get("source") != "recovered":
                found[turn["id"]] = (session, turn)
    return sorted(found.values(), key=lambda pair: seconds(pair[1].get("started_at")))


def _fill_gaps(store, sessions):
    try:
        import transcripts
        transcripts.fill_gaps(store, sessions)
    except Exception as fault:      # model and token counts are extras
        if os.environ.get("AGENT_RECAP_DEBUG"):
            print("Could not read the transcripts: %r" % fault, file=sys.stderr)


# shaping --------------------------------------------------------------

def _page_turn(session, turn, patch, links):
    shown = {key: value for key, value in turn.items() if key not in HIDDEN_TURN_FIELDS}
    ended = turn.get("ended_at") if seconds(turn.get("ended_at")) else None
    started = next((t for t in (turn.get("started_at"), ended, session.get("started_at")) if seconds(t)), None)
    return {**shown, "started_at": started, "ended_at": ended, "session": session["id"], "source": turn.get("source", session.get("source", "live")),
            "files": patch["files"], **links}


def _page_commit(commit, turns):
    files = []
    for file in commit["files"]:
        omitted = file["omitted"]
        if is_secret(file["path"]) or (file["old_path"] and is_secret(file["old_path"])):
            omitted = "secret"
        elif file["diff"].count("\n") >= LARGE_LINES or len(file["diff"]) > LARGE_CHARS:
            omitted = "large"
        files.append({**file, "omitted": omitted, "diff": "" if omitted else file["diff"]})
    shown = {key: value for key, value in commit.items() if key != "committed"}
    return {**shown, "cut": False, "added": sum(f["added"] for f in files),
            "removed": sum(f["removed"] for f in files), "files": files, "turns": turns}


def _fit(data):
    """`data` as JSON, leaving out the diffs of whatever is too big to show."""
    holders = data["commits"] + data["turns"] + data["outside"]
    size = {id(h): sum(len(f["diff"]) for f in h["files"]) for h in holders}
    holders.sort(key=lambda h: size[id(h)], reverse=True)
    while holders and size[id(holders[0])] > COMMIT_CHARS:
        _cut(holders.pop(0))
    text = json.dumps(data, ensure_ascii=False)
    over = len(text.encode("utf-8", "replace")) - PAGE_BYTES
    if over > 0:
        for holder in holders:
            if over <= 0:
                break
            over -= size[id(holder)]
            _cut(holder)
        text = json.dumps(data, ensure_ascii=False)
    return text


def _cut(holder):
    for file in holder["files"]:
        file.update(diff="", omitted=file["omitted"] or "large")
    if "cut" in holder:             # only a commit says so; elsewhere the files do
        holder["cut"] = True


def _owner(cwd, commits, recorded):
    if recorded:
        name = (git(cwd, "config", "user.name") or "").strip()
        if name:
            return name
    authors = [c["author"] for c in commits if not c["merge"]]
    return max(sorted(set(authors)), key=authors.count, default=None)


def _utc(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")
