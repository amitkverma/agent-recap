"""Recovering past sessions from transcripts. Every row here is invented."""

import copy
import json
import os
import random
import shutil
import unittest

from support import RecapTest

HUNK = {"oldStart": 1, "oldLines": 1, "newStart": 1, "newLines": 1}


class Transcript:
    """Writes rows the way Claude Code does, a second apart."""

    def __init__(self, test, session="old", cwd=None, branch="main", folder="project", start=0):
        self.test, self.session, self.branch, self.clock = test, session, branch, start
        self.cwd = cwd or test.repo
        self.path = os.path.join(test.home, ".claude", "projects", folder, session + ".jsonl")
        self.rows, self.count, self.prompt_id = [], 0, None

    def row(self, kind, **fields):
        self.clock += 1
        self.count += 1
        row = {"type": kind, "uuid": "%s-%d" % (self.session, self.count), "sessionId": self.session,
               "cwd": self.cwd, "gitBranch": self.branch, "isSidechain": False,
               "timestamp": "2026-01-02T03:%02d:%02d.000Z" % divmod(self.clock, 60), **fields}
        self.rows.append({k: v for k, v in row.items() if v is not None})
        return self

    def user(self, text, prompt_id=None, **fields):
        self.prompt_id = prompt_id or self.prompt_id
        return self.row("user", promptId=self.prompt_id,
                        message={"role": "user", "content": text}, **fields)

    def prompt(self, text, prompt_id, **fields):
        return self.user(text, prompt_id, **{"origin": {"kind": "human"}, "promptSource": "typed", **fields})

    def says(self, *blocks, message=None, tokens=10, stop="end_turn", **fields):
        content = [{"type": "text", "text": b} if isinstance(b, str) else b for b in blocks]
        return self.row("assistant", message={
            "id": message or "m-%s-%d" % (self.session, self.count), "model": "model-a",
            "stop_reason": stop, "content": content,
            "usage": {"input_tokens": tokens, "output_tokens": 0}}, **fields)

    def tool(self, name, result, error=False, **given):
        call = "call-%s-%d" % (self.session, self.count)
        self.says({"type": "tool_use", "id": call, "name": name, "input": given}, stop="tool_use")
        content = result if isinstance(result, str) else "ok"
        return self.row("user", promptId=self.prompt_id, toolUseResult=result, message={
            "content": [{"type": "tool_result", "tool_use_id": call, "content": content,
                         "is_error": error}]})

    def edit(self, name, old, new, original=None, cwd=None):
        return self.tool("Edit", {
            "filePath": os.path.join(cwd or self.cwd, name), "originalFile": original,
            "structuredPatch": [{**HUNK, "lines": ["-" + old, "+" + new]}]})

    def create(self, name, text, cwd=None):
        return self.tool("Write", {"type": "create", "filePath": os.path.join(cwd or self.cwd, name),
                                   "content": text, "originalFile": None, "structuredPatch": []})

    def bash(self, command, output, **fields):
        return self.tool("Bash", {"stdout": output, "stderr": "", **fields}, command=command)

    def ended(self):
        return self.row("system", subtype="turn_duration")

    def save(self, extra=""):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in self.rows) + extra)
        os.utime(self.path, (1, 1))         # long finished
        return self


class TranscriptTest(RecapTest):
    def recover(self):
        return int(self.recap("recover").stdout.split()[1])

    def turns(self, session="old"):
        return self.store.session(session)["turns"]

    def files(self, turn_id="p1"):
        return {f["path"]: f for f in self.store.patch(turn_id)["files"]}

    def recordings(self):
        found = {}
        for folder, _, names in os.walk(self.store.root):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, "rb") as handle:
                    found[path] = handle.read(), os.stat(path).st_mtime_ns
        return found


