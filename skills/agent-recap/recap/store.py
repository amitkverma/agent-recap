"""The private recordings folder. The only module that reads or writes it.

    ~/.agent-recap/
        bin/recap/                 the installed copy the hook runs
        <repo id>/
            deleted.json           what the user deleted, so recovery skips it
            repo.json              which repo this is, and whether it is on
            sessions/<id>.json     one Session and its Turns
            patches/<turn>.json    what one Turn changed
            outside.jsonl          changes made between Turns
            state/                 locks, open-turn bookkeeping, latest snapshots
            page/                  generated page data
            writing/<branch>.json  the summary, intent and highlights of a branch
            briefs/                what a helper agent reads before writing them
            share/<code>.json      a file the user may still agree to share

Everything is created readable by the user alone, and known key patterns are
hidden before any text is written.
"""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import time

SECRETS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{30,}|\bglpat-[A-Za-z0-9_-]{20,}"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bAIza[A-Za-z0-9_-]{35}"
    r"|\bxox[abprs]-[A-Za-z0-9-]{20,}|\b[rs]k_live_[A-Za-z0-9]{20,}"
    r"|\beyJ[A-Za-z0-9_-]{15,8000}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]*",
    re.S,
)
# Every match holds one of these. Looking for them first is far cheaper, and a
# long session is checked in full on every save.
HINTS = ("PRIVATE KEY", "sk-", "ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "glpat-",
         "AKIA", "ASIA", "AIza", "xox", "k_live_", "eyJ")
KEY_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")
KEY_LINE = re.compile(r"[+\- ]?[ \t]*[\"']?[A-Za-z0-9+/=\\]*\r?")      # as it is, or in a diff
HIDDEN = "[hidden]"
# Its first part is limited, or a long title without a space takes minutes to check.
EMAIL = re.compile(r"[\w.+-]{1,80}@[\w-]+(?:\.[\w-]+)*\.[A-Za-z]{2,}(?::[^\s'\"]+)?")
DAMAGED = ".damaged-"       # then hex: ends the name of a branch's text that was moved aside
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def home():
    return os.environ.get("AGENT_RECAP_HOME") or os.path.expanduser("~/.agent-recap")


def hide_secrets(value):
    """`value` with known key patterns replaced, through lists and dicts."""
    if isinstance(value, str):
        return _hide_tails(SECRETS.sub(HIDDEN, value)) if any(hint in value for hint in HINTS) else value
    if isinstance(value, list):
        return [hide_secrets(item) for item in value]
    if isinstance(value, dict):
        return {hide_secrets(key): hide_secrets(item) for key, item in value.items()}
    return value


def public(text):
    """`text` without email addresses, or this user's home folder."""
    home_folder = os.path.expanduser("~")
    text = EMAIL.sub("[email]", text)
    return text.replace(home_folder, "~") if len(home_folder) > 1 else text


def _hide_tails(text):
    """Hide keys whose first lines are missing, as in part of a diff: every line
    that could be key material, back from an END line with no BEGIN."""
    kept, done = [], 0
    for end in KEY_END.finditer(text):
        start = end.start()
        while start > done:
            line = text.rfind("\n", done, start - 1) + 1 or done
            if not KEY_LINE.fullmatch(text[line:start].rstrip("\n")):
                # Words can share the first line with the key.
                start = line + re.search(r"[A-Za-z0-9+/=\\]*\Z", text[line:start].rstrip("\n")).start() \
                    if start == end.start() else start
                break
            start = line
        kept += [text[done:start], HIDDEN]
        done = end.end()
    return "".join(kept) + text[done:]


def has_secret(text):
    return hide_secrets(text) != text


def _started(item):
    """When a Session or Turn started, or "" if that can't be compared."""
    at = item.get("started_at")
    return at if isinstance(at, str) else ""


def find_repo(cwd):
    """(checkout root, shared git folder) for `cwd`, or None outside a repo.

    Reads the .git entry directly instead of running git, because the hook asks
    this on every event in every folder, including ones that are not recorded.
    """
    path = os.path.realpath(cwd)
    while True:
        dot_git = os.path.join(path, ".git")
        if os.path.isdir(dot_git):
            return path, os.path.realpath(dot_git)
        if os.path.isfile(dot_git):
            with open(dot_git, encoding="utf-8", errors="replace") as handle:
                target = handle.read().partition("gitdir:")[2].strip()
            git_dir = os.path.realpath(os.path.join(path, target))
            common = os.path.join(git_dir, "commondir")
            if os.path.isfile(common):
                with open(common, encoding="utf-8") as handle:
                    git_dir = os.path.realpath(os.path.join(git_dir, handle.read().strip()))
            return path, git_dir
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def safe_id(value):
    """`value` if it can be a file name, else a hash of it."""
    value = str(value)
    return value if SAFE_ID.fullmatch(value) else hashlib.sha256(value.encode()).hexdigest()[:32]


