"""The hook: folds one Claude Code event into the repo's recordings.

Most events only touch two small JSON files. Git runs when a prompt arrives or
ends, when a subagent starts or stops in a checkout of its own, and when the
agent moves to another checkout.

Between events, state/live.json holds what a Session can't:

    sessions  {id: {"at", "ended", "active": the Turn now running, "opened",
                    "roots": checkouts it works in, "prompts": {prompt_id: turn},
                    "seen": {tool_use_id: turn}, "answered": {tool_use_id: 1},
                    "tasks": {background task: turn}, "stopped": [turns ended by the user],
                    "committed": [turns that made a commit], "pid", "pid_seen",
                    "agents": {id: {"turn", "roots", "at", "running"}}}}
    spans     [{"turn", "session", "root", "start": snapshot, "sure", "closed",
                "with": Turns that overlapped it, "edits": {path: {"+": [], "-": []}}}]
    latest    {checkout: newest snapshot}

A span is a stretch of time in which changes in one checkout count to one Turn.
It is not `sure` when no snapshot could be taken at its start. Then, as when a
session dies, only changes an edit tool is known to have made count to the Turn.
Edits are kept as short hashes of their lines, never as text.
"""

import contextlib
import hashlib
import json
import os
import re
import time

import testruns
from store import Store, find_repo, home, read_json, safe_id, write_private

QUIET = 3600            # seconds of silence after which a session is taken to have crashed
WAIT = 2                # seconds to wait for another hook before giving up
FORGET = 7 * 24 * 3600  # when a quiet session's bookkeeping is dropped
SAME_EVENT = 10         # seconds within which a second identical start is a copy
REMEMBER = 1000         # tool calls per session kept to recognise repeats


def record(text):
    """Record one hook payload. Anything unusable is ignored."""
    arrived = time.time()
    try:
        payload = json.loads(text)
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    event, session_id = _text(payload, "hook_event_name"), _text(payload, "session_id")
    if not session_id or event not in _Recorder.HANDLERS:
        return
    here = find_repo(_text(payload, "cwd")) if _text(payload, "cwd") else None
    typed = event == "UserPromptSubmit" and not _is_notification(payload)
    for store in _stores(here, session_id, typed):
        with contextlib.suppress(TimeoutError), store.lock(WAIT):
            if store.is_on():           # it may have been turned off while we waited
                recorder = _Recorder(store, payload, session_id, arrived, here)
                _Recorder.HANDLERS[event](recorder)


def _text(payload, name):
    value = payload.get(name)
    return value if isinstance(value, str) else ""


def _is_gone(session, at):
    """Whether a session seems to have died without a SessionEnd.

    The hook's parent is Claude Code itself. But a hook can also be started
    through a passing shell, so only a parent seen twice is worth asking about."""
    if session["pid_seen"] > 1:
        try:
            os.kill(session["pid"], 0)
        except ProcessLookupError:
            return True
        except OSError:
            pass                        # it exists, but is not ours to signal
    return at - session["at"] > QUIET


def _is_notification(payload):
    return _text(payload, "prompt").lstrip().startswith("<task-notification>")


def _stores(here, session_id, typed):
    """The recorded repos this event concerns.

    A typed prompt belongs to the repo it was typed in. Later events go wherever
    the session is recorded, because the agent may have moved to another repo."""
    store = Store(here[1]) if here else None
    if typed:
        return [store] if store and store.is_on() else []
    try:
        names = os.listdir(home())
    except OSError:
        return []
    found = []
    for name in names:
        if os.path.exists(os.path.join(home(), name, "sessions", safe_id(session_id) + ".json")):
            about = read_json(os.path.join(home(), name, "repo.json")) or {}
            if about.get("on") and about.get("git_dir"):
                found.append(Store(about["git_dir"]))
    return found


