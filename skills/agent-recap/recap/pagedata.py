"""Turn one branch's commits and recordings into the file the page reads."""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import documents
import gitread
import sharing
import writing
from gitread import git
from history import History, main_line, split_line
from linker import branches_of, link, seconds, work_files
from snapshot import is_secret
from store import find_repo, hide_secrets, write_private

MAIN_DAYS = 30                          # how far back the main branch's own page goes
LARGE_LINES, LARGE_CHARS = 2000, 200_000    # one file's diff in one commit
COMMIT_CHARS = 500_000                  # all the diffs of one commit or Turn
PAGE_BYTES = 19_000_000                 # the whole file, so that a browser can still load it
MANY_PATHS = 500                        # more than this may not fit on a command line
HIDDEN_TURN_FIELDS = ("branches", "checkout", "head_before", "head_after")

# Settings in a user's git config must not change what the parser reads.
PLAIN_DIFF = ("-M", "-U3", "--no-color", "--no-ext-diff", "--no-textconv", "--no-relative",
              "--submodule=short", "--src-prefix=a/", "--dst-prefix=b/")
MERGED_ID = re.compile(r"(.+)~([0-9a-f]{12})", re.S)
LITERAL = {"GIT_LITERAL_PATHSPECS": "1"}
NAMED = ["--no-walk=unsorted", "--stdin"]
MOST_TRIES = 40     # git calls to find which commits can't be read
MARK = "\x01"       # starts a commit; every line of a diff starts with something else


class NoBranch(SystemExit):
    """Asked for a branch that neither git nor the recordings know."""

    def __init__(self, name):
        shown = gitread.CONTROL.sub(" ", hide_secrets(name))
        super().__init__('No branch called "%s" in this repo.' % (shown if len(shown) <= 200 else shown[:200] + "..."))


def build(store, cwd, branch=None):
    """Write the page data for `branch`, a branch ID (default: the current one).
    Returns its path.

    An ID is a branch's name, or NAME~HASH for one merge of a branch whose name has
    gone or was used again. "~" can't occur in a branch name."""
    cwd = find_repo(cwd)[0]         # git reads paths from the folder it runs in
    with store.lock():              # so that no deletion is half done
        deletions = store.deletions()
    sessions = store.sessions()
    recorded = recorded_turns(sessions)
    view = _View(cwd, branch, [turn for _, turn in recorded], store)
    patches = {turn["id"]: store.patch(turn["id"]) for turn in view.turns}

    last = max((seconds(c["committed"]) for c in view.commits), default=0)
    paths = {p for c in view.commits for f in c["files"] for p in (f["path"], f["old_path"])}
    own, others = {turn["id"] for turn in view.turns}, []
    for _, turn in recorded:
        if turn["id"] not in own and seconds(turn.get("started_at")) <= last:
            patch = store.patch(turn["id"])
            if any(f["path"] in paths or f.get("old_path") in paths for f in work_files(patch["files"])):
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
               and seconds(c.get("to")) >= view.since and view.holds(seconds(c.get("from")))]
    times = [c["at"] for c in commits] + [
        t for turn in turns for t in (turn["started_at"], turn["ended_at"]) if t]
    with store.lock():
        text = writing.stored(store, view.label)
    page = writing.for_page(text, turns)
    used = bool(view.shared) and page["writing"]["state"] == "none"
    if used:
        page = {**page, **sharing.for_page(view.shared, view.commits),
                "writing": {**page["writing"], "state": "shared"}}
        times = times or [t for t in (view.shared.text["started_at"], view.shared.text["ended_at"]) if t]
    data = {
        "version": 2,
        "generated_at": _utc(datetime.now(timezone.utc)),
        "repo": {"name": store.name},
        "branch": {"id": view.label, "name": view.name or view.label, "base": view.base,
                   "owner": view.shared.by if view.shared and not view.commits and not view.recorded and view.base
                   else _owner(cwd, view.commits, view.recorded),
                   "shared": sharing.about(view.shared, used),
                   "recorded": view.recorded or bool(turns),
                   "recovered": any(turn["source"] == "recovered" for turn in turns),
                   "since": _utc(datetime.fromtimestamp(view.since, timezone.utc)) if view.since else None,
                   "started_at": min(times, key=seconds, default=None),
                   "ended_at": max(times, key=seconds, default=None)},
        **page,
        "documents": documents.find(cwd, view.name, view.commits, view.turns, patches, [turn for _, turn in recorded]),
        "commits": commits, "turns": turns, "outside": outside,
    }
    path = store.path("page", writing.file_name(view.label) + ".json")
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
    if not name:
        return _detached(gitread.head(cwd))
    return name if MERGED_ID.fullmatch(name) else _own_name(cwd, name)


