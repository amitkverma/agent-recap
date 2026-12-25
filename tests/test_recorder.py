"""The hook, driven by real events and real git operations."""

import contextlib
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

from support import RECAP, RecapTest

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "live-session.json"
KEY = "sk-ant-" + "a1B2c3D4" * 5           # shaped like a key, but not one
PEM = "-----BEGIN RSA PRIVATE KEY-----\nMIIfakefakefake\n-----END RSA PRIVATE KEY-----\n"


class RecorderTest(RecapTest):
    real = False

    def setUp(self):
        super().setUp()
        self.calls = 0
        self.write("a.txt", "one\ntwo\nthree\n")
        self.commit("first")
        self.store.turn_on()

    # sending events

    def event(self, name, cwd=None, **fields):
        """As in RecapTest, but in this process, which is five times faster. The
        classes marked `real` start the hook as Claude Code does."""
        if self.real:
            return super().event(name, cwd=cwd, **fields)
        import recorder
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            recorder.record(json.dumps({
                "session_id": "s1", "transcript_path": os.path.join(self.tmp, "none.jsonl"),
                "cwd": cwd or self.repo, "hook_event_name": name, **fields}))
        self.assertEqual(said.getvalue(), "")

    def prompt(self, turn, text="do it", session="s1", cwd=None):
        self.event("UserPromptSubmit", prompt_id=turn, prompt=text, session_id=session, cwd=cwd)

    def stop(self, turn, reply="done", session="s1", cwd=None, tasks=(), **fields):
        self.event("Stop", prompt_id=turn, last_assistant_message=reply, session_id=session, cwd=cwd,
                   background_tasks=list(tasks), **fields)

    def tool(self, turn, name, given=None, result=None, session="s1", cwd=None, event="PostToolUse", **fields):
        self.calls += 1
        fields.setdefault("tool_use_id", "toolu_%d" % self.calls)
        self.event(event, prompt_id=turn, tool_name=name, tool_input=given or {},
                   tool_response=result if result is not None else {}, session_id=session, cwd=cwd,
                   model="claude-x", **fields)

    def bash(self, turn, command, output="", **fields):
        self.tool(turn, "Bash", {"command": command}, {"stdout": output, "stderr": ""}, **fields)

    def edit(self, turn, name, old, new, cwd=None, **fields):
        """Really edit a file, then send the payload the Edit tool sends."""
        path = os.path.join(cwd or self.repo, name)
        with open(path, encoding="utf-8") as handle:
            before = handle.read()
        self.write(name, before.replace(old, new, 1), cwd=cwd)
        lines = ["-" + l for l in old.split("\n")] + ["+" + l for l in new.split("\n")]
        self.tool(turn, "Edit", {"file_path": path, "old_string": old, "new_string": new},
                  {"filePath": path, "originalFile": before, "structuredPatch": [{"lines": lines}]},
                  cwd=cwd, **fields)

    def create(self, turn, name, text, **fields):
        path = os.path.join(self.repo, name)
        self.write(name, text)
        self.tool(turn, "Write", {"file_path": path, "content": text},
                  {"type": "create", "filePath": path, "structuredPatch": [], "originalFile": None}, **fields)

    # reading results

    def turn(self, turn, session="s1"):
        return next(t for t in self.store.session(session)["turns"] if t["id"] == turn)

    def files(self, turn):
        return {f["path"]: f for f in self.store.patch(turn)["files"]}

    def credits(self, turn):
        return {path: f["credit"] for path, f in self.files(turn).items()}

    def outside(self):
        return [f["path"] for change in self.store.outside() for f in change["files"]]

    def snapshots(self):
        base = self.store.path("state", "snapshots")
        return os.listdir(base) if os.path.isdir(base) else []

    def stored_bytes(self):
        """Everything in the private folder, git's objects included."""
        everything = b""
        for folder, _, names in os.walk(os.environ["AGENT_RECAP_HOME"]):
            for name in names:
                with open(os.path.join(folder, name), "rb") as handle:
                    raw = handle.read()
                everything += name.encode() + b"\n" + raw + b"\n"
        return everything + self.objects()

    def objects(self):
        """The contents of every git object in the store."""
        contents = b""
        for name in self.snapshots():
            contents += subprocess.run(
                ["git", "-C", self.repo, "cat-file", "--batch", "--batch-all-objects"], check=True,
                env={**os.environ, "GIT_OBJECT_DIRECTORY": self.store.path("state", "snapshots", name, "objects")},
                capture_output=True).stdout
        return contents

    def git_folder(self):
        found = {}
        for folder, _, names in os.walk(os.path.join(self.repo, ".git")):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, "rb") as handle:
                    found[path] = hashlib.sha256(handle.read()).hexdigest()
        return found


class Basics(RecorderTest):
    real = True

    def test_skills_are_named_without_their_arguments(self):
        self.prompt("t1", "tidy up")
        for given in ({"skill": "simplify", "args": "private words"}, {"skill": "simplify"}, {"skill": "a b"}, {}):
            self.tool("t1", "Skill", given)
        self.stop("t1")
        turn = self.turn("t1")
        self.assertEqual((turn["tools"], turn["skills"]), ({"Skill": 4}, {"simplify": 2}))
        self.assertNotIn("private words", str(turn))

    def test_a_turn_from_prompt_to_reply(self):
        head = self.git("rev-parse", "HEAD")
        self.prompt("t1", "change it")
        self.assertEqual(self.turn("t1")["state"], "open")
        self.edit("t1", "a.txt", "one", "ONE")
        self.bash("t1", "echo x > b.txt")
        self.write("b.txt", "bash wrote this\n")
        after = self.commit("second")
        self.stop("t1", "all done")
        turn = self.turn("t1")
        self.assertEqual((turn["prompt"], turn["reply"], turn["state"]), ("change it", "all done", "done"))
        self.assertEqual((turn["head_before"], turn["head_after"]), (head, after))
        self.assertEqual((turn["branch"], turn["checkout"]), ("main", self.repo))
        self.assertEqual(turn["tools"], {"Edit": 1, "Bash": 1})
        self.assertEqual((turn["model"], turn["shared"]), ("claude-x", False))
        self.assertTrue(turn["ended_at"].endswith("Z") and turn["ended_at"] >= turn["started_at"])
        self.assertEqual(self.credits("t1"), {"a.txt": "agent", "b.txt": "prompt"})
        edited = self.files("t1")["a.txt"]
        self.assertEqual((edited["status"], edited["added"], edited["removed"], edited["old_path"]),
                         ("modified", 1, 1, None))
        self.assertTrue(edited["diff"].startswith("@@ -1,3 +1,3 @@"))
        self.assertIn("\n-one\n+ONE\n", edited["diff"])
        session = self.store.session("s1")
        self.assertEqual(session["transcript"], os.path.join(self.tmp, "none.jsonl"))
        self.assertIsNone(session["ended_at"])
        self.event("SessionEnd", reason="other")
        self.assertIsNotNone(self.store.session("s1")["ended_at"])

    def test_off_or_outside_git_creates_nothing_and_runs_no_git(self):
        self.store.turn_on(False)
        before = sorted(os.listdir(self.store.root))
        marker = os.path.join(self.tmp, "git-ran")
        fake = os.path.join(self.tmp, "bin", "git")
        self.write("bin/git", "#!/bin/sh\ntouch '%s'\n" % marker, cwd=self.tmp)
        os.chmod(fake, 0o755)
        path = os.environ["PATH"]
        os.environ["PATH"] = os.path.dirname(fake) + ":" + path
        self.addCleanup(os.environ.update, {"PATH": path})
        self.prompt("t1")
        self.stop("t1")
        plain = os.path.join(self.tmp, "plain")
        os.mkdir(plain)
        self.prompt("t2", cwd=plain)
        self.assertEqual(sorted(os.listdir(self.store.root)), before)
        self.assertEqual(os.listdir(os.environ["AGENT_RECAP_HOME"]), [self.store.id])
        self.assertFalse(os.path.exists(marker))

    def test_no_store_at_all_is_not_created(self):
        shutil.rmtree(os.environ["AGENT_RECAP_HOME"])
        self.prompt("t1")
        self.stop("t1")
        self.assertFalse(os.path.exists(os.environ["AGENT_RECAP_HOME"]))

    def test_unusable_payloads_are_ignored(self):
        for text in ("", "nonsense", "[]", "null", '{"hook_event_name": "Stop"}',
                     json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": 7, "cwd": self.repo}),
                     json.dumps({"hook_event_name": ["Stop"], "session_id": "s", "cwd": self.repo})):
            self.assertEqual(self.recap("record", stdin=text).stdout, "")
        self.prompt("t1")
        self.tool("t1", "Edit", result="a string")
        self.tool("t1", "Bash", {"command": 5}, {"stdout": None})
        self.stop("t1")
        self.assertEqual(self.turn("t1")["state"], "done")

    def test_ids_never_become_paths(self):
        self.prompt("../../escape", session="../../../s")
        self.create("../../escape", "n.txt", "new\n", session="../../../s")
        self.stop("../../escape", session="../../../s")
        self.assertEqual(self.credits("../../escape"), {"n.txt": "agent"})
        inside = os.path.realpath(os.environ["AGENT_RECAP_HOME"])
        for folder, _, names in os.walk(self.tmp):
            for name in names:
                self.assertFalse("escape" in name and not folder.startswith(inside))

    def test_an_unborn_branch(self):
        fresh = os.path.join(self.tmp, "fresh")
        os.mkdir(fresh)
        self.git("init", "-q", "-b", "main", cwd=fresh)
        from store import Store
        store = Store.at(fresh)
        store.turn_on()
        self.event("UserPromptSubmit", prompt_id="t1", prompt="start", cwd=fresh)
        self.write("x.txt", "hello world\n", cwd=fresh)
        self.commit("first", cwd=fresh)
        self.event("Stop", prompt_id="t1", last_assistant_message="ok", cwd=fresh)
        turn = store.session("s1")["turns"][0]
        self.assertEqual((turn["head_before"], turn["state"]), (None, "done"))
        self.assertEqual([f["path"] for f in store.patch("t1")["files"]], ["x.txt"])


