"""Match Turns to commits by the lines they changed. Pure: no git, no disk.

The rule, for each Turn and commit:

- A changed line counts only in the same file, following renames, and only if the
  commit was made after the Turn started. "Made" is the committer date: an amend or
  rebase keeps the old author date, so that date would hide work added by an amend.
- A line is worth more the more it says and the fewer places it appears. Blank lines,
  brackets, `return` and `import React` are worth nothing.
- Three distinctive lines link. Fewer do only if they are at least half of what the Turn
  did, or of what the commit did to that file. A dropped Turn often shares a line or two
  with later work on the same file.
- One copy of a line in a commit is credited to one Turn. If several wrote it, one
  whose copy was not removed again wins, then the latest. Turns are paired by author
  date first, so that they keep their own commits after a rebase. Overlapping Turns
  marked "shared" are credited together.
- Removed lines count only where nothing meaningful replaced them. Otherwise a Turn
  whose new text was itself replaced would still look committed.
- A Turn whose every line is worth nothing goes to the next commit of the same file that
  holds all of those lines.
- Files with no recorded text (binary, large, secret, pure rename, empty) go by name,
  to the next commit that changed them.

A Turn that matches nothing is "reworked" only if a later Turn or commit shows at least
half of it being replaced. Lines that merely disappear may have been stashed or reset.
"""

import re
from collections import Counter, defaultdict
from datetime import datetime

# Words found in any codebase. They say nothing about who wrote a line.
COMMON = set("""
abstract and any args as assert async await bool boolean break case catch char class console const
continue def default defer del div do double elif else end enum err error except export extends extern
false final finally float fn for from func function global go if impl implements import in include init
instanceof int interface is it json key kwargs lambda let list log long loop main map match mod module mut
namespace new nil none not null number object of or os package pass path print private props protected
pub public raise react react_dom ref require return self set short span static str string struct super
switch sys test then this throw throws true try type typeof typing undefined unless until use useeffect
usememo useref usestate using val value var void when where while with yield
""".split())
WORD = re.compile(r"[^\W_]+")
FULL = 12           # letters of uncommon words that make a line fully distinctive
STRONG = 3.0        # three distinctive lines, or more weaker ones, always link
FAINT = 0.15        # the least that can link when it is most of what the Turn did
HALF = 0.5
SHARED = ".agent-recap/"        # files that `share` writes, which are about the work and not part of it


def link(turns, patches, commits, branch=None):
    """{turn_id: {"commits": [hash], "label", "under"}} for every Turn.

    `commits` is oldest first, as in the page data. Two optional keys help:
    "committed", the committer date (else "at" is used), and "merge", true for a merge.
    `branch` lets that branch's own Turns claim a line before others do. A Turn may
    carry "session", so that it sits under a commit of its own Session.
    """
    spots = [_Spot(c["hash"], c["files"], seconds(c["at"]), seconds(c.get("committed") or c["at"]),
                   bool(c.get("merge"))) for c in commits]
    works = [_Work(turn, (patches.get(turn["id"]) or {}).get("files") or [])
             for turn in sorted(turns, key=lambda t: seconds(t.get("started_at")))]
    weigh = _read(works, spots)
    holding = _by_file(spots)
    _match_lines(works, spots, branch, weigh)
    _match_names(works, holding)
    _match_plain(works, holding, weigh)

    order = {spot: at for at, spot in enumerate(spots)}
    merges = [s for s in spots if s.merge]
    found, sessions = {}, defaultdict(set)      # Session -> the commits it had a part in
    for work in works:
        found[work] = sorted(work.spots, key=order.get)
        moved = work.turn.get("head_before") != work.turn.get("head_after")
        if not found[work] and work.files and moved:
            # A clean merge has no lines of its own, so only its time can tie it to a Turn.
            found[work] = [s for s in merges if work.start <= s.committed <= work.end]
        sessions[work.turn.get("session")].update(s.hash for s in found[work])
        if moved:
            sessions[work.turn.get("session")].add(work.turn.get("head_after"))

    result, later = {}, _by_file(works + spots)
    for work in works:
        label = under = None
        if not found[work]:
            if work.files:
                label = "reworked" if _was_replaced(work, later, weigh) else "not_committed"
            elif not work.turn.get("incomplete") and not work.shared:
                label = "discussion"
            mine = sessions[work.turn.get("session")]
            under = _next([s for s in spots if s.hash in mine], work.start)
        result[work.turn["id"]] = {"commits": [s.hash for s in found[work]],
                                   "label": label, "under": under}
    return result