class _Recorder:
    def __init__(self, store, payload, session_id, arrived, here):
        self.store, self.payload, self.id, self.arrived = store, payload, session_id, arrived
        # Where the event happened, if that is a checkout of this repo.
        self.root = here[0] if here and here[1] == store.git_dir else None
        live = read_json(store.path("state", "live.json"))
        self.live = live if isinstance(live, dict) else {}
        for name, empty in (("sessions", {}), ("spans", []), ("latest", {})):
            self.live.setdefault(name, empty)
        self.me = self.live["sessions"].setdefault(session_id, {
            "at": arrived, "pid": None, "pid_seen": 0, "ended": False, "active": None, "opened": 0,
            "roots": [], "prompts": {}, "seen": {}, "answered": {}, "tasks": {}, "stopped": [],
            "committed": [], "agents": {}})
        # Sessions no longer working. This one just spoke, so whether it had died
        # before only matters to the events that end its last Turn.
        self.over = {name for name, one in self.live["sessions"].items() if one["ended"] or _is_gone(one, arrived)}
        self.was_over = session_id in self.over
        self.over.discard(session_id)
        parent = os.getppid()
        self.me["pid_seen"] = self.me["pid_seen"] + 1 if parent == self.me["pid"] else 1
        self.me.update({"at": arrived, "pid": parent})
        self.sessions, self.changed, self.taken = {}, set(), {}
        self.earlier = dict(self.live["latest"])
        self.doubted, self.lacking = set(), set()
        self.prompt_id = _text(payload, "prompt_id")

    # reading and saving ---------------------------------------------------

    def session(self, session_id):
        if session_id not in self.sessions:
            self.sessions[session_id] = self.store.session(session_id)
        return self.sessions[session_id]

    def turn(self, turn_id, session_id=None):
        """The Turn, ready to change, or None if unknown or deleted by the user."""
        session_id = session_id or self.id
        for turn in reversed((self.session(session_id) or {}).get("turns", [])):
            if turn["id"] == turn_id:
                self.changed.add(session_id)
                return turn
        return None

    def save(self):
        for session_id in self.changed:
            self.store.save_session(self.sessions[session_id])
        self.changed.clear()
        for memory in (self.me["seen"], self.me["answered"]):
            for old in list(memory)[:-REMEMBER]:
                del memory[old]
        write_private(self.store.path("state", "live.json"), json.dumps(self.live))

    # events ---------------------------------------------------------------

    # Each handler saves what it knows before any git runs, so a hook killed
    # halfway loses at most a patch. `settle` then picks the patch up later.

    def prompt(self):
        if not self.prompt_id or not self.root or self.prompt_id in self.me["prompts"]:
            return
        if _is_notification(self.payload):
            self.carry_on()
            return
        session = self.session(self.id)
        if session is None:
            session = self.sessions[self.id] = {
                "version": 1, "id": self.id, "agent": "claude-code", "source": "live",
                "started_at": self.now(), "ended_at": None, "transcript": None, "turns": []}
        if any(turn["id"] == self.prompt_id for turn in session["turns"]):
            return
        import snapshot
        if self.was_over:
            self.over.add(self.id)
        self.end_active()
        session.update({"source": "live", "ended_at": None,
                        "transcript": _text(self.payload, "transcript_path") or session["transcript"]})
        branch = snapshot.branch(self.root)
        session["turns"].append({
            "id": self.prompt_id, "prompt": _text(self.payload, "prompt"), "reply": None,
            "started_at": self.now(), "ended_at": None, "state": "open",
            "branch": branch, "branches": [branch] if branch else [], "checkout": self.root,
            "head_before": None, "head_after": None, "tools": {}, "subagents": [],
            "model": None, "tokens": None, "tests": [], "shared": False})
        self.changed.add(self.id)
        self.begin(self.prompt_id)

    def carry_on(self):
        """A finished background task woke the agent: go on with the Turn that began it."""
        text, turn_id, by_agent = _text(self.payload, "prompt"), None, False
        for task in re.findall(r"<task-id>\s*(.*?)\s*</task-id>", text):
            agent = self.me["agents"].get(task)
            if agent:
                agent["running"], by_agent = False, True
            turn_id = turn_id or (agent["turn"] if agent else self.me["tasks"].get(task))
        for call in re.findall(r"<tool-use-id>\s*(.*?)\s*</tool-use-id>", text):
            turn_id = turn_id or self.me["seen"].get(call)
        turns = (self.session(self.id) or {}).get("turns") or [{"id": None}]
        turn_id = turn_id or turns[-1]["id"]
        if self.turn(turn_id) is None:
            return
        self.me["prompts"][self.prompt_id] = turn_id
        if self.me["active"] != turn_id:
            self.end_active()
        # A background command's changes have shown up since the reply, with
        # nothing else to explain them. A subagent's were already counted.
        self.begin(turn_id, gap_is_ours=not by_agent and turns[-1]["id"] == turn_id)

    def begin(self, turn_id, gap_is_ours=False):
        self.me["prompts"][self.prompt_id] = turn_id
        self.me.update({"active": turn_id, "opened": self.arrived, "roots": [self.root], "ended": False})
        self.doubt(turn_id)
        self.settle()
        self.take_gap(turn_id if gap_is_ours else None)
        self.open_span(turn_id, self.root)
        for name, one in list(self.live["sessions"].items()):
            if self.arrived - one["at"] > FORGET and not any(s["session"] == name for s in self.live["spans"]):
                del self.live["sessions"][name]
        self.finish()

    def stop(self):
        turn_id = self.me["prompts"].get(self.prompt_id) or (None if self.prompt_id else self.me["active"])
        turn = self.turn(turn_id)
        self.read_tasks(turn_id)
        if turn_id is None:
            return
        reply = _text(self.payload, "last_assistant_message") or None
        if self.me["active"] == turn_id:
            self.expect_span(turn_id)
            if turn:
                turn.update({"state": "done", "reply": reply or turn["reply"], "ended_at": self.now()})
                turn.pop("ended_by", None)      # a background task woke it again
                turn["model"] = _text(self.payload, "model") or turn["model"]
            self.me["active"] = None
            self.settle(cut=turn_id)
        elif turn and turn["state"] == "interrupted" and turn_id not in self.me["stopped"]:
            # The next prompt overtook this event; the Turn did finish.
            turn.update({"state": "done", "reply": reply})
        elif turn and turn["state"] == "done" and reply and reply != turn["reply"] \
                and turn is self.session(self.id)["turns"][-1]:
            # Another Stop hook sent the agent back to work after its first reply.
            turn.update({"reply": reply, "ended_at": self.now()})
            self.save()
            if self.root == turn["checkout"]:
                self.take_gap(turn_id)
        else:
            return
        self.finish()

    def interrupt(self):
        """Esc, or an API error. The payload may not say which prompt it ended."""
        by_user = _text(self.payload, "hook_event_name") == "Interrupt"
        turn_id = self.me["prompts"].get(self.prompt_id) or self.me["active"]
        # The next prompt can be sent while this hook is still starting.
        if turn_id is None or turn_id != self.me["active"] or self.me["opened"] > self.arrived:
            if by_user:
                self.stopped_late(turn_id)
            return
        self.me["stopped"].append(turn_id)
        self.expect_span(turn_id)
        turn = self.turn(turn_id)
        if turn:
            turn.update({"state": "interrupted", "ended_at": self.now()})
            turn.pop("ended_by", None)
            if by_user:
                turn["ended_by"] = "user"
        self.me["active"] = None
        self.settle(cut=turn_id)
        self.finish()

    def stopped_late(self, turn_id):
        """The next prompt overtook this event and ended the Turn. Note who stopped it."""
        turns = (self.session(self.id) or {}).get("turns") or []
        if turn_id == self.me["active"]:        # not named, so it was the one before
            turn_id = next((before["id"] for before, turn in zip(turns, turns[1:]) if turn["id"] == turn_id), None)
        turn = self.turn(turn_id)
        if turn and turn["state"] == "interrupted" and turn_id not in self.me["stopped"]:
            self.me["stopped"].append(turn_id)
            turn["ended_by"] = "user"
            self.save()

    def session_end(self):
        if self.was_over:
            self.over.add(self.id)
        self.end_active()
        self.me["ended"] = True
        for agent in self.me["agents"].values():
            agent["running"] = False
        session = self.session(self.id)
        if session:
            session["ended_at"] = self.now()
            self.changed.add(self.id)
        if any(not span["closed"] and span["session"] == self.id for span in self.live["spans"]):
            self.settle()
            self.finish()
        else:
            self.save()

    def subagent_start(self):
        agent_id = _text(self.payload, "agent_id")
        turn_id = self.me["prompts"].get(self.prompt_id) or self.me["active"]
        turn, known = self.turn(turn_id), self.me["agents"].get(agent_id)
        if not agent_id or not turn or not self.root or self.me["ended"] or \
                known and (known["running"] or self.arrived - known["at"] < SAME_EVENT):
            return
        self.me["agents"][agent_id] = {"turn": turn_id, "roots": [self.root], "at": self.arrived, "running": True}
        self.describe_agent(turn, agent_id, _text(self.payload, "agent_type"), None)
        self.doubt(turn_id)
        self.save()
        self.open_span(turn_id, self.root)
        self.finish()

    def subagent_stop(self):
        agent = self.me["agents"].get(_text(self.payload, "agent_id"))
        if agent and agent["running"]:
            agent["running"] = False
            self.settle()
            self.finish()

    def tool(self):
        """PreToolUse, PostToolUse and PostToolUseFailure. Any of them counts the call."""
        call, name = _text(self.payload, "tool_use_id"), _text(self.payload, "tool_name")
        agent = self.me["agents"].get(_text(self.payload, "agent_id"))
        turn_id = agent["turn"] if agent else self.me["prompts"].get(self.prompt_id)
        event = _text(self.payload, "hook_event_name")
        if not call or not name or turn_id is None or \
                call in self.me["answered" if event != "PreToolUse" else "seen"]:
            return
        turn = self.turn(turn_id)
        if turn is None:
            return
        if call not in self.me["seen"]:
            self.me["seen"][call] = turn_id
            turn["tools"][name] = turn["tools"].get(name, 0) + 1
            skill = testruns.skill_name(name, self.payload.get("tool_input"))
            if skill:
                skills = turn.setdefault("skills", {})
                skills[skill] = skills.get(skill, 0) + 1
        if not _text(self.payload, "agent_id"):
            turn["model"] = _text(self.payload, "model") or turn["model"]
        if event != "PreToolUse":
            self.me["answered"][call] = 1
            self.read_result(turn, name)
        worker = agent if agent else self.me
        busy = agent["running"] if agent else self.me["active"] == turn_id
        if busy and self.root and not any(span["turn"] == turn_id for span in self.open_in(self.root)):
            if self.root in worker["roots"]:
                self.lack(turn_id)      # its first snapshot was deleted, or it was taken for dead
            else:
                worker["roots"].append(self.root)       # it moved to another worktree
            self.open_span(turn_id, self.root)
            self.finish()
        else:
            self.save()

    HANDLERS = {"UserPromptSubmit": prompt, "Stop": stop, "StopFailure": interrupt,
                "Interrupt": interrupt, "SessionEnd": session_end, "SubagentStart": subagent_start,
                "SubagentStop": subagent_stop, "PreToolUse": tool, "PostToolUse": tool,
                "PostToolUseFailure": tool}

    # parts of events --------------------------------------------------------

    @staticmethod
    def now(at=None):
        at = time.time() if at is None else at
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + ".%03dZ" % (at % 1 * 1000)

    def end_active(self):
        """The running Turn never got its Stop. One that had replied before a
        background task woke it stays done."""
        turn = self.turn(self.me["active"]) if self.me["active"] else None
        if turn and turn["state"] == "open":
            turn.update({"state": "interrupted", "ended_at": self.now()})
            self.expect_span(turn["id"])
        self.me["active"] = None

    def read_tasks(self, turn_id):
        """Learn from Stop which background tasks are still going."""
        tasks = self.payload.get("background_tasks")
        if not isinstance(tasks, list):
            return
        tasks = {t["id"]: t for t in tasks if isinstance(t, dict) and isinstance(t.get("id"), str)}
        for agent_id, agent in self.me["agents"].items():
            if agent_id not in tasks:
                agent["running"] = False            # stopped without telling us
        for task_id, task in tasks.items():
            if task_id in self.me["agents"]:
                self.describe_agent(self.turn(self.me["agents"][task_id]["turn"]), task_id,
                                    _text(task, "agent_type"), _text(task, "description"))
            elif turn_id:
                self.me["tasks"].setdefault(task_id, turn_id)

    @staticmethod
    def describe_agent(turn, agent_id, kind, description):
        if turn is None:
            return
        for known in turn["subagents"]:
            if known["id"] == agent_id:
                known["type"] = known["type"] or kind or None
                known["description"] = known["description"] or description or None
                return
        turn["subagents"].append({"id": agent_id, "type": kind or None, "description": description or None})

    def read_result(self, turn, name):
        given, result = self.payload.get("tool_input"), self.payload.get("tool_response")
        given = given if isinstance(given, dict) else {}
        output = "\n".join(_text(result, n) for n in ("stdout", "stderr")) if isinstance(result, dict) \
            else result if isinstance(result, str) else ""
        output += "\n" + _text(self.payload, "error")
        result = result if isinstance(result, dict) else {}
        if name == "Bash":
            command = _text(given, "command")
            if _text(result, "backgroundTaskId"):
                self.me["tasks"][result["backgroundTaskId"]] = turn["id"]
            tests = testruns.read(command, output)
            if tests:
                turn["tests"].append(tests)
        elif name in ("Agent", "Task") and _text(result, "agentId"):
            self.describe_agent(turn, result["agentId"], _text(given, "subagent_type"),
                                _text(given, "description"))
        elif name in ("Edit", "Write", "MultiEdit") and result:
            self.note_edit(turn["id"], _text(result, "filePath") or _text(given, "file_path"),
                           _edited_lines(given, result))

    def note_edit(self, turn_id, path, lines):
        """Remember which lines an edit tool wrote, as proof the agent made them."""
        folder = os.path.realpath(os.path.dirname(path)) if os.path.isabs(path) else None
        found = find_repo(folder) if folder else None
        for span in self.live["spans"]:
            if found and span["turn"] == turn_id and span["root"] == found[0] and not span["closed"]:
                name = os.path.relpath(os.path.join(folder, os.path.basename(path)), found[0])
                noted = span["edits"].setdefault(name, {"+": [], "-": []})
                for mark in "+-":
                    noted[mark] = sorted({*noted[mark], *(_hash(line) for line in lines[mark])})

    # spans and patches -------------------------------------------------------

    def snap(self, root):
        """A snapshot of `root` as it is now, taken once per event."""
        import snapshot
        if root not in self.taken:
            self.taken[root] = snapshot.capture(self.store, root)
            if self.taken[root]:
                self.live["latest"][root] = self.taken[root]["name"]
        return self.taken[root]

    def open_in(self, root):
        return [s for s in self.live["spans"] if s["root"] == root and not s["closed"]]

    # A Turn is marked incomplete before any git runs, and cleared when its
    # changes are safely saved. If the hook is killed in between, the mark stays.

    def doubt(self, turn_id, session_id=None):
        turn = self.turn(turn_id, session_id)
        if turn and (turn_id, session_id or self.id) not in self.doubted:
            if turn.get("incomplete"):
                self.lacking.add(turn_id)       # nothing done now can make it whole
            turn["incomplete"] = True
            self.doubted.add((turn_id, session_id or self.id))

    def lack(self, turn_id, session_id=None):
        """Some of this Turn's changes are lost, or can't be told from others'."""
        self.doubt(turn_id, session_id)
        self.lacking.add(turn_id)

    def expect_span(self, turn_id):
        """A Turn that ends without one had its first snapshot deleted."""
        if not any(span["turn"] == turn_id and not span["closed"] for span in self.live["spans"]):
            self.lack(turn_id)

    def open_span(self, turn_id, root):
        others = self.open_in(root)
        if any(span["turn"] == turn_id for span in others):
            return
        start = self.snap(root)
        if start is None:
            self.lack(turn_id)
        turn = self.turn(turn_id)
        if start and turn and turn["head_before"] is None and turn["checkout"] == root:
            turn["head_before"] = start["head"]
        self.live["spans"].append({
            "turn": turn_id, "session": self.id, "root": root, "sure": start is not None, "closed": False,
            "start": self.live["latest"].get(root),     # an older one, if this one failed
            "with": [span["turn"] for span in others], "edits": {}})
        for span in others:
            span["with"].append(turn_id)
            if span["session"] != self.id:
                for each in (turn, self.turn(span["turn"], span["session"])):
                    if each:
                        each["shared"] = True

    def is_needed(self, span):
        """Whether anyone is still working for this span's Turn in its checkout."""
        session = self.live["sessions"].get(span["session"])
        if session is None or session["ended"] or span["session"] in self.over:
            return False
        workers = [a for a in session["agents"].values() if a["running"] and a["turn"] == span["turn"]]
        if session["active"] == span["turn"]:
            workers.append(session)
        return any(span["root"] in worker["roots"] for worker in workers)

    def settle(self, cut=None):
        """Save, then save the patch of every span that is over. The Turn `cut` has
        just replied, so its patch is saved even where a subagent is still going."""
        done = []
        for span in self.live["spans"]:
            needed = self.is_needed(span)
            # A subagent alone in its own worktree has not replied.
            if not span["closed"] and (not needed or span["turn"] == cut and span["root"] == self.root):
                done.append((span, needed))
                self.doubt(span["turn"], span["session"])
        self.save()
        unsure = []
        for span, needed in done:
            if not self.close_span(span, sure=span["sure"] and (span["session"] not in self.over)):
                unsure.append(span)
            if needed:
                self.open_span(span["turn"], span["root"])
        for root in {span["root"] for span in unsure if span["closed"]}:
            # What those Turns can't be shown to have done was done outside, unless
            # another Turn's patch covers the same time.
            if not self.open_in(root) and not any(s["root"] == root and s not in unsure for s, _ in done):
                self.add_outside(root, self.earlier.get(root), unsure)

    def close_span(self, span, sure):
        """Save what changed. Returns whether the Turn could be given all of it."""
        import snapshot
        end = self.snap(span["root"])
        turn = self.turn(span["turn"], span["session"])
        if end is None and os.path.exists(os.path.join(span["root"], ".git")):
            self.lack(span["turn"], span["session"])
            return sure                 # left open, for a later event to settle
        span["closed"] = True
        start = snapshot.load(self.store, span["start"])
        if not sure or not start or not end:
            self.lack(span["turn"], span["session"])
        if not sure and turn and turn["state"] == "open":
            turn.update({"state": "interrupted",
                         "ended_at": self.now(self.live["sessions"][span["session"]]["at"])})
        if turn is None or not start or not end:
            return sure
        files, whole = snapshot.compare(self.store, start, end)
        if not whole:
            self.lack(span["turn"], span["session"])
        files = self.credit(span, files) if sure else _split(files, span["edits"])[0]
        self.add_to_patch(turn, files)
        self.place(turn, span, start, end)
        return sure

    def place(self, turn, span, start, end):
        """Note the branches the Turn was on. It is filed under the last one it
        committed to, or else the one it ended on: an agent often commits its work
        and then switches back."""
        import snapshot
        seen, worked = snapshot.branches(start, end)
        turn["branches"] = list(dict.fromkeys([*turn.get("branches", []), *seen]))
        if turn["checkout"] != span["root"]:
            return
        turn["head_after"] = end["head"]
        committed = self.live["sessions"][span["session"]]["committed"]
        if worked:
            turn["branch"] = worked[-1]
            committed.append(turn["id"])
        elif turn["id"] not in committed:
            turn["branch"] = end["branch"] or turn["branch"]

    def add_to_patch(self, turn, files):
        import snapshot
        if not self.store.is_deleted(turn):
            files = snapshot.merge_files(self.store.patch(turn["id"])["files"], files)
            self.store.save_patch(turn["id"], {"files": files})

    def add_outside(self, root, name, unsure=()):
        """Record what changed since snapshot `name` as made outside any Turn,
        except edits the `unsure` spans are proven to have made."""
        import snapshot
        before, after = snapshot.load(self.store, name), self.snap(root)
        if before is None or after is None or after["name"] == before["name"]:
            return
        files, _ = snapshot.compare(self.store, before, after)
        for span in unsure:
            if span["root"] == root:
                files = _split(files, span["edits"])[1]
        if files:
            self.store.add_outside({
                "from": before["at"], "to": after["at"], "branch": after["branch"],
                "branches": snapshot.branches(before, after)[0], "checkout": root, "files": files})

    def take_gap(self, turn_id=None):
        """Record changes since the last snapshot that no Turn explains: as made
        outside, or as `turn_id`'s when that is known to be the cause."""
        import snapshot
        name = self.live["latest"].get(self.root)
        turn = self.turn(turn_id) if turn_id else None
        if self.open_in(self.root):
            return
        if turn is None:
            self.add_outside(self.root, name)
            return
        self.doubt(turn_id)
        before, after = snapshot.load(self.store, name), self.snap(self.root)
        if before is None or after is None:
            self.lack(turn_id)
        elif after["name"] != before["name"]:
            files, whole = snapshot.compare(self.store, before, after)
            if not whole:
                self.lack(turn_id)
            self.add_to_patch(turn, [{**f, "credit": "prompt"} for f in files])
            turn["head_after"] = after["head"]

    def credit(self, span, files):
        """Say who made each change, dropping what another Turn is proven to have made."""
        others = [s for s in self.live["spans"] if s["root"] == span["root"] and s["turn"] in span["with"]
                  and span["turn"] in s["with"]]
        kept = []
        for entry in files:
            mine, rest = _split([entry], span["edits"])
            for other in others:
                rest = _split(rest, other["edits"])[1]
            if rest and mine:
                # One entry a file: with any part unproven, all of it is.
                rest = [entry] if not others else [_with_hunks(entry, [
                    h for h in _hunks(entry) if h in _hunks(mine[0]) or h in _hunks(rest[0])])]
            if mine and not _hunks(entry) and any(entry["path"] in other["edits"] for other in others):
                mine, rest = [], [entry]        # two Turns touched it, and its lines aren't known
            unproven = "shared" if span["with"] else "prompt"
            kept += [{**f, "credit": unproven} for f in rest] or mine
        return kept

    def finish(self):
        """Save, and delete the snapshots nothing needs any more."""
        import snapshot
        for turn_id, session_id in self.doubted:
            turn = self.turn(turn_id, session_id)
            if turn and turn_id not in self.lacking:
                turn.pop("incomplete", None)
        spans = self.live["spans"]
        watched = {(s["root"], turn) for s in spans if not s["closed"] for turn in s["with"]}
        # A closed span is kept while its edits can still explain another's changes.
        spans[:] = [s for s in spans if not s["closed"] or (s["root"], s["turn"]) in watched]
        latest = self.live["latest"]
        for root in [r for r in latest if not os.path.exists(os.path.join(r, ".git"))]:
            del latest[root]
        self.save()
        snapshot.prune(self.store, {*latest.values(), *(s["start"] for s in spans if not s["closed"])})