def check(store, cwd, branch):
    """The ID of the page for `branch`. Raises NoBranch if there is nothing to show."""
    cwd = find_repo(cwd)[0]
    if MERGED_ID.fullmatch(branch):
        find_merge(store, cwd, branch)
        return branch
    name = _own_name(cwd, branch)
    if not gitread.tip(cwd, branch) and branch != gitread.current_branch(cwd) and not any(
            name in branches_of(turn) for _, turn in recorded_turns(store.sessions())) and not _shared(cwd, name):
        raise NoBranch(branch)
    return name


def _shared(cwd, name, tip=None):
    """The shared file about a branch, wherever it is."""
    main = gitread.main_branch(cwd)
    return sharing.read(cwd, {name}, {name: tip}, [gitread.tip(cwd, ref) for ref in gitread.main_refs(cwd, main)],
                        gitread.current_branch(cwd)).get(name)


def on_main(cwd, name):
    main = gitread.main_branch(cwd)
    return bool(name and main and name in (main, gitread.main_name(main)))


def find_merge(store, cwd, branch):
    """(history, name, Merge) for an ID like NAME~HASH. Raises NoBranch if that merge
    didn't bring in a branch called NAME."""
    name, start = MERGED_ID.fullmatch(branch).groups()
    history = History(cwd, [turn for _, turn in recorded_turns(store.sessions())], store.patch, search,
                      only=name, merge=start)
    use = next((use for use in history.merges.get(name, ()) if use.commit.hash.startswith(start)), None)
    if not use:
        raise NoBranch(branch)
    return history, name, use


# which commits and Turns ----------------------------------------------