def make_private(folder):
    """Create `folder` and any missing parents, all closed to other users.
    `os.makedirs` would leave the parents open."""
    if not os.path.isdir(folder):
        make_private(os.path.dirname(folder))
        with contextlib.suppress(FileExistsError):
            os.mkdir(folder, 0o700)


def write_private(path, text):
    """Replace `path` in one step, readable by the user alone."""
    make_private(os.path.dirname(path))
    handle, temporary = tempfile.mkstemp(dir=os.path.dirname(path))   # created 0600
    try:
        with os.fdopen(handle, "w", encoding="utf-8", errors="replace") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def _names(folder):
    return os.listdir(folder) if os.path.isdir(folder) else []


def read_json(path, fallback=None):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, RecursionError):
        return fallback


class Store:
    """One repo's recordings. Build it with `Store.at(cwd)`."""

    def __init__(self, git_dir):
        self.git_dir = git_dir
        base = os.path.dirname(git_dir) if os.path.basename(git_dir) == ".git" else git_dir
        self.name = os.path.basename(base)
        digest = hashlib.sha256(git_dir.encode()).hexdigest()[:10]
        self.id = re.sub(r"[^A-Za-z0-9._-]+", "-", self.name).lstrip(".-")[:60] + "-" + digest
        self.root = os.path.join(home(), self.id)

    @classmethod
    def at(cls, cwd):
        """The store for the repo containing `cwd`, or None outside a repo."""
        found = find_repo(cwd)
        return cls(found[1]) if found else None

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    # on and off -------------------------------------------------------

    def is_on(self):
        return bool((read_json(self.path("repo.json")) or {}).get("on"))

    def turn_on(self, on=True):
        with self.lock():
            if self.is_on() != on:
                # What happens while recording is off must not be picked up later.
                self._forget_work(end_turns=True)
            self._set_on(on)

    def _set_on(self, on):
        os.chmod(home(), 0o700)
        record = read_json(self.path("repo.json")) or {}
        record.update({"version": 1, "name": self.name, "git_dir": self.git_dir, "on": on})
        write_private(self.path("repo.json"), json.dumps(record, indent=1))

    def _forget_work(self, end_turns=False):
        """Delete the snapshots and the notes that depend on them. With
        `end_turns`, also end every Turn still open. Call it holding the lock."""
        shutil.rmtree(self.path("state", "snapshots"), ignore_errors=True)
        notes = self.path("state", "live.json")
        if not end_turns:
            live = read_json(notes)
            if live:
                write_private(notes, json.dumps({**live, "spans": [], "latest": {}}))
            return
        with contextlib.suppress(FileNotFoundError):
            os.unlink(notes)
        for session in self.sessions():
            open_turns = [t for t in session["turns"] if t.get("state") == "open"]
            for turn in open_turns:
                turn.update({"state": "interrupted", "incomplete": True,
                             "ended_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            if open_turns:
                self.save_session(session)

    @contextlib.contextmanager
    def lock(self, wait=None):
        """Hold this repo's lock. Hooks run in parallel, so every
        read-change-write goes inside one. Not re-entrant. With `wait`, raises
        TimeoutError after that many seconds."""
        make_private(self.path("state"))
        with open(os.open(self.path("state", "lock"), os.O_WRONLY | os.O_CREAT, 0o600), "w") as handle:
            until = time.monotonic() + (wait or 0)
            while True:
                try:
                    fcntl.flock(handle, fcntl.LOCK_EX | (fcntl.LOCK_NB if wait else 0))
                    break
                except BlockingIOError:
                    if time.monotonic() > until:
                        raise TimeoutError("another process holds the lock")
                    time.sleep(0.01)
            yield

    # sessions and patches ---------------------------------------------

    def session(self, session_id):
        return read_json(self.path("sessions", safe_id(session_id) + ".json"))

    def save_session(self, session):
        """Save a Session without any Turn the user has deleted."""
        kept = [turn for turn in session["turns"] if not self.is_deleted(turn)]
        if session["turns"] and not kept:
            return
        session = {**session, "turns": kept}
        write_private(self.path("sessions", safe_id(session["id"]) + ".json"),
                      json.dumps(hide_secrets(session), indent=1))

    def sessions(self):
        """Every readable Session, oldest first."""
        folder = self.path("sessions")
        names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        found = [read_json(os.path.join(folder, n)) for n in names if n.endswith(".json")]
        return sorted((s for s in found if s), key=_started)

    def patch(self, turn_id):
        """What a Turn changed, or {"files": []}."""
        return read_json(self.path("patches", safe_id(turn_id) + ".json")) or {"files": []}

    def save_patch(self, turn_id, patch):
        write_private(self.path("patches", safe_id(turn_id) + ".json"),
                      json.dumps(hide_secrets(patch)))

    def outside(self):
        """Changes made between Turns, oldest first."""
        try:
            with open(self.path("outside.jsonl"), encoding="utf-8") as handle:
                lines = handle.read().split("\n")
        except OSError:
            return []
        found = []
        for line in lines:
            with contextlib.suppress(ValueError):
                found.append(json.loads(line))
        return found

    def add_outside(self, change):
        if (change.get("from") or "") < self._deleted().get("before", ""):
            return
        path = self.path("outside.jsonl")
        make_private(self.root)
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a",
                  encoding="utf-8", errors="replace") as handle:
            handle.write(json.dumps(hide_secrets(change)) + "\n")

    # deleting ---------------------------------------------------------

    # Transcripts can still hold a deleted Turn, so what was deleted is
    # remembered, by ID or by time, or the next recovery would bring it back.

    def _deleted(self):
        return read_json(self.path("deleted.json")) or {}

    def deletions(self):
        """A value that changes with every deletion."""
        return self._deleted().get("last")

    def is_deleted(self, turn):
        return self.any_deleted([turn])

    def any_deleted(self, turns):
        record = self._deleted()
        gone, before = set(record.get("turns", [])), record.get("before", "")
        return any(turn["id"] in gone or _started(turn) < before for turn in turns)

    def _remember_deleted(self, turn_ids=(), before=None):
        record = self._deleted()
        record["turns"] = sorted({*record.get("turns", []), *turn_ids})
        if before:
            record = {"before": before}
        record["last"] = os.urandom(8).hex()
        write_private(self.path("deleted.json"), json.dumps(record))

    def delete_branch(self, branch, holds=None, text=None):
        """Drop every Turn that was ever on `branch`. Returns how many went. `holds`
        limits it to what began at a time it accepts, and `text` names the text to
        drop if that isn't the branch's own."""
        def was_on(item):
            return branch in (item.get("branch"), *(item.get("branches") or ())) and (
                holds is None or holds(item.get("started_at") or item.get("from")))

        with self.lock():
            self._forget_work()     # the snapshots can hold the same code
            sessions = self.sessions()
            ids = [t["id"] for s in sessions for t in s["turns"] if was_on(t)]
            self._remember_deleted(ids)
            for session in sessions:
                kept = [t for t in session["turns"] if not was_on(t)]
                for turn in session["turns"]:
                    if was_on(turn):
                        with contextlib.suppress(FileNotFoundError):
                            os.unlink(self.path("patches", safe_id(turn["id"]) + ".json"))
                if len(kept) == len(session["turns"]):
                    continue
                if kept:
                    self.save_session({**session, "turns": kept})
                else:
                    os.unlink(self.path("sessions", safe_id(session["id"]) + ".json"))
            rest = [c for c in self.outside() if not was_on(c)]
            write_private(self.path("outside.jsonl"), "".join(json.dumps(c) + "\n" for c in rest))
            for made in ("page", "share"):
                shutil.rmtree(self.path(made), ignore_errors=True)
            self._delete_writing(text or branch, ids)
        return len(ids)

    def _delete_writing(self, branch, turn_ids):
        """Drop the text and briefs about `branch`, and any others that draw on
        these Turns. One that is damaged may hold anything, so it goes too."""
        texts, briefs = self.path("writing"), self.path("briefs")
        found = {os.path.join(texts, name): os.path.join(texts, name) for name in _names(texts)}
        for folder in (os.path.join(briefs, name) for name in _names(briefs)):
            for code in _names(folder):
                found[os.path.join(folder, code)] = os.path.join(folder, code, "index.json")
        aside = re.compile(r"\.json%s[0-9a-f]+\Z" % re.escape(DAMAGED))
        for path, about in found.items():
            record = read_json(about)
            record = record if isinstance(record, dict) else {}
            covers = record.get("covers")
            whole = isinstance(record.get("branch"), str) and isinstance(covers, (dict, list)) \
                and all(isinstance(turn_id, str) for turn_id in covers)
            if not whole or aside.search(path) or record["branch"] == branch or not set(turn_ids).isdisjoint(covers):
                if os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.unlink(path)
        for folder in _names(briefs):
            with contextlib.suppress(OSError):
                os.rmdir(os.path.join(briefs, folder))      # refused unless empty

    def delete_all(self):
        """Drop every recording and stop recording. Only the time is kept."""
        with self.lock():
            self._set_on(False)
            self._remember_deleted(before=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            # The lock file stays: a hook may be waiting on it, and must find this
            # repo off rather than hold a lock nobody else can see.
            keep = {self.path("repo.json"), self.path("deleted.json"), self.path("state", "lock")}
            for folder, _, names in os.walk(self.root, topdown=False):
                for path in {os.path.join(folder, name) for name in names} - keep:
                    os.unlink(path)
                with contextlib.suppress(OSError):
                    os.rmdir(folder)            # refused where something was kept
