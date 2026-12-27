"""Turns matched to commits, and the page data built from them, against real git."""

import calendar
import contextlib
import difflib
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import time
import unittest

from support import RECAP, RecapTest

_spec = importlib.util.spec_from_file_location("recap_commands", str(RECAP / "__main__.py"))
COMMANDS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(COMMANDS)

DAY = 24 * 60
CARD = "def charge_card(amount, currency):\n    return gateway.charge(amount, currency)\n"
REFUND = "def refund_card(payment_id):\n    return gateway.refund(payment_id, reason='asked')\n"
INVOICE = "def render_invoice(customer):\n    return template.fill(customer.address, customer.total)\n"
FILLER = "".join("setting_%d = 'original value %d'\n" % (n, n) for n in range(30))


class LinkingTest(RecapTest):

    def setUp(self):
        super().setUp()
        self.start = int(time.time()) - 5 * DAY * 60
        self.minute = 0
        self.at(0)
        self.addCleanup(os.environ.pop, "GIT_AUTHOR_DATE", None)
        self.addCleanup(os.environ.pop, "GIT_COMMITTER_DATE", None)
        self.git("config", "user.name", "Asha")
        self.write("app.py", FILLER)
        self.commit("Start")
        self.git("checkout", "-qb", "feature")
        self.saved = {}

    # helpers ----------------------------------------------------------

    def at(self, minute):
        """Set the clock git and recordings use."""
        self.minute = minute
        os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = \
            "%d +0000" % (self.start + minute * 60)

    def stamp(self, minute):
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(self.start + minute * 60)) + ".250Z"

    def turn(self, name, changes=None, session="s1", branch="feature", cwd=None, files=None,
             credit="agent", minutes=1, source="live", **fields):
        """Record a Turn that made `changes` ({path: new text or None}) just now."""
        cwd, found = cwd or self.repo, list(files or [])
        for path, text in (changes or {}).items():
            full = os.path.join(cwd, path)
            before = ""
            if os.path.exists(full):
                with open(full, encoding="utf-8") as handle:
                    before = handle.read()
            status = "deleted" if text is None else "modified" if before else "added"
            lines = list(difflib.unified_diff(before.splitlines(), (text or "").splitlines(),
                                              lineterm=""))[2:]
            found.append({"path": path, "old_path": None, "status": status, "credit": credit,
                          "added": sum(l[0] == "+" for l in lines), "omitted": None,
                          "removed": sum(l[0] == "-" for l in lines), "diff": "\n".join(lines)})
            if text is None:
                os.unlink(full)
            else:
                self.write(path, text, cwd=cwd)
        saved = self.saved.setdefault(session, {
            "version": 1, "id": session, "agent": "claude-code", "source": source,
            "started_at": self.stamp(self.minute), "ended_at": None, "transcript": None, "turns": []})
        saved["turns"].append({
            "id": name, "prompt": "Prompt " + name, "reply": "Done", "state": "done",
            "started_at": self.stamp(self.minute), "ended_at": self.stamp(self.minute + minutes),
            "branch": branch, "checkout": cwd, "head_before": None, "head_after": None,
            "tools": {}, "subagents": [], "model": None, "tokens": None, "tests": [],
            "shared": credit == "shared", **fields})
        self.store.save_session(saved)
        self.store.save_patch(name, {"files": found})
        self.at(self.minute + minutes)

    def named(self, path, status="modified", omitted="binary", old_path=None):
        return {"path": path, "old_path": old_path, "status": status, "added": 0, "removed": 0,
                "credit": "agent", "omitted": omitted, "diff": ""}

    def then_commit(self, title, cwd=None):
        self.at(self.minute + 1)
        made = self.commit(title, cwd=cwd)
        self.at(self.minute + 1)
        return made

    def page(self, branch=None, cwd=None):
        # The command line's own entry point, without a new process each time.
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = COMMANDS.main(["--repo", cwd or self.repo, "build",
                               *(["--branch", branch] if branch else [])])
        self.assertEqual(code, 0)
        with open(out.getvalue().strip(), encoding="utf-8") as handle:
            data = json.load(handle)
        self.data = data
        self.titles = {c["hash"]: c["title"] for c in data["commits"]}
        return data

    def assertLinks(self, turn, *titles, label=None):
        found = next(t for t in self.data["turns"] if t["id"] == turn)
        self.assertEqual([self.titles[h] for h in found["commits"]], list(titles), turn)
        self.assertEqual(found["label"], label, turn)
        for commit in self.data["commits"]:
            self.assertEqual(turn in commit["turns"], commit["hash"] in found["commits"])
        return found

    # matching ---------------------------------------------------------

    def test_one_turn_in_two_commits_and_one_commit_from_two_turns(self):
        self.turn("a", {"pay.py": CARD, "invoice.py": INVOICE})
        self.git("add", "pay.py")
        self.git("commit", "-qm", "Card")
        self.turn("b", {"pay.py": CARD + "\n" + REFUND}, session="s2")
        self.then_commit("Rest")
        self.page()
        self.assertLinks("a", "Card", "Rest")
        self.assertLinks("b", "Rest")
        self.assertEqual([t["number"] for t in self.data["turns"]], [1, 2])

    def test_common_lines_do_not_link(self):
        common = "import React from 'react'\n\n}\nreturn\n"
        self.turn("a", {"view.jsx": common + "const Basket = renderBasketContents(items)\n"})
        self.write("view.jsx", common + "const Shelf = drawShelfOfBooks(library)\n")
        self.then_commit("By hand")
        self.page()
        self.assertLinks("a", label="reworked")

    def test_a_turn_of_only_common_lines_is_not_called_reworked(self):
        self.write("lib.js", "import React from 'react'\n")
        self.then_commit("Add lib")
        self.turn("tidy", {"lib.js": "import React from 'react'\n\nreturn\n"})
        self.page()
        self.assertLinks("tidy", label="not_committed")
        self.then_commit("Tidy")
        self.page()
        self.assertLinks("tidy", "Tidy")

    def test_a_recovered_turn_in_a_live_session_says_so(self):
        self.turn("early", source="live")
        self.saved["s1"]["turns"][0]["source"] = "recovered"
        self.turn("late")
        self.page()
        self.assertEqual([t["source"] for t in self.data["turns"]], ["recovered", "live"])

    def test_same_line_in_another_file_does_not_link(self):
        self.turn("a", {"pay.py": CARD})
        os.unlink(os.path.join(self.repo, "pay.py"))
        self.write("other.py", CARD)
        self.then_commit("By hand")
        self.page()
        self.assertLinks("a", label="not_committed")

    def test_small_change_links(self):
        self.write("app.py", FILLER + "i = 1\n")
        self.then_commit("Before")
        self.turn("a", {"app.py": FILLER + "i = 2\n"})
        self.then_commit("Two")
        self.page()
        self.assertLinks("a", "Two")

    def test_commit_made_before_the_turn_does_not_link(self):
        self.write("pay.py", CARD)
        self.then_commit("By hand")
        self.turn("a", {"pay.py": ""})
        self.turn("b", {"pay.py": CARD})
        self.page()
        self.assertLinks("a", label="reworked")
        self.assertLinks("b", label="not_committed")

    def test_deleted_lines(self):
        shorter = FILLER.replace("setting_4 = 'original value 4'\n", "")
        self.turn("a", {"app.py": shorter})
        self.then_commit("Drop a setting")
        self.turn("b", {"app.py": None})
        self.then_commit("Drop the file")
        self.page()
        self.assertLinks("a", "Drop a setting")
        self.assertLinks("b", "Drop the file")

    def test_replaced_text_that_was_replaced_again_is_reworked(self):
        old = "setting_4 = 'original value 4'\n"
        self.turn("a", {"app.py": FILLER.replace(old, "colour_scheme = 'purple'\n")})
        self.turn("b", {"app.py": FILLER.replace(old, "background_image = 'forest'\n")})
        self.then_commit("Look")
        self.page()
        self.assertLinks("a", label="reworked")
        self.assertLinks("b", "Look")

    def test_renames(self):
        self.write("pay.py", CARD + INVOICE + FILLER)
        self.then_commit("Pay")
        self.turn("edit", {"pay.py": CARD + INVOICE + FILLER + REFUND})
        self.git("mv", "pay.py", "billing.py")
        self.turn("move", files=[self.named("billing.py", "renamed", None, "pay.py")])
        self.then_commit("Move and refund")
        self.git("mv", "billing.py", "money.py")
        self.turn("again", files=[self.named("money.py", "renamed", None, "billing.py")])
        self.then_commit("Move again")
        self.page()
        self.assertLinks("edit", "Move and refund")
        self.assertLinks("move", "Move and refund")
        self.assertLinks("again", "Move again")
        moved = self.data["commits"][-1]["files"][0]
        self.assertEqual((moved["status"], moved["old_path"], moved["path"]),
                         ("renamed", "billing.py", "money.py"))

    def test_files_recorded_by_name_link_to_the_next_commit_that_changed_them(self):
        with open(os.path.join(self.repo, "logo.png"), "wb") as handle:
            handle.write(b"\x89PNG\0\1")
        self.turn("a", files=[self.named("logo.png", "added")])
        self.then_commit("Logo")
        with open(os.path.join(self.repo, "logo.png"), "wb") as handle:
            handle.write(b"\x89PNG\0\2")
        self.then_commit("Logo by hand")
        self.page()
        self.assertLinks("a", "Logo")
        self.assertEqual(self.data["commits"][0]["files"][0]["omitted"], "binary")

    def test_work_done_twice_goes_to_the_turn_whose_copy_lasted(self):
        self.turn("first", {"pay.py": CARD})
        self.turn("undo", {"pay.py": "# empty for now\n"})
        self.turn("second", {"pay.py": CARD})
        self.then_commit("Card")
        self.page()
        self.assertLinks("first", label="reworked")
        self.assertLinks("second", "Card")

    def test_work_landed_removed_and_landed_again(self):
        self.turn("first", {"pay.py": CARD})
        self.then_commit("Card")
        self.turn("undo", {"pay.py": "# empty for now\n"})
        self.then_commit("No card")
        self.turn("second", {"pay.py": CARD})
        self.then_commit("Card again")
        for _ in range(2):      # the same answer after every commit gets a new date
            self.page()
            self.assertLinks("first", "Card")
            self.assertLinks("undo", "No card")
            self.assertLinks("second", "Card again")
            self.at(60)
            self.git("rebase", "-q", "--force-rebase", "main")

    def test_squash_after_work_was_undone_and_redone(self):
        self.turn("first", {"pay.py": CARD})
        self.then_commit("Card")
        self.turn("undo", {"pay.py": "# empty for now\n"})
        self.then_commit("No card")
        self.turn("second", {"pay.py": CARD})
        self.git("reset", "-q", "--soft", "HEAD~1")
        self.git("commit", "-qa", "--amend", "-m", "All in one")    # keeps the first author date
        self.page()
        self.assertLinks("first", label="reworked")
        self.assertLinks("second", "All in one")

    def test_a_line_repeated_later_by_hand_stays_with_the_first_commit(self):
        line = "expect(basket.total).to_equal(expected_total)\n"
        self.turn("a", {"check.py": line})
        self.then_commit("Check")
        self.write("check.py", line + CARD + REFUND + line)
        self.then_commit("By hand")
        self.page()
        self.assertLinks("a", "Check")

    def test_reverted_revert_links_the_original_turn(self):
        self.turn("a", {"pay.py": CARD})
        self.then_commit("Card")
        for _ in range(2):
            self.at(self.minute + 1)
            self.git("revert", "--no-edit", "HEAD")
        self.page()
        self.assertEqual(len(self.assertLinks("a", *[c["title"] for c in self.data["commits"][::2]])
                             ["commits"]), 2)

    def test_overlapping_shared_turns_both_link(self):
        self.turn("a", {"pay.py": CARD}, credit="shared", minutes=5)
        self.at(3)
        self.turn("b", session="s2", credit="shared", files=self.store.patch("a")["files"], minutes=4)
        self.then_commit("Card")
        self.page()
        self.assertLinks("a", "Card")
        self.assertLinks("b", "Card")

    def test_hidden_keys_still_match(self):
        key = "sk-" + "a1B2" * 8
        self.turn("a", {"pay.py": "client = connect('%s')\n" % key})
        self.then_commit("Client")
        self.page()
        self.assertLinks("a", "Client")
        self.assertNotIn(key, json.dumps(self.data))

    def test_no_part_of_a_key_shows_in_a_change_below_it(self):
        rows = ["%sKeyBody%02d" % ("aB3x" * 12, n) for n in range(12)]
        text = "KEY = 1\n-----BEGIN RSA PRIVATE KEY-----\n%s\n-----END RSA PRIVATE KEY-----\n" % "\n".join(rows)
        self.write("conf.py", text)
        self.then_commit("Key")
        self.write("conf.py", text + "other_setting = 'changed'\n")
        self.then_commit("Below")
        self.page()
        self.assertIn("other_setting", json.dumps(self.data))
        self.assertNotIn("KeyBody", json.dumps(self.data))

    # labels -----------------------------------------------------------

    def test_labels_and_place(self):
        self.turn("talk")
        self.turn("a", {"pay.py": CARD})
        self.then_commit("Card")
        self.turn("new", {"invoice.py": INVOICE})
        self.turn("edit", {"pay.py": CARD + REFUND})
        self.turn("after")
        self.page()
        self.assertEqual(self.assertLinks("talk", label="discussion")["under"],
                         self.data["commits"][0]["hash"])
        self.assertIsNone(self.assertLinks("a", "Card")["under"])
        self.assertIsNone(self.assertLinks("new", label="not_committed")["under"])
        self.assertLinks("edit", label="not_committed")
        self.assertLinks("after", label="discussion")

    def test_lines_a_later_turn_only_moved_are_not_reworked(self):
        self.turn("a", {"pay.py": CARD + "\n" + INVOICE})
        self.turn("move", {"pay.py": INVOICE + "\n" + CARD})
        self.page()
        self.assertLinks("a", label="not_committed")

    def test_work_put_away_or_dropped_is_not_committed(self):
        self.turn("a", {"app.py": FILLER + CARD})
        self.git("stash")
        self.write("app.py", FILLER + INVOICE)
        self.then_commit("Other work in the same file")
        self.page()
        self.assertLinks("a", label="not_committed")
        self.git("stash", "drop")
        self.turn("b", {"pay.py": REFUND})
        self.then_commit("Refund")
        self.git("reset", "-q", "--hard", "HEAD~1")
        self.page()
        self.assertLinks("a", label="not_committed")
        self.assertLinks("b", label="not_committed")

    def test_work_committed_only_on_another_branch_is_not_committed_here(self):
        self.git("checkout", "-q", "main")
        self.turn("a", {"pay.py": CARD}, branch="main", branches=["main", "topic"])
        self.git("checkout", "-qb", "topic")
        self.then_commit("Card")
        self.page("main")
        self.assertLinks("a", label="not_committed")
        self.page("topic")
        self.assertLinks("a", "Card")

    def test_a_turn_seen_on_two_branches_shows_on_both(self):
        self.turn("talk", branch="main", branches=["main", "feature"])
        for branch in ("main", "feature"):
            self.assertEqual([t["id"] for t in self.page(branch)["turns"]], ["talk"])

    def test_work_cleared_away_by_a_command_is_not_called_reworked(self):
        self.turn("a", {"app.py": FILLER + CARD})
        self.turn("stash", {"app.py": FILLER}, credit="prompt")
        self.page()
        self.assertLinks("a", label="not_committed")

    def test_a_commit_that_replaced_the_same_line_makes_a_turn_reworked(self):
        old = "setting_4 = 'original value 4'\n"
        self.turn("a", {"app.py": FILLER.replace(old, "colour_scheme = 'purple'\n")})
        self.write("app.py", FILLER.replace(old, "background_image = 'forest'\n"))
        self.then_commit("By hand")
        self.page()
        self.assertLinks("a", label="reworked")

    def test_one_line_in_common_with_later_work_does_not_link(self):
        shared = "expect(basket.total).to_equal(expected_total)\n"
        self.turn("a", {"check.py": shared + CARD + INVOICE})
        self.git("stash", "-u")
        self.write("check.py", shared + REFUND + "assert_basket_is_empty(customer.basket)\n")
        self.then_commit("By hand")
        self.page()
        self.assertEqual(self.data["turns"][0]["commits"], [])

    def test_one_replaced_line_does_not_make_a_large_turn_reworked(self):
        old = "setting_4 = 'original value 4'\n"
        self.turn("a", {"app.py": FILLER.replace(old, "colour_scheme = 'purple'\n") + CARD + REFUND + INVOICE})
        self.write("app.py", FILLER.replace(old, "background_image = 'forest'\n"))
        self.then_commit("By hand")
        self.page()
        self.assertLinks("a", label="not_committed")

    def test_a_turn_not_fully_recorded_is_not_a_discussion(self):
        self.turn("a", incomplete=True)
        self.page()
        self.assertTrue(self.assertLinks("a", label=None)["incomplete"])

    def test_place_is_the_next_commit_of_the_same_session(self):
        self.turn("talk", session="s1")
        self.turn("other", {"invoice.py": INVOICE}, session="s2")
        self.then_commit("Invoice")
        self.turn("a", {"pay.py": CARD}, session="s1")
        self.then_commit("Card")
        self.turn("chat", session="s3")
        self.turn("commit it", session="s4", head_before="1" * 40,
                  head_after=self.git("rev-parse", "HEAD"))
        self.page()
        self.assertEqual(self.titles[self.assertLinks("talk", label="discussion")["under"]], "Card")
        self.assertIsNone(self.assertLinks("chat", label="discussion")["under"])

    def test_place_of_a_turn_that_made_the_commit(self):
        self.write("pay.py", CARD)
        before, start = self.git("rev-parse", "HEAD"), self.minute
        made = self.then_commit("Card")
        self.at(start)
        self.turn("commit it", minutes=3, head_before=before, head_after=made)
        self.page()
        self.assertEqual(self.assertLinks("commit it", label="discussion")["under"], made)

    # rewritten history ------------------------------------------------

    def two_commits(self):
        self.turn("a", {"pay.py": CARD})
        self.then_commit("Card")
        self.turn("talk")
        self.turn("b", {"invoice.py": INVOICE})
        self.then_commit("Invoice")

    def test_amend(self):
        self.turn("a", {"pay.py": CARD})
        self.then_commit("Card")
        self.turn("b", {"pay.py": CARD + REFUND})
        self.git("commit", "-qa", "--amend", "-m", "Card and refund")
        self.page()
        self.assertLinks("a", "Card and refund")
        self.assertLinks("b", "Card and refund")

    def test_rebase(self):
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base moved")
        self.git("checkout", "-q", "feature")
        self.git("rebase", "-q", "main")
        self.page()
        self.assertEqual(list(self.titles.values()), ["Card", "Invoice"])
        self.assertLinks("a", "Card")
        self.assertLinks("b", "Invoice")
        self.assertEqual(self.titles[self.assertLinks("talk", label="discussion")["under"]], "Invoice")

    def test_squash_on_the_branch(self):
        self.two_commits()
        self.git("reset", "-q", "--soft", "main")
        self.then_commit("Everything")
        self.page()
        self.assertLinks("a", "Everything")
        self.assertLinks("b", "Everything")

    def test_squash_merge_then_deleted_branch(self):
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", "feature")
        self.then_commit("Squashed")
        self.write("later.py", "unrelated_later_work = True\n")
        self.then_commit("Later")
        self.page()
        self.assertIsNone(self.data["branch"]["base"])
        self.assertLinks("a", "Squashed")       # recorded on feature, shown on main
        self.assertNotIn("talk", [t["id"] for t in self.data["turns"]])
        self.page("feature")
        self.assertLinks("a", "Card")
        self.git("branch", "-qD", "feature")
        self.page("feature")
        self.assertEqual(list(self.titles.values()), ["Squashed"])
        self.assertLinks("a", "Squashed")
        self.assertLinks("b", "Squashed")

    def test_cherry_pick_to_another_branch(self):
        self.two_commits()
        self.git("checkout", "-qb", "hotfix", "main")
        self.at(self.minute + 5)
        self.git("cherry-pick", "feature~1")
        self.page()
        self.assertEqual([t["id"] for t in self.data["turns"]], ["a"])
        self.assertLinks("a", "Card")
        self.assertEqual(self.data["turns"][0]["branch"], "feature")

    def test_deleted_unmerged_branch(self):
        self.turn("a", {"pay.py": CARD}, head_after=None)
        made = self.then_commit("Card")
        self.turn("b", head_after=made)
        self.git("checkout", "-q", "main")
        self.git("branch", "-qD", "feature")
        self.page("feature")
        self.assertLinks("a", "Card")

    # already merged ---------------------------------------------------

    def test_merged_branch_keeps_its_commits(self):
        self.two_commits()
        tip = self.git("rev-parse", "HEAD")
        self.turn("last", head_after=tip)
        self.git("checkout", "-q", "main")
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base moved")
        self.git("merge", "-q", "--no-ff", "-m", "Merge feature", "feature")
        for _ in range(2):
            self.page("feature")
            self.assertEqual(list(self.titles.values()), ["Card", "Invoice"])
            self.assertLinks("a", "Card")
            if _ == 0:
                self.git("branch", "-qd", "feature")

    def test_fast_forward(self):
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feature")
        self.page("feature")
        self.assertEqual(list(self.titles.values()), ["Card", "Invoice"])
        self.assertLinks("b", "Invoice")
        self.git("branch", "-qd", "feature")
        self.page("feature")
        self.assertLinks("a", "Card")
        self.assertLinks("b", "Invoice")

    def test_rebase_then_fast_forward(self):
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base moved")
        self.git("checkout", "-q", "feature")
        self.git("rebase", "-q", "main")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "feature")
        self.page("feature")
        self.assertEqual(list(self.titles.values()), ["Card", "Invoice"])

    def test_branch_with_nothing_committed_shows_no_old_commits(self):
        self.page()
        self.assertEqual(self.data["commits"], [])

    # merges into the branch -------------------------------------------

    def test_merge_from_the_base_shows_only_what_the_merge_resolved(self):
        self.write("app.py", FILLER.replace("original value 9", "branch wording"))
        self.then_commit("Branch wording")
        self.git("checkout", "-q", "main")
        self.write("app.py", FILLER.replace("original value 9", "base wording"))
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base wording")
        self.git("checkout", "-q", "feature")
        subprocess.run(["git", "-C", self.repo, "merge", "main"], capture_output=True)
        fixed = FILLER.replace("original value 9", "wording settled by hand")
        self.write("app.py", fixed)
        self.turn("fix", files=[{**self.named("app.py", omitted=None),
                                 "diff": "@@ -10 +10 @@\n+setting_9 = 'wording settled by hand'"}])
        self.then_commit("Merge main")
        self.page()
        self.assertEqual(list(self.titles.values()), ["Branch wording", "Merge main"])
        self.assertNotIn("must not appear", json.dumps(self.data))
        merge = self.data["commits"][1]
        self.assertEqual([f["path"] for f in merge["files"]], ["app.py"])
        self.assertEqual((merge["added"], merge["files"][0]["diff"].count("\n+")), (1, 1))
        self.assertLinks("fix", "Merge main")

    def test_turn_that_only_merged_links_to_the_merge(self):
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base moved")
        self.git("checkout", "-q", "feature")
        before = self.git("rev-parse", "HEAD")
        start = self.minute
        self.at(start + 1)
        self.git("merge", "-q", "--no-edit", "main")
        after = self.git("rev-parse", "HEAD")
        self.at(start)
        self.turn("merge", minutes=3, head_before=before, head_after=after, credit="prompt",
                  files=[{**self.named("base.py", "added", None),
                          "diff": "@@ -0,0 +1 @@\n+from_the_base = 'must not appear'"}])
        self.page()
        self.assertEqual(self.data["commits"][-1]["files"], [])
        self.assertEqual(self.data["commits"][-1]["turns"], ["merge"])
        self.assertEqual([c["merge"] for c in self.data["commits"]], [False, False, True])

    def test_a_merge_made_at_another_time_is_not_the_turns(self):
        self.write("pay.py", CARD)
        self.then_commit("Card")
        self.git("checkout", "-q", "main")
        self.write("base.py", "from_the_base = 'must not appear'\n")
        self.then_commit("Base moved")
        self.git("checkout", "-q", "feature")
        self.git("merge", "-q", "--no-edit", "main")
        self.at(self.minute + 5)
        self.turn("later", {"invoice.py": INVOICE}, head_before="1" * 40, head_after="2" * 40)
        self.page()
        self.assertLinks("later", label="not_committed")

    def test_turn_that_merged_a_helper_branch_does_not_take_its_link(self):
        self.git("checkout", "-qb", "helper")
        self.turn("wrote", {"pay.py": CARD}, branch="helper")
        self.then_commit("Card")
        patch = self.store.patch("wrote")["files"]
        self.git("checkout", "-q", "feature")
        start = self.minute
        self.at(start + 1)
        self.git("cherry-pick", "helper")
        self.at(start)
        self.turn("picked", files=[{**f, "credit": "prompt"} for f in patch], minutes=3)
        self.page()
        self.assertLinks("wrote", "Card")
        self.assertLinks("picked", "Card")

    def test_the_same_lines_written_on_another_branch_do_not_link(self):
        self.turn("theirs", {"pay.py": CARD}, branch="other", session="s2")
        os.unlink(os.path.join(self.repo, "pay.py"))
        self.turn("ours", {"pay.py": CARD})
        self.then_commit("Card")
        self.page()
        self.assertLinks("ours", "Card")
        self.assertEqual([t["id"] for t in self.data["turns"]], ["ours"])

    # what the page holds ----------------------------------------------

    def test_secret_and_large_files_are_named_only(self):
        self.write(".env", "PASSWORD=hunter2hunter2\n")
        self.write("huge.txt", "".join("generated row %d\n" % n for n in range(5000)))
        self.turn("a", files=[self.named("huge.txt", "added", "large"),
                              self.named(".env", "added", "secret")])
        self.then_commit("Files")
        self.page()
        files = {f["path"]: f for f in self.data["commits"][0]["files"]}
        self.assertEqual((files[".env"]["omitted"], files[".env"]["diff"]), ("secret", ""))
        self.assertEqual((files["huge.txt"]["omitted"], files["huge.txt"]["added"]), ("large", 5000))
        self.assertNotIn("hunter2", json.dumps(self.data))
        self.assertLinks("a", "Files")

    def test_shape(self):
        self.write("weird \"name\"\tü.txt", "some words in an odd file\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Odd name\n\nWhy it was done.\n\nMore.")
        self.turn("a", source="recovered", branches=["feature", "main"])
        for branch in ("main", "feature", None):
            self.store.add_outside({"from": self.stamp(0), "to": self.stamp(1), "branch": branch,
                                    "checkout": self.repo, "files": []})
        data = self.page()
        self.assertEqual(set(data), {"version", "generated_at", "repo", "branch", "summary", "design", "intent", "documents",
                                     "highlights", "writing", "commits", "turns", "outside"})
        self.assertEqual(data["branch"]["base"], "main")
        self.assertEqual(data["branch"]["owner"], "Asha")
        self.assertTrue(data["branch"]["recovered"])
        commit = data["commits"][0]
        self.assertEqual(set(commit), {"hash", "short", "title", "body", "author", "at", "added",
                                       "removed", "files", "turns", "merge", "cut"})
        self.assertEqual(commit["body"], "Why it was done.\n\nMore.")
        self.assertEqual(commit["files"][0]["path"], "weird \"name\"\tü.txt")
        self.assertEqual((commit["merge"], commit["cut"], data["branch"]["since"]), (False, False, None))
        self.assertEqual(data["outside"], [{"from": self.stamp(0), "to": self.stamp(1), "files": []}])
        self.assertNotIn(self.tmp, json.dumps(data))
        self.assertNotIn("branches", data["turns"][0])

    def test_user_diff_settings_change_nothing(self):
        self.two_commits()
        before = self.page()["commits"]
        for name, value in (("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"),
                            ("color.ui", "always"), ("diff.suppressBlankEmpty", "true"),
                            ("diff.context", "0"), ("log.showSignature", "true"),
                            ("diff.external", "false"), ("log.date", "relative")):
            self.git("config", name, value)
        self.assertEqual(self.page()["commits"], before)

    def test_nothing_recorded(self):
        os.environ["GIT_AUTHOR_NAME"] = "Priya"
        self.addCleanup(os.environ.__setitem__, "GIT_AUTHOR_NAME", "Test")
        self.write("pay.py", CARD)
        self.then_commit("Card")
        self.page()
        self.assertFalse(self.data["branch"]["recorded"])
        self.assertEqual(self.data["branch"]["owner"], "Priya")
        self.assertEqual(len(self.data["commits"]), 1)

    def test_main_shows_recent_direct_commits(self):
        self.git("checkout", "-q", "main")
        self.at(-40 * DAY)
        self.git("commit", "-q", "--amend", "-m", "Old")
        self.at(1)
        self.git("checkout", "-qB", "feature")
        self.two_commits()
        self.git("checkout", "-q", "main")
        self.write("direct.py", "typed_on_main = 'yes'\n")
        self.then_commit("Direct")
        self.git("merge", "-q", "--no-ff", "-m", "Merge feature", "feature")
        self.page()
        self.assertEqual(list(self.titles.values()), ["Direct"])

    def test_main_says_when_older_work_was_recorded(self):
        self.git("checkout", "-q", "main")
        self.start -= 60 * DAY * 60
        self.at(0)
        self.git("commit", "-q", "--amend", "-m", "Old")
        self.turn("a", {"pay.py": CARD}, branch="main")
        self.then_commit("Card")
        self.store.add_outside({"from": self.stamp(0), "to": self.stamp(1), "branch": "main",
                                "checkout": self.repo, "files": []})
        data = self.page()
        self.assertEqual((data["commits"], data["turns"], data["outside"]), ([], [], []))
        self.assertTrue(data["branch"]["recorded"])
        days = (time.time() - calendar.timegm(
            time.strptime(data["branch"]["since"], "%Y-%m-%dT%H:%M:%SZ"))) / 86400
        self.assertAlmostEqual(days, 30, delta=0.1)

    def test_unpushed_commits_on_main_are_not_the_branchs(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("checkout", "-q", "main")
        self.write("direct.py", "typed_on_main = 'yes'\n")
        self.then_commit("Direct")
        self.git("checkout", "-qB", "feature")
        self.write("pay.py", CARD)
        self.then_commit("Card")
        self.page()
        self.assertEqual(self.data["branch"]["base"], "origin/main")
        self.assertEqual(list(self.titles.values()), ["Card"])

    def test_a_huge_commit_lists_its_files_without_diffs(self):
        self.write("pay.py", CARD)
        self.then_commit("Card")
        for n in range(40):
            self.write("vendor/f%d.js" % n, "".join("row_%d_%d = 'vendored'\n" % (n, i) for i in range(1500)))
        self.turn("a", files=[{**self.named("vendor/f7.js", "added", None),
                               "diff": "+row_7_1 = 'vendored'"}])
        self.then_commit("Vendor")
        data = self.page()
        small, huge = data["commits"]
        self.assertEqual((small["cut"], huge["cut"]), (False, True))
        self.assertIn("charge_card", small["files"][0]["diff"])
        self.assertEqual({(f["omitted"], f["diff"]) for f in huge["files"]}, {("large", "")})
        self.assertEqual((len(huge["files"]), huge["added"]), (40, 60000))
        self.assertLinks("a", "Vendor")

    def test_the_whole_file_stays_loadable(self):
        import pagedata
        limit, pagedata.PAGE_BYTES = pagedata.PAGE_BYTES, 40_000
        self.addCleanup(setattr, pagedata, "PAGE_BYTES", limit)
        for n in range(6):
            self.write("f%d.py" % n, "".join("value_%d_%d = 'é'\n" % (n, i) for i in range(100 * n + 100)))
            self.then_commit("Commit %d" % n)
        self.turn("a", files=[{**self.named("big.py", "added", None),
                               "diff": "\n".join("+other_%d = 1" % i for i in range(1900))}])
        data = self.page()
        self.assertLess(len(json.dumps(data, ensure_ascii=False).encode()), 40_000)
        cuts = [c["cut"] for c in data["commits"]]
        self.assertEqual(cuts, sorted(cuts))        # the largest go first
        self.assertEqual((cuts[0], cuts[-1]), (False, True))
        self.assertEqual(data["turns"][0]["files"][0]["omitted"], "large")

    # odd states -------------------------------------------------------

    def test_same_answer_from_a_subfolder(self):
        self.turn("a", {"src/pay.py": CARD})
        self.then_commit("Card")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", "feature")
        self.then_commit("Squashed")
        self.git("branch", "-qD", "feature")
        for folder in (self.repo, os.path.join(self.repo, "src")):
            self.page("feature", cwd=folder)
            self.assertLinks("a", "Squashed")

    def test_deleted_branch_that_touched_very_many_files(self):
        self.turn("a", {"pay.py": CARD}, files=[
            {**self.named("some/fairly/long/generated/path/number_%d.py" % n, "added", None),
             "diff": "+generated_%d = 'x'" % n} for n in range(24000)])
        self.git("add", "pay.py")
        self.git("commit", "-qm", "Card")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--squash", "feature")
        self.then_commit("Squashed")
        self.git("branch", "-qD", "feature")
        self.page("feature")
        self.assertLinks("a", "Squashed")

    def test_unreadable_times_do_not_stop_a_build(self):
        for name in ("words", "number", "list", "a"):
            self.turn(name, {"pay.py": CARD} if name == "a" else None)
        self.then_commit("Card")
        saved = self.saved["s1"]
        saved["turns"][0]["started_at"] = "garbage"
        saved["turns"][1].update(started_at=1767323000, ended_at=1767323000)
        saved["turns"][2].update(started_at=["x"], ended_at=None)
        with open(self.store.path("sessions", "s1.json"), "w", encoding="utf-8") as handle:
            json.dump(saved, handle)        # as an older or damaged recording would hold it
        self.page()
        self.assertEqual(len(self.data["turns"]), 4)
        self.assertLinks("a", "Card")
        found = {t["id"]: t["started_at"] for t in self.data["turns"]}
        self.assertEqual(found["words"], saved["turns"][0]["ended_at"])
        self.assertEqual(found["number"], saved["started_at"])
        self.assertEqual(self.data["branch"]["started_at"], saved["started_at"])

    def test_each_branch_has_its_own_file(self):
        first = self.recap("build").stdout.strip()
        second = self.recap("build", "--branch", "main").stdout.strip()
        self.assertNotEqual(first, second)
        for path, name in ((first, "feature"), (second, "main")):
            self.assertEqual(os.path.dirname(path), self.store.path("page"))
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["branch"]["name"], name)

    def test_a_revision_is_not_a_branch_name(self):
        self.git("update-ref", "refs/remotes/origin/main", "main")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        for name in ("main~0", "feature@{0}", "HEAD", "origin/HEAD", "main^"):
            with self.assertRaises(SystemExit) as stopped:
                self.page(name)
            self.assertEqual(str(stopped.exception), 'No branch called "%s" in this repo.' % name)

    def test_missing_branch(self):
        self.recap("build")
        done = self.recap("build", "--branch", "nope", check=False)
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.strip(), 'No branch called "nope" in this repo.')

    def test_detached_head(self):
        self.turn("a", {"pay.py": CARD}, branch=None)
        made = self.then_commit("Card")
        self.git("checkout", "-q", "--detach")
        self.turn("talk", branch=None, head_after=made)
        self.turn("elsewhere", branch=None, head_after="1" * 40)
        self.page()
        self.assertEqual([t["id"] for t in self.data["turns"]], ["a", "talk"])
        self.assertTrue(self.data["branch"]["name"].endswith("(detached)"))
        self.assertLinks("a", "Card")

    def test_no_commits_yet(self):
        self.repo = os.path.join(self.tmp, "empty")
        os.makedirs(self.repo)
        self.git("init", "-q", "-b", "main")
        self.turn("a", {"pay.py": CARD}, branch="main")
        self.page()
        self.assertEqual(self.data["commits"], [])
        self.assertLinks("a", label="not_committed")

    def test_no_base_branch(self):
        self.git("branch", "-qm", "main", "trunk")
        self.write("pay.py", CARD)
        self.then_commit("Card")
        self.page()
        self.assertIsNone(self.data["branch"]["base"])
        self.assertEqual(list(self.titles.values()), ["Start", "Card"])

    def test_git_is_only_read(self):
        self.two_commits()
        self.write("pay.py", CARD + REFUND)

        def everything():
            found = {}
            for folder, _, names in os.walk(os.path.join(self.repo, ".git")):
                for name in names:
                    with open(os.path.join(folder, name), "rb") as handle:
                        found[os.path.join(folder, name)] = hashlib.sha256(handle.read()).hexdigest()
            return found
        before = everything()
        self.page()
        self.assertEqual(everything(), before)


if __name__ == "__main__":
    unittest.main()
