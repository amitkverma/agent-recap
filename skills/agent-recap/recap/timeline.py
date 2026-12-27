"""The repo page's data: the main branch, and every branch active in a period.

Git is asked a few questions about many branches at once, because a busy repo has
over a thousand. Only recorded branches get closer looks, such as the search for a
squash. `history` decides which work belongs to which branch.
"""

import json
import os
import re
import time
from collections import Counter
from datetime import datetime, timezone

import gitread
import pagedata
import sharing
import writing
from gitread import git
from history import History, began
from linker import branches_of, seconds, work_files
from pagedata import debug
from store import EMAIL, find_repo, hide_secrets, public, write_private

DAY = 24 * 60 * 60
QUIET = 7 * DAY
DRAWN = 12                      # branches on the timeline; the rest are only listed
COMMITS, POINTS, RELEASES = 500, 500, 50
SQUASHED = 0.9                  # of a branch's changed lines, for it to count as landed

# A pull puts the address or folder it pulled from in the merge's title.
PULLED_FROM = re.compile(r"^(Merge (?:remote-tracking )?branch(?:es)? '.*?') of .*?(?= into \S+$|$)")


def write(store, cwd, days=30):
    """Write the data into the store and return the path."""
    with store.lock():
        deletions = store.deletions()
    data = build(store, cwd, days)
    path = store.path("page", "overview", "repo.json")      # no branch's page can have this name
    with store.lock():
        if store.deletions() != deletions:
            raise SystemExit("Recordings were deleted just now. Run this again.")
        write_private(path, json.dumps(data, ensure_ascii=False))
    return path


def build(store, cwd, days=30):
    return hide_secrets(_Timeline(store, find_repo(cwd)[0], days).data())


