"""Past sessions, read from Claude Code's own transcripts.

The transcript format is internal to Claude Code and changes between releases.
So everything here is tolerant: rows and files that cannot be understood are
skipped, and only facts that were found are filled in.

A recovered Turn carries `"source": "recovered"`. A Turn without that mark was
recorded live, and nothing here changes it beyond a missing model or token count.
"""

import bisect
import collections
import datetime
import difflib
import glob
import json
import os
import re
import time

from gitread import current_branch, git
import testruns
from snapshot import is_secret
from store import find_repo, hide_secrets, safe_id

EDIT_TOOLS = ("Edit", "MultiEdit", "Write")
LARGE_DIFF = 1000000        # characters
SLOW_DIFF = 20000           # lines; beyond this the edits' own hunks are used
STILL_RUNNING = 3600        # seconds since the last write, for a Turn with no ending
NOT_TYPED = re.compile(r"\s*(?:<(?:task-notification|system-reminder|command-name|command-message"
                       r"|local-command-[a-z]+|bash-(?:input|stdout|stderr))>"
                       r"|This session is being continued from a previous conversation)")
INTERRUPTED = "[Request interrupted by user"


# ---------------------------------------------------------------- public

def recover(store, cwd):
    """Copy this repo's past sessions into the store. Returns how many are new."""
    places = _Places(store.git_dir, cwd)
    reader = _Reader()
    sessions = []
    for path in _files_of(places):
        try:
            turns = reader.session(path)
        except Exception:       # one unreadable file must not cost the others
            continue
        sessions.append((os.path.basename(path)[:-len(".jsonl")], path, turns))
    for root in reader.worktrees:
        places.add_worktree(root)
    found = []
    for session_id, path, turns in sessions:
        ready = []
        for turn in turns:
            try:
                checkout = places.checkout(turn.cwd)
                if checkout and turn.started_at:
                    ready.append(turn.finish(places, checkout, path))
            except Exception:
                continue
        if ready:
            found.append((session_id, path, ready))
    return _save(store, found)


def fill_gaps(store, sessions):
    """Set the model and tokens that hooks do not report, in place, and save them."""
    for session in sessions:
        path = session.get("transcript")
        gaps = [t for t in session.get("turns", []) if _has_gap(t)]
        if not gaps or not path or not os.path.isfile(path):
            continue
        reader = _Reader()
        try:
            reader.session(path)
        except Exception:
            continue
        # Hooks may have written since `sessions` was read, so the stored copy is
        # changed too, rather than replaced by ours.
        with store.lock():
            stored = store.session(session["id"]) or {"turns": []}
            changed = [_fill(t, reader.prompts) for t in stored["turns"] if _has_gap(t)]
            if any(changed):
                store.save_session(stored)
        for turn in gaps:
            _fill(turn, reader.prompts)


def _has_gap(turn):
    return (not _recovered(turn) and turn.get("state") != "open"
            and (turn.get("model") is None or turn.get("tokens") is None))


def _fill(turn, prompts):
    """Fill a live Turn's gaps. Returns whether anything was found."""
    read = prompts.get(turn["id"])
    before = turn.get("model"), turn.get("tokens"), turn.get("ended_by")
    if read and before[0] is None:
        turn["model"] = read.model
    if read and before[1] is None:
        turn["tokens"] = read.tokens
    if read and read.interrupted and turn["state"] == "interrupted":    # the hook can miss it
        turn["ended_by"] = "user"
    return before != (turn.get("model"), turn.get("tokens"), turn.get("ended_by"))


# ---------------------------------------------------------------- saving

def _recovered(turn):
    return turn.get("source") == "recovered"


def _moment(turn):
    return turn.get("started_at"), hide_secrets(turn.get("prompt"))