class Endings(RecorderTest):
    def test_no_stop_then_a_new_prompt(self):
        self.prompt("t1")
        self.write("b.txt", "left behind\n")
        self.prompt("t2")
        self.assertEqual((self.turn("t1")["state"], self.turn("t2")["state"]), ("interrupted", "open"))
        self.assertEqual(self.credits("t1"), {"b.txt": "prompt"})
        self.assertEqual(self.outside(), [])
        self.stop("t2")
        self.assertEqual(self.files("t2"), {})

    def test_no_stop_then_session_end(self):
        self.prompt("t1")
        self.write("b.txt", "left behind\n")
        self.event("SessionEnd", prompt_id="t1", reason="other")
        self.assertEqual(self.turn("t1")["state"], "interrupted")
        self.assertEqual(list(self.files("t1")), ["b.txt"])

    def test_interrupt_without_a_prompt_id(self):
        self.prompt("t1")
        self.create("t1", "b.txt", "half of it\n")
        self.event("Interrupt", source="user", reason="stop", via="terminal")
        turn = self.turn("t1")
        self.assertEqual((turn["state"], turn["reply"]), ("interrupted", None))
        self.assertEqual(self.credits("t1"), {"b.txt": "agent"})
        self.assertEqual(turn["ended_by"], "user")
        self.write("c.txt", "by hand\n")
        self.event("Interrupt", source="user", reason="stop")      # the second copy
        self.prompt("t2")
        self.assertEqual(self.outside(), ["c.txt"])
        self.assertEqual(list(self.files("t1")), ["b.txt"])

    def test_an_interrupt_that_lands_after_the_next_prompt(self):
        import recorder
        self.prompt("t1")
        started = time.time()
        self.prompt("t2")
        real, recorder.time.time = time.time, lambda: started
        try:
            recorder.record(json.dumps({"session_id": "s1", "cwd": self.repo, "hook_event_name": "Interrupt"}))
        finally:
            recorder.time.time = real
        self.assertEqual(self.turn("t2")["state"], "open")
        self.assertNotIn("ended_by", self.turn("t2"))
        self.assertEqual((self.turn("t1")["state"], self.turn("t1")["ended_by"]), ("interrupted", "user"))

    def test_a_late_interrupt_that_names_its_prompt(self):
        self.prompt("t1")
        self.prompt("t2")
        self.event("Interrupt", prompt_id="t1")
        self.assertEqual((self.turn("t1")["ended_by"], self.turn("t2")["state"]), ("user", "open"))
        self.stop("t2")
        self.event("Interrupt", prompt_id="t2")
        self.assertNotIn("ended_by", self.turn("t2"))

    def test_only_the_user_stopping_it_is_noted(self):
        self.prompt("t1")
        self.prompt("t2")
        self.event("SessionEnd", prompt_id="t2", reason="other")
        for name in ("t1", "t2"):
            self.assertEqual((self.turn(name)["state"], "ended_by" in self.turn(name)), ("interrupted", False))

    def test_a_stopped_turn_that_goes_on_and_finishes(self):
        self.prompt("t1")
        self.event("Interrupt")
        self.prompt("n1", "<task-notification><task-id>x</task-id></task-notification>")
        self.stop("n1", "all done")
        self.assertEqual((self.turn("t1")["state"], "ended_by" in self.turn("t1")), ("done", False))

    def test_an_api_error_is_an_interruption(self):
        self.prompt("t1")
        self.event("StopFailure", prompt_id="t1", error="rate_limit", last_assistant_message="API Error")
        turn = self.turn("t1")
        self.assertNotIn("ended_by", turn)
        self.assertEqual((turn["state"], turn["reply"]), ("interrupted", None))

    def test_late_and_repeated_events(self):
        self.prompt("t1", "first")
        self.edit("t1", "a.txt", "one", "ONE")
        self.stop("t1", "reply one")
        self.write("b.txt", "by hand\n")
        ended = self.turn("t1")["ended_at"]
        self.stop("t1", "reply one")
        self.prompt("t1", "first")
        self.assertEqual((self.turn("t1")["ended_at"], self.turn("t1")["state"]), (ended, "done"))
        self.assertEqual(list(self.files("t1")), ["a.txt"])
        self.prompt("t2", "second")
        self.stop("t1", "reply one")
        self.assertEqual(self.turn("t2")["state"], "open")
        self.assertEqual(self.outside(), ["b.txt"])
        self.assertEqual(len(self.store.session("s1")["turns"]), 2)

    def test_a_stop_overtaken_by_the_next_prompt(self):
        self.prompt("t1")
        self.prompt("t2")
        self.stop("t1", "finished after all")
        self.assertEqual((self.turn("t1")["state"], self.turn("t1")["reply"]), ("done", "finished after all"))
        self.assertEqual(self.turn("t2")["state"], "open")

    def test_another_stop_hook_sends_the_agent_back_to_work(self):
        self.prompt("t1")
        self.stop("t1", "one")
        self.write("b.txt", "more work\n")
        self.stop("t1", "two", stop_hook_active=True)
        self.assertEqual(self.turn("t1")["reply"], "two")
        self.assertEqual(list(self.files("t1")), ["b.txt"])

    def test_a_resumed_session_continues(self):
        self.prompt("t1")
        self.stop("t1")
        self.event("SessionEnd", prompt_id="t1", reason="other")
        self.prompt("t2")
        session = self.store.session("s1")
        self.assertIsNone(session["ended_at"])
        self.assertEqual([t["id"] for t in session["turns"]], ["t1", "t2"])

    def test_session_end_killed_before_the_patch(self):
        self.prompt("t1")
        self.create("t1", "b.txt", "nearly lost\n")
        import recorder
        original = recorder._Recorder.close_span
        recorder._Recorder.close_span = lambda *_, **__: (_ for _ in ()).throw(KeyboardInterrupt())
        try:
            with self.assertRaises(KeyboardInterrupt):
                recorder.record(json.dumps({"session_id": "s1", "cwd": self.repo, "prompt_id": "t1",
                                            "hook_event_name": "SessionEnd"}))
        finally:
            recorder._Recorder.close_span = original
        self.assertEqual(self.turn("t1")["state"], "interrupted")
        self.assertIsNotNone(self.store.session("s1")["ended_at"])
        self.prompt("t2", session="s2")
        self.assertEqual(self.credits("t1"), {"b.txt": "agent"})
        self.assertFalse(self.turn("t2", "s2")["shared"])
        self.assertEqual(self.outside(), [])

    def test_a_deleted_turn_stays_deleted(self):
        self.prompt("t1")
        self.create("t1", "b.txt", "secret plan\n")
        self.store.delete_branch("main")
        self.stop("t1")
        self.assertIsNone(self.store.session("s1"))
        self.assertFalse(os.path.exists(self.store.path("patches", "t1.json")))
        self.prompt("t2")
        self.stop("t2")
        self.assertEqual([t["id"] for t in self.store.session("s1")["turns"]], ["t2"])


