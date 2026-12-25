"""Which work belongs to which branch: the main branch's line, the merges on it, and
what became of each branch. The repo page and a branch's own page both ask here, so
that they agree.

A name is attached to work on the main branch only on evidence. Anyone can merge a
branch called "fix", so a merge is a use of the user's own "fix" only if a commit
recorded or kept under that name came in with it, or a rebased copy of one, or the
lines its Turns wrote.
"""

import heapq
import re
import time
from collections import defaultdict, namedtuple

import gitread
import sharing
from gitread import git
from linker import branches_of, seconds, work_files

Branch = namedtuple("Branch", "tip tips at local")      # `at`: the newer of the local and origin times
Merge = namedtuple("Merge", "commit parent")            # one use of a name: `parent` is what was merged

# What became of a branch. `commits` are its own, newest first, and `what` selects them
# for `git log`. `use` is the last merge of the name if that is what it shows. `uses`
# are the merges of this name's own work, `others` of somebody else's, newest first.
Fate = namedtuple("Fate", "status how commits what turns landed use uses others exists")

LANDED = 0.5            # more than this much of a shared file's commits, for its branch to count as merged
WORK = re.compile(r"(commit|cherry-pick|revert|am|rebase|merge .*: Merge made|pull.*: Merge made)\b")


def main_line(cwd, tips, main):
    """{hash: Commit}: what was committed or merged on the main branch itself. After a
    pull that made a merge, the line goes on along both sides of it."""
    found, tips = {}, list(tips)
    while True:
        found = gitread.commits(cwd, "--first-parent", lines=tips) or found
        pulled = {parent for c in found.values() if len(c.parents) == 2 and gitread.merged_names(c, main) == []
                  for parent in c.parents[1:]} - set(found) - set(tips)
        if not pulled:
            return found
        tips += sorted(pulled)


def split_line(line, tips, since):
    """(commits not wholly before `since`, oldest first; hashes to stop at). One with an
    old date among newer ones, as an import or a wrong clock leaves, hides nothing."""
    above = defaultdict(list)
    for commit in line.values():
        for parent in commit.parents:
            if parent in line:
                above[parent].append(commit.hash)
    young, waiting = set(), [c.hash for c in line.values() if c.at >= since]
    while waiting:
        commit = waiting.pop()
        if commit not in young:
            young.add(commit)
            waiting += above[commit]
    edges = {p for h in young for p in line[h].parents if p in line and p not in young}
    edges |= {tip for tip in tips if tip in line and tip not in young}
    left = {h: sum(p in young for p in set(line[h].parents)) for h in young}
    ready = [(line[h].at, h) for h in young if not left[h]]
    heapq.heapify(ready)
    ordered = []
    while ready:
        commit = heapq.heappop(ready)[1]
        ordered.append(line[commit])
        for child in set(above[commit]) & young:
            left[child] -= 1
            if not left[child]:
                heapq.heappush(ready, (line[child].at, child))
    return ordered, sorted(edges)


def same_as(commit):
    """What a rebase keeps."""
    return commit.email, commit.authored, commit.title


def began(turn):
    return seconds(turn.get("started_at")) or seconds(turn.get("ended_at"))


def moved(turn):
    return bool(turn.get("head_after")) and turn.get("head_before") != turn.get("head_after")