def _save(store, found):
    """Merge what was read into the store. Live Turns are never replaced, deleted
    ones stay deleted, and a file is only written when its contents differ."""
    with store.lock():
        stored = {s["id"]: s for s in store.sessions()}
        home = {}       # where a Turn is already kept, by ID and, as copies can lack that, by time
        for session in stored.values():
            for turn in session["turns"]:
                home[turn["id"]] = home[_moment(turn)] = session["id"]
        merged, patches, new = [], {}, 0
        for session_id, path, ready in found:
            old = stored.get(session_id)
            before = (old or {}).get("turns", [])
            turns = {t["id"]: t for t in before}
            live = [t for t in before if not _recovered(t)]
            live_ids = {t["id"] for t in live}
            first_live = min((t.get("started_at") or "" for t in live), default=None)
            added = False
            for turn, patch, has_prompt_id in ready:
                if turn["id"] in live_ids or store.is_deleted(turn):
                    continue
                # A fork or resumed copy: the session that has the Turn keeps it.
                if session_id != home.get(turn["id"], home.get(_moment(turn), session_id)):
                    continue
                # Without a prompt ID, a Turn recorded live cannot be recognised.
                if live and not has_prompt_id and turn["started_at"] >= first_live:
                    continue
                added = True
                turns[turn["id"]] = turn
                patches[turn["id"]] = patch
                home[turn["id"]] = home[_moment(turn)] = session_id
            if not added:
                continue
            new += not any(_recovered(t) for t in before)
            ordered = sorted(turns.values(), key=lambda t: t.get("started_at") or "")
            session = dict(old) if old else {
                "version": 1, "id": session_id, "agent": "claude-code", "source": "recovered",
                "transcript": path}
            session["turns"] = ordered
            session["started_at"] = ordered[0]["started_at"]
            if not live:
                session["ended_at"] = ordered[-1]["ended_at"]
            merged.append(session)

        _mark_shared({**stored, **{s["id"]: s for s in merged}}.values(), patches)
        for turn_id, patch in patches.items():
            if hide_secrets(patch) != store.patch(turn_id) or \
                    not os.path.exists(store.path("patches", safe_id(turn_id) + ".json")):
                store.save_patch(turn_id, patch)
        for session in merged:
            if hide_secrets(session) != stored.get(session["id"]):
                store.save_session(session)
    return new


def _mark_shared(sessions, fresh):
    """Mark the freshly read Turns that overlap another session in one checkout."""
    by_checkout = collections.defaultdict(list)
    for session in sessions:
        for turn in session["turns"]:
            by_checkout[turn.get("checkout")].append(
                (turn.get("started_at") or "", turn.get("ended_at") or "9999", session["id"], turn))
    for spans in by_checkout.values():
        for start, end, owner, turn in spans:
            if turn["id"] in fresh and _recovered(turn):
                turn["shared"] = any(other != owner and begin < end and start < finish
                                     for begin, finish, other, _ in spans)


# ---------------------------------------------------------------- finding files

def _files_of(places):
    """Transcripts with a row from this repo, the ones created first leading, so
    that a copy made by resume or fork comes after its original."""
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    scanned = []
    for path in glob.glob(os.path.join(glob.escape(config), "projects", "*", "*.jsonl")):
        try:
            folders, moves = _scan(path)
            info = os.stat(path)
        except Exception:       # one unreadable file must not cost the others
            continue
        created = getattr(info, "st_birthtime", info.st_mtime)
        scanned.append((created, info.st_mtime, path, folders))
        for origin, worktree in moves:
            if places.checkout(origin):
                places.add_worktree(worktree)
    return [path for _, _, path, folders in sorted(scanned, key=lambda s: s[:3])
            if any(places.checkout(folder) for folder in folders)]


def _scan(path):
    """The folders a transcript worked in, and (from, to) for each worktree it
    entered. Searches the bytes, because parsing every project's rows is slow."""
    key = b'"cwd":'
    folders, moves = set(), set()
    with open(path, "rb") as handle:
        for line in handle:
            at = line.find(key)
            while at >= 0:
                start = line.find(b'"', at + len(key)) + 1
                end = line.find(b'"', start)
                folders.add(line[start:end])
                at = line.find(key, end) if 0 < start < end else -1
            if b'"worktree-state"' in line:
                state = (_parse(line) or {}).get("worktreeSession") or {}
                if state.get("originalCwd") and state.get("worktreePath"):
                    moves.add((state["originalCwd"], state["worktreePath"]))
    names = set()
    for raw in folders:
        try:
            names.add(json.loads(b'"' + raw + b'"'))
        except ValueError:
            continue
    return names, moves


def _parse(line):
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return _clean(row) if isinstance(row, dict) else None