class Duplicates(RecorderTest):
    def test_every_event_twice_at_once(self):
        """The plugin and the user's own hook both installed."""
        self.write("t.txt", "x\n")

        def both(name, **fields):
            payload = json.dumps({"session_id": "s1", "cwd": self.repo, "hook_event_name": name, **fields})
            running = [threading.Thread(target=self.recap, args=("record",), kwargs={"stdin": payload})
                       for _ in range(2)]
            for each in running:
                each.start()
            for each in running:
                each.join()

        both("UserPromptSubmit", prompt_id="t1", prompt="go")
        for number in range(3):
            both("PostToolUse", prompt_id="t1", tool_name="Bash", tool_use_id="c%d" % number,
                 tool_input={"command": "pytest"}, tool_response={"stdout": "1 passed in 0.1s"})
        both("SubagentStart", prompt_id="t1", agent_id="a1", agent_type="general-purpose")
        self.write("b.txt", "bash wrote this\n")
        both("SubagentStop", prompt_id="t1", agent_id="a1")
        both("Stop", prompt_id="t1", last_assistant_message="ok")
        turn = self.turn("t1")
        self.assertEqual(turn["tools"], {"Bash": 3})
        self.assertEqual((len(turn["tests"]), len(turn["subagents"])), (3, 1))
        self.assertEqual(self.files("t1")["b.txt"]["added"], 1)

    def test_before_and_after_count_as_one_call(self):
        self.prompt("t1")
        for event in ("PreToolUse", "PostToolUse", "PostToolUse"):
            self.tool("t1", "Read", tool_use_id="same", event=event)
        self.tool("t1", "Read", tool_use_id="other", event="PostToolUseFailure", error="no such file")
        self.assertEqual(self.turn("t1")["tools"], {"Read": 2})


class Outside(RecorderTest):
    def test_edits_between_turns(self):
        self.prompt("t1")
        self.stop("t1")
        self.write("a.txt", "one\ntwo\nthree\nmine\n")
        self.prompt("t2")
        self.stop("t2")
        change, = self.store.outside()
        self.assertEqual((change["branch"], change["checkout"]), ("main", self.repo))
        self.assertLess(change["from"], change["to"])
        self.assertEqual(change["files"][0]["path"], "a.txt")
        self.assertNotIn("credit", change["files"][0])
        self.assertEqual(self.files("t2"), {})

    def test_a_pull_between_turns_is_nobodys_edit(self):
        clone = os.path.join(self.tmp, "clone")
        self.git("clone", "-q", self.repo, clone)
        self.prompt("t1")
        self.stop("t1")
        self.write("theirs.txt", "from elsewhere\n", cwd=clone)
        self.commit("theirs", cwd=clone)
        self.git("pull", "-q", clone, "main")
        self.write("hand.txt", "mine\n")
        self.prompt("t2")
        self.assertEqual(self.outside(), ["hand.txt"])


class Background(RecorderTest):
    def notify(self, prompt_id, task, call="none"):
        self.prompt(prompt_id, "<task-notification>\n<task-id>%s</task-id>\n<tool-use-id>%s</tool-use-id>\n"
                               "</task-notification>" % (task, call))

    def test_a_background_command_continues_its_turn(self):
        self.prompt("t1", "build it")
        self.tool("t1", "Bash", {"command": "make &"}, {"stdout": "", "backgroundTaskId": "bg1"})
        self.create("t1", "b.txt", "first\n")
        self.stop("t1", "started", tasks=[{"id": "bg1", "type": "shell"}])
        self.write("made.txt", "by the command\n")
        self.notify("n1", "bg1")
        self.create("n1", "c.txt", "second\n")
        self.bash("n1", "true")
        self.stop("n1", "finished")
        turn, = self.store.session("s1")["turns"]
        self.assertEqual((turn["id"], turn["reply"], turn["state"]), ("t1", "finished", "done"))
        self.assertEqual(turn["tools"], {"Bash": 2, "Write": 2})
        self.assertEqual(self.credits("t1"), {"b.txt": "agent", "c.txt": "agent", "made.txt": "prompt"})
        self.assertEqual(self.outside(), [])

    def test_it_continues_the_turn_that_launched_it_not_the_last_one(self):
        self.prompt("t1")
        self.tool("t1", "Bash", {"command": "sleep"}, {}, tool_use_id="launch")
        self.stop("t1", "one")
        self.prompt("t2")
        self.stop("t2", "two")
        self.write("hand.txt", "mine\n")
        self.notify("n1", "unknown", "launch")
        self.write("b.txt", "more\n")
        self.stop("n1", "one again")
        self.assertEqual((self.turn("t1")["reply"], self.turn("t2")["reply"]), ("one again", "two"))
        self.assertEqual((list(self.files("t1")), self.outside()), (["b.txt"], ["hand.txt"]))

    def test_a_repeated_or_unknown_notification(self):
        self.notify("n0", "nothing")
        self.assertIsNone(self.store.session("s1"))
        self.prompt("t1")
        self.stop("t1", "one")
        self.notify("n1", "x")
        self.stop("n1", "two")
        self.notify("n1", "x")
        self.assertEqual(len(self.store.session("s1")["turns"]), 1)
        self.assertEqual(self.turn("t1")["state"], "done")


