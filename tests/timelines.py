"""An invented repo with branches of many kinds, for the tests of the repo page."""

import contextlib
import difflib
import importlib.util
import io
import json
import os
import re
import subprocess
import time

from support import RECAP, RecapTest

_spec = importlib.util.spec_from_file_location("recap_commands", str(RECAP / "__main__.py"))
COMMANDS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(COMMANDS)

HOUR, DAY = 3600, 24 * 3600
PEOPLE = {"Asha": "asha@example.com", "Priya": "priya@example.com", "Ben": "ben@example.com"}


def lines(topic, count=6):
    """Distinctive code, so that it can be matched."""
    return "".join("def %s_step_%d(order): return %s_table.lookup(order, %d)\n" % (topic, n, topic, n)
                   for n in range(count))


class TimelineTest(RecapTest):
    """Asha is the user. The clock starts 20 days ago and moves by hand."""

    def setUp(self):
        super().setUp()
        for name in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
            self.addCleanup(os.environ.pop, name, None)
        self.now, self.saved = int(time.time()), {}
        self.git("config", "user.name", "Asha")
        self.git("config", "user.email", PEOPLE["Asha"])
        self.ago(days=20)
        self.by("Asha")
        self.write("app.py", lines("app"))
        self.commit("Start")

    # helpers ----------------------------------------------------------

    def ago(self, days=0, hours=0):
        self.clock = self.now - int(days * DAY + hours * HOUR)
        os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = "%d +0000" % self.clock

    def by(self, person):
        for role in ("AUTHOR", "COMMITTER"):
            os.environ["GIT_%s_NAME" % role] = person
            os.environ["GIT_%s_EMAIL" % role] = PEOPLE.get(person, "someone@example.com")

    def stamp(self, at=None):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.clock if at is None else at))

    def work(self, branch, topic, start="main", title=None, person=None):
        """Commit `topic` on `branch`, made from `start` if it is new."""
        if person:
            self.by(person)
        known = subprocess.run(["git", "-C", self.repo, "show-ref", "-q", "--verify", "refs/heads/" + branch])
        self.git("checkout", "-q", *([branch] if not known.returncode else ["-b", branch, start]))
        self.write(topic + ".py", lines(topic))
        made = self.commit(title or "Add " + topic)
        self.by("Asha")
        return made

    def merge(self, branch, title=None, delete=False):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", *(["-m", title] if title else ["--no-edit"]), branch)
        if delete:
            self.git("branch", "-qD", branch)
        return self.git("rev-parse", "HEAD")

    def squash(self, branch, title, delete=False):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", branch)
        made = self.commit(title)
        if delete:
            self.git("branch", "-qD", branch)
        return made

    def turn(self, name, branch, topics=(), session="s1", **fields):
        """Record a Turn that wrote `topics`, without touching the repo."""
        files = []
        for topic in topics:
            text = list(difflib.unified_diff([], lines(topic).splitlines(), lineterm=""))[2:]
            files.append({"path": topic + ".py", "old_path": None, "status": "added", "credit": "agent",
                          "added": len(text) - 1, "removed": 0, "omitted": None, "diff": "\n".join(text)})
        saved = self.saved.setdefault(session, {
            "version": 1, "id": session, "agent": "claude-code", "source": "live",
            "started_at": self.stamp(), "ended_at": None, "transcript": None, "turns": []})
        saved["turns"].append({
            "id": name, "prompt": "Prompt " + name, "reply": "Done", "state": "done",
            "started_at": self.stamp(self.clock - 60), "ended_at": self.stamp(self.clock - 30),
            "branch": branch, "checkout": self.repo, "head_before": None, "head_after": None,
            "tools": {}, "subagents": [], "model": None, "tokens": None, "tests": [], "shared": False, **fields})
        self.store.save_session(saved)
        self.store.save_patch(name, {"files": files})

    def text(self, branch, turns, summary="A summary.", title="A highlight", again=False, each=False):
        """Store text about a branch, as the helper would. With `each`, one highlight a Turn."""
        said = json.loads(self.run_recap("brief", "--branch", branch, *(["--again"] if again else [])))
        index = os.path.join(os.path.dirname(said["draft"]), "index.json")
        with open(index, encoding="utf-8") as handle:
            refs = {turn: ref for ref, turn in json.load(handle)["refs"].items()}
        wanted = [refs[turn] for turn in turns]
        with open(said["draft"], "w", encoding="utf-8") as handle:
            json.dump({"summary": summary, "intent": [{"text": "An aim.", "turns": wanted}],
                       "highlights": [{"title": title, "reason": "It mattered.", "turns": some}
                                      for some in ([[ref] for ref in wanted] if each else [wanted])]}, handle)
        self.run_recap("save", "--branch", branch, "--brief", os.path.basename(os.path.dirname(index)))

    def run_recap(self, *args, cwd=None):
        """The command line's own entry point, without a new process each time."""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = COMMANDS.main(["--repo", cwd or self.repo, *args])
        self.assertEqual(code, 0)
        return out.getvalue().strip()

    def overview(self, cwd=None):
        with open(self.run_recap("build", "--overview", cwd=cwd), encoding="utf-8") as handle:
            self.raw = handle.read()
        self.data = json.loads(self.raw)
        self.by_id = {entry["id"]: entry for entry in self.data["branches"]}
        self.assertEqual(len(self.by_id), len(self.data["branches"]), "IDs must differ")
        return self.data

    def page(self, branch, cwd=None):
        with open(self.run_recap("build", "--branch=" + branch, cwd=cwd), encoding="utf-8") as handle:
            return json.load(handle)

    def said(self, *args, cwd=None):
        """(exit code, stdout and stderr) of a command that may be refused."""
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(out):
            try:
                code = COMMANDS.main(["--repo", cwd or self.repo, *args])
            except SystemExit as fault:
                print(fault)
                code = fault.code if isinstance(fault.code, int) else 1
        return code, out.getvalue()

    def share(self, branch, *args, commit=True, cwd=None):
        """Share a branch and commit the file, as its owner. Returns the file's data."""
        cwd = cwd or self.repo
        preview = self.run_recap("share", "--branch", branch, *args, cwd=cwd)
        self.run_recap("share", "--yes", self.code(preview), cwd=cwd)
        name = self.shared_file(branch)
        with open(os.path.join(cwd, name), encoding="utf-8") as handle:
            data = json.load(handle)
        if commit:
            self.git("add", name, cwd=cwd)
            self.git("commit", "-qm", "Share a summary", "--", name, cwd=cwd)
        return data

    @staticmethod
    def code(preview):
        """The code that writes what a preview of `share` showed."""
        return re.search(r"--yes ([0-9a-f]+)", preview).group(1)

    @staticmethod
    def shared_file(branch):
        import pagedata             # first: it and sharing need each other
        import sharing
        return sharing.file_path(branch)

    def teammate(self, name="Priya"):
        """A real second clone, with nothing recorded in it."""
        clone = os.path.join(self.tmp, "clone-" + name)
        self.git("clone", "-q", "-b", "main", "file://" + self.repo, clone)
        self.git("remote", "set-head", "origin", "main", cwd=clone)
        self.git("config", "user.name", name, cwd=clone)
        self.git("config", "user.email", PEOPLE[name], cwd=clone)
        return clone

    def on_main(self, commit):
        """The branch the repo page gives for a commit on the main branch."""
        return next(c["branch"] for c in self.data["main"]["commits"] if c["hash"] == commit)