def _clean(row):
    """`row` with the fields every row shares either usable or absent, so that
    nothing odd in one of them reaches the store or stops the rows after it."""
    for name in ("uuid", "promptId", "cwd", "gitBranch"):
        row[name] = _word(row.get(name))
    row["timestamp"] = _time(row.get("timestamp"))
    if "worktreeSession" in row:
        row["worktreeSession"] = _words(row["worktreeSession"])
    return row


def _word(value):
    """`value` if it can be an ID, name or path, else None."""
    if not isinstance(value, str) or "\0" in value:
        return None
    try:
        value.encode()
    except UnicodeEncodeError:      # half of a surrogate pair
        return None
    return value or None


def _words(value):
    """The usable names and paths in a dict; empty for anything else."""
    return {k: v for k, v in value.items() if _word(v)} if isinstance(value, dict) else {}


def _time(stamp):
    """An ISO time in UTC ending in Z, or None if `stamp` is not a time."""
    if not isinstance(stamp, str):
        return None
    try:
        # Python 3.9 reads only some fractions, and no Z.
        moment = datetime.datetime.fromisoformat(re.sub(r"\.\d+", "", stamp).replace("Z", "+00:00"))
        if moment.year < 2000:
            return None
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?Z", stamp):
            return stamp
        if moment.tzinfo:
            moment = moment.astimezone(datetime.timezone.utc)
        return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    except (ValueError, OverflowError):
        return None


def _rows(path):
    # Reading bytes splits on "\n" alone; text such as U+2028 stays inside its row.
    with open(path, "rb") as handle:
        for line in handle:
            row = _parse(line)
            if row:
                yield row


class _Places:
    """Which checkout of this repo a path is in, including worktrees since deleted."""

    def __init__(self, git_dir, cwd):
        self.git_dir = git_dir
        self.cwd = cwd
        self.gone = set()
        self.known = {}
        self.moves = {}
        for line in (git(cwd, "worktree", "list", "--porcelain") or "").split("\n"):
            if line.startswith("worktree "):
                self.add_worktree(line[len("worktree "):])

    def add_worktree(self, root):
        if not os.path.isabs(root):
            return
        root = os.path.realpath(root)
        if root not in self.gone and not os.path.exists(os.path.join(root, ".git")):
            self.gone.add(root)
            self.known.clear()

    def checkout(self, folder):
        """The checkout root holding `folder`, or None when it is not this repo's."""
        if not isinstance(folder, str) or not os.path.isabs(folder):
            return None
        if folder not in self.known:
            self.known[folder] = self._look(folder)
        return self.known[folder]

    def _look(self, folder):
        try:
            path = os.path.realpath(folder)
            for root in self.gone:
                if path == root or path.startswith(root + os.sep):
                    return root
            found = find_repo(path)
        except (OSError, ValueError):
            return None
        if not found or found[1] != self.git_dir:
            return None
        # A deleted worktree inside the main checkout would pass for a subfolder of it.
        inside = re.match(re.escape(os.path.join(found[0], ".claude", "worktrees") + os.sep)
                          + r"[^/]+", path)
        return inside.group() if inside else found[0]

    def relative(self, path):
        """(checkout, path within it) for a file, or None outside this repo."""
        folder, name = os.path.split(_word(path) or "")
        checkout = self.checkout(folder)
        if not checkout or not name:
            return None
        inside = os.path.relpath(os.path.join(os.path.realpath(folder), name), checkout)
        return None if inside.split(os.sep)[0] in ("..", ".git") else (checkout, inside)

    def ignored(self, checkout, paths):
        """Those of `paths` git ignores. Live snapshots skip them too."""
        where = checkout if os.path.isdir(checkout) else self.cwd
        return set((git(where, "check-ignore", "--", *paths) or "").split("\n"))

    def branch(self, checkout, at):
        """The branch checked out at a moment, from git's own log of HEAD moves.
        None when the log does not reach back that far."""
        if checkout not in self.moves:
            self.moves[checkout] = self._read_moves(checkout)
        first, times, names, earliest = self.moves[checkout]
        moment = _seconds(at)
        if first is None or moment < first:
            return None
        index = bisect.bisect_right(times, moment)
        return names[index - 1] if index else earliest

    def first_branch(self, checkout):
        return self.moves[checkout][3]

    @staticmethod
    def _read_moves(checkout):
        """(time of the first entry, times of moves, branch after each, branch before any)"""
        log = git(checkout, "reflog", "show", "--date=unix", "--format=%gd%x09%gs", "HEAD") \
            if os.path.isdir(checkout) else None
        first, times, names, earliest = None, [], [], None
        for line in reversed((log or "").split("\n")):
            entry = re.match(r"HEAD@\{(\d+)[^}]*\}\t(.*)", line)
            if not entry:
                continue
            first = first or int(entry.group(1))
            move = re.match(r"checkout: moving from (\S+) to (\S+)", entry.group(2))
            if move:
                was, now = (None if re.fullmatch(r"[0-9a-f]{7,40}|HEAD", n) else n
                            for n in move.groups())
                earliest = earliest if times else was
                times.append(int(entry.group(1)))
                names.append(now)
        if not times and os.path.isdir(checkout):
            earliest = current_branch(checkout)
        return first, times, names, earliest