class Subagents(RecorderTest):
    def setUp(self):
        super().setUp()
        self.tree = os.path.join(self.repo, ".claude", "worktrees", "agent-1")

    def start(self, turn, agent="ag1", cwd=None):
        self.event("SubagentStart", prompt_id=turn, agent_id=agent, agent_type="general-purpose", cwd=cwd)

    def finish(self, turn, agent="ag1", cwd=None):
        self.event("SubagentStop", prompt_id=turn, agent_id=agent, agent_type="general-purpose", cwd=cwd)

    def test_own_worktree_finishing_after_stop(self):
        self.prompt("t1")
        self.git("worktree", "add", "-q", self.tree, "-b", "agent-1")
        self.start("t1", cwd=self.tree)
        self.edit("t1", "a.txt", "two", "TWO", cwd=self.tree, agent_id="ag1")
        self.write("b.txt", "main work\n")
        self.stop("t1", tasks=[{"id": "ag1", "type": "subagent", "description": "The task"}])
        self.assertEqual(list(self.files("t1")), ["b.txt"])
        self.write("sub.txt", "sub\n", cwd=self.tree)
        self.commit("sub", cwd=self.tree)
        self.finish("t1", cwd=self.tree)
        self.finish("t1", cwd=self.tree)
        self.assertEqual(self.credits("t1"), {"a.txt": "agent", "b.txt": "prompt", "sub.txt": "prompt"})
        turn = self.turn("t1")
        self.assertEqual(turn["subagents"],
                         [{"id": "ag1", "type": "general-purpose", "description": "The task"}])
        self.assertEqual((turn["tools"], turn["branch"]), ({"Edit": 1}, "main"))
        self.git("worktree", "remove", "--force", self.tree)
        self.prompt("t2")
        self.assertEqual(self.outside(), [], "a nested worktree is not the main checkout's change")
        self.assertEqual(len(self.snapshots()), 1)

    def test_same_checkout_finishing_after_the_next_prompt(self):
        self.prompt("t1")
        self.start("t1")
        self.stop("t1", tasks=[{"id": "ag1", "type": "subagent"}])
        self.prompt("t2")
        self.create("t1", "sub.txt", "by the subagent\n", agent_id="ag1")
        self.create("t2", "main.txt", "by the main agent\n")
        self.finish("t1")
        self.stop("t2")
        self.assertEqual(self.credits("t1"), {"sub.txt": "agent"})
        self.assertEqual(self.credits("t2"), {"main.txt": "agent"})
        self.assertFalse(self.turn("t2")["shared"], "one session does not overlap itself")

    def test_merging_the_worktree_does_not_count_twice(self):
        self.prompt("t1")
        self.git("worktree", "add", "-q", self.tree, "-b", "agent-1")
        self.start("t1", cwd=self.tree)
        self.write("sub.txt", "sub\n", cwd=self.tree)
        self.commit("sub", cwd=self.tree)
        self.finish("t1", cwd=self.tree)
        self.git("merge", "-q", "agent-1")
        self.stop("t1")
        self.assertEqual(self.files("t1")["sub.txt"]["added"], 1)

    def test_one_that_never_reports_back(self):
        self.prompt("t1")
        self.start("t1")
        self.stop("t1", tasks=[])
        self.write("hand.txt", "mine\n")
        self.prompt("t2")
        self.assertEqual((self.files("t1"), self.outside()), ({}, ["hand.txt"]))

    def test_the_main_agent_moves_to_a_worktree(self):
        self.prompt("t1")
        self.git("worktree", "add", "-q", self.tree, "-b", "agent-1")
        self.tool("t1", "EnterWorktree", cwd=self.tree)
        self.create("t1", "main.txt", "x\n")
        self.write("wt.txt", "in the worktree\n", cwd=self.tree)
        self.stop("t1", cwd=self.tree)
        self.assertEqual(set(self.files("t1")), {"main.txt", "wt.txt"})
        self.assertEqual(self.turn("t1")["branch"], "main")


class Overlap(RecorderTest):
    def test_two_sessions_in_one_checkout(self):
        self.prompt("t1", session="s1")
        self.prompt("t2", session="s2")
        self.create("t1", "one.txt", "from one\n", session="s1")
        self.create("t2", "two.txt", "from two\n", session="s2")
        self.write("bash.txt", "from somebody\n")
        self.stop("t2", session="s2")
        self.stop("t1", session="s1")
        self.assertTrue(self.turn("t1", "s1")["shared"] and self.turn("t2", "s2")["shared"])
        self.assertEqual(self.credits("t1"), {"one.txt": "agent", "bash.txt": "shared"})
        self.assertEqual(self.credits("t2"), {"two.txt": "agent", "bash.txt": "shared"})
        self.assertEqual(self.outside(), [])

    def test_both_edit_one_file(self):
        self.write("long.txt", "".join("line %d\n" % n for n in range(40)))
        self.commit("long")
        self.prompt("t1", session="s1")
        self.prompt("t2", session="s2")
        self.edit("t1", "long.txt", "line 2\n", "ONE\n", session="s1")
        self.edit("t2", "long.txt", "line 30\n", "TWO\n", session="s2")
        self.stop("t1", session="s1")
        self.stop("t2", session="s2")
        for turn, mine, theirs in (("t1", "ONE", "TWO"), ("t2", "TWO", "ONE")):
            entry = self.files(turn)["long.txt"]
            self.assertEqual((entry["credit"], entry["added"]), ("agent", 1))
            self.assertIn("+" + mine, entry["diff"])
            self.assertNotIn(theirs, entry["diff"])

    def test_one_after_the_other_is_not_shared(self):
        self.prompt("t1", session="s1")
        self.stop("t1", session="s1")
        self.prompt("t2", session="s2")
        self.stop("t2", session="s2")
        self.assertFalse(self.turn("t1", "s1")["shared"] or self.turn("t2", "s2")["shared"])

    def test_separate_worktrees_do_not_overlap(self):
        tree = os.path.join(self.tmp, "tree")
        self.git("worktree", "add", "-q", tree, "-b", "side")
        self.prompt("t1", session="s1")
        self.prompt("t2", session="s2", cwd=tree)
        self.write("side.txt", "side\n", cwd=tree)
        self.stop("t2", session="s2", cwd=tree)
        self.stop("t1", session="s1")
        self.assertEqual((self.turn("t2", "s2")["branch"], self.credits("t2")), ("side", {"side.txt": "prompt"}))
        self.assertEqual((self.files("t1"), self.turn("t1")["shared"]), ({}, False))


class Credit(RecorderTest):
    def test_an_edit_then_a_command_on_the_same_file(self):
        self.prompt("t1")
        self.edit("t1", "a.txt", "one", "ONE")
        self.write("a.txt", "ONE\ntwo\nthree\nfrom bash\n")
        self.stop("t1")
        self.assertEqual(self.credits("t1"), {"a.txt": "prompt"})

    def test_two_edits_to_the_same_line(self):
        self.prompt("t1")
        self.edit("t1", "a.txt", "one", "uno")
        self.edit("t1", "a.txt", "uno", "eins")
        self.stop("t1")
        self.assertEqual(self.credits("t1"), {"a.txt": "agent"})

    def test_rename_delete_and_undo(self):
        self.write("gone.txt", "goodbye\n")
        self.write("old.txt", "".join("row %d\n" % n for n in range(20)))
        self.commit("more")
        self.prompt("t1")
        os.unlink(os.path.join(self.repo, "gone.txt"))
        self.git("mv", "old.txt", "new.txt")
        self.write("a.txt", "changed\n")
        self.write("a.txt", "one\ntwo\nthree\n")
        self.stop("t1")
        files = self.files("t1")
        self.assertEqual({p: f["status"] for p, f in files.items()}, {"gone.txt": "deleted", "new.txt": "renamed"})
        self.assertEqual(files["new.txt"]["old_path"], "old.txt")

    def test_odd_names(self):
        name = "dir with space/caf\u00e9 \"q\"\n.txt"
        self.prompt("t1")
        self.create("t1", name, "hello there\n")
        self.stop("t1")
        self.assertEqual(self.credits("t1"), {name: "agent"})