class RecoverTest(TranscriptTest):
    def test_a_finished_session(self):
        Transcript(self).prompt("Add a greeting", "p1").create("hi.txt", "hello\n") \
            .says("Working", stop="tool_use").says("Added it.").ended().save()
        self.assertEqual(self.recover(), 1)
        session = self.store.session("old")
        self.assertEqual((session["source"], session["agent"], session["ended_at"]),
                         ("recovered", "claude-code", "2026-01-02T03:00:05.000Z"))
        turn, = session["turns"]
        self.assertEqual(
            (turn["id"], turn["prompt"], turn["reply"], turn["state"], turn["branch"], turn["checkout"]),
            ("p1", "Add a greeting", "Added it.", "done", "main", self.repo))
        self.assertEqual((turn["tools"], turn["model"], turn["tokens"]), ({"Write": 1}, "model-a", 30))
        self.assertEqual(self.files()["hi.txt"], {
            "path": "hi.txt", "old_path": None, "status": "added", "added": 1, "removed": 0,
            "credit": "agent", "omitted": None, "diff": "@@ -0,0 +1 @@\n+hello"})

    def test_twice_changes_nothing(self):
        Transcript(self).prompt("One", "p1").create("a", "a\n").says("Done").save()
        self.recover()
        before = self.recordings()
        self.assertEqual(self.recover(), 0)
        self.assertEqual(self.recordings(), before)

    def test_a_session_that_grew_is_brought_up_to_date(self):
        log = Transcript(self).prompt("One", "p1").says("Done").save()
        self.recover()
        log.prompt("Two", "p2").says("Done too").save()
        self.assertEqual(self.recover(), 0)
        self.assertEqual([t["id"] for t in self.turns()], ["p1", "p2"])

    def test_deleted_turns_stay_deleted(self):
        Transcript(self).prompt("One", "p1").create("a", "a\n").says("Done").save()
        Transcript(self, "side", branch="topic", start=60).prompt("Two", "p2") \
            .create("b", "b\n").says("Done").save()
        self.assertEqual(self.recover(), 2)
        self.recap("delete", "--branch", "topic")
        self.assertEqual(self.recover(), 0)
        self.assertIsNone(self.store.session("side"))
        self.assertEqual(self.files("p2"), {})
        self.recap("delete", "--all")
        self.assertEqual(self.recover(), 0)
        self.assertEqual((self.store.sessions(), self.files("p1")), ([], {}))

    def test_other_projects_are_left_out(self):
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.git("init", "-q", cwd=other)
        # The folder name is this repo's; the working directory is what counts.
        Transcript(self, "other", cwd=other, folder=self.repo.replace("/", "-")) \
            .prompt("Elsewhere", "p1").says("Done").save()
        os.makedirs(os.path.join(self.repo, "src"))
        Transcript(self, "sub", cwd=os.path.join(self.repo, "src"), folder="odd") \
            .prompt("Here", "p2").create("a", "a\n").says("Done").save()
        self.assertEqual(self.recover(), 1)
        self.assertEqual(self.turns("sub")[0]["checkout"], self.repo)
        self.assertEqual(list(self.files("p2")), ["src/a"])

    def test_worktrees_including_deleted_ones(self):
        self.write("a", "a\n")
        self.commit("first")
        beside, inside = os.path.join(self.tmp, "beside"), os.path.join(self.repo, ".claude/worktrees/in")
        gone = os.path.join(self.tmp, "gone")
        for number, tree in enumerate((beside, inside, gone)):
            self.git("worktree", "add", "-q", "-b", "topic-%d" % number, tree)
            log = Transcript(self, "s%d" % number, cwd=tree, branch="HEAD")
            log.row("worktree-state", worktreeSession={
                "originalCwd": self.repo, "originalBranch": "main", "worktreePath": tree,
                "worktreeBranch": "topic-%d" % number})
            log.prompt("In worktree %d" % number, "p%d" % number).create("new", "x\n").says("Done").save()
        for tree in (inside, gone):
            shutil.rmtree(tree)
        self.git("worktree", "prune")
        self.assertEqual(self.recover(), 3)
        for number, tree in enumerate((beside, inside, gone)):
            turn, = self.turns("s%d" % number)
            self.assertEqual((turn["checkout"], turn["branch"]), (tree, "topic-%d" % number))
            self.assertEqual(list(self.files("p%d" % number)), ["new"])

    def test_git_corrects_the_branch(self):
        self.write("a", "a\n")
        self.commit("first")
        self.git("checkout", "-qb", "topic")
        log = Transcript(self, branch="HEAD")
        log.prompt("Go", "p1").says("Done")
        for row in log.rows:
            row["timestamp"] = "2099-01-01T00:00:00.000Z"
        log.save()
        self.recover()
        self.assertEqual(self.turns()[0]["branch"], "topic")

    def test_damaged_and_unknown_rows(self):
        log = Transcript(self).prompt("Split\u2028here", "p1")
        log.row("new-kind", message=3).row("user", message="odd").row("assistant", message=None)
        log.row("assistant", message={"id": "x", "content": 5, "usage": "?"})
        log.tool("Edit", {"filePath": 7, "structuredPatch": "?"}).says("Fine\u2028still").save(
            extra='{"type": "user", "cut\n[1]\nnot json\n\n')
        with open(os.path.join(os.path.dirname(log.path), "bad.jsonl"), "wb") as handle:
            handle.write(b"\xff\xfe\x00" + self.repo.encode())
        os.makedirs(os.path.join(os.path.dirname(log.path), "folder.jsonl"))
        self.assertEqual(self.recover(), 1)
        turn, = self.turns()
        self.assertEqual((turn["prompt"], turn["reply"]), ("Split\u2028here", "Fine\u2028still"))

    def test_only_typed_prompts_make_turns(self):
        log = Transcript(self).user("Earlier talk", "p0", isMeta=True)
        log.prompt("Real", "p1").says("First answer")
        log.user("<task-notification>\n<task-id>x</task-id>", "p2", origin={"kind": "task-notification"})
        log.says("After the task")
        log.user("Summary of before", "p3", isCompactSummary=True)
        log.user("<local-command-caveat>Note", "p4", isMeta=True)
        log.user("<command-name>/model</command-name>", "p4")
        log.user("<local-command-stdout>Set</local-command-stdout>", "p4")
        log.user("<bash-input>ls</bash-input>", "p5").user("<bash-stdout>a</bash-stdout>", "p5")
        log.prompt("<command-message>tidy</command-message>\n<command-name>/tidy</command-name>\n"
                   "<command-args>the docs</command-args>", "p6").says("Tidied")
        log.user("<command-name>/goal</command-name>\n<command-args>ship it</command-args>", "p7")
        log.user("<local-command-stdout>Goal set</local-command-stdout>", "p7").says("On it").save()
        self.recover()
        self.assertEqual([(t["id"], t["prompt"], t["reply"]) for t in self.turns()],
                         [("p1", "Real", "After the task"), ("p6", "/tidy the docs", "Tidied"),
                          ("p7", "/goal ship it", "On it")])

    def test_messages_typed_while_working_join_the_turn(self):
        log = Transcript(self).prompt("One", "p1").prompt("And two", "p1")
        log.row("attachment", attachment={"type": "queued_command", "prompt": "Also three",
                                          "origin": {"kind": "human"}})
        log.row("attachment", attachment={"type": "queued_command", "prompt": "Not typed",
                                          "origin": {"kind": "task-notification"}})
        log.says("Done").save()
        self.recover()
        self.assertEqual([t["prompt"] for t in self.turns()], ["One\n\nAnd two\n\nAlso three"])

    def test_interrupted_and_open_turns(self):
        log = Transcript(self).prompt("Stop me", "p1").create("a", "a\n").says("Partly", stop="tool_use")
        log.user("[Request interrupted by user]").prompt("Unanswered", "p2").prompt("Now", "p3")
        log.says("Starting", stop="tool_use").save()
        self.recover()
        self.assertEqual([(t["state"], t["reply"]) for t in self.turns()], [("interrupted", None)] * 3)
        self.assertEqual([t.get("ended_by") for t in self.turns()], ["user", None, None])
        self.assertIn("a", self.files("p1"))
        os.utime(log.path)
        self.recover()
        self.assertEqual([t["state"] for t in self.turns()], ["interrupted", "interrupted", "open"])
        self.assertIsNone(self.turns()[2]["ended_at"])

    def test_streamed_messages_count_once(self):
        Transcript(self).prompt("One", "p1").says("Part one", message="m", tokens=100) \
            .says("Part two", message="m", tokens=100).save()
        self.recover()
        turn, = self.turns()
        self.assertEqual((turn["tokens"], turn["reply"]), (100, "Part one\n\nPart two"))

    def test_rows_copied_by_a_resume_count_once(self):
        first = Transcript(self).prompt("One", "p1").create("a", "a\n").says("Done").save()
        copy = Transcript(self, "copy", start=60)
        copy.rows = [{**{k: v for k, v in row.items() if k != "promptId"}, "sessionId": "copy"}
                     for row in first.rows]
        copy.count = 50
        copy.prompt("Two", "p2").says("Done").save()
        os.utime(copy.path, (2, 2))
        self.recover()
        self.assertEqual([[t["id"] for t in self.turns(s)] for s in ("old", "copy")], [["p1"], ["p2"]])
        self.assertEqual(self.turns()[0]["tokens"], 20)
        before = self.recordings()
        os.unlink(first.path)       # Claude Code removes old files; the copy must not repeat them
        self.recover()
        self.assertEqual(self.recordings(), before)

    def test_subagents_are_credited_to_the_turn_that_started_them(self):
        log = Transcript(self).prompt("Delegate", "p1")
        log.tool("Agent", {"agentId": "a1", "status": "async_launched"})
        call = log.rows[-1]["message"]["content"][0]["tool_use_id"]
        log.says("Started").prompt("Meanwhile", "p2").says("Yes").save()
        tree = os.path.join(self.repo, ".claude", "worktrees", "agent-a1")      # since removed
        agent = Transcript(self, "agent-a1", cwd=tree)
        agent.path = os.path.join(log.path[:-len(".jsonl")], "subagents", "agent-a1.jsonl")
        agent.user("Do the part", "p1", isSidechain=True).create("part", "x\n")
        agent.says("Report", isSidechain=True).save()
        with open(agent.path[:-len(".jsonl")] + ".meta.json", "w") as handle:
            json.dump({"agentType": "helper", "description": "The part", "toolUseId": call,
                       "worktreePath": tree}, handle)
        self.assertEqual(self.recover(), 1)
        first, second = self.turns()
        self.assertEqual(first["subagents"], [{"id": "a1", "type": "helper", "description": "The part"}])
        self.assertEqual((first["tools"], first["tokens"], first["reply"]),
                         ({"Agent": 1, "Write": 1}, 40, "Started"))
        self.assertEqual((second["subagents"], second["tokens"]), ([], 10))
        self.assertEqual(list(self.files("p1")), ["part"])

    def test_skills_are_named(self):
        Transcript(self).prompt("Tidy up", "p1").says(
            {"type": "tool_use", "id": "c1", "name": "Skill", "input": {"skill": "simplify", "args": "x"}},
            stop="tool_use").says("Done.").ended().save()
        self.recover()
        turn, = self.turns("old")
        self.assertEqual((turn["tools"], turn["skills"]), ({"Skill": 1}, {"simplify": 1}))

    def test_overlapping_sessions_are_marked(self):
        Transcript(self).prompt("One", "p1").says("a").says("b").save()
        Transcript(self, "other", start=1).prompt("Two", "p2").says("c").save()
        Transcript(self, "later", start=90).prompt("Three", "p3").says("d").save()
        self.recover()
        self.assertEqual([self.turns(s)[0]["shared"] for s in ("old", "other", "later")],
                         [True, True, False])


