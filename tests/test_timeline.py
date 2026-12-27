"""The repo page's data: which branches there are, and how each one ended."""

import os
import unittest

from timelines import DAY, HOUR, TimelineTest, lines


class Landing(TimelineTest):
    """How a branch's work reached the main branch."""

    def test_merge_titles(self):
        titles = {"a/one": None,                                    # git's own
                  "two": "Merge pull request #7 from shop/two",
                  "three": "Merge remote-tracking branch 'origin/three'",
                  "four": "Merge branch 'four' of git@example.com:shop/four.git into main",
                  "five": "Merge branch 'five' of /Users/someone/shop",
                  "six": "Merged in six (pull request #9)"}
        merges = {}
        for number, (branch, title) in enumerate(titles.items()):
            self.ago(days=15 - number)
            self.work(branch, "topic%d" % number, person="Priya")
            merges[branch] = self.merge(branch, title, delete=True)
        self.overview()
        for branch, merge in merges.items():
            with self.subTest(branch):
                entry = self.by_id["%s~%s" % (branch, merge[:12])]
                self.assertEqual((entry["name"], entry["status"], entry["how"], entry["merge"]),
                                 (branch, "merged", "merge", merge))
                self.assertEqual((entry["commits"], entry["owner"], entry["others"], entry["mine"]),
                                 (1, "Priya", 0, False))
                self.assertEqual(self.on_main(merge), entry["id"])
        self.assertNotIn("git@", self.raw)
        self.assertNotIn("/Users/", self.raw)
        self.assertIn("Merge branch 'four' into main", self.raw)

    def test_two_branches_in_one_merge(self):
        self.ago(days=5)
        self.work("a", "one")
        self.work("b", "two")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "a", "b")
        self.overview()
        self.assertEqual([self.by_id[n]["commits"] for n in "ab"], [1, 1])
        self.assertEqual({self.by_id[n]["merge"] for n in "ab"}, {self.git("rev-parse", "main")})

    def test_an_edited_title(self):
        self.ago(days=6)
        self.work("kept", "kept")
        kept = self.merge("kept", "Everything for the spring release")
        self.work("gone", "gone")
        gone = self.merge("gone", "Another edited title", delete=True)
        self.work("first", "shared")
        self.git("branch", "second", "first")
        unsure = self.merge("first", "Two branches end here")
        self.overview()
        self.assertEqual((self.by_id["kept"]["merge"], self.on_main(kept)), (kept, "kept"))
        self.assertEqual((self.on_main(gone), self.on_main(unsure)), (None, "first"))
        self.assertEqual(set(self.by_id), {"kept", "first"}, "git saw the commit made on first")

    def test_an_edited_title_and_a_recording(self):
        self.ago(days=6)
        made = self.work("gone", "gone")
        self.turn("t", "gone", ["gone"], head_before="0" * 40, head_after=made)
        merge = self.merge("gone", "Edited", delete=True)
        self.overview()
        entry = self.by_id["gone"]
        self.assertEqual((entry["status"], entry["how"], entry["merge"], entry["commits"], entry["prompts"]),
                         ("merged", "merge", merge, 1, 1))
        self.assertEqual(self.on_main(merge), "gone")

    def test_merging_main_itself_is_an_ordinary_point(self):
        self.ago(days=6)
        self.git("branch", "other")
        self.git("checkout", "-q", "main")
        self.write("x.py", lines("x"))
        self.commit("On main")
        self.git("checkout", "-q", "-b", "ahead", "HEAD~1")
        self.write("y.py", lines("y"))
        self.commit("Ahead")
        self.git("merge", "-q", "--no-edit", "main", "-m", "Merge branch 'main' of github.com:shop/app")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "ahead")
        pull = self.git("rev-parse", "HEAD")
        self.git("branch", "-qD", "ahead")
        self.overview()
        self.assertIsNone(self.on_main(pull))
        self.assertEqual(self.data["branches"], [])

    def test_squash_with_and_without_a_recording(self):
        self.ago(days=9)
        for name in ("gone", "kept"):
            self.turn(name, name, [name])
            self.work(name, name)
            self.work(name, name + "_more")     # not recorded
        self.work("plain", "plain", person="Ben")
        self.ago(days=8)
        gone, kept, plain = (self.squash(name, name + " (#1)", delete=name != "kept")
                             for name in ("gone", "kept", "plain"))
        self.overview()
        for name, commit in (("gone", gone), ("kept", kept)):
            entry = self.by_id[name]
            self.assertEqual((entry["status"], entry["how"], entry["merge"], entry["merged_at"]),
                             ("merged", "squash", commit, self.stamp()), name)
            self.assertEqual(self.on_main(commit), name)
        self.assertEqual(self.by_id["kept"]["commits"], 2)
        self.assertIsNone(self.on_main(plain))
        self.assertNotIn("plain", self.by_id)

    def test_one_picked_commit_is_not_a_merge(self):
        self.ago(days=5)
        self.turn("t", "wide", ["small", "large"])
        small = self.work("wide", "small")
        self.work("wide", "large")
        self.git("checkout", "-q", "main")
        self.write("x.py", lines("x"))
        self.commit("Something else")
        self.git("cherry-pick", small)
        self.overview()
        self.assertEqual((self.by_id["wide"]["status"], self.by_id["wide"]["merge"]), ("open", None))

    def test_work_after_a_squash_is_open_again(self):
        self.ago(days=5)
        self.turn("t", "again", ["again"])
        self.work("again", "again")
        self.squash("again", "Again (#1)")
        self.ago(days=2)
        self.work("again", "later")
        self.overview()
        self.assertEqual(self.by_id["again"]["status"], "open")

    def test_fast_forward(self):
        self.ago(days=5)
        self.work("fast", "one")
        self.ago(days=4)
        tip = self.work("fast", "two")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "fast")
        self.overview()
        entry = self.by_id["fast"]
        self.assertEqual((entry["status"], entry["how"], entry["commits"], entry["merge"]),
                         ("merged", "other", 2, tip))
        self.assertEqual(entry["from"], self.stamp(self.now - 20 * DAY))

    def test_rebase_and_merge(self):
        self.ago(days=6)
        self.work("moved", "one")
        self.work("moved", "two")
        self.git("checkout", "-q", "main")
        self.write("x.py", lines("x"))
        self.commit("Meanwhile")
        self.git("checkout", "-q", "--detach", "moved")
        self.ago(days=5)
        self.git("rebase", "-q", "main")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", tip)
        self.overview()
        entry = self.by_id["moved"]
        self.assertEqual((entry["status"], entry["how"], entry["merge"], entry["commits"]),
                         ("merged", "other", tip, 2))

    def test_copying_from_main_is_not_landing(self):
        self.ago(days=6)
        self.git("branch", "release-1")
        self.write("fix.py", lines("fix"))
        fix = self.commit("Fix")
        self.git("checkout", "-q", "release-1")
        self.write("version.txt", "1.1")
        self.commit("Version")
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.ago(days=5)
        self.git("cherry-pick", fix)
        self.git("commit", "-q", "--amend", "--no-edit")
        self.overview()
        self.assertEqual(self.by_id["release-1"]["status"], "open")

    def test_deleted_with_a_recording(self):
        self.ago(days=2)
        self.turn("t", "idea", ["idea"])
        self.work("idea", "idea")
        self.git("checkout", "-q", "main")
        self.git("branch", "-qD", "idea")
        self.overview()
        entry = self.by_id["idea"]
        self.assertEqual((entry["status"], entry["how"], entry["merge"], entry["prompts"], entry["owner"]),
                         ("deleted", None, None, 1, "Asha"))
        self.assertEqual(self.page("idea")["branch"]["id"], "idea")

    def test_a_name_used_again_after_a_merge(self):
        self.ago(days=12)
        self.turn("t1", "fix", ["one"])
        self.work("fix", "one", title="One")
        first = self.merge("fix", delete=True)
        self.ago(days=8)
        self.turn("t2", "fix", ["two"])
        self.work("fix", "two", title="Two")
        second = self.merge("fix", delete=True)
        self.overview()
        old = "fix~" + first[:12]
        self.assertEqual(set(self.by_id), {"fix", old})
        self.assertEqual([self.by_id[i]["merge"] for i in ("fix", old)], [second, first])
        self.assertEqual([self.by_id[i]["prompts"] for i in ("fix", old)], [1, 1])

        self.text("fix", ["t2"])
        self.ago(days=1)
        self.turn("t3", "fix", ["three"])
        self.work("fix", "three", title="Three")
        self.overview()
        new = "fix~" + second[:12]
        self.assertEqual(set(self.by_id), {"fix", old, new})
        self.assertEqual((self.by_id["fix"]["status"], self.by_id["fix"]["commits"], self.by_id["fix"]["prompts"]),
                         ("open", 1, 1))
        self.assertEqual(self.by_id["fix"]["summary"], "A summary.", "text stays with the plain name")
        self.assertIsNone(self.by_id[new]["summary"])
        self.assertEqual([t["id"] for t in self.page("fix")["turns"]], ["t2", "t3"], "and so do its prompts")
        for branch, title, turn in ((old, "One", "t1"), (new, "Two", "t2")):
            page = self.page(branch)
            self.assertEqual((page["branch"]["id"], page["branch"]["name"]), (branch, "fix"))
            self.assertEqual([c["title"] for c in page["commits"]], [title])
            self.assertEqual([t["id"] for t in page["turns"]], [turn])
            self.assertEqual(page["commits"][0]["turns"], [turn])

    def test_an_entry_and_its_page_agree(self):
        self.ago(days=10)
        self.work("moved-on", "one")
        self.merge("moved-on")
        self.write("x.py", lines("x"))
        self.commit("Later on main")
        self.git("checkout", "-q", "moved-on")
        self.git("merge", "-q", "--ff-only", "main")
        self.overview()
        self.assertEqual((self.by_id["moved-on"]["status"], self.by_id["moved-on"]["commits"]), ("merged", 1))
        self.assertEqual([c["title"] for c in self.page("moved-on")["commits"]], ["Add one"])

    def test_a_new_branch_with_an_old_name(self):
        self.ago(days=40)
        self.work("fix", "one")
        self.merge("fix", delete=True)
        self.ago(days=1)
        self.git("checkout", "-qb", "fix")
        self.overview()
        self.assertEqual((self.by_id["fix"]["status"], self.by_id["fix"]["commits"]), ("open", 0))
        self.assertEqual(self.page("fix")["commits"], [])