class History:
    """`patch_of(turn_id)` reads a Turn's patch. `search(history, members)` finds recorded
    lines on the main branch, as `pagedata.search` does. With `only`, just that branch is
    judged, however old; `merge` is then the start of a merge's hash that must be found."""

    def __init__(self, cwd, turns, patch_of, search, since=0, only=None, merge=None):
        self.cwd, self.patch_of, self.search = cwd, patch_of, search
        self.now, self.since = int(time.time()), since
        self.current = gitread.current_branch(cwd)
        self.main_ref = gitread.main_branch(cwd)
        self.main = gitread.main_name(self.main_ref)
        self.bases = gitread.main_refs(cwd, self.main_ref)
        self.base_tips = list(dict.fromkeys(gitread.tip(cwd, ref) for ref in self.bases))
        self.recorded = defaultdict(list)
        for turn in turns:
            for name in branches_of(turn) - {None, "HEAD"}:
                self.recorded[name].append(turn)
        self.branches = self._read_branches()
        self.whole_line = self._clamp(main_line(cwd, self.base_tips, self.main)) if self.bases else {}
        self.shared, self.own_files = {}, None
        if only:
            self._read_shared({only, "%s~%s" % (only, merge)} if merge else {only})
        self._read_main(self._active(only, merge))
        self.names = {only} if only else self._names()
        if not only:
            uses = {"%s~%s" % (name, merge.hash[:12]) for merge in self.line
                    for name, _ in gitread.merged_names(merge, self.main) or ()}
            self._read_shared(self.names | uses | {self.main} - {None}, since)
            self.names |= {name for name in self.shared if "~" not in name}
        self.names -= {self.main}
        self._read_reflogs()
        self._read_own()
        self._name_merges()
        self.landed = sharing.search(self, {name: one for name, one in self.shared.items() if name in self.names})
        self._split_uses()

    # reading git ------------------------------------------------------

    def _clamp(self, commits):
        """A clock that ran ahead must not make a commit newer than now."""
        return {h: c._replace(at=min(c.at, self.now), authored=min(c.authored, self.now))
                for h, c in (commits or {}).items()}

    def _commits(self, *what, lines):
        found = gitread.commits(self.cwd, *what, lines=lines)
        return None if found is None else self._clamp(found)

    def _read_branches(self):
        refs = gitread.refs(self.cwd)
        times = self._commits("--no-walk=unsorted", "--ignore-missing",
                              lines=sorted({commit for _, commit in refs})) or {}
        found = {}
        # Local ones first, then origin's, so that another remote's never takes their name.
        for ref, commit in sorted(refs, key=lambda r: (r[0].startswith("refs/remotes/"),
                                                       not r[0].startswith("refs/remotes/origin/"), r)):
            local, origin = ref.startswith("refs/heads/"), ref.startswith("refs/remotes/origin/")
            name = ref[len("refs/heads/" if local else "refs/remotes/origin/" if origin else "refs/remotes/"):]
            if name in found and not origin:
                name = ref[len("refs/"):]
            at = times[commit].at if commit in times else 0
            old = found.get(name)
            found[name] = Branch(old.tip, {*old.tips, commit}, max(old.at, at), old.local) if old \
                else Branch(commit, {commit}, at, local)
        return found

    def _read_shared(self, names, since=None):
        tips = {name: self.branches[name].tip for name in names if name in self.branches}
        self.shared = sharing.read(self.cwd, names, tips, self.base_tips, self.current, since)

    def _active(self, only, merge):
        """How far back to read, so that every merge that can matter is seen."""
        if merge:
            found = [c.at for c in self.whole_line.values() if c.hash.startswith(merge)]
            self.since = min([self.since or self.now, *found])
        names = {only} if only else {self.current} | {
            name for name, b in self.branches.items() if b.at >= self.since and name in self.recorded} | {
            name for name, turns in self.recorded.items() if began(turns[-1]) >= self.since} | {
            name for c in self.whole_line.values() if c.at >= self.since and len(c.parents) > 1
            for name, _ in gitread.merged_names(c, self.main) or () if name in self.recorded}
        names -= {None, self.main}
        back = [began(self.recorded[name][0]) for name in names if self.recorded.get(name)]
        back += [self.branches[name].at for name in names if name in self.branches]
        back += [seconds(commit["at"]) for one in self.shared.values() for commit in one.text["commits"]]
        return min([self.now if only and not merge else self.since] + [at for at in back if at])

    def _read_main(self, since):
        """`line`: the main branch's own commits, oldest first. `brought`: {commit: the
        merge on that line which brought it in}."""
        self.back = since
        self.line, edges = split_line(self.whole_line, self.base_tips, since)
        self.graph = self._commits("--boundary", lines=[*self.base_tips, *("^" + e for e in edges)]) or {} \
            if self.line else {}
        self.brought = {}
        for merge in self.line:
            for commit in self.reach(merge.parents[1:], self.graph, self.whole_line, self.brought):
                self.brought[commit.hash] = merge
        self.copies = {}                # what a rebase made: the newest commit on main of each kind
        for commit in (*self.line, *(self.graph[h] for h in self.brought)):
            if len(commit.parents) < 2:
                old = self.copies.get(same_as(commit))
                if not old or commit.at >= old.at:
                    self.copies[same_as(commit)] = commit

    def limits(self, since):
        """What to give `git log` for the main branch's history since then."""
        return [*self.base_tips, *("^" + edge for edge in split_line(self.whole_line, self.base_tips, since)[1])]

    def _names(self):
        names = {name for name, b in self.branches.items() if b.at >= self.since}
        merged = [merge for merge in self.line if len(merge.parents) > 1]
        names |= {name for merge in merged for name, _ in gitread.merged_names(merge, self.main) or ()}
        ends = {parent for merge in merged for parent in merge.parents[1:]}
        names |= {name for name, b in self.branches.items() if b.tips & ends}
        return names | set(self.recorded) | ({self.current} if self.current else set())

    def _read_reflogs(self):
        """{local branch: [(commit, when, action)], newest first}."""
        self.reflogs = defaultdict(list)
        refs = ["refs/heads/" + name for name in sorted(self.names)
                if name in self.branches and self.branches[name].local] if self.bases else []
        wanted = [refs[at:at + 500] for at in range(0, len(refs), 500)]
        while wanted:
            some = wanted.pop()
            out = git(self.cwd, "log", "-g", "--date=unix", "--format=%gD%x00%H%x00%gs", *some, "--")
            if out is None and len(some) > 1:       # one of them has no reflog, or a damaged one
                wanted += [some[:len(some) // 2], some[len(some) // 2:]]
            for row in (out or "").split("\n"):
                ref, _, rest = row.partition("\0")
                commit, _, action = rest.partition("\0")
                at = re.search(r"@\{(\d+)\}$", ref)
                if at:
                    self.reflogs[ref[len("refs/heads/"):at.start()]].append((commit, int(at.group(1)), action))

    def _read_own(self):
        """Every commit that is on some branch we may show but not on the main branch."""
        tips = {self.branches[name].tip for name in self.names if name in self.branches}
        tips |= {t["head_after"] for name in self.names for t in self.recorded.get(name, ()) if t.get("head_after")}
        without = ["^" + tip for tip in self.base_tips]
        options = ["--ignore-missing"] + (["--boundary"] if self.bases else ["--since=%d" % self.since])
        self.own_graph = self._commits(*options, lines=sorted(tips) + without) if tips else {}
        if self.own_graph is None:      # part of one branch's history is damaged or missing
            self.own_graph = {}
            for tip in sorted(tips):
                self.own_graph.update(self._commits(*options, lines=[tip] + without) or {})

    @staticmethod
    def reach(starts, graph, *stops):
        """The commits in `graph` behind `starts`, newest first, not going past `stops`."""
        found, waiting = {}, list(starts)
        while waiting:
            commit = graph.get(waiting.pop())
            if commit and not commit.edge and commit.hash not in found and not any(commit.hash in s for s in stops):
                found[commit.hash] = commit
                waiting += commit.parents
        return sorted(found.values(), key=lambda c: -c.at)

    # merges -----------------------------------------------------------

    def _name_merges(self):
        """`merges`: {branch name: its Merges, newest first}, by title."""
        self.merges, self.named_by = defaultdict(list), defaultdict(set)
        at_tip = defaultdict(set)
        for name, branch in self.branches.items():
            for tip in branch.tips if name != self.main else ():
                at_tip[tip].add(name)
        for merge in reversed(self.line):
            if len(merge.parents) < 2:
                continue
            named = gitread.merged_names(merge, self.main)
            if named is None:           # an edited title. One branch that ends there is evidence.
                named = [(name, parent) for parent in merge.parents[1:] if len(at_tip[parent]) == 1
                         for name in at_tip[parent] if not self._made_after(name, merge)]
            for name, parent in named:
                self.merges[name].append(Merge(merge, parent))
                self.named_by[merge.hash].add(name)

    def _made_after(self, name, merge):
        """Whether the local branch git has now is newer than a merge."""
        branch, log = self.branches.get(name), self.reflogs.get(name)
        return bool(branch and branch.local and len(branch.tips) == 1 and log and log[-1][1] > merge.at)

    def commits_of(self, use):
        """The commits a merge brought in from one of its parents."""
        return [c for c in self.reach([use.parent], self.graph, self.whole_line)
                if self.brought.get(c.hash) == use.commit]

    def _split_uses(self):
        """`uses`: {name: the Merges known to hold that name's own work}."""
        self.uses, unsure = {}, []
        for name, merges in self.merges.items():
            only_shared = name not in self.recorded and name not in self.branches
            if only_shared and name not in self.shared or name not in self.names:
                self.uses[name] = []
                continue
            branch, turns = self.branches.get(name), self.recorded.get(name, [])
            own = self.own(name)
            heads = {h for t in turns for h in (t.get("head_before"), t.get("head_after")) if h}
            heads |= {commit for commit, _, _ in self.reflogs.get(name, ())} | (branch.tips if branch else set())
            heads |= {p for c in own for p in c.parents}
            heads |= {copy.hash for copy in map(self.copy_of, own) if copy}
            # Somebody else's file must not tie their merge to this user's own branch.
            heads |= self._traces(name) if only_shared else set()
            arrived = {self.brought[h].hash for h in heads if h in self.brought}
            self.uses[name] = [m for m in merges if m.commit.hash in arrived and (
                len(m.commit.parents) == 2 or any(c.hash in heads for c in self.commits_of(m)))]
            rest = [m for m in merges if m not in self.uses[name]]
            turns = [t for t in self.working(name) if rest and began(t) <= rest[0].commit.at]
            if turns:
                unsure.append((name, turns, began(turns[0])))
        for name, (commits, _) in (self.search(self, unsure) if unsure else {}).items():
            arrived = {c["hash"] for c in commits if c["hash"] in self.brought}
            self.uses[name] = [m for m in self.merges[name] if m in self.uses[name]
                               or any(c.hash in arrived for c in self.commits_of(m))]

    def working(self, name, turns=None):
        """The Turns that can show what a branch did. One Turn can finish a branch and make
        the next, so for a branch git still has, only those filed under it."""
        turns = self.recorded.get(name, []) if turns is None else turns
        return [t for t in turns if t.get("branch") == name] if name in self.branches or name == self.current \
            else turns

    def turns_in(self, name, use):
        """The Turns that belong to one merge: up to it, and after the one before it."""
        after, until = self.window(name, use)
        return [t for t in self.recorded.get(name, []) if after < began(t) <= until]

    def window(self, name, use):
        """(after, until) for `turns_in`. Nothing fits the window of somebody else's merge."""
        uses = self.uses.get(name, [])
        if use not in uses:
            return self.now, 0
        at = uses.index(use) + 1
        return uses[at].commit.at if at < len(uses) else -1, use.commit.at

    # branches ---------------------------------------------------------

    def own(self, name):
        """A branch's commits that are not on the main branch."""
        branch = self.branches.get(name)
        return self.reach([branch.tip], self.own_graph) if branch else []

    def copy_of(self, commit):
        """The commit on the main branch that a rebase made from this one. An older one is
        where a release branch copied from."""
        copy = self.copies.get(same_as(commit)) if len(commit.parents) < 2 else None
        return copy if copy and copy.at >= commit.at and copy.hash != commit.hash else None

    def did(self, name, turns):
        """Commits made on the branch itself, as its reflog or a Turn shows."""
        made = {commit for commit, _, action in self.reflogs.get(name, ()) if WORK.match(action)
                and not (action.startswith("rebase") and re.search(r"onto %s" % commit, action))}
        return made | {t["head_after"] for t in turns if t.get("branch") == name and moved(t)}

    def judge(self, name):
        """The Fate of a branch: where it is now, and which work and Turns are its own."""
        branch, turns = self.branches.get(name), self.recorded.get(name, [])
        exists = branch is not None or name == self.current
        uses = self.uses.get(name, [])
        others = [m for m in self.merges.get(name, []) if m not in uses]
        own = self.own(name)
        work = [c for c in own if len(c.parents) < 2]
        copies = [self.copy_of(c) for c in work]
        fast, start = self._fast_forwarded(name, turns) if branch and not own else ([], None)

        def fate(status, how=None, commits=(), what=(), landed=None, use=None):
            return Fate(status, how, list(commits), list(what), turns, landed, use, uses, others, exists)

        if uses:
            last = uses[0]
            at = last.commit.at
            new = [c for c, copy in zip(work, copies) if not copy]
            again = new or self._changed_after(turns, name, at) or fast and fast[0].at > at or (
                branch and not own and self.brought.get(branch.tip) != last.commit
                and self._made_after(name, last.commit))
            if not again:
                before = uses[1].commit.at if len(uses) > 1 else -1
                turns = [t for t in turns if began(t) > before]
                return fate("merged", "merge", self.commits_of(last), [last.parent, "^%s^1" % last.commit.hash],
                            last.commit, last)
            turns = [t for t in turns if began(t) > at]
        without = ["^" + tip for tip in self.base_tips]
        if own:
            if copies and all(copies):
                top = max(copies, key=lambda c: c.at)
                merge = self.brought.get(top.hash)
                return fate("merged", "merge" if merge else "other", own, [branch.tip] + without, merge or top)
            return fate("open", None, own, [branch.tip] + without)
        if fast:
            return fate("merged", "other", fast, [branch.tip, "^" + start, "--first-parent"], fast[0])
        tip = branch.tip if branch else self._recorded_tip(name, turns)
        merge = self.brought.get(tip) if not branch or any(
            self.brought.get(h) == self.brought.get(tip) for h in self.did(name, turns)) else None
        if merge:                       # it came in with another branch, or under an edited title
            # The merge can also have brought in what came after the last Turn.
            tips = [tip] if branch else merge.parents[1:]
            commits = [c for c in self.reach(tips, self.graph, self.whole_line) if self.brought.get(c.hash) == merge]
            return fate("merged", "merge", commits, [*tips, "^%s^1" % merge.hash], merge)
        if branch or not tip:
            return fate("open" if exists else "deleted")
        return fate("deleted", None, self.reach([tip], self.own_graph), [tip] + without if self.bases else [])

    def _changed_after(self, turns, name, at):
        """Whether the name was used again after a merge: a later Turn there changed files."""
        return any(began(turn) > at and turn.get("branch") == name
                   and work_files(self.patch_of(turn["id"])["files"]) for turn in turns)

    def _recorded_tip(self, name, turns):
        """Where a branch that git no longer has ended. A Turn that went on to another
        branch has that branch's commit, so it is only asked when there is no other. A
        commit git has thrown away says nothing."""
        heads = [t for t in reversed(turns) if t.get("head_after") and (
            t["head_after"] in self.graph or t["head_after"] in self.own_graph)]
        heads = [t for t in heads if t.get("branch") == name] or heads
        return heads[0]["head_after"] if heads and any(map(moved, turns)) else None

    def _fast_forwarded(self, name, turns):
        """(a branch's own commits, where they began) if it is on the main branch's line
        and its reflog shows it made them."""
        tip, made = self.branches[name].tip, self.did(name, turns)
        start = self._start_of(name)
        found, at = [], tip
        while start and at in self.graph and not self.graph[at].edge and not at.startswith(start):
            found.append(self.graph[at])
            at = next(iter(self.graph[at].parents), None)
        if tip in self.whole_line and at and start and at.startswith(start) and any(c.hash in made for c in found):
            return found, at
        return [], None

    def _start_of(self, name):
        """Where a branch's own commits begin, by its reflog. None if it doesn't say."""
        for commit, _, action in self.reflogs.get(name, ()):
            onto = re.search(r"\(finish\).* onto ([0-9a-f]{7,})$", action)
            # A plain pull may have brought in the main branch, so nothing before it is claimed.
            if onto or action.startswith("branch: ") or re.match(r"pull\b.*: Fast-forward$", action) or any(
                    action in ("merge %s: Fast-forward" % ref, "reset: moving to %s" % ref) for ref in self.bases):
                return onto.group(1) if onto else commit
        return None

    def may_have_landed(self, name, fate):
        """The Turns whose lines on the main branch would show that a branch landed, for one
        that nothing else explains. Without commits of its own, git must show it had some."""
        if fate.status == "merged" or not self.bases or name == self.main:
            return []
        if name in self.branches and not fate.commits:
            after = fate.uses[0].commit.at if fate.uses else 0
            logged = any(at > after and WORK.match(action) for _, at, action in self.reflogs.get(name, ()))
            if not logged and not any(t.get("branch") == name and moved(t) for t in fate.turns):
                return []
        return self.working(name, fate.turns)

    # shared files -----------------------------------------------------

    def _traces(self, name):
        """Commits on the main branch that hold what a shared file is about, or the file."""
        return {commit["hash"] for commit in self.landed.get(name, ()) if commit} | {self.shared[name].commit} - {None}

    def _carried(self, name, use):
        return any(self.brought.get(commit) == use.commit for commit in self._traces(name))

    def shared_by(self, name, fate):
        """The shared file about a branch as it is now. One about an earlier branch of the
        same name is left out."""
        shared = self.shared.get(name)
        if not shared or fate.use and self._carried(name, fate.use):
            return shared
        if any(self._carried(name, use) for use in (*fate.uses, *fate.others) if use != fate.use):
            return None
        landed = any(self.landed.get(name, ())) or shared.commit in self.whole_line or shared.commit in self.brought
        if landed and fate.exists and fate.commits and fate.status != "merged":
            return shared if self._about(shared, fate.commits) else None
        return shared

    def _about(self, shared, commits):
        if self.own_files is None:      # read once, for every branch that may be asked about
            hashes = {c.hash for name in self.shared if name in self.names for c in self.own(name)}
            self.own_files = {c["hash"]: c for c in sharing.commits(self.cwd, sorted(hashes))}
        return any(sharing.find(shared.text, [self.own_files[c.hash] for c in commits if c.hash in self.own_files]))

    def shared_with(self, name, use):
        """The shared file about one merge that has its own page."""
        exact = self.shared.get("%s~%s" % (name, use.commit.hash[:12]))
        return exact or (self.shared[name] if name in self.shared and self._carried(name, use) else None)

    def shared_landing(self, name, shared):
        """[a commit on the main branch, or None] for each in a shared file, if that shows
        the branch landed. A few of them there can have been picked."""
        if not shared:
            return []
        found = self.landed.get(name, [])
        return found if sum(map(bool, found)) > LANDED * sum(bool(c["lines"]) for c in shared.text["commits"]) else []