class _View:
    """What the page is about: a branch, its commits and its own Turns."""

    def __init__(self, cwd, branch, turns, store):
        current = gitread.current_branch(cwd)
        self.name = branch or current
        self.label = self.name
        self.since = 0              # the start of the period shown, or 0 for all of it
        self.window = None          # (after, until): the times it is about, for NAME~HASH
        self.commits, self.shared = [], None
        main = self.base = gitread.main_branch(cwd)
        if branch and MERGED_ID.fullmatch(branch):
            history, self.name, use = find_merge(store, cwd, branch)
            self.window = history.window(self.name, use)
            self.turns = history.turns_in(self.name, use)
            self.recorded = bool(self.turns)
            self.commits = _log(cwd, use.parent, "^%s^1" % use.commit.hash)
            self.shared = history.shared_with(self.name, use)
            return
        tip = gitread.tip(cwd, self.name) if self.name else gitread.head(cwd)
        if tip and self.name:
            self.name = self.label = _own_name(cwd, self.name)
        self.turns = [t for t in turns if self.name and self.name in branches_of(t)]
        self.recorded = bool(self.turns)
        if self.name and not tip and self.name != current and not self.turns \
                and not (main and _shared(cwd, self.name)):
            raise NoBranch(self.name)

        is_main = on_main(cwd, self.name)
        if is_main or not main:
            self.base = None
            if tip:
                self._recent(cwd, main, tip, is_main)
                self.shared = _shared(cwd, self.name, tip) if self.name else None
        elif self.name:
            self._judged(cwd, turns, store)
        elif tip:
            self.commits = _log(cwd, tip, *["^" + gitread.tip(cwd, ref) for ref in gitread.main_refs(cwd, main)])

        if not self.name:
            self.label = _detached(tip)
            known = {c["hash"] for c in self.commits} | {tip}
            self.turns = [t for t in turns if not t.get("branch") and t.get("head_after") in known]
            self.recorded = bool(self.turns)

    def _recent(self, cwd, main, tip, is_main):
        """The main branch, or a repo where no main branch can be found."""
        start = datetime.now(timezone.utc) - timedelta(days=MAIN_DAYS)
        self.since = int(start.timestamp())
        tips = [gitread.tip(cwd, ref) for ref in gitread.main_refs(cwd, main)] if is_main else [tip]
        line = split_line(main_line(cwd, tips, gitread.main_name(main)), tips, self.since)[0]
        self.commits = _log(cwd, hashes=[c.hash for c in line if c.at >= self.since and len(c.parents) < 2])
        self.turns = [t for t in self.turns if (
            seconds(t.get("started_at")) or seconds(t.get("ended_at"))) >= self.since]

    def _judged(self, cwd, turns, store):
        """Any other branch: its own commits, or those it had when it landed."""
        history = History(cwd, turns, store.patch, search, only=self.name)
        fate = history.judge(self.name)
        looked = history.may_have_landed(self.name, fate) if not (fate.exists and fate.commits) else ()
        landed = search(history, [(self.name, looked, _first(looked))]).get(self.name) if looked else None
        self.shared = history.shared_by(self.name, fate)
        if not landed and fate.status != "merged" and not (fate.exists and (fate.commits or self.recorded)):
            found = [c for c in history.shared_landing(self.name, self.shared) if c]
            landed = found and [sorted({c["hash"]: c for c in found}.values(), key=lambda c: seconds(c["committed"]))]
        if landed:                  # read again, because the search saw only the recorded files
            self.commits = _log(cwd, hashes=[c["hash"] for c in landed[0]])
        elif fate.what:
            self.commits = _log(cwd, *fate.what)
        # Text written before the name was used again stays, and so do the Turns it is about.
        with store.lock():
            text = writing.stored(store, self.name)
        kept = {t["id"] for t in fate.turns} | set(text["covers"] if text else ())
        self.turns = [t for t in self.turns if t["id"] in kept]

    def holds(self, at):
        return not self.window or self.window[0] < at <= self.window[1]


def _first(turns):
    return min((seconds(t.get("started_at")) for t in turns), default=0)


def _own_name(cwd, name):
    """`name`, or "x" when it was given as "origin/x"."""
    remote = name.startswith("origin/") and not gitread.ref(cwd, "refs/heads/" + name) \
        and gitread.ref(cwd, "refs/remotes/" + name)
    return name[len("origin/"):] if remote else name


def _detached(tip):
    return "%s (detached)" % (tip or "")[:7]


def search(history, members):
    """{name: (commits on the main branch that hold its recorded lines, oldest first, the
    links)}. `members` is [(name, its Turns, since when)]. Reads many branches at once.
    One that can't be read is left out, and so is not known to have landed."""
    wanted, groups, found = [], [], {}
    for name, turns, since in members:
        try:
            patches = {turn["id"]: history.patch_of(turn["id"]) for turn in turns}
            paths = {p for patch in patches.values() for f in work_files(patch["files"])
                     for p in (f["path"], f.get("old_path")) if p}
        except Exception as fault:
            debug(name, fault)
            continue
        if paths:
            wanted.append((name, turns, patches, paths, since))
    for one in wanted:
        if groups and len(groups[-1][0] | one[3]) <= MANY_PATHS:
            groups[-1] = (groups[-1][0] | one[3], groups[-1][1] + [one])
        else:
            groups.append((one[3], [one]))
    while groups:
        paths, some = groups.pop()
        try:
            commits = _log(history.cwd, *history.limits(min(one[4] for one in some)), "--no-merges",
                           paths=sorted(paths) if len(paths) <= MANY_PATHS else (), whole=True)
        except (Exception, SystemExit) as fault:
            debug(some[0][0], fault)
            groups += [(one[3], [one]) for one in some] if len(some) > 1 else []
            continue
        for name, turns, patches, own, since in some:
            try:
                near = [c for c in commits if seconds(c["committed"]) >= since and any(
                    f["path"] in own or f["old_path"] in own for f in c["files"])]
                links = link(turns, patches, near)
            except Exception as fault:
                debug(name, fault)
                continue
            hashes = {commit for one in links.values() for commit in one["commits"]}
            if hashes:
                found[name] = ([c for c in near if c["hash"] in hashes], links)
    return found


