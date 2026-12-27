"""`share`: what the file and the preview hold, and above all what they don't."""

import json
import os
import re
import stat
import subprocess
import unittest

from timelines import TimelineTest, lines

KEY = "ghp_" + "a1B2" * 9
HOME_PATH = "/Users/zed-marker/secret-plans"


class SharingTest(TimelineTest):
    def setUp(self):
        super().setUp()
        self.ago(days=5)

    def branch(self, name="feat/pay", topic="pay", text=True, **turn):
        """A branch with one committed Turn, and text about it."""
        self.turn("t-" + topic, name, [topic], **turn)
        self.work(name, topic)
        if text:
            self.text(name, ["t-" + topic])

    def raw(self, branch="feat/pay", cwd=None):
        with open(os.path.join(cwd or self.repo, self.shared_file(branch)), encoding="utf-8") as handle:
            return handle.read()

    def run_brief(self, *groups, titles, summary, intent):
        said = json.loads(self.run_recap("brief", "--branch", "feat/pay"))
        with open(os.path.join(os.path.dirname(said["draft"]), "index.json"), encoding="utf-8") as handle:
            refs = {turn: ref for ref, turn in json.load(handle)["refs"].items()}
        with open(said["draft"], "w", encoding="utf-8") as handle:
            json.dump({"summary": summary,
                       "intent": [{"text": t, "turns": [refs[i] for i in own]} for t, own in intent],
                       "highlights": [{"title": title, "reason": "It mattered.", "turns": [refs[i] for i in own]}
                                      for title, own in zip(titles, groups)]}, handle)
        self.run_recap("save", "--branch", "feat/pay", "--brief", os.path.basename(os.path.dirname(said["draft"])))


class Privacy(SharingTest):
    def test_nothing_private_gets_out(self):
        """A marker in everything recorded. None may reach the file or the preview."""
        mark = "zq%szq".__mod__
        dropped = lines(mark("patch"))
        self.branch(text=False, prompt=mark("prompt") + " do it", reply=mark("reply") + " done",
                    tests=[{"command": "pytest " + mark("command"), "passed": 7, "failed": 0}])
        self.turn("t-drop", "feat/pay", [mark("patch")], prompt=mark("dropped"), reply=mark("droppedreply"),
                  tests=[{"command": "pytest " + mark("command"), "passed": 91, "failed": 92}])
        self.assertIn(dropped.split("\n")[0], self.store.patch("t-drop")["files"][0]["diff"])
        self.turn("t-talk", "feat/pay", prompt=mark("talk"), reply=mark("talkreply"))
        self.run_brief(["t-pay"], ["t-drop"], ["t-talk"], titles=["Paying works", mark("abandoned"), "Chose one table"],
                       summary="Pays. Ask zqmailzq@example.com, key %s, see %s/zqhomezq and %s/zqtoo." % (
                           KEY, HOME_PATH, os.path.expanduser("~")),
                       intent=[("An aim.", ["t-pay"]), (mark("lostaim"), ["t-drop"])])
        code, preview = self.said("share")
        self.assertEqual(code, 0, preview)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-recap")), "a preview writes nothing")
        self.share("feat/pay")
        for where, text in (("file", self.raw()), ("preview", preview)):
            self.assertEqual(re.findall(r"zq\w*?zq|zq\w+", text), [], where)
            for private in (KEY, "example.com", "zed-marker", self.tmp, os.path.expanduser("~"), '"t-pay', "pytest"):
                self.assertNotIn(private, text, where)
        data = json.loads(self.raw())
        self.assertEqual([h["title"] for h in data["highlights"]], ["Paying works", "Chose one table"])
        self.assertEqual((data["prompts"], data["tests"], data["intent"]), (2, {"passed": 7, "failed": 0}, ["An aim."]))
        self.assertEqual(data["summary"], "Pays. Ask [email], key [hidden], see [path] and [path].")
        self.assertEqual(data["highlights"][0]["files"], ["pay.py"])
        self.assertEqual(data["highlights"][0]["commits"], [0])
        self.assertIn("left out", preview.lower())
        self.assertIn("1 prompt", preview)
        self.assertRegex(preview, r"Hidden: \d+")

    def test_lines_that_say_too_much_are_not_hashed(self):
        import hashlib
        self.turn("t", "x", ["x"])
        self.work("x", "x")
        secret = ['TOKEN = "%s"' % KEY, 'OWNER = "zed.marker@example.com"', 'PLANS = "%s"' % HOME_PATH]
        self.write("conf.py", "\n".join(secret) + "\nsettings_for_orders = lookup_table\n")
        self.write(".env", "ORDINARY_LOOKING_VALUE=mango-lantern\n")
        self.commit("Settings")
        self.text("x", ["t"])
        found = {one for commit in self.share("x")["commits"] for one in commit["lines"]}
        code = lambda path, text: hashlib.sha256((path + "\0" + text).encode()).hexdigest()[:10]
        self.assertIn(code("conf.py", "settings_for_orders = lookup_table"), found)
        self.assertFalse(found & {code("conf.py", text) for text in secret})
        self.assertNotIn(code(".env", "ORDINARY_LOOKING_VALUE=mango-lantern"), found)

    def test_uncommitted_lines_are_not_hashed(self):
        self.branch()
        before = self.share("feat/pay", commit=False)
        self.write("pay.py", lines("pay") + lines("unfinished"))
        self.assertEqual(self.share("feat/pay", commit=False)["commits"], before["commits"])


