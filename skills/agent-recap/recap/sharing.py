"""One readable file per branch that the user may commit, and those of others.

    .agent-recap/<the branch's name, made fit for a file>.json

`share` first shows a preview, kept in the private store under a code. `share --yes CODE`
then writes the text of that preview, whatever has changed since.

The file holds the text about a branch and short hashes of a few lines of each commit,
never a prompt, reply, patch or command, or the files of work that isn't in a commit.
The one exception is excerpts that the user picks. Everything it holds is listed in
`_File.data`, so that a new field in a recording can't leak out.

`read` gets such files out of git. They come from other people, so each is checked
whole by `_parsed`, and is only ever shown as text. `find` ties their commits to those
in this clone, whatever a rebase or squash made of them.
"""

import contextlib
import hashlib
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict, namedtuple

import gitread
import writing
from gitread import git
from linker import COMMON, SHARED, WORD, distinctive, seconds, work_files
from snapshot import is_secret
from store import HIDDEN, SAFE_ID, find_repo, hide_secrets, home, public, read_json, write_private

BYTES = 1_000_000               # the largest shared file that is read
FILES, ALL_BYTES = 300, 20_000_000      # as many as one page reads
COMMITS, EXCERPT_CHARS, EXCERPTS, PATHS = 500, 2_000, 20, 300
SEARCHED = 2_000                # the newest commits on the main branch to look for shared ones in

# Measured on 1,100 invented and real commits, each rebased, squashed, amended and
# cherry-picked: with half of the sample, 99% or more of the untouched ones are found,
# and about 1 in 100,000 pairs of unrelated ones match. With 0.3 there were three times as many.
SAMPLE, ENOUGH = 40, 0.5
LEAST = 0.25                    # how distinctive a line must be, see `linker`
EARLY = 24 * 60 * 60            # how much earlier a copy may seem to be, as clocks differ
WIDESPREAD = 20                 # a line that more commits than this added tells nothing about any of them
LETTERS = 10                    # a line that says less than this can be guessed from its hash
KEPT = 24 * 60 * 60             # how long the code of a preview works

# A file read from git. `commit` last changed it, or None if it isn't committed yet.
Shared = namedtuple("Shared", "text by at commit")

NAME = re.compile(r"[a-z0-9_][a-z0-9._-]{0,127}\.json")
LINE = re.compile(r"[0-9a-f]{10}")
IDENTITY = re.compile(r"[A-Za-z0-9_-]{1,40}")
CODE = re.compile(r"[0-9a-f]{8}")

# Where a path outside the repo starts. Inside a URL or a path in the repo, these folders
# follow a letter. An API route can look just the same, and is then hidden too.
_START = (r"(?:(?<![\w.~-])(?:/(?:Users|home|root|private|tmp|var|etc|opt|usr|mnt|srv|media|Volumes|Library|System"
          r"|Applications|workspaces?|data|app|builds)/|/users/(?!me/|[\d:])[^\s/'\"`<>()\[\]{},;]+/"
          r"|~(?:[A-Za-z][\w.-]*)?[/\\]|\$\{?\w*(?:HOME|PROFILE)\}?[/\\]|%\w+%[/\\]|-Users-|-home-\w+-)"
          r"|(?<![\w.~/-])\.\.[/\\]|\\\\[\w.$-]+\\|\b[A-Za-z]:[/\\](?!/))")
_REST = r"(?:\\ |[^\s'\"`<>()\[\]{},;])*[^\s'\"`<>()\[\]{},;.:!?]"
_WORD = r"[^\s'\"`<>()\[\]{},;/\\~$]"
# The rest of a name with spaces, as in "/Users/ann/My Plans/x.txt", unless the path has
# already ended in a file type.
_SPACED = (r"(?<!\.\w)(?<!\.\w\w)(?<!\.\w{3})(?<!\.\w{4})(?:(?: " + _WORD + r"+){0,3} " + _WORD + r"+[/\\]" + _REST
           + r"|(?: " + _WORD + r"+){0,3} " + _WORD + r"+\.\w{1,5}\b|(?: [A-Z][\w-]*)+)")
OUTSIDE = re.compile(r"(?<=[\"'`])" + _START + r"[^\"'`\n]{1,500}(?=[\"'`])|" + _START + _REST
                     + r"(?:" + _SPACED + r"){0,4}")

# Whoever knows the code around a password or a PIN can try every likely one against a hash.
# The repeats have limits, or a long line would take minutes.
SECRET = re.compile(r"(?:(?i:pass(?:word|wd|phrase|code)|pwd|secret|token|key|credential)"
                    r"|(?:(?<![A-Za-z])(?i:pin|otp|cvv|pass)|(?<=[a-z])(?:Pin|Otp|Cvv|Pass))(?![a-z]))"
                    r"[\w\"'\]-]{0,40}\s{0,9}(?::=|=>|[:=>](?!=)|\(\s*[\"'\d]|\s[\"'\d]|\s\S+\Z)")