class MovingHead(RecorderTest):
    def setUp(self):
        super().setUp()
        self.git("checkout", "-qb", "theirs")
        self.write("theirs.txt", "from elsewhere\n")
        self.write("a.txt", "one\ntwo\nthree\nfrom elsewhere\n")
        self.commit("theirs")
        self.git("checkout", "-q", "main")

    def work(self, *steps):
        self.prompt("t1")
        for step in steps:
            step()
        self.stop("t1")
        return set(self.files("t1"))

    def mine(self, name="mine.txt"):
        self.write(name, "written by %s\n" % name)
        self.commit("mine " + name)

    def test_merges(self):
        self.assertEqual(self.work(lambda: self.git("merge", "-q", "theirs")), set())

    def test_own_commits_around_a_merge_commit(self):
        self.assertEqual(self.work(self.mine, lambda: self.git("merge", "-q", "--no-edit", "theirs"),
                                   lambda: self.mine("later.txt")), {"mine.txt", "later.txt"})

    def test_pull(self):
        clone = os.path.join(self.tmp, "clone")
        self.git("clone", "-q", self.repo, clone)
        self.write("pulled.txt", "pulled\n", cwd=clone)
        self.commit("pulled", cwd=clone)
        self.git("push", "-q", "origin", "HEAD:refs/heads/shared", cwd=clone)
        for how in ("--ff", "--rebase"):
            with self.subTest(how):
                self.git("reset", "-q", "--hard", "main")
                self.prompt(how)
                self.write("mine%s.txt" % how, "own work\n")
                self.commit("own")
                self.git("pull", "-q", "--no-edit", *(["--no-rebase"] if how == "--ff" else [how]),
                         ".", "shared")
                self.stop(how)
                self.assertEqual(set(self.files(how)), {"mine%s.txt" % how})
                self.git("reset", "-q", "--hard", "HEAD@{1}")

    def test_rebase(self):
        self.assertEqual(self.work(self.mine, lambda: self.git("rebase", "-q", "theirs")), {"mine.txt"})

    def test_rebase_of_earlier_work(self):
        self.mine()
        self.assertEqual(self.work(lambda: self.git("rebase", "-q", "theirs")), set())

    def test_checkout_and_work_there(self):
        self.assertEqual(self.work(lambda: self.git("checkout", "-q", "theirs"), self.mine), {"mine.txt"})
        self.assertEqual(self.turn("t1")["branch"], "theirs")

    def test_work_on_another_branch_and_back(self):
        self.assertEqual(self.work(lambda: self.git("checkout", "-q", "theirs"), self.mine,
                                   lambda: self.git("checkout", "-q", "main")), {"mine.txt"})

    def test_own_edit_to_a_file_that_also_arrived(self):
        self.work(lambda: self.git("merge", "-q", "theirs"),
                  lambda: self.write("a.txt", "ONE\ntwo\nthree\nfrom elsewhere\n"))
        entry = self.files("t1")["a.txt"]
        self.assertEqual((entry["added"], entry["removed"]), (1, 1))
        self.assertNotIn("+from elsewhere", entry["diff"])

    def test_undoing_a_commit_and_making_it_again(self):
        self.assertEqual(self.work(self.mine, lambda: self.git("reset", "-q", "--soft", "HEAD~1"),
                                   lambda: self.commit("again"),
                                   lambda: self.git("commit", "-q", "--amend", "-m", "amended")), {"mine.txt"})
        self.assertEqual(self.files("t1")["mine.txt"]["added"], 1)

    def test_reset_to_work_made_elsewhere(self):
        self.assertEqual(self.work(lambda: self.git("reset", "-q", "--hard", "theirs")), set())

    def test_a_merge_left_in_conflict_then_finished(self):
        self.write("a.txt", "ours\ntwo\nthree\nours\n")
        self.commit("ours")
        self.prompt("t1")
        subprocess.run(["git", "-C", self.repo, "merge", "-q", "theirs"], capture_output=True)
        self.stop("t1")
        self.assertEqual(set(self.files("t1")), {"a.txt"}, "only the conflicted file was changed here")
        self.prompt("t2")
        self.write("a.txt", "ours\ntwo\nthree\nboth\n")
        self.commit("merged")
        self.stop("t2")
        self.assertEqual(set(self.files("t2")), {"a.txt"})
        self.assertEqual(self.outside(), [])

    def test_without_a_reflog(self):
        self.git("config", "core.logAllRefUpdates", "false")
        shutil.rmtree(os.path.join(self.repo, ".git", "logs"))
        # The arriving commit has to be older than the turn, to the second.
        os.environ["GIT_COMMITTER_DATE"] = "2020-01-01T00:00:00Z"
        try:
            self.git("commit", "-q", "--amend", "--no-edit", "--allow-empty")
            self.git("checkout", "-q", "theirs")
            self.git("commit", "-q", "--amend", "--no-edit")
        finally:
            del os.environ["GIT_COMMITTER_DATE"]
        self.git("checkout", "-q", "main")
        self.assertEqual(self.work(self.mine), {"mine.txt"})
        self.prompt("t2")
        self.git("reset", "-q", "--hard", "theirs")
        self.stop("t2")
        self.assertNotIn("theirs.txt", self.files("t2"))


class Privacy(RecorderTest):
    def test_left_out_files(self):
        self.write("logo.png", "old\0")
        self.write(".env.example", "NAME=\n")
        self.write(".gitignore", "ignored/\n")
        self.commit("more")
        self.prompt("t1")
        self.create("t1", ".env", "PASSWORD=hunter2hunter2\n")
        self.write("logo.png", "new\0")
        self.write("deploy/id_rsa", "correct horse battery\n")
        self.write(".env.example", "NAME=changed-example\n")
        self.write("big.txt", "x" * 1000001)
        self.write("config.py", "KEY = '%s'\n" % KEY)
        self.write("ignored/x.txt", "ignored\n")
        self.write("empty.txt", "")
        os.symlink("a.txt", os.path.join(self.repo, "link"))
        self.stop("t1")
        files = self.files("t1")
        self.assertEqual({p: (f["status"], f["omitted"]) for p, f in files.items()}, {
            ".env": ("added", "secret"), ".env.example": ("modified", None),
            "logo.png": ("modified", "binary"), "deploy/id_rsa": ("added", "secret"),
            "big.txt": ("added", "large"), "config.py": ("added", "secret"),
            "empty.txt": ("added", None), "link": ("added", None)})
        self.assertTrue(all(f["diff"] == "" for f in files.values() if f["omitted"]))
        stored = self.stored_bytes()
        for text in (b"hunter2", b"correct horse", KEY.encode(), b"x" * 1000):
            self.assertNotIn(text, stored)
        self.commit("save them")
        self.prompt("t2")
        self.assertEqual(self.outside(), [], "committing them is not a change")
        os.unlink(os.path.join(self.repo, ".env"))
        self.stop("t2")
        self.assertEqual([(p, f["status"]) for p, f in self.files("t2").items()], [(".env", "deleted")])

    def test_no_key_reaches_the_disk(self):
        self.prompt("t1", "use " + KEY)
        self.create("t1", "settings.txt", "token %s\n%s" % (KEY, PEM))
        self.edit("t1", "a.txt", "one", KEY)
        self.bash("t1", "TOKEN=%s pytest" % KEY, "%s\n1 passed in 0.1s" % KEY)
        self.stop("t1", "I used " + KEY)
        self.write("hand.txt", PEM)
        self.prompt("t2")
        self.event("SessionEnd", reason="other")
        stored = self.stored_bytes()
        self.assertNotIn(KEY.encode(), stored)
        self.assertNotIn(b"MIIfake", stored)
        self.assertEqual(self.turn("t1")["tests"], [{"command": "TOKEN=[hidden] pytest", "passed": 1, "failed": 0}])

    def test_hunk_headers_repeat_no_line_of_the_file(self):
        """Git puts an earlier line there, whatever it holds."""
        lines = ["privateline = 1", *("    x%d" % n for n in range(20))]
        self.write("b.py", "\n".join(lines))
        self.commit("b")
        self.prompt("t1")
        self.write("b.py", "\n".join([*lines[:-3], "    changed", *lines[-2:]]))
        self.stop("t1")
        diff = self.files("t1")["b.py"]["diff"]
        self.assertIn("+    changed", diff)
        self.assertRegex(diff, r"\A@@ -[\d,]+ \+[\d,]+ @@\n")
        self.assertNotIn("privateline", diff)

    def test_the_middle_of_a_committed_key(self):
        body = "".join("MIIE%02dAbCdEfGh%s\n" % (n, "x" * 40) for n in range(20))
        key = "-----BEGIN PRIVATE KEY-----\n%s-----END PRIVATE KEY-----\n"
        self.write("deploy.txt", key % body)
        self.commit("key")
        self.prompt("t1")
        self.write("deploy.txt", key % body.replace("MIIE10", "ROTATED"))
        self.write("a.txt", "one\ntwo\nchanged\n")
        self.commit("rotate")
        self.stop("t1")
        files = self.files("t1")
        self.assertEqual((files["deploy.txt"]["omitted"], files["deploy.txt"]["diff"]), ("secret", ""))
        self.assertIn("+changed", files["a.txt"]["diff"])
        self.assertNotIn(b"ROTATED", self.stored_bytes())

    def test_everything_is_private(self):
        self.prompt("t1")
        self.write("b.txt", "x\n")
        self.stop("t1")
        for folder, folders, names in os.walk(self.store.root):
            for name in folders + names:
                path = os.path.join(folder, name)
                # The 0700 folders above guard the empty lock file and git's objects.
                if "/snapshots/" not in path and name != "lock":
                    self.assertEqual(os.stat(path).st_mode & 0o077, 0, path)
        for name in self.snapshots():
            self.assertEqual(os.stat(self.store.path("state", "snapshots", name)).st_mode & 0o777, 0o700)

    def test_the_repo_is_never_changed(self):
        self.write(".gitattributes", "*.dat filter=trap\n*.lf text\n")
        self.git("config", "filter.trap.clean", "touch '%s/ran'; cat" % self.tmp)
        self.git("config", "filter.trap.required", "true")
        self.git("config", "core.fsmonitor", "touch '%s/ran'" % self.tmp)
        self.git("config", "diff.external", "touch '%s/ran'" % self.tmp)
        self.git("config", "core.safecrlf", "true")
        self.git("config", "core.splitIndex", "true")
        self.git("add", ".gitattributes")
        self.git("commit", "-qm", "attributes")
        self.write("staged.txt", "staged\n")
        self.git("add", "staged.txt")
        if os.path.exists(os.path.join(self.tmp, "ran")):
            os.unlink(os.path.join(self.tmp, "ran"))
        before = self.git_folder()
        self.prompt("t1")
        self.write("x.dat", "encrypted when committed\n")
        self.write("a.txt", "one\r\ntwo\r\nchanged\r\n")
        self.write("w.lf", "crlf\r\nline\r\n")
        self.stop("t1")
        self.prompt("t2")
        self.event("SessionEnd", reason="other")
        self.assertEqual(self.git_folder(), before)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ran")), "a program from config was run")
        self.assertEqual(self.files("t1")["x.dat"]["omitted"], "secret")
        self.assertNotIn(b"encrypted when committed", self.stored_bytes())
        self.assertIn("+changed", self.files("t1")["a.txt"]["diff"])

    def test_embedded_repos_and_submodules(self):
        inner = os.path.join(self.repo, "vendor")
        os.mkdir(inner)
        self.git("init", "-q", cwd=inner)
        self.write("inner.txt", "inner\n", cwd=inner)
        self.commit("inner", cwd=inner)
        self.prompt("t1")
        self.write("inner.txt", "changed inside\n", cwd=inner)
        self.stop("t1")
        self.git("add", "vendor")
        self.git("commit", "-qm", "as a submodule")
        self.prompt("t2")
        self.commit("inner again", cwd=inner)
        self.stop("t2")
        self.assertEqual((self.files("t1"), self.files("t2"), self.outside()), ({}, {}, []))