def seconds(stamp):
    """An ISO-8601 time as whole seconds, as git keeps them. 0 if missing or unreadable."""
    try:
        # Python 3.9 reads only some fractions, and no Z.
        stamp = re.sub(r"\.\d+", "", stamp).replace("Z", "+00:00")
        return int(datetime.fromisoformat(stamp).timestamp())
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def work_files(files):
    """`files` without those that `share` wrote."""
    return [file for file in files if not file["path"].lower().startswith(SHARED)]


def distinctive(commits):
    """How to tell, for a line in `commits`, how distinctive it is: from 0 to 1."""
    return _read([_Spot(c["hash"], c["files"], 0, 0, False) for c in commits], [])


def branches_of(turn):
    """Every branch the Turn was seen on, or {None}."""
    return {turn.get("branch"), *(turn.get("branches") or ())}


class _Spot:
    """A commit, where lines can end up."""

    def __init__(self, hash_, files, authored, committed, merge):
        self.hash, self.files, self.merge = hash_, work_files(files), merge
        self.authored, self.committed = authored, committed
        self.lines = {}             # file name -> {(sign, text): copies}
        self.named = {}             # file name -> file
        self.runs = {}              # as in _Work


class _Work:
    """What one Turn did."""

    def __init__(self, turn, files):
        self.turn, self.files = turn, work_files(files)
        self.shared = len(self.files) < len(files)      # it ran `share`
        self.start = seconds(turn.get("started_at"))
        self.end = seconds(turn.get("ended_at")) or self.start
        self.lines = {}
        self.named = {}
        self.runs = {}              # file name -> [(removed texts, added texts)], where text was replaced
        self.branches = branches_of(turn)
        self.spots = set()          # where its work ended up


class _Claim:
    """One Turn's copies of one line."""

    def __init__(self, work, copies, credit):
        self.work, self.copies, self.credit = work, copies, credit
        self.left = copies          # copies not yet matched
        self.live = copies          # copies no later Turn undid

    @property
    def undone(self):
        return self.live <= 0

    def beside(self, other):
        """Whether the two may be the same edit, seen by overlapping Turns."""
        return ("shared" in (self.credit, other.credit) and self is not other
                and self.work.start <= other.work.end and other.work.start <= self.work.end)


# reading diffs --------------------------------------------------------

def _read(works, spots):
    """Parse every diff that matters. Returns weigh(text), how distinctive a line is."""
    aliases = {}

    def name(path):
        while path in aliases:
            path = aliases[path]
        return path

    for file in (f for owner in works + spots for f in owner.files):
        old, new = name(file.get("old_path") or file["path"]), name(file["path"])
        if old != new:
            aliases[old] = new

    places, copies = defaultdict(set), Counter()
    touched = {name(f["path"]) for work in works for f in work.files}
    for owner in works + spots:
        for file in owner.files:
            file_name = name(file["path"])
            if file_name not in touched:
                continue
            owner.named[file_name] = file
            changed, runs, before, after = _parse(file.get("diff") or "")
            owner.lines.setdefault(file_name, Counter()).update(changed)
            owner.runs.setdefault(file_name, []).extend(runs)
            for side in (before, after):
                for text, count in side.items():
                    places[text].add(file_name)
                    copies[text] = max(copies[text], count)

    known = {}

    def weigh(text):
        if text not in known:
            known[text] = _meaning(text) / max(len(places[text]), copies[text], 1)
        return known[text]
    return weigh


def _parse(diff):
    """(changed lines, runs where text was replaced, old side, new side)."""
    changed, runs, before, after = Counter(), [], Counter(), Counter()
    removed, added = [], []

    def close_run():
        if removed and any(_meaning(text) for text in added):
            runs.append((tuple(removed), tuple(added)))
        del removed[:], added[:]

    for line in diff.split("\n"):
        sign, text = line[:1], line[1:].strip()
        if sign == "-":
            removed.append(text)
            before[text] += 1
        elif sign == "+":
            added.append(text)
            after[text] += 1
        elif sign != "\\":          # "\ No newline at end of file" does not end a run
            close_run()
            if sign == " ":
                before[text] += 1
                after[text] += 1
            continue
        else:
            continue
        changed[(sign, text)] += 1
    close_run()
    return changed, runs, before, after