class _Timeline:
    def __init__(self, store, cwd, days):
        self.store, self.cwd, self.days = store, cwd, days
        turns = [turn for _, turn in pagedata.recorded_turns(store.sessions())]
        since = max(0, int(time.time()) - days * DAY)
        self.history = History(cwd, turns, store.patch, pagedata.search, since)
        self.now, self.since, self.main = self.history.now, since, self.history.main
        self.recorded = self.history.recorded
        self.started = {t["id"]: _iso(min(began(t), self.now)) for t in turns if began(t)}     # in the page's order
        self.me = self._me()

    def data(self):
        entries = self._entries()
        order = sorted(entries, key=lambda e: (
            not e["current"], not e["recorded"], not e["shared"], not e["mine"], -_last(e), e["id"]))
        for at, entry in enumerate(order):
            entry["drawn"] = at < DRAWN
        shown = {entry["name"] for entry in order}
        landed = {}
        # A merge's title names one branch. Others that came along must not replace it.
        for entry in sorted(order, key=lambda e: e["name"] not in self.history.named_by.get(e["merge"], ())):
            if entry["merge"]:
                landed.setdefault(entry["merge"], entry["id"])
        remote = bool((git(self.cwd, "remote") or "").strip())
        current = self.history.current
        return {
            "version": 1, "generated_at": _iso(self.now), "repo": {
                "name": self.store.name, "recorded": bool(self.started or self.recorded),
                "shallow": (git(self.cwd, "rev-parse", "--is-shallow-repository") or "").strip() == "true"},
            "days": self.days, "since": _iso(self.since), "start": None if current == self.main else current,
            "remote": remote, "fetched_at": self._fetched_at() if remote else None,
            "main": self._main(landed), "releases": self._releases(), "branches": order,
            "older": len(set(self.history.branches) - shown - {self.main})}

    # reading git ------------------------------------------------------

    def _me(self):
        rows = git(self.cwd, "config", "-z", "--get-regexp", r"^user\.(name|email)$") or ""
        found = dict(row.split("\n", 1) for row in rows.split("\0") if "\n" in row)
        return {key: found.get("user." + key, "").strip() for key in ("name", "email")}

    def _releases(self):
        found = {}
        for tip in self.history.base_tips:
            rows = git(self.cwd, "for-each-ref", "--merged=" + tip, "refs/tags",
                       "--format=%(refname)%00%(creatordate:unix)") or ""
            for row in rows.split("\n"):
                name, _, at = row.partition("\0")
                if at.isdigit() and int(at) >= self.since:
                    found[_public(name[len("refs/tags/"):])] = min(int(at), self.now)
        newest = sorted(found.items(), key=lambda item: (-item[1], item[0]))[:RELEASES]
        return [{"name": name, "at": _iso(at)} for name, at in newest]

    def _fetched_at(self):
        """When git last fetched. Each worktree keeps its own note, and a failed fetch
        leaves an empty one. A clone leaves none, only a line in a reflog."""
        trees = os.path.join(self.store.git_dir, "worktrees")
        folders = [self.store.git_dir] + [os.path.join(trees, name) for name in (
            os.listdir(trees) if os.path.isdir(trees) else ())]
        times = []
        for folder in folders:
            try:
                note = os.stat(os.path.join(folder, "FETCH_HEAD"))
            except OSError:
                continue
            times += [int(note.st_mtime)] if note.st_size else []
        if not times:
            cloned = git(self.cwd, "log", "-g", "--date=unix", "--format=%gd %gs", "refs/remotes/origin/HEAD", "--")
            times = [int(at) for at in re.findall(r"@\{(\d+)\} clone: ", cloned or "")]
        return _iso(max(times)) if times else None

    # branches ---------------------------------------------------------

    def _entries(self):
        entries, waiting = [], []
        for name in sorted(self.history.names):
            entry = _blank(name, name == self.history.current)
            try:
                fate = self.history.judge(name)
            except Exception as fault:      # one branch must not lose the others
                debug(name, fault)
                entries.append(self._known(name, entry))
                continue
            for use in [*fate.others, *(use for use in fate.uses if use != fate.use)]:
                merged = _blank(name, False, "%s~%s" % (name, use.commit.hash[:12]))
                entries.append(merged)
                if use.commit.at >= self.since:
                    self._fill(merged, self.history.commits_of(use), self.history.turns_in(name, use), "merged",
                               shared=self.history.shared_with(name, use))
                self._land(merged, use.commit, "merge")
            shared = self.history.shared_by(name, fate)
            if not fate.exists and not self.recorded.get(name) and not shared:
                continue                    # known only from merges
            entries.append(entry)
            self._fill(entry, fate.commits, fate.turns, fate.status, self.history.branches[name].at
                       if name in self.history.branches and fate.commits and fate.status == "open" else 0,
                       shared)
            if fate.landed:
                self._land(entry, fate.landed, fate.how)
            turns = self.history.may_have_landed(name, fate)
            if turns:
                # An older squash matters only to a branch that is shown for another reason.
                shown = entry["current"] or _last(entry) >= self.since
                waiting.append((entry, fate, shared, (name, turns, began(turns[0]) if shown else max(
                    self.since, began(turns[0])))))
            elif fate.status != "merged" and shared and not (fate.exists and self.recorded.get(name)):
                waiting.append((entry, fate, shared, (name, [], 0)))
        landed = pagedata.search(self.history, [member for *_, member in waiting])
        for entry, fate, shared, (name, turns, _) in waiting:
            try:
                there = self.history.shared_landing(name, shared)
                if name in landed:
                    self._squashed(entry, fate, turns, *landed[name], shared)
                elif there and not (fate.exists and self.recorded.get(name) and not fate.commits):
                    self._squashed(entry, fate, turns, list({c["hash"]: c for c in there if c}.values()),
                                   {at: {"commits": [c["hash"]]} for at, c in enumerate(there) if c}, shared)
            except (Exception, SystemExit) as fault:
                debug(name, fault)
        return [e for e in entries if e["current"] or max(_last(e), seconds(e["merged_at"])) >= self.since]

    def _known(self, name, entry):
        """What can be said about a branch that could not be read."""
        branch, turns = self.history.branches.get(name), self.recorded.get(name, [])
        times = [branch.at] * bool(branch) + [min(began(turn), self.now) for turn in turns]
        fresh = self._fresh(max(times, default=self.now))
        entry.update(status="deleted" if not branch else "open" if fresh else "quiet",
                     recorded=bool(turns), mine=bool(turns), prompts=len(turns),
                     started_at=_iso(min(times, default=0)), ended_at=_iso(max(times, default=0)))
        return entry

    def _fill(self, entry, commits, turns, status, at=0, shared=None):
        said = shared and shared.text
        times = [at] + [c.at for c in commits] + [min(t, self.now) for turn in turns for t in (
            began(turn), seconds(turn.get("ended_at")))]
        if said and not commits and not turns:
            times += [seconds(said["started_at"]), seconds(said["ended_at"])]
        starts = [t for t in [c.authored for c in commits] + [min(began(turn), self.now) for turn in turns] if t] or [
            t for t in sorted(times) if t][:1]
        last, first = max(times), min(starts, default=0)
        inside, history = {c.hash for c in commits}, self.history
        left = [parent.at for c in commits for p in c.parents if p not in inside
                for parent in (history.own_graph.get(p) or history.graph.get(p),) if parent]
        if not commits and status != "merged" and entry["name"] in history.branches:
            tip = history.graph.get(history.branches[entry["name"]].tip)
            left = [tip.at] if tip else []
        owner, others, mine = self._people(commits, bool(turns), shared and shared.by)
        text = self._text(entry["id"]) if self.recorded.get(entry["name"]) else None
        summary, highlights = writing.for_timeline(text, self.started)
        own = {turn["id"] for turn in turns}
        if entry["id"] == entry["name"] and turns:      # not those from before an earlier merge
            began_at = began(turns[0])
            highlights = [h for h in highlights if own & set(h["turns"]) or seconds(h["at"]) >= began_at]
        shared_by = None
        if summary is None and shared:
            summary, highlights = sharing.for_timeline(shared)
            shared_by = shared.by or ""
        entry.update(
            status=status if status != "open" or not last or self._fresh(last) else "quiet",
            recorded=bool(self.recorded.get(entry["name"]) if entry["id"] == entry["name"] else turns),
            shared=bool(shared), shared_by=shared_by, mine=mine, owner=owner, others=others,
            summary=_public(summary), highlights=_short(highlights),
            points=[_iso(t) for t in sorted(c.authored for c in commits)[-POINTS:]], commits=len(commits),
            prompts=len(turns), started_at=_iso(first), ended_at=_iso(last))
        # After a rebase the branch leaves the main branch later than its work began.
        entry["from"] = _iso(min(filter(None, (min(left), first)), default=0)) if left else None

    def _fresh(self, at):
        return self.now - at <= QUIET

    def _land(self, entry, commit, how):
        entry.update(status="merged", how=how, merge=commit.hash, merged_at=_iso(commit.at))

    def _people(self, commits, recorded, sharer=None):
        """(owner, how many others, whether it is the user's). Two names with one email,
        or two emails with one name, are one person."""
        known, count, names = {}, Counter(), {}
        for commit in [c for c in commits if len(c.parents) < 2] or commits:
            keys = [key for key in (commit.email.lower(), commit.author.lower()) if key]
            person = next((known[key] for key in keys if key in known), commit.hash)
            known.update({key: known.get(key, person) for key in keys})
            count[person] += 1
            names.setdefault(person, commit.author)
        me = known.get(self.me["email"].lower()) or known.get(self.me["name"].lower())
        top = max(sorted(count), key=lambda p: (count[p], p == me, names[p]), default=None)
        if recorded and self.me["name"]:
            return _person(self.me["name"]), len(set(count) - {me}), True
        if sharer and not count:
            return sharer, 0, sharer == self.me["name"]
        return _person(names.get(top)), max(0, len(count) - 1), recorded or bool(top and top == me)

    def _text(self, branch):
        with self.store.lock():
            return writing.stored(self.store, branch)

    # squashes ---------------------------------------------------------

    def _squashed(self, entry, fate, turns, commits, links, shared):
        """Mark a branch as merged if its recorded or shared work is on the main branch."""
        own, graph, brought = fate.commits, self.history.graph, self.history.brought
        if own and fate.exists and not self._all_landed(own, commits):
            return
        linked = Counter(commit for one in links.values() for commit in one["commits"])
        top = max(commits, key=lambda c: (linked[c["hash"]], seconds(c["committed"])))
        single = linked[top["hash"]] == sum(bool(one["commits"]) for one in links.values())
        # A commit first made on the branch itself was not squashed.
        made = {t.get("head_after") for t in turns if self.main not in branches_of(t)}
        how = "squash" if single and top["hash"] not in made else "other"
        if how == "other":
            top = max(commits, key=lambda c: seconds(c["committed"]))
        lines = {c["hash"]: gitread.Commit(c["hash"], [], c["author"], "", min(seconds(c["at"]), self.now),
                                           min(seconds(c["committed"]), self.now), c["title"], False) for c in commits}
        if not (own and fate.exists):
            left = entry["from"]
            self._fill(entry, [graph.get(h, c) for h, c in lines.items()], fate.turns, "merged", shared=shared)
            entry["from"] = left        # where the squash sits says nothing about it
        merge = brought.get(top["hash"], lines[top["hash"]])
        self._land(entry, merge, how if merge.hash == top["hash"] else "other")

    def _all_landed(self, own, commits):
        """Whether nearly every line a branch changed is in `commits`, made since. One
        cherry-picked commit doesn't make a branch merged."""
        tip = own[0].hash
        base = next((b for b in ((git(self.cwd, "merge-base", tip, main) or "").strip()
                                 for main in self.history.base_tips) if b), None)
        if not base:
            return False
        diff = git(self.cwd, "-c", "diff.suppressBlankEmpty=false", "diff", *pagedata.PLAIN_DIFF, base, tip, "--")
        if diff is None:
            return False
        want = _lines(pagedata._files(diff))
        if not want:
            return not diff.strip()
        if max(seconds(c["committed"]) for c in commits) < own[0].at:
            return False
        # Read again: the search saw only the recorded files.
        landed = pagedata._log(self.cwd, hashes=[c["hash"] for c in commits], whole=True)
        have = _lines(f for c in landed for f in c["files"])
        return sum((want & have).values()) >= SQUASHED * sum(want.values())

    # the main branch --------------------------------------------------

    def _main(self, landed):
        if not self.main:
            return None
        # Its own page always covers the same days, so only what is there can be linked to.
        first = self.now - pagedata.MAIN_DAYS * DAY
        shown = {i: at for i, at in self.started.items() if seconds(at) >= first}
        turns = self.recorded.get(self.main, [])
        summary, highlights = writing.for_timeline(self._text(self.main) if turns else None, shown)
        shared = self.history.shared.get(self.main)
        shared_by = None
        if summary is None and shared:
            shared_by = shared.by or ""
            summary, highlights = sharing.for_timeline(shared)
            highlights = [h for h in highlights if seconds(h["at"]) >= first]
        line = [c for c in reversed(self.history.line) if c.at >= self.since]
        return {"id": self.main, "name": self.main, "recorded": bool(turns),
                "shared": bool(shared), "shared_by": shared_by,
                "prompts": sum(began(t) >= self.since for t in turns), "summary": _public(summary),
                "highlights": _short(highlights), "total": len(line),
                "commits": [{"hash": c.hash, "short": c.hash[:7], "title": _public(c.title), "at": _iso(c.at),
                             "author": _person(c.author), "branch": landed.get(c.hash)} for c in line[:COMMITS]]}