class Shapes(RecorderTest):
    def test_many_untracked_files(self):
        for number in range(1500):
            self.write("data/%d.txt" % number, "row %d\n" % number * 20)
        self.prompt("t1")
        self.write("data/7.txt", "changed\n")
        started = time.time()
        self.stop("t1")
        self.assertLess(time.time() - started, 5)
        self.assertEqual(list(self.files("t1")), ["data/7.txt"])

    def test_a_file_that_becomes_ignored(self):
        self.write("out.log", "noise\n")
        self.prompt("t1")
        self.write(".gitignore", "*.log\n")
        self.stop("t1")
        self.assertEqual(list(self.files("t1")), [".gitignore"])

    def test_a_folder_replaces_a_file(self):
        self.prompt("t1")
        os.unlink(os.path.join(self.repo, "a.txt"))
        self.write("a.txt/inside.md", "now a folder\n")
        self.stop("t1")
        self.assertEqual({p: f["status"] for p, f in self.files("t1").items()},
                         {"a.txt": "deleted", "a.txt/inside.md": "added"})

    def test_moving_to_another_recorded_repo(self):
        other = os.path.join(self.tmp, "other")
        os.mkdir(other)
        self.git("init", "-q", cwd=other)
        self.prompt("t1")
        self.bash("t1", "cd ../other", cwd=other)
        self.stop("t1", cwd=other)
        self.assertEqual((self.turn("t1")["state"], self.turn("t1")["tools"]), ("done", {"Bash": 1}))