VALUE = re.compile(r"[:=]\s{0,9}(?:[\"'`].{0,12}[\"'`]|[\w.+-]{0,40}\d[\w.+-]{0,40})[\s,;)\]}]*\Z")
EXCERPT = re.compile(r"\s*[Pp](\d{1,9})\s*(?::(.*))?", re.S)


def file_path(branch):
    """A path no other branch gets, even on a disk that ignores case."""
    name = branch
    if not SAFE_ID.fullmatch(branch) or branch != branch.lower() or re.search(r"-[0-9a-f]{8}\Z", branch):
        readable = re.sub(r"[^a-z0-9]+", "-", branch.lower())[:60].strip("-") or "branch"
        name = "%s-%s" % (readable, hashlib.sha256(branch.encode("utf-8", "replace")).hexdigest()[:8])
    return "%s%s.json" % (SHARED, name)


def keeps_recordings(root):
    """Whether this repo's `.agent-recap` is the private store, as when it is the home folder."""
    place = os.path.join(root, SHARED.rstrip("/"))
    if os.path.realpath(place) == os.path.realpath(home()):
        return True
    return os.path.exists(place) and os.path.exists(home()) and os.path.samefile(place, home())


# matching commits by a few of their lines ------------------------------

def _added(files):
    """{(path, text): copies}. A line taken out and put back, as when a block is moved or
    indented, isn't new."""
    found = Counter()
    for file in work_files(files):
        for line in file["diff"].split("\n"):
            if line[:1] in ("+", "-") and line[1:].strip():
                found[file["path"], line[1:].strip()] += 1 if line[0] == "+" else -1
    return {key: count for key, count in found.items() if count > 0}


def _hash(path, text):
    return hashlib.sha256(("%s\0%s" % (path, text)).encode("utf-8", "replace")).hexdigest()[:10]


def samples(commits):
    """For each commit, the hashes of its most distinctive lines, without those that hold
    a secret or that can be guessed."""
    weigh, added = distinctive(commits), [_added(commit["files"]) for commit in commits]
    writers = Counter(line for lines in added for line in lines)
    found = []
    for lines in added:
        ranked = sorted((-round(weight, 1), _hash(path, text), path, text) for path, text in lines
                        for weight in [weigh(text) / writers[path, text]] if weight >= LEAST)
        chosen = []
        for _, short, path, text in ranked:
            if len(chosen) == SAMPLE:
                break
            if not is_secret(path) and not _guessable(text) and _cleaned(text)[1] == 0 and HIDDEN not in text:
                chosen.append(short)
        found.append(sorted(chosen))
    return found


def _guessable(text):
    said = {word for word in WORD.findall(text.lower())} - COMMON
    return bool(sum(c.isalpha() for word in said for c in word) < LETTERS or SECRET.search(text) or VALUE.search(text))


def find(text, commits):
    """For each commit in a shared file, the one of `commits` that it became, or None:
    the one with most of its sampled lines, if that is enough of them."""
    return _find_all([text], commits)[0]


def _find_all(texts, commits):
    """What `find` finds for each of several files. Every line is hashed only once."""
    wanted = {line for text in texts for shared in text["commits"] for line in shared["lines"]}
    holding, times = defaultdict(list), [seconds(commit["committed"]) for commit in commits]
    for at, commit in enumerate(commits if wanted else ()):
        for line in {_hash(*line) for line in _added(commit["files"])} & wanted:
            holding[line].append(at)
    holding = {line: held for line, held in holding.items() if len(held) <= WIDESPREAD}

    def one(shared):
        made = seconds(shared["at"])
        hits = Counter(at for line in shared["lines"] for at in holding.get(line, ()) if times[at] >= made - EARLY)
        best = max(hits, key=lambda at: (hits[at], times[at] >= made, -at), default=None)
        return commits[best] if hits and hits[best] >= ENOUGH * len(shared["lines"]) else None
    return [[one(shared) for shared in text["commits"]] for text in texts]


def commits(cwd, hashes):
    """Commits with their diffs, or none if git can't read them, as that loses no page."""
    import pagedata             # which reads shared files through this module
    try:
        return pagedata._log(cwd, hashes=hashes)
    except (Exception, SystemExit) as fault:
        pagedata.debug("in a shared file", fault)
        return []


def search(history, texts):
    """{branch ID: what `find` finds on the main branch} for several shared files."""
    starts = [seconds(commit["at"]) for shared in texts.values() for commit in shared.text["commits"]
              if commit["lines"]]
    if not starts:
        return {}
    near = [commit for commit in history.graph.values()
            if len(commit.parents) < 2 and not commit.edge and commit.at >= min(starts) - EARLY]
    near = sorted(near, key=lambda commit: commit.at)[-SEARCHED:]
    there = commits(history.cwd, [commit.hash for commit in near])
    return dict(zip(texts, _find_all([shared.text for shared in texts.values()], there)))


# reading --------------------------------------------------------------