def debug(name, fault):
    if os.environ.get("AGENT_RECAP_DEBUG"):
        print("Could not read all of branch %s: %r" % (name, fault), file=sys.stderr)


# reading commits ------------------------------------------------------

def _log(cwd, *what, paths=(), hashes=None, whole=False):
    """The commits `what` selects, oldest first, with their files and full diffs, or those
    in `hashes`, in that order. Diffs that can't be read leave only the files' names, or
    with `whole` raise."""
    if hashes is not None and not hashes:
        return []
    scope = ["--topo-order", "--reverse", *what, "--", *paths] if hashes is None else ["--no-walk=unsorted", "--stdin"]
    about = git(cwd, "log", "-z", "--encoding=UTF-8", "--no-show-signature",
                "--format=%H%x00%P%x00%an%x00%aI%x00%cI%x00%s%x00%b", *scope, lines=hashes,
                env=LITERAL, timeout=120)
    files = _diffs(cwd, scope, hashes) if about is not None else None
    if about is None or files is None and whole:
        raise SystemExit("git could not read this branch's commits.")
    fields = about.split("\0")
    if files is None:
        files = _diffs_apart(cwd, [fields[at] for at in range(0, len(fields) - 6, 7)])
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


def _diffs(cwd, scope, hashes):
    """{commit: its files}, or None if git can't read some of them."""
    diffs = git(cwd, "-c", "log.showRoot=true", "-c", "diff.suppressBlankEmpty=false", "log",
                "--encoding=UTF-8", "--no-show-signature", "--format=%x01%H", "--cc", "-p", *PLAIN_DIFF, *scope,
                lines=hashes, env=LITERAL, timeout=120)
    if diffs is None:
        return None
    files = {}
    for part in ("\n" + diffs).split("\n" + MARK)[1:]:
        commit, _, text = part.partition("\n")
        files[commit] = _files(text)
    return files


def _diffs_apart(cwd, hashes):
    """Like `_diffs`, when a damaged object or a partial clone lacks some: halves the list
    until the unreadable commits stand alone, and gives only the names of their files."""
    found, waiting, tries = {}, [hashes], MOST_TRIES
    while waiting:
        some = waiting.pop()
        files = _diffs(cwd, NAMED, some) if tries > 0 else None
        tries -= 1
        if files is None and tries > 0 and len(some) > 1:
            waiting += [some[:len(some) // 2], some[len(some) // 2:]]
            continue
        if files is None:
            files = {}
            listed = git(cwd, "-c", "log.showRoot=true", "log", "--no-show-signature", "--format=%x01%H",
                         "--name-status", "--no-renames", "--no-relative", *NAMED, lines=some) or ""
            for part in ("\n" + listed).split("\n" + MARK)[1:]:
                commit, _, text = part.partition("\n")
                rows = [row.split("\t", 1) for row in text.split("\n") if "\t" in row]
                files[commit] = [{"path": _path(name), "old_path": None, "added": 0, "removed": 0, "diff": "",
                                  "status": {"A": "added", "D": "deleted"}.get(kind, "modified"),
                                  "omitted": "missing"} for kind, name in rows]
        found.update(files)
    return found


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