class Limits(RecorderTest):
    """What happens when a snapshot can't be taken, or can't hold everything."""

    def break_git(self, command="write-tree"):
        real = shutil.which("git")
        self.write("bin/git", '#!/bin/sh\nfor a in "$@"; do [ "$a" = %s ] && exit 1; done\nexec %s "$@"\n'
                   % (command, real), cwd=self.tmp)
        os.chmod(os.path.join(self.tmp, "bin", "git"), 0o755)
        import gitread
        path = gitread.READ_ONLY["PATH"]

        def mend():
            gitread.READ_ONLY["PATH"] = path

        self.addCleanup(mend)
        gitread.READ_ONLY["PATH"] = os.path.join(self.tmp, "bin") + ":" + path
        return mend

    def test_a_snapshot_that_fails_at_the_end(self):
        self.prompt("t1")
        mend = self.break_git()
        self.create("t1", "real.py", "work = 1\n")
        self.stop("t1", "edited real.py")
        self.assertTrue(self.turn("t1")["incomplete"])
        self.assertEqual((self.turn("t1")["state"], self.turn("t1")["reply"]), ("done", "edited real.py"))
        mend()
        self.prompt("t2")
        self.stop("t2")
        self.assertEqual((self.credits("t1"), self.outside()), ({"real.py": "agent"}, []))
        self.assertTrue(self.turn("t1")["incomplete"])
        self.assertNotIn("incomplete", self.turn("t2"))

    def test_a_snapshot_that_fails_at_the_start(self):
        self.prompt("t0")
        self.stop("t0")
        self.write("hand.txt", "mine\n")
        mend = self.break_git()
        self.prompt("t1")
        self.assertTrue(self.turn("t1")["incomplete"])
        self.create("t1", "real.py", "work = 1\n")
        mend()
        self.stop("t1")
        self.assertEqual((self.credits("t1"), self.outside()), ({"real.py": "agent"}, ["hand.txt"]))
        self.assertTrue(self.turn("t1")["incomplete"])

    def test_a_comparison_that_fails(self):
        self.prompt("t1")
        self.create("t1", "real.py", "work = 1\n")
        mend = self.break_git("diff-tree")
        self.stop("t1")
        mend()
        self.prompt("t2")
        self.assertTrue(self.turn("t1")["incomplete"])
        self.assertEqual(self.outside(), [])

    def test_a_whole_turn_is_not_marked(self):
        self.prompt("t1")
        self.create("t1", "b.txt", "x = 1\n")
        self.stop("t1")
        self.assertNotIn("incomplete", self.turn("t1"))

    def test_more_new_files_than_fit(self):
        for number in range(12000):
            path = os.path.join(self.repo, "data", str(number // 500))
            os.makedirs(path, exist_ok=True)
            with open(os.path.join(path, "%d.txt" % number), "w") as handle:
                handle.write("row %d\n" % number * 200)
        started = time.time()
        self.prompt("t1")
        self.assertLess(time.time() - started, 4)
        self.write("made.txt", "by bash\n")
        started = time.time()
        self.stop("t1")
        self.assertLess(time.time() - started, 5)
        self.assertEqual(self.credits("t1"), {"made.txt": "prompt"})
        self.assertIn("+by bash", self.files("t1")["made.txt"]["diff"])
        self.assertNotIn("incomplete", self.turn("t1"))
        self.prompt("t2")
        self.write("data/0/1.txt", "changed\n")
        self.stop("t2")
        entry, = self.store.patch("t2")["files"]
        self.assertEqual((entry["path"], entry["status"], entry["omitted"]), ("data/0/1.txt", "modified", "skipped"))
        self.assertTrue(self.turn("t2")["incomplete"])
        self.assertEqual(self.outside(), [])

    def test_too_many_bytes(self):
        for number in range(40):
            self.write("big/%d.csv" % number, ("%d," % number) * 200000)
        self.prompt("t1")
        self.write("made.txt", "by bash\n")
        self.stop("t1")
        self.assertEqual(list(self.files("t1")), ["made.txt"])
        self.assertLess(len(self.objects()), 12000000)

    def test_the_lock_is_not_waited_for_long(self):
        import recorder
        self.prompt("t1")
        self.addCleanup(setattr, recorder, "WAIT", recorder.WAIT)
        self.assertLess(recorder.WAIT, 5)
        recorder.WAIT = 0.1
        with self.store.lock():
            self.stop("t1")
        self.assertEqual(self.turn("t1")["state"], "open")

    def test_turned_off_while_waiting(self):
        import recorder
        real = recorder.Store.lock

        @contextlib.contextmanager
        def lock(store, wait=None):
            with real(store, wait):
                store._set_on(False)
                yield

        recorder.Store.lock = lock
        try:
            self.prompt("t1")
        finally:
            recorder.Store.lock = real
        self.assertIsNone(self.store.session("s1"))

    def test_a_big_committed_file(self):
        self.prompt("t1")
        self.write("big.json", '{"row": 1}\n' * 200000)
        self.commit("big")
        self.stop("t1")
        self.assertEqual(self.files("t1")["big.json"]["omitted"], "large")


class Deleted(RecorderTest):
    """Nothing survives that the user deleted, or made while recording was off."""

    def test_deleting_a_branch_clears_snapshots(self):
        self.git("checkout", "-qb", "feat")
        self.prompt("t1")
        self.write("plan.txt", "TOPSECRETPLAN\n")
        self.stop("t1")
        self.assertIn(b"TOPSECRETPLAN", self.stored_bytes())
        self.recap("delete", "--branch", "feat")
        self.assertNotIn(b"TOPSECRETPLAN", self.stored_bytes())
        self.assertNotIn(b"plan.txt", self.stored_bytes())

    def test_deleting_a_branch_during_another_turn(self):
        self.prompt("t1")
        self.create("t1", "early.txt", "early\n")
        self.recap("delete", "--branch", "feat")
        self.create("t1", "mid.txt", "mid\n")
        self.create("t1", "late.txt", "late\n")
        self.stop("t1", "fine")
        turn = self.turn("t1")
        self.assertEqual((turn["state"], turn["reply"], turn["incomplete"]), ("done", "fine", True))
        self.assertEqual(self.credits("t1"), {"late.txt": "agent"})
        self.prompt("t2")
        self.assertEqual(self.outside(), [])

    def test_work_done_while_off(self):
        self.prompt("t1")
        self.stop("t1")
        self.prompt("t2")
        self.recap("off")
        self.write("private.txt", "DONEWHILEOFF\n")
        self.store.turn_on()
        self.stop("t2")
        self.prompt("t3")
        self.assertEqual((self.outside(), self.files("t2")), ([], {}))
        self.assertEqual((self.turn("t2")["state"], self.turn("t2")["incomplete"]), ("interrupted", True))

    def test_every_branch_a_turn_was_on(self):
        self.prompt("t1")
        self.git("checkout", "-qb", "feat")
        self.write("f.txt", "feature line\n")
        self.commit("feat work")
        self.git("checkout", "-q", "main")
        self.stop("t1")
        turn = self.turn("t1")
        self.assertEqual((turn["branch"], turn["branches"]), ("feat", ["main", "feat"]))
        self.assertIn("1 prompts", self.recap("delete", "--branch", "feat").stdout)
        self.assertNotIn(b"feature line", self.stored_bytes())

    def test_a_turn_that_only_switches_is_filed_where_it_ends(self):
        self.prompt("t1")
        self.git("checkout", "-qb", "feat")
        self.stop("t1")
        self.assertEqual((self.turn("t1")["branch"], self.turn("t1")["branches"]), ("feat", ["main", "feat"]))

    def test_outside_changes_go_with_their_branches(self):
        self.git("checkout", "-qb", "feat")
        self.prompt("t1")
        self.stop("t1")
        self.write("hand.txt", "HANDMADE\n")
        self.git("checkout", "-q", "main")
        self.prompt("t2")
        self.assertEqual(self.outside(), ["hand.txt"])
        self.store.delete_branch("feat")
        self.assertEqual(self.outside(), [])


class Crashed(RecorderTest):
    def silence(self, session, seconds):
        path = self.store.path("state", "live.json")
        with open(path) as handle:
            live = json.load(handle)
        live["sessions"][session]["at"] -= seconds
        with open(path, "w") as handle:
            json.dump(live, handle)

    def test_others_work_is_not_given_to_a_dead_turn(self):
        self.prompt("t0", session="dead")
        self.create("t0", "proven.txt", "by the agent\n", session="dead")
        self.silence("dead", 2 * 3600)
        self.write("hand.txt", "mine\n")
        self.prompt("u1", session="s2")
        self.write("u1.txt", "u1 bash\n")
        self.stop("u1", session="s2")
        dead = self.turn("t0", "dead")
        self.assertEqual((dead["state"], dead["incomplete"], dead["shared"]), ("interrupted", True, False))
        self.assertEqual(self.credits("t0"), {"proven.txt": "agent"})
        self.assertEqual((self.credits("u1"), self.outside()), ({"u1.txt": "prompt"}, ["hand.txt"]))
        self.assertFalse(self.turn("u1", "s2")["shared"])

    def test_resumed_the_next_day(self):
        self.prompt("t1")
        self.create("t1", "proven.txt", "by the agent\n")
        self.silence("s1", 20 * 3600)
        self.write("hand.txt", "mine\n")
        self.prompt("t2")
        self.assertEqual((self.credits("t1"), self.outside()), ({"proven.txt": "agent"}, ["hand.txt"]))

    def test_a_long_wait_is_not_a_crash(self):
        self.prompt("t1")
        self.write("bash.txt", "slow\n")
        self.silence("s1", 5 * 3600)
        self.stop("t1", "at last")
        self.assertEqual((self.credits("t1"), self.turn("t1")["state"]), ({"bash.txt": "prompt"}, "done"))

    def test_taken_for_dead_but_alive(self):
        self.prompt("t1")
        self.silence("s1", 5 * 3600)
        self.prompt("u1", session="s2")
        self.stop("u1", session="s2")
        self.bash("t1", "true")
        self.write("more.txt", "more\n")
        self.stop("t1", "still here")
        turn = self.turn("t1")
        self.assertEqual((turn["state"], turn["incomplete"]), ("done", True))
        self.assertEqual(self.credits("t1"), {"more.txt": "prompt"})

    def test_a_process_that_has_exited(self):
        """Known at once, when two events came from the same Claude Code."""
        events = [{"session_id": "dead", "cwd": self.repo, "hook_event_name": "UserPromptSubmit",
                   "prompt_id": "t0", "prompt": "x"},
                  {"session_id": "dead", "cwd": self.repo, "hook_event_name": "PostToolUse", "prompt_id": "t0",
                   "tool_name": "Bash", "tool_use_id": "c", "tool_input": {}, "tool_response": {}}]
        code = "import subprocess, sys\nfor event in sys.argv[2:]:\n" \
               "    subprocess.run([sys.executable, sys.argv[1], 'record'], input=event, text=True, check=True)"
        subprocess.run([sys.executable, "-c", code, str(RECAP), *map(json.dumps, events)], check=True)
        self.write("hand.txt", "mine\n")
        self.prompt("u1", session="s2")
        self.assertEqual((self.files("t0"), self.outside()), ({}, ["hand.txt"]))
        self.assertFalse(self.turn("u1", "s2")["shared"])


class Cleanup(RecorderTest):
    def test_only_the_latest_snapshot_is_kept(self):
        for number in range(3):
            self.prompt("t%d" % number)
            self.write("b.txt", "only in snapshot %d\n" % number)
            self.stop("t%d" % number)
        self.assertEqual(len(self.snapshots()), 1)
        contents = self.objects()
        self.assertIn(b"only in snapshot 2", contents)
        self.assertNotIn(b"only in snapshot 1", contents)

    def test_leftovers_from_a_crash(self):
        self.prompt("t1")
        half = self.store.path("state", "snapshots", "half", "objects", "ab")
        os.makedirs(half)
        stray = self.store.path("state", "tmpabc123")
        with open(stray, "w") as handle:
            handle.write("x")
        self.stop("t1")
        self.assertFalse(os.path.exists(half) or os.path.exists(stray))
        self.assertEqual(len(self.snapshots()), 1)

    def test_a_lost_snapshot_still_records_the_turn(self):
        self.prompt("t1")
        shutil.rmtree(self.store.path("state", "snapshots"))
        self.stop("t1", "fine")
        self.assertEqual((self.turn("t1")["state"], self.files("t1")), ("done", {}))


class TestRuns(RecorderTest):
    CASES = [
        ("pytest -q | tail -1", "1 failed, 2 passed in 0.03s", (2, 1)),
        ("cd api && uv run pytest", "=== 3 passed, 1 skipped, 2 errors in 1.2s ===", (3, 2)),
        ("python3 -m unittest", "Ran 5 tests in 0.1s\n\nFAILED (failures=1, errors=1, skipped=1)", (2, 2)),
        ("python -m unittest | tail -1", "FAILED (failures=2)", (0, 2)),
        ("PYTHONPATH=x /usr/bin/python3 -m unittest a", "Ran 4 tests in 0.1s\n\nOK", (4, 0)),
        ("npm test", "Test Suites: 1 failed, 1 total\nTests:       1 failed, 2 passed, 3 total", (2, 1)),
        ("npx vitest run", "\x1b[2m Test Files \x1b[22m 1 failed (1)\n\x1b[2m      Tests \x1b[22m "
                           "\x1b[31m1 failed\x1b[39m | \x1b[32m4 passed\x1b[39m (5)", (4, 1)),
        ("node --test tests/", "# tests 3\n# pass 2\n# fail 1\n# cancelled 0", (2, 1)),
        ("node --import x --test", "\u2139 tests 3\n\u2139 pass 3\n\u2139 fail 0", (3, 0)),
        ("go test -v ./...", "--- PASS: TestA (0.0s)\n--- FAIL: TestB (0.0s)\nFAIL\nFAIL\tm/x\t0.1s", (1, 1)),
        ("go test ./...", "ok  \tm/a\t0.1s\nok  \tm/b\t(cached)\n?   \tm/c\t[no test files]", (2, 0)),
        ("cargo test", "test result: FAILED. 3 passed; 1 failed; 0 ignored; 0 measured\n"
                       "test result: ok. 2 passed; 0 failed; 0 ignored", (5, 1)),
        ("pytest --version", "pytest 8.0", None),
        ("echo pytest", "1 passed in 0.1s", None),
        ("git commit -m 'run pytest; pytest'", "1 passed in 0.1s", None),
        ("cat pytest.log", "2 failed in 0.1s", None),
        ("pip install pytest", "1 passed", None),
    ]

    def test_counts(self):
        self.prompt("t1")
        for command, output, _ in self.CASES:
            self.bash("t1", command, output)
        expected = [{"command": c, "passed": n[0], "failed": n[1]} for c, _, n in self.CASES if n]
        self.assertEqual(self.turn("t1")["tests"], expected)

    def test_comments_and_inline_files(self):
        import testruns
        summary = "1 failed, 2 passed in 0.03s"
        for command in ("# Let's run it\npytest -q", "grep x <<< y; pytest -q", "cat > f <<'E'\nit's\nE\npytest",
                        "echo $((1 << 2)); pytest", "make -j4 test", "npm run -s test", "if true; then pytest; fi",
                        "timeout -k 5 60 pytest"):
            self.assertEqual(testruns.read(command, summary)["failed"], 1, command)
        for command in ("cat > f <<'E'\npytest\nE", "# pytest", "echo hi # ; pytest", "echo 'a\npytest\n'",
                        "npm install", "go vet", "python build.py"):
            self.assertIsNone(testruns.read(command, summary), command)

    def test_a_key_across_the_cut(self):
        import testruns
        command = "pytest " + "x" * 470 + " " + KEY
        self.assertNotIn("sk-ant", testruns.read(command, "1 passed in 0.1s")["command"])

    def test_odd_input_is_read_quickly(self):
        import testruns
        started = time.time()
        for command, output in (("npx " + "--flag " * 5000 + "build", ""), ("npm " + "-s run -- " * 5000 + "x", ""),
                                ("a=" * 20000, ""), ("'" * 20001, ""), ("x <<E\n" * 5000, ""), ('"\\' * 20000, ""),
                                ("npm test", "x" + "\n" * 50000 + "x"), ("npm test", " " * 50000),
                                ("npm test", "1" * 50000), ("npm test", "FAIL" + "\n" * 50000),
                                ("npm test", "1 passed " + "1" * 50000), ("npm test", "=" * 50000)):
            testruns.read(command, output)
        self.assertLess(time.time() - started, 3)

    def test_a_failed_command_reports_through_the_error(self):
        self.prompt("t1")
        self.tool("t1", "Bash", {"command": "pytest"}, event="PostToolUseFailure",
                  error="Exit code 1\n1 failed, 2 passed in 0.03s")
        self.assertEqual(self.turn("t1")["tests"], [{"command": "pytest", "passed": 2, "failed": 1}])


class Live(RecorderTest):
    def test_replay(self):
        """A real session, with the work it did done for real between events."""
        self.write("a.txt", "one\n")
        self.commit("start")
        text = FIXTURE.read_text().replace("{{REPO}}", self.repo).replace("{{CLAUDE}}", self.home)
        text = text.replace("{{TMP}}", self.tmp)
        events = json.loads(text)
        tree = os.path.join(self.repo, ".claude", "worktrees", "agent-a0235a4167e653e16")
        for payload in events:
            name = payload["hook_event_name"]
            command = payload.get("tool_input", {}).get("command", "")
            if name == "SubagentStart":
                self.git("worktree", "add", "-q", tree, "-b", "sub")
            if name == "PostToolUse" and ".txt" in command:
                subprocess.run(command, shell=True, cwd=payload["cwd"], check=True, capture_output=True)
            if name == "PostToolUse" and payload["tool_name"] == "Edit":
                self.write("a.txt", "ONE\ntwo\n")
            self.assertEqual(self.recap("record", stdin=json.dumps(payload), cwd=payload["cwd"]).stdout, "")
        session, = self.store.sessions()
        turn, = session["turns"]
        self.assertEqual(turn["id"], events[1]["prompt_id"])
        self.assertEqual((turn["state"], turn["reply"]), ("done", events[-2]["last_assistant_message"]))
        self.assertEqual(turn["tools"], {"Bash": 4, "Read": 1, "Edit": 1, "Agent": 1})
        self.assertEqual(turn["subagents"], [{"id": "a0235a4167e653e16", "type": "general-purpose",
                                              "description": "Write sub.txt in worktree"}])
        self.assertEqual((turn["model"], turn["tests"]), ("claude-haiku-5-5", []))
        self.assertEqual(self.credits(turn["id"]), {"a.txt": "prompt", "sub.txt": "prompt"})
        self.assertEqual(turn["head_after"], self.git("rev-parse", "HEAD"))
        self.assertIsNotNone(session["ended_at"])


if __name__ == "__main__":
    import unittest
    unittest.main()