class Listing(TimelineTest):
    """Which branches are listed, in what order, and what is said about each."""

    def clone(self):
        """A copy whose origin is this repo."""
        path = os.path.join(self.tmp, "clone")
        self.git("clone", "-q", self.repo, path)
        self.git("config", "user.email", "asha@example.com", cwd=path)
        return path

    def test_local_and_origin_copies_are_one_branch(self):
        self.ago(days=5)
        self.work("both", "one", person="Priya")
        self.work("theirs", "two", person="Priya")
        self.git("checkout", "-q", "main")
        clone = self.clone()
        self.git("branch", "-q", "both", "origin/both", cwd=clone)
        self.ago(days=1)
        self.work("both", "three", person="Priya")
        self.git("checkout", "-q", "main")
        self.git("fetch", "-q", cwd=clone)
        self.overview(cwd=clone)
        self.assertEqual(set(self.by_id), {"both", "theirs"})
        self.assertEqual((self.by_id["both"]["commits"], self.by_id["both"]["ended_at"]), (1, self.stamp()))
        self.assertEqual((self.data["main"]["name"], self.data["remote"], self.data["older"]), ("main", True, 0))

    def test_when_it_was_fetched(self):
        self.assertEqual([self.overview()[key] for key in ("remote", "fetched_at")], [False, None])
        clone = self.clone()                    # its reflog has the time set above
        self.assertEqual(self.overview(cwd=clone)["fetched_at"], self.stamp())
        self.git("fetch", "-q", cwd=clone)
        note = os.path.join(clone, ".git", "FETCH_HEAD")
        os.utime(note, (self.now - 5 * HOUR,) * 2)
        self.assertEqual(self.overview(cwd=clone)["fetched_at"], self.stamp(self.now - 5 * HOUR))

    def test_a_new_branch_with_no_commits(self):
        self.git("branch", "empty")
        self.git("checkout", "-qb", "here")
        self.overview()
        self.assertEqual(set(self.by_id), {"here"})
        entry = self.by_id["here"]
        self.assertEqual((entry["status"], entry["commits"], entry["points"], entry["ended_at"], entry["merge"]),
                         ("open", 0, [], None, None))
        self.assertEqual((self.data["start"], self.data["older"]), ("here", 1))
        self.git("checkout", "-q", "empty")
        self.git("branch", "-qD", "here")
        self.ago(days=1)
        self.turn("t", "empty")
        self.overview()
        self.assertEqual((self.by_id["empty"]["status"], self.by_id["empty"]["prompts"]), ("open", 1))

    def test_quiet_after_seven_days(self):
        for name, hours in (("just-open", 7 * 24 - 0.1), ("just-quiet", 7 * 24 + 0.1)):
            self.ago(hours=hours)
            self.work(name, name.replace("-", "_"))
        self.work("talked", "talked")
        self.ago(days=1)
        self.turn("t", "talked")
        self.git("checkout", "-q", "main")
        self.overview()
        self.assertEqual({name: e["status"] for name, e in self.by_id.items()},
                         {"just-open": "open", "just-quiet": "quiet", "talked": "open"})

    def test_order_and_the_limit(self):
        for number in range(11):
            self.ago(days=3, hours=number)
            self.work("other-%02d" % number, "other%d" % number, person="Priya")
        self.ago(days=9)
        self.work("mine", "mine")
        self.work("told", "told", person="Priya")
        self.turn("t", "told", ["told"])
        self.ago(days=10)
        self.work("now", "now", person="Priya")
        self.ago(days=35)
        self.git("checkout", "-qb", "old", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "Old")
        self.git("checkout", "-q", "now")
        data = self.overview()
        order = ["now", "told", "mine"] + ["other-%02d" % n for n in range(11)]
        self.assertEqual([e["id"] for e in data["branches"]], order)
        self.assertEqual([e["drawn"] for e in data["branches"]], [True] * 12 + [False] * 2)
        self.assertEqual([e["mine"] for e in data["branches"]][:4], [False, True, True, False])
        self.assertEqual(data["older"], 1)

    def test_owners(self):
        self.ago(days=3)
        self.work("team", "one", person="Priya")
        self.work("team", "two", person="Priya")
        self.work("team", "three", person="Ben")
        os.environ["GIT_AUTHOR_NAME"], os.environ["GIT_AUTHOR_EMAIL"] = "Priya", "priya@home.example"
        self.write("four.py", lines("four"))
        self.commit("Four")
        os.environ["GIT_AUTHOR_NAME"] = "zoe@example.com"
        self.git("checkout", "-qb", "address", "main")
        os.environ["GIT_AUTHOR_EMAIL"] = "zoe@example.com"
        self.write("five.py", lines("five"))
        self.commit("Written by zoe@example.com")
        self.overview()
        self.assertEqual((self.by_id["team"]["owner"], self.by_id["team"]["others"]), ("Priya", 1))
        self.assertEqual(self.by_id["address"]["owner"], "zoe")
        self.assertNotIn("example.com", self.raw)

    def test_main_commits_and_releases(self):
        self.ago(days=40)
        self.git("commit", "-q", "--allow-empty", "-m", "Long ago", "--date", "%d +0000" % self.clock)
        self.ago(days=6)
        self.git("tag", "-am", "Notes", "v2")
        self.ago(days=5)
        self.work("side", "side")
        self.git("tag", "side-tag")
        self.git("checkout", "-q", "main")
        self.git("tag", "a-file", self.git("rev-parse", "HEAD:app.py"))
        data = self.overview()
        self.assertEqual(data["releases"], [{"name": "v2", "at": self.stamp(self.now - 6 * DAY)}])
        self.assertEqual(([c["title"] for c in data["main"]["commits"]], data["main"]["total"]),
                         (["Start"], 1))        # below a commit with an older date

    def test_a_main_branch_with_another_name(self):
        self.ago(days=5)
        self.git("branch", "-m", "main", "trunk")
        self.work("side", "side", start="trunk")
        self.git("checkout", "-q", "trunk")
        clone = self.clone()
        self.overview(cwd=clone)
        self.assertEqual((self.data["main"]["id"], self.data["main"]["total"], self.data["start"]),
                         ("trunk", 1, None))
        self.assertEqual(set(self.by_id), {"side"})

    def test_no_main_branch(self):
        self.ago(days=3)
        self.git("branch", "-m", "main", "work")
        self.write("x.py", lines("x"))
        self.commit("More")
        data = self.overview()
        self.assertIsNone(data["main"])
        self.assertEqual((data["start"], self.by_id["work"]["commits"], self.by_id["work"]["from"]),
                         ("work", 2, None))

    def test_no_commits(self):
        self.git("checkout", "-q", "--orphan", "fresh")
        self.git("branch", "-qD", "main")
        data = self.overview()
        self.assertEqual((data["main"], data["releases"], data["start"], list(self.by_id)),
                         (None, [], "fresh", ["fresh"]))

    def test_detached_head(self):
        self.ago(days=3)
        self.work("side", "side")
        self.git("checkout", "-q", "--detach")
        data = self.overview()
        self.assertIsNone(data["start"])
        self.assertFalse(self.by_id["side"]["current"])

    def test_similar_names_stay_apart(self):
        self.ago(days=3)
        names = ["fix/a", "fix-a", "Fix-a"]
        for number, name in enumerate(names):
            self.work("made", "topic%d" % number, title=name)
            self.git("checkout", "-q", "main")
            self.git("update-ref", "refs/heads/" + name, "made")
            self.git("branch", "-qD", "made")
            self.git("pack-refs", "--all")      # some disks can't hold both as files
            self.turn("t%d" % number, name)
        self.overview()
        self.assertEqual(set(self.by_id), set(names))
        paths = {self.run_recap("build", "--branch", name).lower() for name in names}
        self.assertEqual(len(paths), 3)
        for number, name in enumerate(names):
            page = self.page(name)
            self.assertEqual(([c["title"] for c in page["commits"]], [t["id"] for t in page["turns"]]),
                             ([name], ["t%d" % number]))

    def test_one_damaged_branch_does_not_lose_the_page(self):
        self.ago(days=3)
        self.work("good", "good")
        self.turn("t", "broken", ["x"])
        with open(os.path.join(self.repo, ".git", "refs", "heads", "broken"), "w") as handle:
            handle.write("1" * 40 + "\n")
        self.turn("u", "torn", ["y"])
        self.store.save_patch("u", {"files": [{"nothing": 1}]})
        self.git("checkout", "-q", "main")
        self.overview()
        self.assertEqual({name: e["prompts"] for name, e in self.by_id.items()}, {"good": 0, "broken": 1, "torn": 1})


if __name__ == "__main__":
    unittest.main()