def _seconds(stamp):
    return datetime.datetime.fromisoformat(re.sub(r"\.\d+", "", stamp).replace("Z", "+00:00")).timestamp()


# ---------------------------------------------------------------- reading rows

class _Turn:
    def __init__(self, row, prompt, worktree=None):
        self.prompt_id = row.get("promptId")
        self.row_id = row.get("uuid")
        self.prompt = prompt
        self.cwd = row.get("cwd")
        self.git_branch = row.get("gitBranch")
        self.worktree = worktree or {}
        self.started_at = self.ended_at = row.get("timestamp")
        self.reply = self.reply_message = self.model = self.tokens = None
        self.interrupted = self.finished = self.last = False
        self.tools, self.skills = collections.Counter(), collections.Counter()
        self.subagents = []
        self.tests = []
        self.edits = []

    def finish(self, places, checkout, path):
        """(Turn, Patch, whether the ID is the prompt's own) in the store's format."""
        if self.interrupted:
            state = "interrupted"
        elif self.finished:
            state = "done"
        elif self.last and time.time() - os.path.getmtime(path) < STILL_RUNNING:
            state = "open"
        else:
            state = "interrupted"
        turn = {
            "id": self.prompt_id or self.row_id, "source": "recovered",
            "prompt": self.prompt, "reply": self.reply if state == "done" else None,
            "started_at": self.started_at,
            "ended_at": None if state == "open" else max(self.started_at, self.ended_at or ""),
            "state": state, "branch": self._branch(places, checkout), "checkout": checkout,
            "head_before": None, "head_after": None,
            "tools": dict(self.tools), "subagents": self.subagents,
            "model": self.model, "tokens": self.tokens, "tests": self.tests, "shared": False}
        if self.skills:
            turn["skills"] = dict(self.skills)
        if self.interrupted:
            turn["ended_by"] = "user"
        return turn, _patch(self.edits, places), bool(self.prompt_id)

    def _branch(self, places, checkout):
        # The row's own branch is often "HEAD" or another checkout's, so git comes first.
        named = self.git_branch if self.git_branch != "HEAD" else None
        entered = self.worktree.get("worktreePath")
        if entered and os.path.realpath(entered) == checkout \
                and named in (None, self.worktree.get("originalBranch")):
            named = self.worktree.get("worktreeBranch") or named
        # With neither, the folder was probably not a repo yet: the first branch is the best guess.
        return places.branch(checkout, self.started_at) or named or places.first_branch(checkout)