class DamageTest(TranscriptTest):
    """Whatever one transcript holds, the others are recovered and the page builds."""

    ODD = [None, True, -5, 1767323000, 1.5, "", "garbage", "\0", "\ud800", [], [3], {}, {"a": 1}]

    def check(self):
        """Recover and build, and make sure what was saved can be read by others."""
        from linker import seconds
        Transcript(self, "good", start=600).prompt("Good", "good").create("good", "x\n").says("Yes").save()
        self.assertGreater(self.recover(), 0)
        self.assertEqual((self.turns("good")[0]["reply"], list(self.files("good"))), ("Yes", ["good"]))
        before = self.recordings()
        self.assertEqual(self.recover(), 0)
        self.assertEqual(self.recordings(), before)
        for session in self.store.sessions():
            for turn in session["turns"]:
                start, end = turn["started_at"], turn["ended_at"]
                self.assertGreater(seconds(start), 0)
                self.assertTrue(end is None or seconds(end) >= seconds(start), (start, end))
                for name in ("id", "prompt", "checkout", "state"):
                    self.assertIsInstance(turn[name], str)
                for name in ("reply", "branch", "model"):
                    self.assertIsInstance(turn[name], (str, type(None)))
                for agent in turn["subagents"]:
                    self.assertIsInstance(agent["description"], (str, type(None)))
        self.recap("build")

    def test_a_prompt_with_an_unreadable_time(self):
        for number, stamp in enumerate(("garbage", 1767323000, None, "2026-13-45T99:00:00Z", [])):
            log = Transcript(self, "s%d" % number, start=60 * number)
            log.prompt("Odd time %d" % number, "p%d" % number).says("Done").prompt("Next", "n%d" % number)
            log.says("Done").save()
            log.rows[0]["timestamp"] = stamp
            log.save()
        self.check()
        for number in range(5):     # the reply comes moments later, so its time will do
            self.assertEqual([(t["id"], t["started_at"]) for t in self.turns("s%d" % number)],
                             [("p%d" % number, "2026-01-02T03:0%d:02.000Z" % number),
                              ("n%d" % number, "2026-01-02T03:0%d:03.000Z" % number)])

    def test_turns_with_no_readable_time_are_left_out(self):
        log = Transcript(self).prompt("Never", "p1").says("Done")
        for row in log.rows:
            row["timestamp"] = "garbage"
        log.prompt("Fine", "p2").says("Done").save()
        self.check()
        self.assertEqual([t["id"] for t in self.turns()], ["p2"])

    def test_an_unreadable_end_time_is_not_kept(self):
        log = Transcript(self).prompt("One", "p1").says("Done")
        log.rows[-1]["timestamp"] = "garbage"
        log.save()
        self.check()
        self.assertEqual((self.turns()[0]["started_at"], self.turns()[0]["ended_at"]),
                         ("2026-01-02T03:00:01.000Z",) * 2)

    def test_times_in_other_iso_forms(self):
        log = Transcript(self).prompt("One", "p1").says("Done")
        log.rows[0]["timestamp"] = "2026-01-02T08:30:00+05:30"
        log.rows[1]["timestamp"] = "2026-01-02T03:00:09.1234567Z"
        log.save()
        self.check()
        self.assertEqual((self.turns()[0]["started_at"], self.turns()[0]["ended_at"]),
                         ("2026-01-02T03:00:00.000Z", "2026-01-02T03:00:09.1234567Z"))

    def test_any_field_may_hold_anything(self):
        def places(value, path=()):
            yield path
            for key, item in value.items() if isinstance(value, dict) else \
                    enumerate(value) if isinstance(value, list) else ():
                yield from places(item, path + (key,))

        def session(name):
            log = Transcript(self, name)
            log.row("worktree-state", worktreeSession={
                "originalCwd": self.repo, "originalBranch": "main", "worktreeBranch": "topic",
                "worktreePath": os.path.join(self.tmp, "gone")})
            log.prompt("Go " + name, "p-" + name).create("a", "x\n").edit("a", "x", "y")
            log.edit("b", "x", "y", original="x\n").tool("Agent", {"agentId": name})
            log.bash("pytest", "1 passed in 0.1s", bashEditDiff={"files": [
                {"filePath": os.path.join(self.repo, "c"), "hunks": [{**HUNK, "lines": ["+c"]}]}]})
            log.row("attachment", attachment={"type": "queued_command", "prompt": "More",
                                              "origin": {"kind": "human"}})
            log.user("[Request interrupted by user]").prompt("Again " + name, "q-" + name).says("Done").ended()
            agent = Transcript(self, "agent-" + name)
            agent.path = os.path.join(log.path[:-len(".jsonl")], "subagents", "agent-a.jsonl")
            agent.user("Part", "p-" + name, isSidechain=True).create("d", "x\n")
            call = log.rows[8]["message"]["content"][0]["id"]
            return log, agent, {"agentType": "helper", "description": "Part", "toolUseId": call,
                                "spawnDepth": 1, "worktreePath": os.path.join(self.tmp, "gone-too")}

        log, agent, meta = session("s")
        swaps = [(part, path, odd) for part, value in enumerate((log.rows, agent.rows, meta))
                 for path in places(value) if len(path) > (part < 2) for odd in self.ODD]
        swaps += [(0, (row,), odd) for row in range(len(log.rows)) for odd in self.ODD]
        for number, (part, path, odd) in enumerate(random.Random(7).sample(swaps, 200)):
            log, agent, meta = session("s%d" % number)
            log.rows, agent.rows, meta = parts = copy.deepcopy([log.rows, agent.rows, meta])
            target = parts[part]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = odd
            for written in (log, agent):
                os.makedirs(os.path.dirname(written.path), exist_ok=True)
                with open(written.path, "w") as handle:
                    handle.write("".join(json.dumps(row) + "\n" for row in written.rows))
                os.utime(written.path, (1, 1))
            with open(agent.path[:-len(".jsonl")] + ".meta.json", "w") as handle:
                json.dump(meta, handle)
        self.check()
        # One odd field costs its own row or Turn, not the rest of its session.
        self.assertGreater(sum(len(s["turns"]) for s in self.store.sessions()), 2 * 200 - 10)