# edits ------------------------------------------------------------------


def _hash(line):
    return hashlib.sha256(line.rstrip("\r\n").encode("utf-8", "replace")).hexdigest()[:12]


def _edited_lines(given, result):
    """{"+": lines the edit wrote, "-": lines it removed}."""
    lines = {"+": [], "-": []}
    hunks = result.get("structuredPatch")
    for hunk in hunks if isinstance(hunks, list) else []:
        body = hunk.get("lines") if isinstance(hunk, dict) else None
        for line in body if isinstance(body, list) else []:
            if isinstance(line, str) and line[:1] in ("+", "-"):
                lines[line[0]].append(line[1:])
    if isinstance(given.get("content"), str):       # Write: a new file comes with no patch
        lines["+"] += given["content"].split("\n")
    return lines


def _hunks(entry):
    return [h for h in re.split(r"(?m)^(?=@@ )", entry["diff"]) if h]


def _with_hunks(entry, hunks):
    import snapshot
    diff = "".join(hunks)
    added, removed = snapshot.count(diff)
    return {**entry, "diff": diff, "added": added, "removed": removed}


def _split(files, edits):
    """(what `edits` prove an agent made, credited to it; the rest)"""
    proven, rest = [], []
    for entry in files:
        mine, hunks = edits.get(entry["path"]), _hunks(entry)
        if not hunks:                   # only its name is known
            (proven if mine else rest).append(entry)
            continue
        ours = [h for h in hunks if _proves(mine, h)]
        if ours:
            proven.append(_with_hunks(entry, ours))
        if len(ours) < len(hunks):
            rest.append(_with_hunks(entry, [h for h in hunks if h not in ours]))
    return [{**entry, "credit": "agent"} for entry in proven], rest


def _proves(edits, hunk):
    """Whether edit tools account for every changed line in a diff hunk. Lines
    with no letter or digit are too common to count either way."""
    if not edits:
        return False
    marked = [line for line in hunk.split("\n")[1:] if line[:1] in ("+", "-")]
    telling = [line for line in marked if re.search(r"\w", line[1:])] or marked
    return all(_hash(line[1:]) in edits[line[0]] for line in telling)
