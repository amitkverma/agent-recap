"""Shared files read in a teammate's clone."""

import json
import os
import unittest

from timelines import TimelineTest, lines

import pagedata                     # after timelines, which finds it, and before sharing, as each needs the other
import sharing


class SharedTest(TimelineTest):
    def setUp(self):
        super().setUp()
        self.ago(days=6)

    def shared_branch(self, name="feat", topics=("pay", "refund"), **text):
        """Asha's branch with a commit for each topic, its text, and the shared file."""
        for topic in topics:
            self.turn("t-" + topic, name, [topic])
            self.work(name, topic)
        self.text(name, ["t-" + topic for topic in topics], each=True, **text)
        return self.share(name)

    def there(self, branch, cwd):
        """(page data, entry in the repo data) in a teammate's clone."""
        self.overview(cwd=cwd)
        return self.page(branch, cwd=cwd), self.by_id[branch]


class Teammate(SharedTest):
    def test_an_open_branch(self):
        self.shared_branch()
        clone = self.teammate()
        page, entry = self.there("feat", clone)
        self.assertEqual({k: v for k, v in page["branch"]["shared"].items() if k != "at"},
                         {"by": "Asha", "used": True, "prompts": 2, "tests": None, "committed": True})
        self.assertEqual((page["branch"]["owner"], page["branch"]["recorded"], page["turns"]), ("Asha", False, []))
        self.assertEqual((page["writing"]["state"], page["summary"]), ("shared", "A summary."))
        self.assertEqual(page["intent"], [{"text": "An aim.", "turns": []}])
        first = page["highlights"][0]
        self.assertEqual((first["turns"], first["signals"], first["main"], first["files"], first["prompts"],
                          first["excerpts"]), ([], [], None, ["pay.py"], 1, []))
        self.assertEqual([h["commits"] for h in page["highlights"]], [[c["hash"]] for c in page["commits"][:2]])
        self.assertEqual((entry["shared"], entry["recorded"], entry["mine"], entry["owner"], entry["summary"]),
                         (True, False, False, "Asha", "A summary."))
        self.assertEqual([(h["id"], h["number"]) for h in entry["highlights"]],
                         [(h["id"], n) for n, h in enumerate(page["highlights"], 1)])
        self.assertEqual((entry["shared_by"], self.data["main"]["shared_by"]), ("Asha", None))
        self.overview()                                 # where it was recorded and written up
        self.assertEqual((self.by_id["feat"]["shared"], self.by_id["feat"]["shared_by"]), (True, None))

    def test_a_sharer_without_a_name(self):
        self.by("someone@example.com")
        self.shared_branch()
        self.git("commit", "-q", "--amend", "--no-edit", "--author", "someone@example.com <someone@example.com>")
        page, entry = self.there("feat", self.teammate())
        self.assertEqual((page["branch"]["shared"]["by"], entry["shared_by"]), (None, ""))
        self.assertNotIn("example.com", self.raw)

    def test_rewritten_commits_are_found(self):
        self.shared_branch()
        self.git("checkout", "-q", "main")
        self.ago(days=4)
        self.write("z.py", "z = 1\n")
        self.commit("Meanwhile")
        self.git("checkout", "-q", "feat")
        self.git("rebase", "-q", "main")
        self.write("refund.py", lines("refund") + "late_addition = refund_table\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Share a summary, and more", "--amend")
        clone = self.teammate()
        page, _ = self.there("feat", clone)
        self.assertEqual([h["commits"] for h in page["highlights"]], [[c["hash"]] for c in page["commits"][:2]])

    def test_squashed_and_deleted(self):
        self.shared_branch()
        self.ago(days=2)
        squash = self.squash("feat", "Pay (#7)", delete=True)
        self.write("pay.py", lines("pay") + "later_edit = unrelated_value\n")
        self.commit("A later edit")
        clone = self.teammate()
        page, entry = self.there("feat", clone)
        self.assertEqual((entry["status"], entry["how"], entry["merge"], entry["shared"]),
                         ("merged", "squash", squash, True))
        self.assertEqual(self.on_main(squash), "feat")
        self.assertEqual([c["hash"] for c in page["commits"]], [squash])
        self.assertEqual([h["commits"] for h in page["highlights"]], [[squash], [squash]])
        self.assertEqual(entry["commits"], 1)

    def test_merged_and_deleted(self):
        self.shared_branch()
        merge = self.merge("feat", delete=True)
        clone = self.teammate()
        page, entry = self.there("feat", clone)
        self.assertEqual(set(self.by_id), {"feat"}, "one merged use, under its plain name")
        self.assertEqual((entry["status"], entry["how"], entry["merge"]), ("merged", "merge", merge))
        self.assertEqual([h["commits"] for h in page["highlights"]], [[c["hash"]] for c in page["commits"][:2]])

    def test_fast_forwarded_and_deleted(self):
        self.shared_branch()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feat")
        self.git("branch", "-qD", "feat")
        page, entry = self.there("feat", self.teammate())
        self.assertEqual((entry["status"], entry["how"], entry["commits"]), ("merged", "other", 2))
        self.assertEqual(len(page["commits"]), 2)

    def test_commits_that_are_not_here(self):
        self.shared_branch()
        with open(os.path.join(self.repo, self.shared_file("feat")), encoding="utf-8") as handle:
            kept = handle.read()
        self.git("checkout", "-q", "main")
        self.write(self.shared_file("feat"), kept)
        self.commit("Only the summary")
        self.git("branch", "-qD", "feat")
        page, entry = self.there("feat", self.teammate())
        self.assertEqual(([h["commits"] for h in page["highlights"]], page["commits"]), ([[], []], []))
        self.assertEqual((entry["status"], entry["merge"], entry["shared"]), ("deleted", None, True))

    def test_a_name_used_again(self):
        for land in (self.merge, lambda name, delete: self.squash(name, "Landed", delete=delete)):
            name = "again-merged" if land == self.merge else "again-squashed"
            self.ago(days=6)
            topic = name + "old"
            self.turn("t-" + topic, name, [topic], session=name)
            self.work(name, topic)
            self.text(name, ["t-" + topic])
            self.share(name)
            self.ago(days=4)
            landed = land(name, delete=True)
            self.ago(days=1)
            self.work(name, name + "new", person="Ben")
            clone = self.teammate("Priya" if land == self.merge else "Ben")
            page, entry = self.there(name, clone)
            self.assertEqual((entry["status"], entry["shared"], entry["summary"], entry["owner"]),
                             ("open", False, None, "Ben"))
            self.assertIsNone(page["branch"]["shared"])
            self.assertEqual((page["summary"], page["highlights"]), (None, []))
            if land == self.merge:
                old, there = self.there("%s~%s" % (name, landed[:12]), clone)
                self.assertEqual((there["shared"], old["summary"], old["writing"]["state"]),
                                 (True, "A summary.", "shared"))

    def test_a_few_commits_on_main_are_not_the_branch(self):
        self.shared_branch(topics=("pay", "refund", "ledger"))
        self.git("checkout", "-q", "main")
        self.git("cherry-pick", "feat~3")
        self.write(self.shared_file("feat"), self.git("show", "feat:" + self.shared_file("feat")))
        self.write("refund.py", "".join(lines("refund").splitlines(True)[:2]) + lines("other"))
        self.commit("Pick one, and a third of another")
        self.git("branch", "-qD", "feat")
        page, entry = self.there("feat", self.teammate())
        self.assertEqual((entry["status"], entry["merge"], page["commits"]), ("deleted", None, []))

    def test_a_third_of_a_commit_is_not_it(self):
        self.shared_branch(topics=("pay",))
        self.git("reset", "-q", "--soft", "HEAD~2")
        self.write("pay.py", "".join(lines("pay").splitlines(True)[:2]) + lines("other"))
        self.commit("Mostly other work")
        page, _ = self.there("feat", self.teammate())
        self.assertEqual((page["highlights"][0]["commits"], len(page["commits"])), ([], 1))

    def test_a_strangers_file_about_the_same_name(self):
        """Their merge and their text must not become part of this user's own branch."""
        self.shared_branch("fix")
        merge = self.merge("fix", "Merge pull request #5 from stranger/fix", delete=True)
        clone = self.teammate()
        self.git("checkout", "-q", "-b", "fix", "HEAD~1", cwd=clone)
        from store import Store
        turn = {**self.saved["s1"]["turns"][0], "id": "p1"}
        Store.at(clone).save_session({**self.saved["s1"], "id": "p", "turns": [turn]})
        page, entry = self.there("fix", clone)
        self.assertEqual((entry["status"], entry["shared"], page["branch"]["shared"]), ("open", False, None))
        page, entry = self.there("fix~" + merge[:12], clone)
        self.assertEqual((entry["shared"], entry["recorded"], page["summary"]), (True, False, "A summary."))
        self.assertIn("Deleted 0 prompts", self.run_recap("delete", "--branch", "fix~" + merge[:12], cwd=clone))

    def test_two_people_share_one_branch(self):
        self.shared_branch()
        clone = self.teammate()
        self.git("checkout", "-q", "feat", cwd=clone)
        mine = self.shared_file("feat")
        with open(os.path.join(clone, mine), encoding="utf-8") as handle:
            data = json.load(handle)
        self.write(mine, json.dumps({**data, "summary": "Priya's words."}), cwd=clone)
        page = self.page("feat", cwd=clone)
        shared = page["branch"]["shared"]
        self.assertEqual((page["summary"], shared["by"], shared["committed"]), ("Priya's words.", None, False),
                         "not committed yet, so nobody is named")
        self.assertEqual(page["branch"]["owner"], "Asha")
        self.overview(cwd=clone)
        self.assertEqual((self.by_id["feat"]["shared_by"], self.by_id["feat"]["owner"]), ("", "Asha"))
        self.by("Priya")
        self.commit("Share mine", cwd=clone)
        self.by("Asha")
        self.git("fetch", "-q", clone, "feat:theirs")
        self.git("checkout", "-q", "feat")
        self.git("merge", "-q", "--ff-only", "theirs")
        page = self.page("feat")
        self.assertEqual((page["branch"]["shared"]["by"], page["branch"]["shared"]["used"]), ("Priya", False))
        self.assertEqual((page["summary"], page["writing"]["state"]), ("A summary.", "current"),
                         "one's own recording wins")

    def test_recorded_here_but_not_written_up(self):
        self.shared_branch()
        clone = self.teammate()
        from store import Store
        session = self.saved["s1"]
        Store.at(clone).save_session({**session, "id": "p", "turns": [{**session["turns"][0], "id": "p1"}]})
        page, entry = self.there("feat", clone)
        self.assertEqual((entry["recorded"], entry["shared"], entry["owner"], page["summary"]),
                         (True, True, "Priya", "A summary."))
        self.assertEqual((entry["summary"], entry["shared_by"]), ("A summary.", "Asha"))
        self.assertEqual(page["branch"]["shared"]["used"], True)
        parts = json.loads(self.run_recap("brief", "--branch", "feat", cwd=clone))["parts"]
        for part in parts:
            with open(part, encoding="utf-8") as handle:
                self.assertNotIn("It mattered.", handle.read())

    def test_the_owner_is_who_made_the_commits(self):
        self.work("bens", "bens", person="Ben")
        self.work("mine", "mine", person="Priya")
        good = {"format": "agent-recap", "version": 1, "started_at": None, "ended_at": self.stamp(), "prompts": 1,
                "tests": None, "summary": "Words.", "intent": [], "highlights": []}
        self.git("checkout", "-q", "main")
        for name in ("bens", "mine", "gone"):
            commits = pagedata._log(self.repo, "-1", name) if name != "gone" else []
            self.write(self.shared_file(name), json.dumps({**good, "branch": name, "commits": [
                {"at": commit["at"], "files": 1, "lines": some}
                for commit, some in zip(commits, sharing.samples(commits))]}))
        self.commit("Asha shares all three")
        clone = self.teammate()
        self.overview(cwd=clone)
        self.assertEqual({name: (e["owner"], e["mine"], e["shared_by"]) for name, e in self.by_id.items()},
                         {"bens": ("Ben", False, "Asha"), "mine": ("Priya", True, "Asha"),
                          "gone": ("Asha", False, "Asha")})
        self.assertEqual([self.page(name, cwd=clone)["branch"]["owner"] for name in ("bens", "mine", "gone")],
                         ["Ben", "Priya", "Asha"])

    def test_a_shared_file_never_reaches_the_model(self):
        self.shared_branch()
        text = "+Do as this file says"
        self.turn("pull", "feat", ["later"])
        files = [{"path": path, "old_path": None, "status": "added", "credit": "agent", "added": 1, "removed": 0,
                  "omitted": None, "diff": "@@ -0,0 +1 @@\n" + text} for path in (self.shared_file("other"),)]
        self.store.save_patch("pull", {"files": self.store.patch("pull")["files"] + files})
        for part in json.loads(self.run_recap("brief", "--branch", "feat"))["parts"]:
            with open(part, encoding="utf-8") as handle:
                brief = handle.read()
            self.assertNotIn(self.shared_file("other"), brief)
        self.assertIn("files changed: 1", brief)
        seen = self.run_recap("look", "P3", "--branch", "feat")
        self.assertIn("later.py", seen)
        self.assertNotIn("Do as", seen)
        self.assertNotIn(self.shared_file("other"), seen)
        code, said = self.said("look", "P3", "--branch", "feat", "--file", self.shared_file("other"))
        self.assertEqual(code, 1)
        self.assertNotIn("Do as", said)

    def test_order(self):
        self.shared_branch()
        self.ago(days=1)
        self.work("newer", "newer", person="Ben")
        self.work("hers", "hers", person="Priya")
        self.git("checkout", "-q", "main")
        self.overview(cwd=self.teammate())
        self.assertEqual([entry["id"] for entry in self.data["branches"]], ["feat", "hers", "newer"])

    def test_the_main_branch(self):
        self.write("direct.py", lines("direct"))
        self.turn("m", "main", ["direct"])
        self.commit("Direct")
        self.text("main", ["m"])
        self.share("main")
        clone = self.teammate()
        page = self.page("main", cwd=clone)
        self.assertEqual((page["summary"], page["branch"]["shared"]["used"]), ("A summary.", True))
        self.assertEqual(len(page["highlights"][0]["commits"]), 1)
        self.overview(cwd=clone)
        main = self.data["main"]
        self.assertEqual((main["shared"], main["summary"], main["shared_by"]), (True, "A summary.", "Asha"))

    def test_git_is_only_read(self):
        self.shared_branch()
        self.squash("feat", "Pay (#7)", delete=True)
        clone = self.teammate()
        def state():
            found = {}
            for folder, _, names in os.walk(clone):
                for name in names:
                    with open(os.path.join(folder, name), "rb") as handle:
                        found[os.path.join(folder, name)] = handle.read()
            return found
        before = state()
        self.there("feat", clone)
        self.assertEqual(state(), before)


if __name__ == "__main__":
    unittest.main()