class PatchTest(TranscriptTest):
    def test_successive_edits_become_one_diff(self):
        Transcript(self).prompt("Go", "p1").create("a", "one\n").edit("a", "one", "two") \
            .edit("b", "x", "y", original="x\n").edit("b", "y", "z", original="y\n") \
            .edit("c", "x", "y", original="x\n").edit("c", "y", "x", original="y\n").says("Done").save()
        self.recover()
        files = self.files()
        self.assertEqual(files["a"]["diff"], "@@ -0,0 +1 @@\n+two")
        self.assertEqual(files["b"]["diff"], "@@ -1 +1 @@\n-x\n+z")
        self.assertEqual((files["b"]["status"], files["b"]["added"], files["b"]["removed"]),
                         ("modified", 1, 1))
        self.assertNotIn("c", files)

    def test_an_edit_without_the_original_text_keeps_its_hunks(self):
        Transcript(self).prompt("Go", "p1").edit("a", "x", "y").says("Done").save()
        self.recover()
        self.assertEqual(self.files()["a"]["diff"], "@@ -1,1 +1,1 @@\n-x\n+y")

    def test_files_that_are_not_shown(self):
        self.write(".gitignore", "build/\n")
        log = Transcript(self).prompt("Go", "p1").create(".env", "KEY=abc\n").create("build/out", "x\n")
        log.create("notes", "x\n", cwd=self.tmp).create("big", "x" * 1000001 + "\n")
        log.tool("Edit", "String not found", error=True).says("Done").save()
        self.recover()
        files = self.files()
        self.assertEqual({p: (f["omitted"], f["diff"]) for p, f in files.items()},
                         {".env": ("secret", ""), "big": ("large", "")})

    def test_bash_changes_only_when_a_row_has_them(self):
        def change(name, **fields):
            return {"filePath": os.path.join(self.repo, name),
                    "hunks": [{**HUNK, "lines": ["-x", "+y"]}], **fields}
        Transcript(self).prompt("Go", "p1").bash("sed a", "", bashEditDiff={"files": [change("a")]}) \
            .bash("sed b", "", bashEditDiff={"files": [change("b")], "shared": True}) \
            .bash("sed c", "").says("Done").save()
        self.recover()
        self.assertEqual({p: f["credit"] for p, f in self.files().items()}, {"a": "prompt", "b": "shared"})