def _by_file(owners):
    """{file name: the owners that changed it, in order}."""
    found = defaultdict(list)
    for owner in owners:
        for name in owner.named:
            found[name].append(owner)
    return found


def _replaced(owner, file):
    """How many copies of each removed text had something take their place."""
    return Counter(text for removed, _ in owner.runs.get(file, ()) for text in removed)


def _meaning(text):
    """0 for a line that could be anyone's, up to 1 for one that says a lot."""
    words = {word.lower() for word in WORD.findall(text)} - COMMON
    return min(1.0, sum(min(len(word), 10) for word in words) / FULL)


# matching -------------------------------------------------------------

def _match_lines(works, spots, branch, weigh):
    claims = _claims(works, weigh)
    wanted = defaultdict(list)          # line -> [(spot, copies)], oldest first
    for spot in spots:
        for file, lines in spot.lines.items():
            for (sign, text), count in lines.items():
                if (file, sign, text) in claims:
                    wanted[file, sign, text].append((spot, count))
    fresh, again = defaultdict(float), defaultdict(float)       # (work, spot, file) -> score
    for (file, sign, text), found in claims.items():
        needs = wanted.get((file, sign, text))
        if not needs:
            continue
        weight = weigh(text)
        ours = [c for c in found if branch is None or branch in c.work.branches]
        theirs = [c for c in found if branch is not None and branch not in c.work.branches]
        # A Turn that merged or cherry-picked shows another branch's lines as its own
        # changes, but only a snapshot saw them. The Turn that wrote them keeps its link
        # too, so only lines an edit tool confirms are closed to other branches.
        sure = Counter()
        for claims_now in (ours, theirs):
            pairs, repeats = _pair(claims_now, [(s, n - sure[s]) for s, n in needs if n > sure[s]])
            for scores_now, some in ((fresh, pairs), (again, repeats)):
                for claim, spot, taken in some:
                    scores_now[claim.work, spot, file] += weight * taken
                    sure[spot] += taken if claim.credit == "agent" else 0

    totals = {}

    def total(spot, file):
        if (spot, file) not in totals:
            totals[spot, file] = sum(weigh(text) * n for (_, text), n in spot.lines[file].items())
        return totals[spot, file]

    whole, scores = Counter(), defaultdict(float)
    for (file, sign, text), found in claims.items():
        for claim in found:
            whole[claim.work] += weigh(text) * claim.copies
    for key in set(fresh) | set(again):
        work, spot, file = key
        most = HALF * total(spot, file)
        score = fresh[key]
        if again[key] and score + again[key] >= most:
            score += again[key]
        scores[work, spot] += score
        if score >= HALF and score >= most:
            work.spots.add(spot)
    for (work, spot), score in scores.items():
        if score >= STRONG or (score >= FAINT and score >= HALF * whole[work]):
            work.spots.add(spot)


def _claims(works, weigh):
    """{(file, sign, text): [_Claim, oldest first]}, noting which were later undone."""
    claims = defaultdict(list)
    for work in works:
        mine = []
        for file, lines in work.lines.items():
            replaced = _replaced(work, file)
            for (sign, text), count in lines.items():
                if not weigh(text):
                    continue
                undone = count
                for claim in reversed(claims.get((file, "+" if sign == "-" else "-", text), ())):
                    if claim.work.branches & work.branches:
                        taken = min(undone, claim.live)
                        claim.live -= taken
                        undone -= taken
                kept = count - (replaced[text] if sign == "-" else 0)
                if kept > 0:
                    mine.append(((file, sign, text),
                                 _Claim(work, kept, work.named[file].get("credit"))))
        for key, claim in mine:     # added last, so a line moved within a Turn is not undone
            claims[key].append(claim)
    return claims