class Command(SharingTest):
    def test_the_file(self):
        self.branch()
        code, preview = self.said("share")
        for wanted in ("as public as this repo", self.shared_file("feat/pay"), "A summary.", "An aim.",
                       "A highlight", "It mattered.", "--yes"):
            self.assertIn(wanted, preview)
        said = self.run_recap("share", "--yes", self.code(preview))
        self.assertIn("commit", said)
        data = json.loads(self.raw())
        self.assertEqual(list(data), ["format", "version", "branch", "started_at", "ended_at", "prompts", "tests",
                                      "summary", "intent", "highlights", "commits"])
        self.assertEqual((data["format"], data["version"], data["branch"]), ("agent-recap", 1, "feat/pay"))
        self.assertEqual(set(data["highlights"][0]), {"id", "title", "reason", "started_at", "ended_at", "prompts",
                                                      "files", "commits", "excerpts"})
        self.assertEqual(set(data["commits"][0]), {"at", "files", "lines"})
        self.assertEqual(self.git("status", "--porcelain"), "?? .agent-recap/", "it neither stages nor commits")
        first = self.raw()
        self.share("feat/pay", commit=False)
        self.assertEqual(self.raw(), first)
        self.git("add", ".agent-recap")
        self.git("commit", "-qm", "Share")
        self.share("feat/pay", commit=False)
        self.assertEqual(self.raw(), first, "the commit of the file itself is not work")

    def test_it_needs_text(self):
        self.branch(text=False)
        code, said = self.said("share")
        self.assertEqual(code, 1)
        self.assertIn("/agent-recap", said)
        self.text("feat/pay", ["t-pay"])
        self.turn("later", "feat/pay")
        code, said = self.said("share")
        self.assertEqual(code, 0)
        self.assertIn("behind", said)

    def test_without(self):
        self.branch()
        highlight = self.page("feat/pay")["highlights"][0]["id"]
        self.assertEqual(self.share("feat/pay", "--without", highlight, commit=False)["highlights"], [])
        self.assertEqual(self.said("share", "--without", "nope")[0], 1)

    def test_excerpts(self):
        self.branch(prompt="Please use one table.\nIt is simpler, says ann@example.com.",
                    reply="One table it is, then.")
        shared = lambda *args: self.share("feat/pay", *args, commit=False)["highlights"][0]["excerpts"]
        self.assertEqual(shared("--excerpt", "P1"), [
            {"from": "prompt", "text": "Please use one table.\nIt is simpler, says [email]."}])
        self.assertEqual(shared("--excerpt", "P1: One table it is", "--excerpt", "p1: use one table"), [
            {"from": "reply", "text": "One table it is"}, {"from": "prompt", "text": "use one table"}])
        code, said = self.said("share")
        self.assertIn("2 excerpts", said, "it says that they will go")
        self.assertEqual(shared(), [])
        for wrong in ("P1: two tables", "P9", "P1:", "table", "P1: " + "x" * 2001):
            code, said = self.said("share", "--excerpt", wrong)
            self.assertEqual(code, 1, wrong)
        self.assertEqual(json.loads(self.raw())["highlights"][0]["excerpts"], [])
        self.turn("long", "feat/pay", prompt="word " * 500)
        self.text("feat/pay", ["t-pay", "long"], again=True, each=True)
        self.assertEqual(self.said("share", "--excerpt", "P2")[0], 1)

    def test_an_excerpt_needs_a_shared_highlight(self):
        self.branch()
        self.turn("other", "feat/pay")
        code, said = self.said("share", "--excerpt", "P2")
        self.assertEqual(code, 1)
        self.assertIn("highlight", said)

    def test_unsafe_places(self):
        self.branch()
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        folder, path = os.path.join(self.repo, ".agent-recap"), os.path.join(self.repo, self.shared_file("feat/pay"))
        os.symlink(outside, folder)
        self.assertEqual(self.said("share")[0], 1)
        os.unlink(folder)
        os.mkdir(folder)
        target = os.path.join(outside, "target")
        os.symlink(target, path)
        self.assertEqual(self.said("share")[0], 1)
        os.unlink(path)
        os.mkdir(path)
        self.assertEqual(self.said("share")[0], 1)
        os.rmdir(path)
        os.rmdir(folder)
        self.write(".agent-recap", "a file")
        self.assertEqual(self.said("share")[0], 1)
        os.unlink(folder)
        self.git("checkout", "-q", "--detach")
        self.assertEqual(self.said("share", "--branch", "feat/pay")[0], 1)
        self.assertEqual(os.listdir(outside), [])
        self.assertFalse(os.path.exists(folder))

    def test_warnings(self):
        self.branch()
        self.git("checkout", "-q", "main")
        code, said = self.said("share", "--branch", "feat/pay")
        self.assertIn("main", said)
        self.assertIn("checked out", said)
        self.write(".gitignore", ".agent-recap/\n")
        self.assertIn("ignored by git", self.said("share", "--branch", "feat/pay")[1])
        os.unlink(os.path.join(self.repo, ".gitignore"))
        self.share("feat/pay", commit=False)
        self.assertNotIn("shared by", self.said("share", "--branch", "feat/pay")[1])
        self.by("Priya")
        self.commit("Share")
        self.by("Asha")
        self.assertIn("shared by Priya", self.said("share", "--branch", "feat/pay")[1])
        self.assertFalse(stat.S_IMODE(os.stat(os.path.join(self.repo, self.shared_file("feat/pay"))).st_mode) & 0o111)

    def test_deleting_keeps_the_file(self):
        self.branch()
        self.assertNotIn(".agent-recap", self.run_recap("delete", "--branch", "nothing"))
        self.share("feat/pay")
        said = self.run_recap("delete", "--branch", "feat/pay")
        self.assertIn(self.shared_file("feat/pay"), said)
        self.assertTrue(self.raw())
        self.assertIn(".agent-recap", self.run_recap("delete", "--all"))
        self.assertTrue(self.raw())

    def test_the_shared_file_is_not_work(self):
        self.branch()
        self.share("feat/pay")
        text = self.raw().split("\n")
        self.turn("share", "feat/pay")
        self.store.save_patch("share", {"files": [{
            "path": self.shared_file("feat/pay"), "old_path": None, "status": "added", "credit": "agent",
            "added": len(text), "removed": 0, "omitted": None,
            "diff": "@@ -0,0 +1,%d @@\n" % len(text) + "\n".join("+" + line for line in text)}]})
        turn = self.page("feat/pay")["turns"][-1]
        self.assertEqual((turn["id"], turn["commits"]), ("share", []))
        self.squash("feat/pay", "Pay (#1)")
        self.git("rm", "-q", self.shared_file("feat/pay"))
        self.git("commit", "-q", "--amend", "--no-edit")
        self.overview()
        self.assertEqual(self.by_id["feat/pay"]["how"], "squash", "the missing file says nothing about it")

    def test_help_names_it(self):
        done = subprocess.run(["python3", os.path.dirname(__import__("writing").__file__), "--help"],
                              capture_output=True, text=True)
        self.assertIn("share", done.stdout)


if __name__ == "__main__":
    unittest.main()
