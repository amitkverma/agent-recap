"""The repo page: nothing in a repo's history, names, clocks or objects loses it."""

import os
import time
import unittest
from unittest import mock

from timelines import DAY, TimelineTest, lines


class Survival(TimelineTest):
    """What must not lose the page."""

    def test_unusual_line_ends_in_names_and_titles(self):
        self.ago(days=3)
        for number, end in enumerate("\u2028\u0085\x0c"):
            name = "bad%sname" % (end if end != "\x0c" else "-")
            self.work("made", "topic%d" % number, title="Fix%sit" % end)
            self.git("branch", "-m", "made", name)
            self.git("tag", "v" + name)
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--ff-only", name)
            self.overview()
            self.assertEqual((self.by_id[name]["status"], self.by_id[name]["how"]), ("merged", "other"))
            self.assertIn("v" + name, [r["name"] for r in self.data["releases"]])
            self.assertEqual(len(self.page(name)["commits"]), 1)

    def test_one_unreadable_file_on_main(self):
        self.ago(days=6)
        for name in ("lost", "fine"):
            self.turn(name, name, [name], session=name)
            self.work(name, name)
            commit = self.squash(name, name + " (#1)", delete=True)
            if name == "lost":
                blob = self.git("rev-parse", commit + ":lost.py")
        path = os.path.join(self.repo, ".git", "objects", blob[:2], blob[2:])
        os.chmod(path, 0o600)
        os.unlink(path)
        self.overview()
        self.assertEqual((self.by_id["fine"]["how"], self.by_id["lost"]["status"]), ("squash", "deleted"))
        files = {c["title"]: c["files"][0] for c in self.page("main")["commits"]}
        self.assertEqual((files["lost (#1)"]["path"], files["lost (#1)"]["omitted"]), ("lost.py", "missing"))
        self.assertIsNone(files["fine (#1)"]["omitted"], "only the unreadable one loses its diff")

    def test_a_partial_clone_is_never_filled_in(self):
        import gitread
        from store import Store
        self.ago(days=6)
        self.turn("t", "gone", ["one"])
        self.work("gone", "one")
        self.squash("gone", "Gone (#1)", delete=True)
        self.work("side", "two")
        self.git("checkout", "-q", "main")
        self.git("config", "uploadpack.allowFilter", "true")
        for older_git in (False, True):
            clone = os.path.join(self.tmp, "clone%d" % older_git)
            self.git("clone", "-q", "--no-checkout", "--filter=blob:none", "file://" + self.repo, clone)
            store = Store.at(clone)
            for session in self.store.sessions():
                store.save_session(session)
            store.save_patch("t", self.store.patch("t"))
            packs = os.path.join(clone, ".git", "objects", "pack")
            before = sorted(os.listdir(packs))
            env = {k: v for k, v in gitread.READ_ONLY.items() if not older_git or k != "GIT_NO_LAZY_FETCH"}
            with mock.patch.object(gitread, "READ_ONLY", env):
                self.overview(cwd=clone)
                self.assertEqual({n: e["status"] for n, e in self.by_id.items()}, {"gone": "deleted", "side": "open"})
                self.run_recap("build", "--branch", "side", cwd=clone)
                self.run_recap("build", "--branch", "main", cwd=clone)
            self.assertEqual(sorted(os.listdir(packs)), before)

    def test_a_shallow_clone_says_so(self):
        self.assertIs(self.overview()["repo"]["shallow"], False)
        clone = os.path.join(self.tmp, "clone")
        self.ago(days=2)
        self.git("commit", "-q", "--allow-empty", "-m", "Second")
        self.git("clone", "-q", "--depth", "1", "file://" + self.repo, clone)
        self.assertIs(self.overview(cwd=clone)["repo"]["shallow"], True)

    def test_an_old_date_on_main_hides_nothing(self):
        self.ago(days=5)
        self.work("x", "one")
        self.merge("x")
        self.ago(days=100)
        self.write("z", "z")
        self.commit("Old date")
        self.ago(days=1)
        self.write("z", "y")
        self.commit("Today")
        self.overview()
        self.assertEqual([c["title"] for c in self.data["main"]["commits"]], ["Today", "Merge branch 'x'", "Start"])
        self.assertEqual(self.by_id["x"]["status"], "merged")
        self.assertEqual([c["title"] for c in self.page("main")["commits"]], ["Start", "Today"])

    def test_merges_behind_a_pull(self):
        self.ago(days=6)
        self.work("feat", "one")
        self.ago(days=5)
        merge = self.merge("feat")
        self.git("branch", "theirs", "main")
        self.ago(days=1)
        self.git("reset", "-q", "--hard", "main~1")
        self.write("l", "l")
        self.commit("Local")
        self.git("merge", "-q", "--no-ff", "-m", "Merge branch 'main' of github.com:shop/app", "theirs")
        self.git("branch", "-qD", "theirs")
        self.overview()
        self.assertEqual((self.by_id["feat"]["merge"], self.by_id["feat"]["merged_at"]),
                         (merge, self.stamp(self.now - 5 * DAY)))
        self.assertEqual(self.on_main(merge), "feat")

    def test_clocks_that_run_ahead(self):
        self.ago(days=-400)
        self.work("ahead", "one")
        self.ago(hours=1)
        self.work("now", "two")
        self.git("checkout", "-q", "main")
        self.overview()
        self.assertLessEqual(self.by_id["ahead"]["ended_at"], self.data["generated_at"])
        self.assertEqual(self.by_id["ahead"]["status"], "open")

    def test_long_titles_are_quick(self):
        import gitread
        import timeline
        from store import hide_secrets
        started = time.time()
        for title in ("a" * 100000, "a." * 50000, "-eyJ" * 25000, "Merge branch 'x' of" + " into a" * 14000,
                      "Merge branches " + "'a', " * 20000):
            timeline._public(title)
            hide_secrets(title)
            gitread.merged_names(gitread.Commit("", ["", ""], "", "", 0, 0, title, False), "main")
        self.assertLess(time.time() - started, 5)

    def test_what_is_recorded(self):
        self.assertIs(self.overview()["repo"]["recorded"], False)
        self.ago(days=50)
        self.turn("old", "main")
        self.ago(days=2)
        self.turn("new", "main")
        self.git("tag", "by-ben@example.com")
        self.write("x", "x")
        self.commit("X")
        self.git("tag", "by-ann@example.com")
        self.overview()
        self.assertEqual((self.data["repo"]["recorded"], self.data["main"]["prompts"]), (True, 1))
        self.assertNotIn("example.com", self.raw)


if __name__ == "__main__":
    unittest.main()