def read(cwd, names, tips, main_tips, current=None, since=None):
    """{branch ID: Shared} for the files about `names`, and with `since`, also those that
    changed on the main branch since then. A branch's own file, at its tip in `tips`,
    comes before the one on the main branch. For the `current` one, the file in the
    working tree comes first. A bad file counts as none."""
    found = {}
    if current in names:
        found[current] = _working(cwd, current)
    changed = _changed(cwd, main_tips, since) if since is not None and main_tips else {}
    wanted = {file_path(name): name for name in names}
    # (path, commit to read it from, the branch it must be about)
    sources = [(file_path(name), tips[name], name) for name in names if tips.get(name)]
    sources += [(path, tip, name) for path, name in wanted.items() for tip in main_tips]
    sources += [(path, shared[0], None) for path, shared in changed.items() if path not in wanted]
    for (path, tip, name), raw in zip(sources, _blobs(cwd, ["%s:%s" % (tip, path) for path, tip, _ in sources])):
        text = _parsed(raw, path) if raw is not None and not found.get(name) else None
        if text and not found.get(text["branch"]):
            commit, by, at = changed[path] if name is None else _last_change(cwd, tip, path)
            found[text["branch"]] = Shared(text, _person(by), at, commit)
    return {name: shared for name, shared in found.items() if shared}


def _last_change(cwd, tip, path):
    rows = (git(cwd, "log", "-1", "--no-show-signature", "--encoding=UTF-8", "--format=%H%x00%an%x00%at", tip,
                "--", path, env={"GIT_LITERAL_PATHSPECS": "1"}) or "").rstrip("\n").split("\0")
    return (rows[0], rows[1], int(rows[2])) if len(rows) == 3 and rows[2].isdigit() else (None, None, 0)


def _changed(cwd, tips, since):
    """{path: (commit, author, time)} of the shared files changed on the main branch."""
    out = git(cwd, "log", "--since=%d" % since, "--no-show-signature", "--encoding=UTF-8", "--name-only",
              "--format=%x01%H%x00%an%x00%at", *tips, "--", SHARED, timeout=120) or ""
    found = {}
    for part in ("\n" + out).split("\n\x01")[1:]:
        about, _, names = part.partition("\n")
        commit, by, at = (about.split("\0") + ["", ""])[:3]
        for path in names.split("\n"):
            if path.startswith(SHARED) and NAME.fullmatch(path[len(SHARED):]) and len(found) < FILES:
                found.setdefault(path, (commit, by, int(at) if at.isdigit() else 0))
    return found


def _blobs(cwd, names):
    """The content of each "commit:path", or None where there is none of a fair size."""
    listed = (git(cwd, "cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)", lines=names) or ""
              ).split("\n") if names else []
    found, wanted, room = {}, [], ALL_BYTES
    for row in listed:
        blob, kind, size = (row.split(" ") + ["", ""])[:3]
        if kind == "blob" and size.isdigit() and int(size) <= min(BYTES, room) and blob not in wanted:
            wanted.append(blob)
            room -= int(size)
    out = (git(cwd, "cat-file", "--batch", lines=wanted, text=False) or b"") if wanted else b""
    while out:
        head, _, out = out.partition(b"\n")
        blob, kind, size = (head.split(b" ") + [b"", b""])[:3]
        if kind == b"blob":
            found[blob.decode()], out = out[:int(size)], out[int(size) + 1:]
    return [found.get(row.split(" ")[0]) for row in listed] if len(listed) >= len(names) else [None] * len(names)


def _working(cwd, name):
    """The file in the working tree, if it differs from the one in the last commit. Nobody
    can tell who wrote it."""
    path = file_path(name)
    raw = _open(os.path.join(cwd, path))
    if raw is None or raw.replace(b"\r\n", b"\n") == (_blobs(cwd, ["HEAD:" + path])[0] or b"").replace(b"\r\n", b"\n"):
        return None
    text = _parsed(raw, path)
    with contextlib.suppress(OSError):
        return text and Shared(text, None, int(os.lstat(os.path.join(cwd, path)).st_mtime), None)


def _open(path):
    """The bytes of a plain file in a plain folder, or None. Follows no links."""
    try:
        if not stat.S_ISDIR(os.lstat(os.path.dirname(path)).st_mode) or not stat.S_ISREG(os.lstat(path).st_mode):
            return None
        with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
            raw = handle.read(BYTES + 1)
        return raw if len(raw) <= BYTES else None
    except OSError:
        return None


class _Bad(Exception):
    """A shared file isn't what it should be."""


