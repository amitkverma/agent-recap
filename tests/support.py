"""A throwaway home folder and git repo, driven through the command line."""

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RECAP = ROOT / "skills" / "agent-recap" / "recap"
sys.path.insert(0, str(RECAP))
sys.dont_write_bytecode = True


class RecapTest(unittest.TestCase):
    """Every test gets its own HOME, so nothing real is read or written."""

    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="recap-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = os.path.join(self.tmp, "home")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.repo)
        changes = {"HOME": self.home, "AGENT_RECAP_HOME": os.path.join(self.home, ".agent-recap"),
                   "CLAUDE_CONFIG_DIR": os.path.join(self.home, ".claude"), "AGENT_RECAP_DEBUG": "1",
                   "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                   "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
                   "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
        before = {name: os.environ.get(name) for name in changes}
        os.environ.update(changes)
        self.addCleanup(self._restore, before)
        self.git("init", "-q", "-b", "main")

    @staticmethod
    def _restore(before):
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo, *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def write(self, name, text, cwd=None):
        path = os.path.join(cwd or self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def commit(self, title, cwd=None):
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-qm", title, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def recap(self, *args, stdin="", cwd=None, check=True):
        """Run the program as the hook or skill would."""
        return subprocess.run([sys.executable, str(RECAP), *args], cwd=cwd or self.repo,
                              input=stdin, check=check, capture_output=True, text=True)

    def event(self, name, cwd=None, **fields):
        """Send one hook event. See tests/fixtures/live-session.json for real ones."""
        payload = {"session_id": "s1", "transcript_path": os.path.join(self.tmp, "none.jsonl"),
                   "cwd": cwd or self.repo, "hook_event_name": name, **fields}
        done = self.recap("record", stdin=json.dumps(payload), cwd=cwd)
        self.assertEqual(done.stdout, "", "the hook must print nothing")
        return done

    @property
    def store(self):
        from store import Store
        return Store.at(self.repo)