class LiveTest(TranscriptTest):
    def live(self, *ids, **fields):
        self.store.save_session({
            "version": 1, "id": "old", "agent": "claude-code", "source": "live",
            "started_at": "2026-01-02T03:01:00Z", "ended_at": None, "transcript": self.log.path,
            "turns": [{"id": i, "prompt": "as recorded", "started_at": "2026-01-02T03:01:00Z",
                       "ended_at": "2026-01-02T03:01:09Z", "state": "done", "branch": "main",
                       "checkout": self.repo, "model": None, "tokens": None, **fields} for i in ids]})

    def setUp(self):
        super().setUp()
        self.log = Transcript(self).prompt("Before", "p1").create("a", "a\n").says("Done")
        self.log.clock = 59
        self.log.prompt("Recorded", "p2").create("b", "b\n").says("Done").prompt("No ID", None)
        del self.log.rows[-1]["promptId"]
        self.log.says("Done").save()

    def test_live_turns_win_and_earlier_ones_are_added(self):
        self.live("p2")
        recorded = self.turns()[0]
        self.assertEqual(self.recover(), 1)
        session = self.store.session("old")
        self.assertEqual((session["source"], session["started_at"]), ("live", "2026-01-02T03:00:01.000Z"))
        self.assertEqual([t["id"] for t in session["turns"]], ["p1", "p2"])
        self.assertEqual(session["turns"][1], recorded)
        self.assertEqual((list(self.files("p1")), self.files("p2")), (["a"], {}))
        before = self.recordings()
        self.assertEqual(self.recover(), 0)
        self.assertEqual(self.recordings(), before)

    def test_gaps_are_filled(self):
        from transcripts import fill_gaps
        self.live("p2", "unknown")
        sessions = self.store.sessions()
        fill_gaps(self.store, sessions)
        for turns in (sessions[0]["turns"], self.turns()):
            self.assertEqual([(t["prompt"], t["model"], t["tokens"]) for t in turns],
                             [("as recorded", "model-a", 20), ("as recorded", None, None)])

    def test_who_stopped_a_turn_is_filled_in(self):
        from transcripts import fill_gaps
        log = Transcript(self).prompt("Stop me", "i1").says("Partly", stop="tool_use")
        log.user("[Request interrupted by user]").prompt("Unanswered", "i2").save()
        self.log = log
        self.live("i1", "i2")
        session = self.store.sessions()[0]
        for turn in session["turns"]:
            turn["state"] = "interrupted"
        self.store.save_session(session)
        fill_gaps(self.store, self.store.sessions())
        self.assertEqual([t.get("ended_by") for t in self.turns()], ["user", None])

    def test_gaps_leave_known_values_and_missing_files_alone(self):
        from transcripts import fill_gaps
        self.live("p2", model="mine")
        fill_gaps(self.store, self.store.sessions())
        self.assertEqual((self.turns()[0]["model"], self.turns()[0]["tokens"]), ("mine", 20))
        self.live("p2")
        os.unlink(self.log.path)
        fill_gaps(self.store, self.store.sessions())
        self.assertIsNone(self.turns()[0]["tokens"])