def _parsed(raw, path):
    """What a shared file says, cleaned, or None if any of it is wrong."""
    try:
        # Long numbers are refused unread: Python 3.9 takes seconds over a huge one.
        data = json.loads(raw.decode("utf-8"), parse_int=lambda n: int(n) if len(n) < 10 else None,
                          parse_float=lambda n: None, parse_constant=lambda n: None)
        _need(isinstance(data, dict) and data.get("format") == "agent-recap" and data.get("version") == 1
              and data["version"] is not True)
        branch = data.get("branch")
        _need(isinstance(branch, str) and len(branch) < 1000 and file_path(branch) == path and _names_branch(branch))
        commits = [{"at": _stamp(item["at"]), "files": _count(item["files"]),
                    "lines": _all(item["lines"], str, SAMPLE, LINE.fullmatch)}
                   for item in _all(data["commits"], dict, COMMITS)]
        _need(all(len(set(commit["lines"])) == len(commit["lines"]) for commit in commits))
        highlights = [_highlight(item, len(commits)) for item in _all(data["highlights"], dict, writing.HIGHLIGHTS)]
        _need(len({item["id"] for item in highlights}) == len(highlights))
        tests = data["tests"]
        _need(tests is None or isinstance(tests, dict))
        return {"branch": branch, "started_at": _stamp(data["started_at"], True),
                "ended_at": _stamp(data["ended_at"], True),
                "prompts": _count(data["prompts"]),
                "tests": None if tests is None else {key: _count(tests[key]) for key in ("passed", "failed")},
                "summary": _words(data["summary"], writing.LONGEST["summary"], lines=True),
                "intent": [_words(item, writing.LONGEST["text"])
                           for item in _all(data["intent"], str, writing.INTENTS)],
                "highlights": highlights, "commits": commits}
    except (_Bad, KeyError, ValueError, RecursionError):
        return None


def _highlight(item, commits):
    _need(isinstance(item["id"], str) and IDENTITY.fullmatch(item["id"]))
    numbers = _all(item["commits"], int, COMMITS)
    _need(all(_count(number) < commits for number in numbers))
    excerpts = []
    for excerpt in _all(item["excerpts"], dict, EXCERPTS):
        _need(excerpt["from"] in ("prompt", "reply"))
        excerpts.append({"from": excerpt["from"], "text": _words(excerpt["text"], EXCERPT_CHARS, lines=True)})
    return {"id": item["id"], "title": _words(item["title"], writing.LONGEST["title"]),
            "reason": _words(item["reason"], writing.LONGEST["reason"]),
            "started_at": _stamp(item["started_at"], True), "ended_at": _stamp(item["ended_at"], True),
            "prompts": _count(item["prompts"]), "files": [p for p in _all(item["files"], str, PATHS) if _inside(p)],
            "commits": numbers, "excerpts": excerpts}


def _names_branch(name):
    """Whether a page can have this ID: a name git allows, all of it visible, and nothing private."""
    merged = re.fullmatch(r"(.+)~[0-9a-f]{12}", name)
    return gitread.is_branch_name(merged.group(1) if merged else name) and public(hide_secrets(name)) == name \
        and not any(unicodedata.category(c)[0] in "CZ" or c in writing.BLANK for c in name)


def _need(fine):
    if not fine:
        raise _Bad


def _all(items, kind, most, fits=lambda item: True):
    _need(isinstance(items, list) and len(items) <= most
          and all(isinstance(item, kind) and fits(item) for item in items))
    return items


def _count(number):
    _need(isinstance(number, int) and not isinstance(number, bool) and number >= 0)
    return number


def _stamp(at, optional=False):
    """A time as everywhere else in the page data. One in the future is now."""
    if at is None and optional:
        return None
    _need(isinstance(at, str) and len(at) < 40 and seconds(at) > 0)
    return _iso(min(seconds(at), int(time.time())))


def _iso(at):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def _words(text, longest, lines=False):
    _need(isinstance(text, str) and len(text) <= longest)
    text = _cleaned(text, lines=lines)[0]
    _need(writing._shows(text))
    # Taking out addresses and keys can make a text longer.
    return text[:longest]


def _inside(path):
    """Whether a path can be shown as one in the repo."""
    plain = re.sub(r"@\d+x\b", "", path)      # "icon@2x.png" looks like an address
    return 0 < len(path) <= 1000 and not writing.CONTROLS.search(path) and "\n" not in path \
        and "\\" not in path and not re.match(r"/|~|[A-Za-z]:", path) \
        and not {"", ".", ".."} & set(path.split("/")) and public(hide_secrets(plain)) == plain


def _person(name):
    name = _cleaned(str(name or ""))[0][:100]
    return name if re.search(r"\w", name) and "[email]" not in name else None


def _cleaned(text, root=None, lines=False):
    """(text fit to be shared, how many keys, addresses and paths were hidden)."""
    if root:
        text = text.replace(root + "/", "")
    before = [text.count(mark) for mark in (HIDDEN, "[email]", "[path]")]
    text = public(hide_secrets(text))
    text = OUTSIDE.sub("[path]", text)
    beside = os.path.dirname(root) if root else ""
    if len(beside) > 1:         # wherever the repo is, what lies beside it is outside too
        text = re.sub(re.escape(beside) + r"(?![\w.-])(?:" + _REST + ")?", "[path]", text)
    after = [text.count(mark) for mark in (HIDDEN, "[email]", "[path]")]
    parts = [writing._clean(line) for line in text.split("\n")] if lines else [writing._clean(text)]
    return "\n".join(parts).strip("\n"), sum(max(0, b - a) for a, b in zip(before, after))