# small things ---------------------------------------------------------

def _blank(name, current, branch_id=None):
    return {"id": branch_id or name, "name": name, "status": "open", "how": None, "current": current,
            "recorded": False, "shared": False, "shared_by": None, "mine": False, "drawn": False, "owner": None,
            "others": 0, "summary": None, "highlights": [], "points": [], "commits": 0, "prompts": 0, "from": None,
            "started_at": None, "ended_at": None, "merged_at": None, "merge": None}


def _last(entry):
    return max(seconds(entry["ended_at"]), seconds(entry["merged_at"]))


def _iso(at):
    try:
        return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if at else None
    except (OverflowError, OSError, ValueError):
        return None


def _lines(files):
    """How often each line with text was added or removed, in all the files."""
    found = Counter()
    for file in work_files(files):
        for line in file["diff"].split("\n"):
            if line[:1] in ("+", "-") and line[1:].strip():
                found[file["path"], line[0], line[1:].strip()] += 1
    return found


def _short(highlights):
    return [{"id": h["id"], "number": h["number"], "title": _public(h["title"]), "at": h["at"]} for h in highlights]


def _public(text):
    """Text without email addresses, or folders of this machine."""
    return public(PULLED_FROM.sub(r"\1", text)) if text else text


def _person(name):
    """A name to show. Some people have their email address as their name in git."""
    name = (name or "").strip()
    return (name.partition("@")[0] if EMAIL.fullmatch(name) else _public(name)) or None