class ReadTestsTest(TranscriptTest):
    def test_counts_come_from_the_output(self):
        runs = [
            ("pytest | tail -3", "=== 2 failed, 5 passed, 1 error in 0.31s ===", 5, 3),
            ("pytest -q", "\x1b[32m7 passed\x1b[0m in 1.02s", 7, 0),
            ("python3 -m unittest", "Ran 5 tests in 0.1s\n\nFAILED (failures=1, errors=1, skipped=1)", 2, 2),
            ("npx jest", "Tests:       1 failed, 5 passed, 6 total", 5, 1),
            ("npm test", " Tests  1 failed | 4 passed (5)", 4, 1),
            ("node --test", "# tests 4\n# pass 3\n# fail 1", 3, 1),
            ("cargo test", "test result: ok. 5 passed; 0 failed;\ntest result: FAILED. 1 passed; 2 failed;", 6, 2),
            ("go test -v ./...", "--- PASS: TestA (0.00s)\n--- FAIL: TestB (0.00s)", 1, 1),
            ("flutter test", "00:01 +1: a\r00:02 +4 -1: Some tests failed.", 4, 1),
            ("npx mocha", "  5 passing (8ms)\n  1 failing\n", 5, 1),
            ("cat > t.py <<'EOF'\nx = 1\nEOF\npython3 -m unittest t | tail -3", "Ran 2 tests in 0.1s\n\nOK", 2, 0),
            ("bundle exec rspec", "5 examples, 1 failure", 4, 1)]
        log = Transcript(self).prompt("Test", "p1")
        for command, output, _, _ in runs:
            log.bash(command, output)
        log.bash("cat > n <<EOF\npytest\nEOF\ncat n", "5 passed in 0.1s")
        log.bash("cat notes", "5 passed in 0.1s").bash("pytest &", "started")
        log.tool("Bash", "Error: Exit code 1\n1 failed in 0.10s", error=True, command="pytest x")
        log.says("Done").save()
        self.recover()
        self.assertEqual([(t["command"], t["passed"], t["failed"]) for t in self.turns()[0]["tests"]],
                         [(c, p, f) for c, _, p, f in runs] + [("pytest x", 0, 1)])


if __name__ == "__main__":
    unittest.main()