# what the pages show ---------------------------------------------------

def about(shared, used):
    """`branch.shared` in the page data."""
    return shared and {"by": shared.by, "at": _iso(shared.at) if shared.at else None, "used": used,
                       "committed": shared.commit is not None, "prompts": shared.text["prompts"],
                       "tests": shared.text["tests"]}


def for_page(shared, commits):
    """The page data's `writing`, `summary`, `intent` and `highlights`, from a shared file."""
    found = [commit and commit["hash"] for commit in find(shared.text, commits)]
    shown = []
    for item in shared.text["highlights"]:
        hashes = list(dict.fromkeys(found[number] for number in item["commits"] if found[number]))
        shown.append({**item, "aliases": [], "turns": [], "signals": [], "main": None, "pinned": False, "edited": [],
                      "gone": 0, "commits": hashes})
    return {"summary": shared.text["summary"], "design": None, "intent": [
        {"text": text, "turns": []} for text in shared.text["intent"]] or None, "highlights": shown}


def for_timeline(shared):
    """As `writing.for_timeline`."""
    return shared.text["summary"], [
        {"id": item["id"], "number": number, "title": item["title"], "turns": [],
         "at": item["started_at"] or item["ended_at"] or shared.text["ended_at"] or _iso(shared.at)}
        for number, item in enumerate(shared.text["highlights"], 1)]


# sharing --------------------------------------------------------------

class _Refused(Exception):
    pass


