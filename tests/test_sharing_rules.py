"""`share`: that only a preview the user saw is written, and what it refuses or leaves out."""

import hashlib
import json
import os
import time
import unittest
from unittest import mock

from test_sharing import KEY, SharingTest
from timelines import lines

import pagedata                     # after timelines, which finds it, and before sharing, as each needs the other
import sharing


class Preview(SharingTest):
    """The saved preview, and the code that writes it."""

    def previews(self):
        folder = self.store.path("share")
        return [os.path.join(folder, name) for name in (os.listdir(folder) if os.path.isdir(folder) else ())]

    def test_what_was_previewed_is_what_is_written(self):
        self.branch()
        code, preview = self.said("share")
        self.text("feat/pay", ["t-pay"], summary="Never seen.", again=True)
        self.git("commit", "-q", "--amend", "-m", "Changed")
        said = self.run_recap("share", "--yes", self.code(preview))
        self.assertEqual(json.loads(self.raw())["summary"], "A summary.")
        self.assertIn(self.shared_file("feat/pay"), said)
        os.unlink(os.path.join(self.repo, self.shared_file("feat/pay")))
        code, said = self.said("share", "--yes", self.code(preview))
        self.assertEqual(code, 1, "a code works once")
        self.assertFalse(os.path.exists(os.path.join(self.repo, self.shared_file("feat/pay"))))

    def test_numbers_that_shift_change_nothing(self):
        self.branch(prompt="public prompt")
        code, preview = self.said("share", "--excerpt", "P1")
        self.ago(days=5.5)
        self.turn("earlier", "feat/pay", ["pay"], session="s0", prompt="a private prompt")
        self.assertEqual(self.page("feat/pay")["turns"][0]["prompt"], "a private prompt")
        self.run_recap("share", "--yes", self.code(preview))
        self.assertIn("public prompt", self.raw())
        self.assertNotIn("private", self.raw())

    def test_yes_needs_the_code_and_nothing_else(self):
        self.branch()
        made = self.code(self.said("share")[1])
        for wrong in (["--yes"], ["--yes", "0" * len(made)], ["--yes", "../" + made], ["--yes", ""],
                      ["--yes", made, "--branch", "feat/pay"], ["--yes", made, "--excerpt", "P1"],
                      ["--yes", made, "--without", "I1"]):
            code, said = self.said("share", *wrong)
            self.assertEqual(code, 1, wrong)
            self.assertIn("Not shared", said)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-recap")))
        self.run_recap("share", "--yes", made)

    def test_an_old_preview_is_refused_and_dropped(self):
        self.branch()
        made = self.code(self.said("share")[1])
        later = time.time() + 25 * 3600
        with mock.patch("time.time", lambda: later):
            self.assertEqual(self.said("share", "--yes", made)[0], 1)
            self.said("share")
        self.assertEqual(len(self.previews()), 1)

    def test_deleting_drops_previews(self):
        for args in (["--branch", "feat/pay"], ["--all"]):
            self.branch(topic="pay" + args[0].strip("-"))
            made = self.code(self.said("share")[1])
            self.assertEqual(len(self.previews()), 1)
            self.run_recap("delete", *args)
            self.assertEqual(self.previews(), [])
            self.assertEqual(self.said("share", "--yes", made)[0], 1)

    def test_deleting_meanwhile(self):
        self.branch()
        build = pagedata.build

        def slow(*args):
            path = build(*args)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.store.delete_branch("feat/pay")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            return path
        with mock.patch("pagedata.build", slow):
            code, said = self.said("share")
        self.assertEqual((code, self.previews()), (1, []), said)
        self.assertIn("deleted", said)

    def test_a_preview_of_deleted_recordings_that_is_still_there(self):
        self.branch()
        made = self.code(self.said("share")[1])
        with mock.patch("shutil.rmtree"):
            self.run_recap("delete", "--branch", "feat/pay")
        self.assertEqual(len(self.previews()), 1)
        self.assertEqual(self.said("share", "--yes", made)[0], 1)

    def test_the_place_is_checked_again(self):
        self.branch()
        made = self.code(self.said("share")[1])
        folder, outside = os.path.join(self.repo, ".agent-recap"), os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        os.symlink(outside, folder)
        self.assertEqual(self.said("share", "--yes", made)[0], 1)
        self.assertEqual(os.listdir(outside), [])
        os.unlink(folder)
        self.run_recap("share", "--yes", made)

    def test_only_in_the_checkout_it_was_made_for(self):
        self.branch()
        made = self.code(self.said("share")[1])
        other = os.path.join(self.tmp, "other")
        self.git("worktree", "add", "-q", other, "main")
        self.assertEqual(self.said("share", "--yes", made, cwd=other)[0], 1)
        self.assertFalse(os.path.exists(os.path.join(other, ".agent-recap")))
        self.git("checkout", "-q", "--detach")
        self.assertIn("no branch", self.run_recap("share", "--yes", made))

    def test_it_shows_every_value(self):
        self.branch(tests=[{"command": "pytest", "passed": 41, "failed": 43}])
        self.work("feat/pay", "more")
        code, preview = self.said("share", "--excerpt", "P1")
        self.run_recap("share", "--yes", self.code(preview))

        def values(item):
            for one in item.values() if isinstance(item, dict) else item if isinstance(item, list) else ():
                yield from values(one)
            if not isinstance(item, (dict, list)):
                yield str(item)
        data = json.loads(self.raw())
        for commit in data["commits"]:
            del commit["lines"]
        for value in values(data):
            self.assertIn(value, preview)

    def test_it_says_who_wrote_the_text(self):
        self.branch()
        code, preview = self.said("share")
        self.assertIn("An agent wrote this text. It may mention work that isn't committed", preview)
        self.assertNotIn("in no commit", preview)
        self.turn("t-lost", "feat/pay", ["lost"])
        self.assertIn("Some prompts led to work that is in no commit", self.said("share")[1])

    def test_without_an_aim(self):
        self.branch(text=False)
        self.turn("t-lost", "feat/pay", ["lost"])
        aims = [("First aim.", ["t-pay"]), ("Lost aim.", ["t-lost"]), ("Last aim.", ["t-pay"])]
        self.run_brief(["t-pay"], titles=["Paying works"], summary="Pays.", intent=aims)
        code, preview = self.said("share")
        self.assertIn("I1: First aim.", preview)
        self.assertIn("I3: Last aim.", preview, "numbered as on the page")
        self.assertNotIn("Lost aim", preview)
        self.assertEqual(self.share("feat/pay", "--without", "i3", commit=False)["intent"], ["First aim."])
        for wrong in ("I0", "I4", "I"):
            self.assertEqual(self.said("share", "--without", wrong)[0], 1, wrong)

    def test_the_largest_file(self):
        self.branch()
        size = len(json.dumps(self.share("feat/pay", commit=False)))
        with mock.patch.object(sharing, "BYTES", size // 2):
            code, said = self.said("share")
        self.assertEqual(code, 1)
        self.assertIn("larger", said)


class Rules(SharingTest):
    def test_the_file_name_shows_the_branch(self):
        for branch, name in (("feat/map", "feat-map-f32cad81"), ("cards", "cards"), ("fix-1.2_x", "fix-1.2_x")):
            self.assertEqual(sharing.file_path(branch), ".agent-recap/%s.json" % name)
        names = ["feat/map", "feat-map", "feat-map-f32cad81", "Feat/Map", "feat/map~0123456789ab", "x" * 400,
                 "x" * 401, "\u65e5\u672c", "\u65e5", "-.-", "caf\u00e9"]
        paths = [sharing.file_path(name)[len(".agent-recap/"):] for name in names]
        self.assertEqual(len({path.lower() for path in paths}), len(names))
        for path in paths:
            self.assertRegex(path, sharing.NAME.pattern + r"\Z")

    def test_text_that_hiding_makes_longer(self):
        self.branch(text=False, prompt="~/a " * 480 + "end.")
        self.text("feat/pay", ["t-pay"], title="T" * 73 + " a@b.co", summary="See " + "~/a " * 200 + "end.")
        data = self.share("feat/pay", "--excerpt", "P1", commit=False)
        path = self.shared_file("feat/pay")
        self.assertEqual(sharing._parsed(self.raw().encode(), path)["highlights"], data["highlights"])

    def test_a_file_nobody_could_read_is_not_written(self):
        self.branch()
        with mock.patch.object(sharing, "_parsed", return_value=None):
            code, said = self.said("share")
        self.assertEqual(code, 1)
        self.assertIn("read back", said)

    def test_paths_outside_the_repo(self):
        hidden = """/Users/zq/x|/workspace/zq/x|/data/zq/x|/app/zq|/Applications/zq.app|../zq/secret.py|~zq/plans
            /users/zq/x|$HOME/zq/x|${HOME}/zq|\\\\zq\\share\\x|-Users-zq-Projects-acme|/usr/local/zq|file:///Users/zq/x
            ~/.claude/projects/-Users-zq-acme/x.jsonl|C:\\Users\\zq\\x|C:/Users/zq/x|%USERPROFILE%\\zq|../../zq
            /Users/ann/My zqsecret zqplans/x.txt|/Users/ann/My zqnotes.txt|/Users/ann/My\\ zqplans|"/Users/ann/My zq"
            /Users/ann/My Zq Plans|`/data/a zq b/c`|C:\\Users\\Ann Zq\\x|C:\\Program Files\\Zq\\x|/builds/zq/x"""
        for text in (one.strip() for one in hidden.replace("\n", "|").split("|")):
            for before, after in (("", ""), ("See ", "."), ("path=", ", then")):
                shown, count = sharing._cleaned(before + text + after)
                self.assertNotIn("zq", shown.lower(), text)
                self.assertGreaterEqual(count, 1, text)
        for text in ("and/or", "/agent-recap", "the /users route", "GET /users/42/orders", "/users/:id/orders",
                     "/api/v1/users", "https://example.com/data/x", "src/app/x.py", "3 +/- 1", "1/2", "~5 lines",
                     "a -> b", "--home-dir", "on/off", "$HOME", "a/../b", "\\d+\\w", "x: y", "// a note", "24/7"):
            self.assertEqual(sharing._cleaned(text), (text, 0))
        self.assertEqual(sharing._cleaned("Moved /Users/ann/x.py and src/pay.py too")[0],
                         "Moved [path] and src/pay.py too")

    def test_paths_beside_the_repo(self):
        root = "/odd-place/zq-team/repo"
        self.assertEqual(sharing._cleaned("From /odd-place/zq-team/other/x, %s and %s/pay.py" % (root, root), root),
                         ("From [path], [path] and pay.py", 2))

    def test_branch_names_that_say_too_much(self):
        for number, name in enumerate(("ann@example.com/fix", "fix-" + KEY)):
            self.branch(name, topic="topic%d" % number)
            code, said = self.said("share")
            self.assertEqual(code, 1, said)
            self.assertIn("email address or what looks like a key", said)
            self.assertNotIn(KEY, said)

    def test_file_names_that_say_too_much(self):
        self.branch(text=False)
        patch = self.store.patch("t-pay")
        for name in ("mail/ann@example.com.txt", KEY + ".txt", "icon@2x.png"):
            self.write(name, "some words for the lantern\n")
            patch["files"].append({**patch["files"][0], "path": name,
                                   "diff": "@@ -0,0 +1 @@\n+some words for the lantern"})
        self.git("add", "-A")
        self.git("commit", "-q", "--amend", "--no-edit")
        self.store.save_patch("t-pay", patch)
        self.text("feat/pay", ["t-pay"])
        code, preview = self.said("share")
        self.assertIn("2 file names", preview)
        self.assertNotIn("ann@", preview)
        self.assertEqual(self.share("feat/pay", commit=False)["highlights"][0]["files"], ["icon@2x.png", "pay.py"])

    def test_lines_that_can_be_guessed_are_not_hashed(self):
        guessable = ['db_password = "hunter2"', "ADMIN_PIN = 4821", "adminPin: 4821,", "maximum_orders = 4821",
                     '"apiKey": "lantern-mango"', "const sessionToken = 'abcdef';", 'signIn(password="hunter2")',
                     'warehouse_room = "B12"', "zone = blue", "<password>hunter2</password>", "secret: lantern",
                     "ENV WAREHOUSE_PASSWORD hunter2", "door_code_for_warehouse: '4821'", "PASSPHRASE => lantern"]
        self.write("conf.py", "\n".join(guessable) + "\nsettings_for_orders = lookup_table\n")
        self.commit("Settings")
        found = sharing.samples(pagedata._log(self.repo, "-1", "HEAD"))[0]
        code = lambda text: hashlib.sha256(("conf.py\0" + text).encode()).hexdigest()[:10]
        self.assertEqual([text for text in guessable if code(text) in found], [])
        self.assertEqual(found, [code("settings_for_orders = lookup_table")])

    def test_commits_that_are_on_no_remote(self):
        self.branch()
        self.assertIn("1 of these commits is on no remote branch", self.said("share")[1])
        self.git("update-ref", "refs/remotes/origin/feat/pay", "HEAD")
        self.assertNotIn("no remote", self.said("share")[1])

    def test_a_home_folder_that_is_a_repo(self):
        os.environ["AGENT_RECAP_HOME"] = os.path.join(self.repo, ".agent-recap")
        self.branch()
        self.git("status")
        code, said = self.said("share")
        self.assertEqual(code, 1)
        self.assertIn("recordings", said)
        self.assertNotIn("was kept", self.run_recap("delete", "--branch", "nothing"))
        self.assertNotIn("was kept", self.run_recap("delete", "--all"))

    def test_a_folder_in_other_letters(self):
        self.branch()
        os.mkdir(os.path.join(self.repo, ".Agent-Recap"))
        if not os.path.exists(os.path.join(self.repo, ".agent-recap")):
            self.skipTest("this disk tells upper case from lower case")
        code, said = self.said("share")
        self.assertEqual(code, 1)
        self.assertIn(".Agent-Recap", said)

    def test_replacing_someone_elses_edited_file(self):
        self.branch()
        data = self.share("feat/pay", commit=False)
        self.by("Priya")
        self.commit("Share")
        self.by("Asha")
        self.write(self.shared_file("feat/pay"), json.dumps({**data, "summary": "Edited."}))
        self.assertIn("shared by Priya", self.said("share")[1])


if __name__ == "__main__":
    unittest.main()
