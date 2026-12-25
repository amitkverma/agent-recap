"""The repo page: a name is attached to work on the main branch only on evidence."""

import random
import unittest

from timelines import TimelineTest, lines

NONE = "0" * 40


class Evidence(TimelineTest):
    def says(self, branch, *wanted):
        """Check (status, how, commits, prompts) of one entry."""
        entry = self.by_id[branch]
        self.assertEqual((entry["status"], entry["how"], entry["commits"], entry["prompts"]), wanted, branch)
        return entry

    # one Turn, two branches -------------------------------------------

    def finish_and_go_on(self, land):
        """A Turn that finishes `a`, then makes `b`."""
        self.ago(days=5)
        self.work("a", "one")
        landed = land("a")
        self.git("checkout", "-qb", "b")
        self.turn("t", "a", ["one"], branches=["a", "main", "b"], head_before=NONE, head_after=landed)
        self.overview()
        self.says("b", "open", None, 0, 1)
        self.assertEqual(self.on_main(landed), "a")
        self.assertEqual(self.page("b")["commits"], [])

    def test_a_squash_then_a_new_branch(self):
        self.finish_and_go_on(lambda name: self.squash(name, "A (#1)"))
        self.says("a", "merged", "squash", 1, 1)

        # Work on b that was dropped again doesn't make a's squash its own.
        self.work("b", "two")
        self.git("reset", "-q", "--hard", "main")
        self.overview()
        self.says("b", "open", None, 0, 1)

    def test_a_merge_then_a_new_branch(self):
        self.finish_and_go_on(self.merge)
        self.says("a", "merged", "merge", 1, 1)

    def test_a_commit_on_main_then_a_new_branch(self):
        self.ago(days=5)
        self.write("one.py", lines("one"))
        made = self.commit("Direct")
        self.git("checkout", "-qb", "b")
        self.turn("t", "main", ["one"], branches=["main", "b"], head_before=NONE, head_after=made)
        self.overview()
        self.says("b", "open", None, 0, 1)
        self.assertIsNone(self.on_main(made))

    def test_a_new_branch_from_a_merged_one(self):
        for delete, title in ((False, None), (True, None), (True, "Edited")):
            self.ago(days=5)
            tip = self.work("a", "one" + str(title) + str(delete))
            self.merge("a", title, delete=delete)
            self.ago(days=1)
            self.git("checkout", "-qb", "b", tip)
            self.overview()
            self.says("b", "open", None, 0, 0)
            self.turn("t%s%s" % (delete, title), "b", ["new"], session=str(title) + str(delete))
            self.assertEqual(self.overview()["branches"][0]["status"], "open")
            self.assertEqual(self.page("b")["commits"], [])
            self.run_recap("delete", "--branch", "b")
            self.git("checkout", "-q", "main")
            self.git("branch", "-qD", "b")

    # the same name, somebody else's -----------------------------------

    def test_a_strangers_fork_with_the_same_name(self):
        for committed in (False, True):
            self.ago(days=6)
            name = "fix%d" % committed
            if committed:
                self.turn("t1", name, ["mine"])
                self.work(name, "mine")
            else:
                self.git("checkout", "-qb", name)
                self.turn("t0", name, ["draft"], session="s0")
            self.ago(days=5)
            self.work("theirs", "other%d" % committed, person="Ben")
            merge = self.merge("theirs", "Merge pull request #5 from stranger/" + name, delete=True)
            self.git("checkout", "-q", name)
            self.overview()
            merged = "%s~%s" % (name, merge[:12])
            self.says(name, "open", None, int(committed), 1)
            entry = self.says(merged, "merged", "merge", 1, 0)
            self.assertEqual((entry["owner"], entry["mine"], entry["recorded"]), ("Ben", False, False))
            page = self.page(merged)
            self.assertEqual((page["turns"], page["branch"]["recorded"], len(page["commits"])), ([], False, 1))
            self.assertEqual([t["id"] for t in self.page(name)["turns"]], ["t%d" % committed])
            self.assertIn("Deleted 0 prompts", self.run_recap("delete", "--branch", merged))
            self.assertEqual(len(self.page(name)["turns"]), 1, "the user's own prompts stay")

    def test_a_recording_without_commits_is_matched_by_its_lines(self):
        self.ago(days=5)
        self.turn("t", "p", ["one"])            # as recovered from a transcript
        self.work("p", "one")
        self.merge("p", delete=True)
        self.overview()
        self.says("p", "merged", "merge", 1, 1)

    def test_rebased_on_the_server_then_merged(self):
        for recorded in (0, 1):
            self.rebased_and_merged("p%d" % recorded, recorded)

    def rebased_and_merged(self, name, recorded):
        self.ago(days=6)
        tip = self.work(name, name)
        if recorded:
            self.turn("t", name, [name], head_before=NONE, head_after=tip)
        self.git("checkout", "-q", "main")
        self.write("x%s.py" % name, lines("x" + name))
        self.commit("Meanwhile")
        self.git("checkout", "-qb", "copy", "main")
        self.ago(days=5)
        self.git("cherry-pick", name)
        merge = self.merge("copy", "Merge pull request #3 from shop/" + name, delete=True)
        self.overview()
        self.assertFalse([i for i in self.by_id if "~" in i])
        self.says(name, "merged", "merge", 1, recorded)
        self.assertEqual(self.on_main(merge), name)

    def test_the_named_branch_keeps_the_merge(self):
        self.ago(days=5)
        self.turn("t", "under", ["one"])
        self.work("under", "one")
        self.work("over", "two", start="under", person="Priya")
        merge = self.merge("over")
        self.git("checkout", "-q", "under")
        self.overview()
        self.assertEqual(self.data["branches"][0]["id"], "under")
        self.assertEqual((self.by_id["under"]["merge"], self.on_main(merge)), (merge, "over"))

    def test_a_commit_made_on_the_branch_is_not_a_squash(self):
        self.ago(days=5)
        made = self.work("fast", "one")
        self.turn("t", "fast", ["one"], head_before=NONE, head_after=made)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "fast")
        self.git("branch", "-qD", "fast")
        self.overview()
        self.says("fast", "merged", "other", 1, 1)

    def test_a_head_git_has_thrown_away(self):
        self.ago(days=6)
        made = self.work("g", "one")
        self.turn("t1", "g", head_before=NONE, head_after=made)
        self.ago(days=5)
        self.merge("g", "Edited", delete=True)
        self.turn("t2", "g", head_before=made, head_after="9" * 40)
        self.overview()
        self.says("g", "merged", "merge", 1, 2)
        self.assertEqual(len(self.page("g")["commits"]), 1)

    def test_a_squash_after_an_earlier_merge(self):
        self.ago(days=9)
        self.turn("t1", "a", ["one"])
        self.work("a", "one", title="One")
        self.merge("a", delete=True)
        self.ago(days=5)
        self.turn("t2", "a", ["two"])
        self.work("a", "two", title="Two")
        self.squash("a", "Squash", delete=True)
        self.overview()
        self.says("a", "merged", "squash", 1, 1)
        page = self.page("a")
        self.assertEqual(([c["title"] for c in page["commits"]], [t["id"] for t in page["turns"]]), (["Squash"], ["t2"]))

    def test_highlights_from_before_an_earlier_merge(self):
        self.ago(days=9)
        self.turn("t1", "a", ["one"])
        self.work("a", "one")
        self.text("a", ["t1"])
        self.merge("a", delete=True)
        self.ago(days=5)
        self.turn("t2", "a", ["two"])
        self.work("a", "two")
        self.overview()
        self.assertEqual(self.by_id["a"]["highlights"], [])
        self.text("a", ["t1", "t2"], again=True, each=True)
        self.overview()
        page = self.page("a")["highlights"]
        self.assertEqual([(h["id"], h["number"]) for h in self.by_id["a"]["highlights"]], [(page[1]["id"], 2)])

    def test_another_remotes_branch_of_the_same_name(self):
        self.ago(days=4)
        for number, ref in enumerate(("origin/fork/x", "fork/x")):
            self.work("made", "topic%d" % number, title=ref)
            self.git("checkout", "-q", "main")
            self.git("update-ref", "refs/remotes/" + ref, "made")
            self.git("branch", "-qD", "made")
        self.overview()
        self.assertEqual(set(self.by_id), {"fork/x", "remotes/fork/x"})
        self.assertEqual([self.page(name)["commits"][0]["title"] for name in ("fork/x", "remotes/fork/x")],
                         ["origin/fork/x", "fork/x"])

    # random histories -------------------------------------------------

    def history(self, chance):
        """Work, merges, squashes, updates and deletions in a random order. Returns
        {branch: whether it has work that never landed} and the number of merges."""
        open_work, merges, days = {}, 0, 18.0
        for number in range(14):
            days -= chance.uniform(.4, 1.1)
            self.ago(days=days)
            does = chance.choice(["work", "work", "work", "merge", "merge", "squash", "main", "update"])
            name = chance.choice("abc")
            there = name in self.git("branch", "--format=%(refname:short)").split("\n")
            if does == "main":
                self.git("checkout", "-q", "main")
                self.write("m%d.py" % number, lines("m%d" % number))
                self.commit("Main %d" % number)
            elif does == "work" or not there:
                topic = "topic%d" % number
                if chance.random() < .6:
                    self.turn("t%d" % number, name, [topic])
                self.ago(days=days, hours=-.2)
                self.work(name, topic)
                open_work[name] = True
            elif does == "update":
                self.git("checkout", "-q", name)
                self.git("merge", "-q", "--no-edit", "main")
            elif open_work.get(name):
                if does == "merge":
                    merges += 1
                    self.merge(name, delete=chance.random() < .5)
                else:
                    self.squash(name, "Squash " + name, delete=True)
                open_work[name] = False
        self.git("checkout", "-q", "main")
        return open_work, merges

    def test_random_histories(self):
        for seed in (4, 24, 106):
            if seed != 4:
                self.doCleanups()
                self.setUp()
            open_work, merges = self.history(random.Random(seed))
            self.overview()
            self.assertEqual(sum(e["how"] == "merge" for e in self.by_id.values()), merges, seed)
            for branch, entry in self.by_id.items():
                self.assertEqual(len(self.page(branch)["commits"]), entry["commits"], (seed, branch))
                if "~" not in branch:
                    self.assertEqual(entry["status"] == "merged", not open_work[branch], (seed, branch))


if __name__ == "__main__":
    unittest.main()