class _File:
    """What `share` would write about a branch, given the data of its page."""

    def __init__(self, root, data, commits, without, excerpts):
        self.root, self.page, self.hidden, self.left_out, self.unfit = root, data, 0, [], set()
        self.commits = [c for c in commits if not c["merge"] and (work_files(c["files"]) or not c["files"])][-COMMITS:]
        self.turns = {turn["id"]: turn for turn in data["turns"] if writing.counts(turn)}
        # Work that isn't in a commit stays out, and so does whatever may be such work.
        self.lost = {i for i, turn in self.turns.items() if not turn["commits"]
                     and (work_files(turn["files"]) or turn.get("incomplete"))}
        self.kept = [turn for i, turn in self.turns.items() if i not in self.lost]
        without = [name.upper() if re.fullmatch(r"i\d+", name) else name for name in without]
        aims = {"I%d" % number: item for number, item in enumerate(data["intent"] or (), 1)}    # as on the page
        self.left_out += ["The aim %s, as asked." % ref for ref in aims if ref in without]
        self.aims = [(ref, item) for ref, item in aims.items() if ref not in without and self._committed(item)]
        self.highlights = self._choose([name for name in without if name not in aims])
        self.excerpts = defaultdict(list)
        for wanted in excerpts:
            self._pick(wanted)

    def _choose(self, without):
        known = {name: item for item in self.page["highlights"] for name in (item["id"], *item["aliases"])}
        unknown = [name for name in without if name not in known]
        if unknown:
            raise _Refused("No highlight or aim is called %s. The preview without --without lists them."
                           % writing._short(unknown[0], 40))
        dropped, chosen = {known[name]["id"] for name in without}, []
        for item in self.page["highlights"]:
            if item["id"] in dropped:
                self.left_out.append("The highlight %s, as asked." % self.title(item))
            elif self._committed(item):
                chosen.append(item)
            else:
                # Its title may describe the dropped work, so only the ID is named.
                self.left_out.append("The highlight %s, because none of its work was found in a commit." % item["id"])
        if len(chosen) > writing.HIGHLIGHTS:
            raise _Refused("%d highlights are too many. At most %d can be shared, so leave some out with --without ID."
                           % (len(chosen), writing.HIGHLIGHTS))
        return chosen

    def _committed(self, item):
        """Whether a text is about committed work, or about none, such as a decision."""
        own = [turn_id for turn_id in item["turns"] if turn_id in self.turns]
        return bool(own) and (not self.lost & set(own) or any(self.turns[i]["commits"] for i in own))

    def title(self, item):
        return writing._short(self.clean(item["title"], 100, count=False), 100)

    def clean(self, text, most, lines=False, count=True):
        """Hiding something can make a text longer than a reader accepts, so it is cut last."""
        text, hidden = _cleaned(text, self.root, lines)
        self.hidden += hidden if count else 0
        return text if len(text) <= most else text[:most - 1].rstrip() + "\u2026"

    def _pick(self, wanted):
        match = EXCERPT.fullmatch(wanted)
        words = match and match.group(2) and match.group(2).strip()
        if not match or match.group(2) is not None and not words:
            raise _Refused("--excerpt takes 'P12' for a whole prompt, or 'P12: exact words' from it or its reply.")
        ref = "P%d" % int(match.group(1))
        turn = next((t for t in self.page["turns"] if t["number"] == int(match.group(1))), None)
        if not turn:
            raise _Refused("There is no %s on this branch's page." % ref)
        item = next((item for item in self.highlights if turn["id"] in item["turns"]), None)
        if not item:
            raise _Refused("%s is in no highlight that would be shared, so an excerpt of it has no place." % ref)
        if words:
            source = next((name for name in ("prompt", "reply") if words in str(turn.get(name) or "")), None)
            if not source:
                raise _Refused("Those words are not in the prompt or reply of %s. They must be exact." % ref)
        else:
            source, words = "prompt", str(turn.get("prompt") or "")
        if len(words) > EXCERPT_CHARS:
            raise _Refused("That excerpt of %s has %d characters. The most is %d, so pick a piece: '%s: exact words'."
                           % (ref, len(words), EXCERPT_CHARS, ref))
        words = self.clean(words, EXCERPT_CHARS, lines=True)
        if not words:
            raise _Refused("%s has no text to share there." % ref)
        if len(self.excerpts[item["id"]]) == EXCERPTS:
            raise _Refused("At most %d excerpts fit in one highlight." % EXCERPTS)
        self.excerpts[item["id"]].append({"from": source, "text": words})

    def data(self):
        """The whole file, and nothing else is ever written."""
        numbers = {commit["hash"]: number for number, commit in enumerate(self.commits)}
        times = [commit["at"] for commit in self.commits] + _times(self.kept)
        runs = [run for turn in self.kept for run in turn.get("tests") or ()]
        gone = sum(not self._committed(item) for item in self.page["intent"] or ())
        if gone:
            self.left_out.append("%d of the aims, because none of their work was found in a commit." % gone)
        if self.lost:
            self.left_out.append("%s whose changes were not found in a commit, from the counts and dates too."
                                 % _many(len(self.lost), "prompt"))
        made = {"format": "agent-recap", "version": 1, "branch": self.page["branch"]["id"],
                "started_at": min(times, key=seconds, default=None), "ended_at": max(times, key=seconds, default=None),
                "prompts": len(self.kept),
                "tests": {key: runs[-1][key] for key in ("passed", "failed")} if runs else None,
                "summary": self.clean(self.page["summary"], writing.LONGEST["summary"], lines=True),
                "intent": [self.clean(item["text"], writing.LONGEST["text"]) for _, item in self.aims],
                "highlights": [self._highlight(item, numbers) for item in self.highlights],
                "commits": [{"at": commit["at"], "files": len(work_files(commit["files"])), "lines": lines}
                            for commit, lines in zip(self.commits, samples(self.commits))]}
        blank = sum(not commit["lines"] for commit in made["commits"])
        if blank:
            self.left_out.append("%s: no line is distinctive enough to find %s again in another clone."
                                 % (_many(blank, "commit"), "it" if blank == 1 else "them"))
        return made

    def _highlight(self, item, numbers):
        turns = [turn for turn in self.kept if turn["id"] in item["turns"]]
        hashes = [c for c in numbers if any(c in turn["commits"] for turn in turns)]
        changed = {path for turn in turns for file in turn["files"] for path in (file["path"], file.get("old_path"))}
        files = {file["path"] for commit in self.commits if commit["hash"] in hashes
                 for file in work_files(commit["files"])
                 if file["path"] in changed or file["old_path"] in changed}
        self.unfit |= {path for path in files if not _inside(path)}
        times = _times(turns)
        return {"id": item["id"], "title": self.clean(item["title"], writing.LONGEST["title"]),
                "reason": self.clean(item["reason"], writing.LONGEST["reason"]),
                "started_at": min(times, key=seconds, default=None), "ended_at": max(times, key=seconds, default=None),
                "prompts": len(turns), "files": sorted(filter(_inside, files))[:PATHS],
                "commits": [numbers[c] for c in hashes], "excerpts": self.excerpts[item["id"]]}


def _times(turns):
    return [turn[key] for turn in turns for key in ("started_at", "ended_at") if seconds(turn[key])]


def _many(count, thing):
    return "%d %s%s" % (count, thing, "" if count == 1 else "s")


def _written(data):
    """The file's text. Each commit is on one line, as nobody reads the hashes."""
    top = json.dumps({key: value for key, value in data.items() if key != "commits"}, ensure_ascii=False, indent=2)
    commits = ",\n".join("    " + json.dumps(commit) for commit in data["commits"])
    return "%s,\n  \"commits\": [%s]\n}\n" % (top[:-2], "\n%s\n  " % commits if commits else "")


def share(store, cwd, branch, without=(), excerpts=(), code=None):
    """Preview the shared file about a branch, or with the `code` of a preview, write it."""
    try:
        if code is None:
            return _show(store, cwd, branch, without, excerpts)
        if branch or without or excerpts:
            raise _Refused("--yes CODE writes what that preview showed, so it takes no other options.")
        return _publish(store, cwd, code)
    except _Refused as fault:
        print("Not shared. %s" % fault, file=sys.stderr)
        return 1