def _pair(claims, needs):
    """Share out one line. `needs` is [(spot, copies)], oldest first.

    Returns (pairs, repeats), each [(claim, spot, copies)]. Repeats are commits that
    hold the line when every Turn's copy is already paired, such as a revert that was
    itself reverted. They are weaker evidence."""
    pairs, repeats, open_needs = [], [], []

    def take(claim, spot, need):
        taken = min(need, claim.left)
        if taken:
            claim.left -= taken
            pairs.append((claim, spot, taken))
            for other in claims:
                if other.beside(claim) and other.left:
                    pairs.append((other, spot, min(taken, other.left)))
                    other.left -= min(taken, other.left)
        return need - taken

    # First by author date, which is right for every commit but an amended or squashed one.
    for spot, need in needs:
        able = sorted((c for c in claims if c.work.start <= spot.authored), reverse=True,
                      key=lambda c: (not c.undone, c.work.start))
        wanted = need
        for claim in able:
            need = take(claim, spot, need)
        if able and need == wanted:
            repeats.append((able[0], spot, need))
        elif need:
            open_needs.append((spot, need))

    # Then Turns left over may have been folded into an older commit.
    for claim in reversed(claims):
        for at in range(len(open_needs) - 1, -1, -1):
            spot, need = open_needs[at]
            if claim.left and claim.work.start <= spot.committed:
                open_needs[at] = (spot, take(claim, spot, need))
        if claim.left and not claim.undone:
            # Its copy lasted, so it is the one there, not an earlier copy that was undone.
            old = next((p for p in reversed(pairs) if p[0].undone
                        and p[0].work.start < claim.work.start <= p[1].committed), None)
            if old:
                pairs.remove(old)
                old[0].left += old[2]
                take(claim, old[1], old[2])
    return pairs, repeats


def _match_names(works, holding):
    """Tie files recorded by name only to the next commit that changed them."""
    for work in works:
        for name, file in work.named.items():
            fits = [s for s in holding[name]
                    if (not file.get("diff") or s.named[name].get("omitted"))
                    and _same_kind(file["status"], s.named[name]["status"])]
            after = [s for s in fits if s.authored >= work.start]
            amended = [s for s in fits if s.committed >= work.start]
            if after or amended:
                work.spots.add(after[0] if after else amended[-1])


def _match_plain(works, holding, weigh):
    """Place Turns that changed nothing distinctive, or their work would look dropped."""
    for work in works:
        if work.spots or any(weigh(text) for lines in work.lines.values() for _, text in lines):
            continue
        for name, lines in work.lines.items():
            fits = [s for s in holding[name] if s.committed >= work.start and lines
                    and not lines - s.lines[name]]
            if fits:
                work.spots.add(next((s for s in fits if s.authored >= work.start), fits[-1]))


def _same_kind(did, landed):
    if did == "renamed":
        return landed != "modified"
    return (did == "deleted") == (landed == "deleted")


def _was_replaced(work, later, weigh):
    """Whether a later Turn or commit put something else where most of this work was."""
    whole = gone = 0
    for file, lines in work.lines.items():
        others = [o for o in later[file] if o is not work and (
            o.committed >= work.start if isinstance(o, _Spot)
            else o.start > work.start and o.branches & work.branches)]
        lost = set()
        for other in others:
            theirs, took = other.lines[file], _replaced(other, file)
            # A command that clears lines away may be a stash or a reset. A commit or an
            # edit tool that removes them means it.
            # Lines taken out and put back in one change only moved.
            meant = isinstance(other, _Spot) or other.named[file].get("credit") == "agent"
            lost.update((sign, text) for sign, text in lines
                        if theirs["-" if sign == "+" else "+", text] > theirs[sign, text]
                        and (meant or sign == "+" and text in took))
            for removed, added in work.runs[file]:
                same = sum(weigh(text) for text in removed if text in took)
                if same and same >= HALF * sum(map(weigh, removed)):
                    lost.update(("+", text) for text in added)
            if work.named[file]["status"] == other.named[file]["status"] == "added" and theirs:
                lost.update(line for line in lines if line not in theirs)
        replaced = _replaced(work, file)
        for (sign, text), count in lines.items():
            weight = weigh(text) * (count - (replaced[text] if sign == "-" else 0))
            whole += weight
            gone += weight if (sign, text) in lost else 0
    return whole > 0 and gone >= HALF * whole


def _next(commits, start):
    """The first of `commits` made after `start`, where a Turn with no match sits."""
    after = [s for s in commits if s.authored >= start]
    if after:
        return min(after, key=lambda s: s.authored).hash
    amended = [s for s in commits if s.committed >= start]
    return amended[-1].hash if amended else None
