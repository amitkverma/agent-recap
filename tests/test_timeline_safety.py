"""The repo page: links and commands, hostile names, privacy, and what is left on disk."""

import json
import os
import re
import subprocess
import unittest
from unittest import mock

from timelines import COMMANDS, TimelineTest, lines

import serve

KEY = "ghp_" + "a1B2" * 9


class Commands(TimelineTest):
    def opened(self, *args, cwd=None):
        """The link `open` would show, without serving."""
        with mock.patch.object(serve, "serve", return_value=0) as served:
            self.assertEqual(COMMANDS.main(["--repo", cwd or self.repo, "open", "--no-browser", *args]), 0)
        return served.call_args[0][4]

    def test_what_open_opens(self):
        self.ago(days=3)
        self.assertEqual(self.opened(), "#/")
        self.assertEqual(self.opened("--branch", "main"), "#/branch/main")
        self.work("feat/a+b%", "one")
        self.assertEqual(self.opened(), "#/branch/feat%2Fa%2Bb%25")
        self.assertEqual(self.opened("--overview"), "#/")
        merge = self.merge("feat/a+b%", delete=True)
        merged = "feat/a+b%~" + merge[:12]
        self.assertEqual(self.opened("--branch", merged), "#/branch/feat%2Fa%2Bb%25~" + merge[:12])
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.opened(), "#/")
        for unknown in ("none", "main~1", "feat~" + merge[:12], "feat/a+b%~000000000000"):
            with self.assertRaises(SystemExit) as fault:
                self.opened("--branch", unknown)
            self.assertIn("No branch called", str(fault.exception))

    def test_a_clone_opens_origins_branches_by_name(self):
        self.ago(days=3)
        self.work("side", "side")
        self.git("checkout", "-q", "main")
        clone = os.path.join(self.tmp, "clone")
        self.git("clone", "-q", self.repo, clone)
        self.assertEqual(self.opened("--branch", "origin/side", cwd=clone), "#/branch/side")

    def test_writing_about_one_merge(self):
        self.ago(days=5)
        self.turn("t1", "fix", ["one"])
        self.work("fix", "one")
        first = self.merge("fix", delete=True)
        self.ago(days=3)
        self.turn("t2", "fix", ["two"])
        self.work("fix", "two")
        merged = "fix~" + first[:12]
        self.text(merged, ["t1"], summary="About the first.")
        self.overview()
        self.assertEqual((self.by_id[merged]["summary"], self.by_id["fix"]["summary"]), ("About the first.", None))
        self.assertEqual(len(self.by_id[merged]["highlights"]), 1)

        self.assertIn("Deleted 1 prompts", self.run_recap("delete", "--branch", merged))
        self.overview()
        self.assertEqual((self.by_id[merged]["prompts"], self.by_id[merged]["summary"]), (0, None))
        self.assertEqual(self.by_id["fix"]["prompts"], 1)


class Privacy(TimelineTest):
    def test_hostile_names_and_titles(self):
        self.ago(days=3)
        names = ['x";alert(1)/x', "<script>alert(1)</script>", "$(touch${IFS}pwned)", "-rf", "🦊/é", "a'b"]
        for number, name in enumerate(names):
            self.work("made", "topic%d" % number,
                      title="</script>\x1b[31m\u202e'%s' \x01 %%x00 of /etc/x" % name)
            self.git("checkout", "-q", "main")
            self.git("update-ref", "refs/heads/" + name, "made")
            self.git("branch", "-qD", "made")
            self.assertEqual(self.page(name)["branch"]["name"], name)
        self.work("made", "last")
        merge = self.merge("made", "Merge branch '../../evil' into main", delete=True)
        self.overview()
        self.assertEqual(set(self.by_id), set(names))
        self.assertIsNone(self.on_main(merge))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "pwned")))

    def test_secrets_addresses_and_folders_are_hidden(self):
        self.ago(days=3)
        self.turn("t", "talk", ["talk"])
        self.work("talk", "talk", title="Use %s for ops@corp.example" % KEY)
        self.text("talk", ["t"], summary="Mail ops@corp.example, see %s/notes." % self.home, title="Key " + KEY)
        self.work(KEY, "key")
        self.merge("talk", "Use %s from %s/x, says ops@corp.example" % (KEY, self.home))
        self.git("tag", "tag-" + KEY)
        self.overview()
        for hidden in (KEY, "corp.example", "example.com", self.tmp):
            self.assertNotIn(hidden, self.raw)
        self.assertIn("[hidden]", self.raw)
        self.assertEqual(os.stat(self.store.path("page", "overview", "repo.json")).st_mode & 0o777, 0o600)

    def test_deleting_leaves_nothing_behind(self):
        for asked in (["--branch", "talk"], ["--all"]):
            self.ago(days=3)
            self.turn("t" + asked[0], "talk", ["talk"], session=asked[0], prompt="wombat prompt")
            self.work("talk", "talk" + str(len(asked)))
            self.text("talk", ["t" + asked[0]], summary="A wombat summary.", title="A wombat title")
            self.run_recap("build", "--branch", "talk")
            self.overview()
            self.assertIn("wombat", self.raw)
            self.run_recap("delete", *asked)
            for folder, _, names in os.walk(self.store.root):
                for name in names:
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        self.assertNotIn("wombat", handle.read(), name)
            self.overview()
            self.assertNotIn("wombat", self.raw)
            self.assertEqual((self.by_id["talk"]["recorded"], self.by_id["talk"]["prompts"]), (False, 0))

    def test_a_deletion_during_a_build(self):
        import timeline
        self.ago(days=3)
        self.turn("t", "talk", ["talk"])
        real = timeline.build

        def slow(*args):
            data = real(*args)
            self.store.delete_branch("talk")
            return data
        with mock.patch.object(timeline, "build", slow), self.assertRaises(SystemExit) as fault:
            self.run_recap("build", "--overview")
        self.assertIn("deleted just now", str(fault.exception))
        self.assertFalse(os.path.exists(self.store.path("page", "overview")))

    def test_the_repo_is_unchanged(self):
        self.ago(days=6)
        self.turn("t", "gone", ["gone"])
        self.work("gone", "gone")
        self.squash("gone", "Gone (#1)", delete=True)
        self.work("side", "side")
        self.merge("side")
        self.turn("u", "open", ["open"])
        self.work("open", "open")
        self.write("loose.txt", lines("loose"))

        def state():
            found = {}
            for folder, _, names in os.walk(self.repo):
                for name in names:
                    path = os.path.join(folder, name)
                    with open(path, "rb") as handle:
                        found[path] = (handle.read(), os.stat(path).st_mtime_ns)
            return found
        before = state()
        for entry in self.overview()["branches"]:
            self.page(entry["id"])
        self.page("main")
        self.assertEqual(state(), before)

    def test_it_never_asks_a_remote(self):
        self.git("remote", "add", "origin", "ext::sh -c touch% " + os.path.join(self.tmp, "asked"))
        self.git("config", "protocol.ext.allow", "always")
        self.assertEqual((self.overview()["remote"], self.data["fetched_at"]), (True, None))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "asked")))


if __name__ == "__main__":
    unittest.main()