def _show(store, cwd, branch, without, excerpts):
    import pagedata             # which reads shared files through this module
    root = find_repo(cwd)[0]
    current = gitread.current_branch(root)
    if (git(cwd, "rev-parse", "--is-inside-work-tree") or "").strip() != "true":
        raise _Refused("This repo has no working tree to write the file in.")
    if not current:
        raise _Refused("No branch is checked out here, so the file could not be committed to one.")
    with store.lock():
        deletions = store.deletions()
    with open(pagedata.build(store, cwd, branch), encoding="utf-8") as handle:
        data = json.load(handle)
    name = data["branch"]["id"]
    if HIDDEN in name or public(name) != name:      # the page has hidden keys already
        raise _Refused("The branch's name holds an email address or what looks like a key, and the file would show it.")
    if data["writing"]["state"] not in ("current", "behind"):
        raise _Refused("Nothing has been written about branch %s yet. Run /agent-recap on it first."
                       % writing._short(name, 300))
    path = file_path(name)
    _check_place(root, path)
    # Read again: a page leaves out the diffs of large files.
    commits = pagedata._log(root, hashes=[commit["hash"] for commit in data["commits"]])
    made = _File(root, data, commits, without, excerpts)
    content = made.data()
    text = _written(content)
    if len(text.encode("utf-8", "replace")) > BYTES:
        raise _Refused("The file would be larger than the 1 MB that agent-recap reads.")
    if not _parsed(text.encode("utf-8", "replace"), path):
        raise _Refused("The file could not be read back, so it would help nobody. The branch's name may hold "
                       "invisible characters, or a text may be empty without them.")
    lines = _preview(path, content, _warnings(root, path, name, current, data, content, made), made)
    code = secrets.token_hex(4)
    with store.lock():
        if store.deletions() != deletions:
            raise _Refused("Recordings were deleted just now. Run this again.")
        for old in _previews(store):
            if not _is_fresh(read_json(old)):
                os.unlink(old)
        write_private(store.path("share", code + ".json"), json.dumps(
            {"made_at": time.time(), "deletions": deletions, "root": root, "path": path, "text": text}))
    print("\n".join([*lines, "", "To write exactly this, run `share --yes %s`, which works once, within a day. "
                     "Nothing is committed for you." % code]))
    return 0


def _previews(store):
    folder = store.path("share")
    return [os.path.join(folder, name) for name in (os.listdir(folder) if os.path.isdir(folder) else ())]


def _is_fresh(saved):
    return isinstance(saved, dict) and isinstance(saved.get("made_at"), (int, float)) \
        and abs(time.time() - saved["made_at"]) <= KEPT


def _publish(store, cwd, code):
    """Write what a preview showed. Nothing is worked out again, or text could get in that
    nobody has seen."""
    root = find_repo(cwd)[0]
    if not CODE.fullmatch(code):
        raise _Refused("--yes needs the code at the end of a preview. Run `share` without it for one.")
    with store.lock():
        kept = store.path("share", code + ".json")
        saved = read_json(kept)
        if not _is_fresh(saved) or saved["deletions"] != store.deletions():
            raise _Refused("No preview has the code %s. It was used, is more than a day old, or recordings were "
                           "deleted since. Run `share` without --yes for a new one." % code)
        if saved["root"] != root:
            raise _Refused("That preview was made in another checkout of this repo, %s."
                           % writing._short(saved["root"], 300))
        _check_place(root, saved["path"])
        _write(os.path.join(root, saved["path"]), saved["text"])
        os.unlink(kept)
    current = gitread.current_branch(root)
    print("Wrote %s, exactly as in the preview. %s\nNothing was committed. Once it is committed and pushed, "
          "it is as public as this repo." % (saved["path"], "Branch %s is checked out." % writing._short(current, 300)
                                             if current else "There is no branch checked out here."))
    return 0


def _check_place(root, path):
    if keeps_recordings(root):
        raise _Refused("%s holds your private recordings here, so no shared file can go there." % SHARED)
    folder, full = os.path.join(root, os.path.dirname(path)), os.path.join(root, path)
    for one in (folder, full):
        beside = os.listdir(os.path.dirname(one)) if os.path.lexists(one) else [os.path.basename(one)]
        if os.path.basename(one) not in beside:         # this disk ignores case, but git doesn't
            other = next((name for name in beside if name.lower() == os.path.basename(one)), "one in other letters")
            raise _Refused("There is already a %s here. Rename it to %s first, or nobody will find the file."
                           % (writing._short(other, 200), os.path.basename(one)))
    if os.path.lexists(folder) and not stat.S_ISDIR(os.lstat(folder).st_mode):
        raise _Refused("%s is a link or a file here, not a plain folder." % SHARED.rstrip("/"))
    if os.path.lexists(full) and not stat.S_ISREG(os.lstat(full).st_mode):
        raise _Refused("%s is not a plain file." % path)