class _Reader:
    """Turns transcripts into Turns. One reader takes all of a repo's files, so a
    row, message or tool call copied between them counts once."""

    def __init__(self):
        self.rows = {}          # row ID -> the Turn it belongs to
        self.prompts = {}       # prompt ID -> Turn, notifications included
        self.calls = {}         # tool call ID -> (Turn, tool name, command)
        self.answered = set()
        self.messages = set()
        self.worktrees = set()  # where subagents worked

    def session(self, path):
        """The Turns that begin in this file, with their subagents' work."""
        turns = []
        current = command = worktree = None
        for row in _rows(path):
            try:
                kind, row_id = row.get("type"), row.get("uuid")
                if kind == "worktree-state":
                    worktree = row.get("worktreeSession")
                if kind not in ("user", "assistant", "system", "attachment"):
                    continue
                known = self.rows.get(row_id)
                if known:
                    current, command = known, None
                    if known.row_id == row_id:      # some copies lack the prompt's ID
                        known.prompt_id = known.prompt_id or row.get("promptId")
                    continue
                if kind == "user" and not _has_result(row):
                    text = _text(row)
                    if text.startswith(INTERRUPTED):
                        if current:
                            current.interrupted = True
                            current.ended_at = row.get("timestamp") or current.ended_at
                    elif _typed(row, text) and current and row.get("promptId") \
                            and row["promptId"] == current.prompt_id:
                        current.prompt += "\n\n" + text      # sent together as one prompt
                    elif _typed(row, text):
                        current, command = _Turn(row, _as_typed(text), worktree), None
                        turns.append(current)
                    elif text.startswith("<command-name>"):
                        # Most built-in commands only change a setting. One that
                        # the agent answers, such as /goal, is a prompt.
                        command = _Turn(row, _as_typed(text), worktree)
                    elif row.get("origin") or row.get("isCompactSummary"):
                        command = None
                elif kind == "assistant" and command and not _is_notice(row):
                    current, command = command, None
                    turns.append(current)
                if not current:
                    continue
                # A prompt without a readable time takes that of the row after it.
                current.started_at = current.started_at or row["timestamp"]
                if row_id:
                    self.rows[row_id] = current
                if row.get("promptId") and not command:
                    self.prompts.setdefault(row["promptId"], current)
                if kind == "system":
                    if row.get("subtype") == "turn_duration":
                        current.finished = True
                elif kind == "attachment":
                    _add_queued(row, current)
                else:
                    self._work(row, current, main=not row.get("isSidechain"))
            except Exception:       # a row in a shape we do not know
                continue
        for turn in turns:
            if turn.prompt_id:
                self.prompts[turn.prompt_id] = turn
        if turns:
            turns[-1].last = True
        self._subagents(path[:-len(".jsonl")])
        return turns

    def _subagents(self, folder):
        found = []
        for path in glob.glob(os.path.join(glob.escape(folder), "subagents", "**", "agent-*.jsonl"),
                              recursive=True):
            try:
                with open(path[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as handle:
                    meta = json.load(handle)
            except (OSError, ValueError):
                meta = {}
            depth = meta.get("spawnDepth") if isinstance(meta, dict) else None
            found.append((depth if isinstance(depth, int) else 1, path, _words(meta)))
        # A subagent's own subagents come later: the call that started them is in its file.
        for _, path, meta in sorted(found, key=lambda f: f[:2]):
            try:
                self._subagent(path, meta)
            except Exception:
                continue

    def _subagent(self, path, meta):
        owner = self.calls.get(meta.get("toolUseId"), (None,))[0]
        listed = False
        for row in _rows(path):
            try:
                if row.get("type") not in ("user", "assistant") or row.get("uuid") in self.rows:
                    continue
                owner = owner or self.prompts.get(row.get("promptId"))
                if not owner:
                    continue
                if not listed:
                    listed = True
                    owner.subagents.append(
                        {"id": os.path.basename(path)[len("agent-"):-len(".jsonl")],
                         "type": meta.get("agentType"), "description": meta.get("description")})
                    if meta.get("worktreePath"):
                        self.worktrees.add(meta["worktreePath"])
                if row.get("uuid"):
                    self.rows[row["uuid"]] = owner
                self._work(row, owner, main=False)
            except Exception:       # a row in a shape we do not know
                continue

    def _work(self, row, turn, main):
        """Add one row's tokens, tools, edits and tests to a Turn."""
        if row["type"] == "user":
            if _has_result(row):
                self._result(row, turn, main)
            return
        if main:
            turn.ended_at = row.get("timestamp") or turn.ended_at
        if _is_notice(row):
            return
        message = row["message"]
        message_id = message.get("id") or row.get("uuid")
        if main:
            turn.model = _word(message.get("model")) or turn.model
            turn.finished = message.get("stop_reason") not in (None, "tool_use")
        if message_id not in self.messages and isinstance(message.get("usage"), dict):
            # Every row of a streamed message repeats the same usage.
            self.messages.add(message_id)
            turn.tokens = (turn.tokens or 0) + _total(message["usage"])
        for block in _blocks(row):
            if block.get("type") == "text" and main and (block.get("text") or "").strip():
                same = turn.reply_message == message_id
                turn.reply = turn.reply + "\n\n" + block["text"] if same else block["text"]
                turn.reply_message = message_id
            elif block.get("type") == "tool_use" and block.get("id") not in self.calls:
                command = (block.get("input") or {}).get("command")
                self.calls[block.get("id")] = (turn, block.get("name"), command)
                turn.tools[str(block.get("name"))] += 1
                skill = testruns.skill_name(block.get("name"), block.get("input"))
                if skill:
                    turn.skills[skill] += 1

    def _result(self, row, turn, main):
        block = next(b for b in _blocks(row) if b.get("type") == "tool_result")
        call = block.get("tool_use_id")
        if call in self.answered:
            return
        self.answered.add(call)
        turn, name, command = self.calls.get(call, (turn, None, None))
        if main:
            turn.ended_at = max(turn.ended_at or "", row.get("timestamp") or "") or None
        result = row.get("toolUseResult")
        if name in EDIT_TOOLS and isinstance(result, dict) and not block.get("is_error"):
            turn.edits.append(_edit(result))
        elif name == "Bash":
            if isinstance(result, dict):
                output = "%s\n%s" % (result.get("stdout") or "", result.get("stderr") or "")
                turn.edits.extend(_bash_edits(result.get("bashEditDiff")))
            else:
                output = result if isinstance(result, str) else _join(block.get("content"))
            tests = testruns.read(command, output)
            if tests:
                turn.tests.append(tests)


def _blocks(row):
    content = (row.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content or [] if isinstance(b, dict)]


def _has_result(row):
    return any(b.get("type") == "tool_result" for b in _blocks(row))


def _join(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))


def _text(row):
    return _join((row.get("message") or {}).get("content")).strip()


def _is_notice(row):
    """Text Claude Code wrote in the agent's place, such as an API error."""
    return bool(row.get("isApiErrorMessage")) or row["message"].get("model") == "<synthetic>"


def _kind(origin):
    return origin.get("kind") if isinstance(origin, dict) else origin


def _typed(row, text):
    """Whether a person sent this row as a prompt."""
    if row.get("isMeta") or row.get("isCompactSummary") or row.get("isSidechain"):
        return False
    if _kind(row.get("origin")) not in (None, "human"):
        return False
    if text.startswith("<command-message>"):        # a skill or custom command
        return True
    return bool(text or _blocks(row)) and not NOT_TYPED.match(text)


def _as_typed(text):
    """A slash command as the person typed it; other prompts unchanged."""
    name = re.search(r"<command-name>\s*(.*?)\s*</command-name>", text, re.S)
    if not name or not text.startswith(("<command-message>", "<command-name>")):
        return text or "[image]"
    arguments = re.search(r"<command-args>(.*)</command-args>", text, re.S)
    typed = "/" + name.group(1).lstrip("/")
    return (typed + " " + arguments.group(1).strip()).strip() if arguments else typed


def _add_queued(row, turn):
    """A message typed while the agent worked joins the Turn it steered."""
    note = row.get("attachment") or {}
    if note.get("type") == "queued_command" and _kind(note.get("origin")) == "human" \
            and not note.get("isMeta") and not row.get("isSidechain"):
        text = _join(note.get("prompt")).strip()
        if text:
            turn.prompt += "\n\n" + text


def _total(usage):
    names = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    return sum(usage[n] for n in names if isinstance(usage.get(n), int))


# ---------------------------------------------------------------- patches

def _edit(result):
    """One Edit or Write as texts and hunks. A text is None when the transcript
    does not hold it, and `before` is "" for a new file."""
    created = result.get("type") == "create"
    before, after = "" if created else result.get("originalFile"), result.get("content")
    if not isinstance(result["filePath"], str) or \
            not all(text is None or isinstance(text, str) for text in (before, after)):
        raise TypeError("not an edit we can read")
    return {"path": result["filePath"], "before": before, "after": after,
            "hunks": _hunks(result.get("structuredPatch")), "credit": "agent",
            "created": created, "deleted": False}


def _bash_edits(diff):
    """The files a Bash command changed, when Claude Code noted a diff. It compares
    the folder before and after, so the change is not certain to be the agent's."""
    files = diff.get("files") if isinstance(diff, dict) else None
    return [{"path": f["filePath"], "before": None, "after": None, "hunks": _hunks(f.get("hunks")),
             "credit": "shared" if diff.get("shared") else "prompt",
             "created": bool(f.get("created")), "deleted": bool(f.get("deleted"))}
            for f in files or [] if isinstance(f, dict) and isinstance(f.get("filePath"), str)]


def _hunks(value):
    names = ("oldStart", "oldLines", "newStart", "newLines")
    return [h for h in value or [] if isinstance(h, dict) and isinstance(h.get("lines"), list)
            and all(isinstance(h.get(n), int) for n in names)
            and all(isinstance(line, str) for line in h["lines"])]


def _patch(edits, places):
    """One Turn's edits as a Patch. Successive edits to a file become one diff
    where its text is known, so lines written and then replaced do not count."""
    files = {}
    for edit in edits:
        where = places.relative(edit["path"])
        if where:
            files.setdefault(where, []).append(edit)
    ignored = {}
    for checkout in {checkout for checkout, _ in files}:
        ignored[checkout] = places.ignored(checkout, [p for c, p in files if c == checkout])
    changed = [_file(path, steps) for (checkout, path), steps in files.items()
               if path not in ignored[checkout]]
    return {"files": [f for f in changed if f]}


def _file(path, edits):
    created, deleted = edits[0]["created"], edits[-1]["deleted"]
    diff = "" if created and deleted else _diff(edits)
    if created and deleted or not (diff or created or deleted):
        return None
    lines = diff.split("\n")
    credits = {e["credit"] for e in edits}
    omitted = "secret" if is_secret(path) else "large" if len(diff) > LARGE_DIFF else None
    return {"path": path, "old_path": None,
            "status": "added" if created else "deleted" if deleted else "modified",
            "added": sum(line.startswith("+") for line in lines),
            "removed": sum(line.startswith("-") for line in lines),
            "credit": next(c for c in ("agent", "shared", "prompt") if c in credits),
            "omitted": omitted, "diff": "" if omitted else diff}


def _diff(edits):
    parts = []          # [before, after], or finished hunks when a text is unknown
    for edit in edits:
        before, after = edit["before"], edit["after"]
        previous = parts[-1] if parts and isinstance(parts[-1], list) else None
        if before is None and previous:
            before = previous[1]
        if after is None and before is not None:
            after = _apply(before, edit["hunks"])
        if before is None or after is None \
                or before and before.count("\n") + after.count("\n") > SLOW_DIFF:
            parts.append(_format(edit["hunks"]))
        elif previous and previous[1] == before:
            previous[1] = after
        else:
            parts.append([before, after])
    texts = (_compare(*p) if isinstance(p, list) else p for p in parts)
    return "\n".join(t for t in texts if t)


def _lines(text):
    parts = text.split("\n")
    return [part + "\n" for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def _apply(text, hunks):
    """`text` after `hunks`, or None if they do not fit it."""
    lines = _lines(text)
    if not hunks:
        return None
    for hunk in sorted(hunks, key=lambda h: h["oldStart"], reverse=True):
        old, new, last = [], [], ""
        for line in hunk["lines"]:
            if line.startswith("\\"):       # "\ No newline at end of file"
                for side in {" ": (old, new), "-": (old,), "+": (new,)}.get(last, ()):
                    side[-1] = side[-1][:-1]
                continue
            last = line[:1]
            if last in (" ", "-"):
                old.append(line[1:] + "\n")
            if last in (" ", "+"):
                new.append(line[1:] + "\n")
        start = max(hunk["oldStart"] - 1, 0)
        if lines[start:start + len(old)] != old:
            return None
        lines[start:start + len(old)] = new
    return "".join(lines)


def _compare(before, after):
    out = []
    for line in list(difflib.unified_diff(_lines(before), _lines(after), n=3))[2:]:
        out.append(line[:-1] if line.endswith("\n") else line + "\n\\ No newline at end of file")
    return "\n".join(out)


def _format(hunks):
    out = []
    for hunk in hunks:
        # Git numbers an empty side by the line before it, which is 0 in an empty file.
        old, new = (hunk[side + "Start"] - (not hunk[side + "Lines"] and hunk[side + "Start"] > 0)
                    for side in ("old", "new"))
        out.append("@@ -%d,%d +%d,%d @@" % (old, hunk["oldLines"], new, hunk["newLines"]))
        out.extend(hunk["lines"])
    return "\n".join(out)