def _write(full, text):
    """Replace the file in one step, with the usual permissions of a file in the repo."""
    folder = os.path.dirname(full)
    os.makedirs(folder, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="replace", newline="\n") as stream:
            stream.write(text)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(temporary, 0o666 & ~mask)
        os.replace(temporary, full)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def _warnings(root, path, name, current, data, content, made):
    notes = []
    if data["writing"]["state"] == "behind":
        notes.append("The text is behind: there are prompts it doesn't cover. Run /agent-recap to update it first.")
    if current != name:
        notes.append("This is about %s, but %s is checked out, so the file goes there." % (
            writing._short(name, 300), writing._short(current, 300)))
    if git(root, "check-ignore", "-q", "--", path) is not None:
        notes.append("The file is ignored by git, so committing it needs `git add -f`.")
    old = _open(os.path.join(root, path))
    if old is not None:
        by = _by_another(root, path)
        if by:
            notes.append("It replaces a file shared by %s." % by)
        before = _parsed(old, path)
        kept = [excerpt for item in content["highlights"] for excerpt in item["excerpts"]]
        gone = sum(excerpt not in kept for item in (before["highlights"] if before else ())
                   for excerpt in item["excerpts"])
        if gone:
            notes.append("%s in the file now will go, because %s not named in this command."
                         % (_many(gone, "excerpt"), "it was" if gone == 1 else "they were"))
        if not before:
            notes.append("It replaces a file that agent-recap can't read.")
    if made.lost:
        notes.append("Some prompts led to work that is in no commit. Check that the text doesn't tell about it.")
    unpushed = _unpushed(root, [commit["hash"] for commit in made.commits])
    if unpushed:
        notes.append("%d of these commits %s on no remote branch that this clone knows of. The file may tell about "
                     "%s before the code is out." % (unpushed, *(("is", "it") if unpushed == 1 else ("are", "them"))))
    if made.unfit:
        notes.append("Left out: %s with an email address, a key or characters that can't be shown. The repo has "
                     "them all the same." % _many(len(made.unfit), "file name"))
    if made.hidden:
        notes.append("Hidden: %d keys, email addresses or paths. Others may remain, so read the text." % made.hidden)
    return notes


def _unpushed(root, hashes):
    alone = (git(root, "rev-list", *hashes, "--not", "--remotes") or "").split() if hashes else ()
    return len(set(hashes) & set(alone))


def _by_another(root, path):
    """Who committed the file that is there now, if that was somebody else."""
    if _blobs(root, ["HEAD:" + path])[0] is None:
        return None
    row = (git(root, "log", "-1", "--no-show-signature", "--encoding=UTF-8", "--format=%an%x00%ae", "--", path)
           or "").rstrip("\n").split("\0")
    mine = [(git(root, "config", "user." + key) or "").strip() for key in ("name", "email")]
    if len(row) < 2 or row[0] == mine[0] or row[1] and row[1].lower() == mine[1].lower():
        return None
    return _person(row[0]) or "somebody else"


def _span(item):
    dates = "From %s to %s, " % (item["started_at"], item["ended_at"]) if item["started_at"] else "No dates, "
    return dates + _many(item["prompts"], "prompt")


def _preview(path, content, notes, made):
    """Every value in the file but the hashes."""
    lines = ["Nothing has been written yet. This would be written to %s" % path, "",
             "Once committed and pushed, the file is as public as this repo, and stays in its history.",
             "An agent wrote this text. It may mention work that isn't committed, so read all of it."]
    lines += ["", *("- " + note for note in notes)] if notes else []
    tests = content["tests"]
    lines += ["", "Branch: " + content["branch"], _span(content)]
    lines += ["Last test run: %d passed, %d failed" % (tests["passed"], tests["failed"])] if tests else []
    lines += ["", "Summary:", *("  " + line for line in content["summary"].split("\n")), "", "Intent:"]
    lines += ["  %s: %s" % (ref, text) for (ref, _), text in zip(made.aims, content["intent"])] or ["  (none)"]
    for number, item in enumerate(content["highlights"], 1):
        lines += ["", "Highlight %d (%s): %s" % (number, item["id"], item["title"]), "  " + item["reason"],
                  "  " + _span(item),
                  "  Commits: " + (", ".join(str(commit + 1) for commit in item["commits"]) or "none")]
        lines += ["  File: " + name for name in item["files"]]
        for excerpt in item["excerpts"]:
            lines += ["  Excerpt from a %s:" % excerpt["from"]]
            lines += ["  | " + line for line in excerpt["text"].split("\n")]
    lines += [] if content["highlights"] else ["", "No highlights."]
    lines += ["", "Commits, each with short hashes of some of its lines to find it by:"]
    lines += ["  %d: %s, %s" % (number, commit["at"], _many(commit["files"], "file"))
              for number, commit in enumerate(content["commits"], 1)] or ["  (none)"]
    lines += ["", "Left out:", "- Every prompt, reply, patch and test command%s." % (
        ", apart from the excerpts above" if any(item["excerpts"] for item in content["highlights"]) else "")]
    lines += ["- " + reason for reason in made.left_out]
    return lines + ["", "The file also says that it is from agent-recap, version 1."]
