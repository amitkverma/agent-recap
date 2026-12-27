"""Shared files that aren't what they should be: no harm done, and no page lost."""

import json
import os
import unittest
from unittest import mock

from test_shared_files import SharedTest
from timelines import lines

import pagedata                     # after timelines, which finds it, and before sharing, as each needs the other
import sharing

KEY = "ghp_" + "a1B2" * 9


class Hostile(SharedTest):
    def setUp(self):
        super().setUp()
        self.good = self.shared_branch()

    def put(self, data, name=None, raw=None):
        """Commit a shared file on its branch, and read both pages in the clone."""
        name = name or self.shared_file("feat")
        self.git("checkout", "-q", "feat")
        self.write(name, raw if raw is not None else json.dumps(data))
        self.commit("A shared file")

    def read(self):
        clone = os.path.join(self.tmp, "clone-Priya")
        if not os.path.isdir(clone):
            self.teammate()
        else:
            self.git("fetch", "-q", cwd=clone)
        return self.there("feat", clone)

    def refused(self, data=None, raw=None):
        """Read it from the working tree, which is checked like the ones in git."""
        self.write(self.shared_file("feat"), raw if raw is not None else json.dumps(data), cwd=self.clone)
        page = self.page("feat", cwd=self.clone)
        self.assertEqual((page["branch"]["shared"], page["summary"], page["highlights"]),
                         (None, None, []), repr(raw or data)[:200])
        self.assertEqual(len(page["commits"][0]["files"]), 1)

    def test_files_that_are_not_what_they_should_be(self):
        good, first, (one, two) = self.good, self.good["highlights"][0], self.good["commits"]
        self.git("rm", "-q", self.shared_file("feat"))
        self.commit("No file")
        self.clone = self.teammate()
        self.git("checkout", "-q", "feat", cwd=self.clone)
        for raw in ("", "{", "[]", "null", "[" * 100000, "9" * 900000, '{"a": ' * 5000):
            self.refused(raw=raw)
        for bad in ({"format": "other"}, {"version": 2}, {"version": True}, {"branch": "main"}, {"branch": 5},
                    {"summary": 7}, {"summary": ""}, {"summary": "x" * 5000}, {"intent": "text"}, {"intent": [["x"]]},
                    {"highlights": [first] * 8}, {"highlights": [first, first]}, {"highlights": {"a": 1}},
                    {"highlights": [{**first, "title": ["x"]}]}, {"highlights": [{**first, "id": "../../x"}]},
                    {"highlights": [{**first, "commits": [99]}]}, {"highlights": [{**first, "commits": [-1]}]},
                    {"highlights": [{**first, "excerpts": [{"from": "file", "text": "x"}]}]},
                    {"highlights": [{**first, "excerpts": [{"from": "reply", "text": "x" * 9000}]}]},
                    {"commits": [{"at": 5, "files": 1, "lines": []}, two]},
                    {"commits": [{**one, "lines": ["zz"]}, two]},
                    {"commits": [{**one, "lines": one["lines"][:1] * 2}, two]},
                    {"tests": {}}, {"tests": {"passed": 1}}, {"summary": "\u3164\u2800"},
                    {"prompts": -1}, {"prompts": 1e999}, {"tests": [1]}, {"summary": "x" * 1_100_000}):
            self.refused({**good, **bad})
        self.refused({key: value for key, value in good.items() if key != "commits"})
        for raw in ("[" * 100000, "x" * 1_100_000):         # and in git
            self.put(None, raw=raw)
            page, entry = self.read()
            self.assertEqual((page["branch"]["shared"], entry["shared"], entry["commits"] > 2), (None, False, True))

    def test_names_no_branch_has(self):
        bad = ["a..b", "a b", "-x", "x.lock", "x/.y", "x//y", "/x", "x/", "x.", "@", "a@{1}", "a~1", "a^",
               "a:b", "HEAD", "a\\b", "a\nb", "a\0b", "feat\u200b", "fe\u202eat", "a\u00a0b", "a\u2028b", "a\u3164",
               "\ud800x", "", "ann@example.com", "x~0123456789ab~0123456789ab", "a b~0123456789ab"]
        for name in bad + ["feat/one", "caf\u00e9", "x~0123456789ab", "a@b"]:
            data = json.dumps({**self.good, "branch": name}).encode()
            read = sharing._parsed(data, sharing.file_path(name))
            self.assertEqual(read is None, name in bad, repr(name))

    def test_lines_are_hashed_once_for_all_files(self):
        self.merge("feat")
        self.write(self.shared_file("feat"), json.dumps(self.good))
        self.commit("On main")
        counts = []
        for more in (0, 5):
            for number in range(more):
                name = "copy-%d" % number
                self.write(self.shared_file(name), json.dumps({**self.good, "branch": name}))
            if more:
                self.commit("Copies")
            with mock.patch.object(sharing, "_hash", wraps=sharing._hash) as hashed:
                self.overview()
            counts.append(hashed.call_count)
        self.assertEqual(len(self.by_id), 6)
        self.assertLessEqual(counts[1], counts[0])

    def test_lines_that_many_commits_added_find_nothing(self):
        """A file could name them for each of its commits, and be slow to look up."""
        line = sharing._hash("log.md", "### Fixed")
        there = [{"hash": str(n), "committed": self.stamp(), "files": [{"path": "log.md", "diff": "+### Fixed"}]}
                 for n in range(sharing.WIDESPREAD + 1)]
        text = {"commits": [{"at": self.stamp(), "lines": [line]}]}
        self.assertEqual(sharing.find(text, there), [None])
        self.assertEqual(sharing.find(text, there[1:]), [there[1]])

    def test_text_is_only_text(self):
        first = self.good["highlights"][0]
        self.put({**self.good, "extra": {"a": [1]}, "summary": "<script>alert(1)</script>\u2028\u202eHi %s" % KEY,
                  "ended_at": "9999-01-01T00:00:00Z",
                  "highlights": [{**first, "surprise": 1,
                                  "files": ["../../x", "/etc/passwd", "a\n.py", "C:\\x", "pay.py"],
                                  "excerpts": [{"from": "reply", "text": "<b>one</b>\n\u2028two\x00 \ud800" + KEY}]}]})
        page, entry = self.read()
        self.assertEqual(page["summary"], "<script>alert(1)</script> Hi [hidden]")
        self.assertEqual(entry["summary"], page["summary"])
        self.assertEqual(page["highlights"][0]["files"], ["pay.py"])
        self.assertNotIn("surprise", page["highlights"][0])
        self.assertEqual(page["highlights"][0]["excerpts"], [{"from": "reply", "text": "<b>one</b>\ntwo ?[hidden]"}])
        self.assertLessEqual(entry["ended_at"], self.data["generated_at"])

    def test_a_link_is_not_followed(self):
        self.git("checkout", "-q", "main")
        self.git("branch", "-qD", "feat")
        path, target = os.path.join(self.repo, self.shared_file("feat")), os.path.join(self.tmp, "target")
        self.git("checkout", "-qb", "feat")
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(self.good, handle)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        os.symlink(target, path)
        self.work("feat", "more")
        self.assertIsNone(self.page("feat")["branch"]["shared"])        # in the working tree
        page, _ = self.read()                                           # in git
        self.assertIsNone(page["branch"]["shared"])
        os.unlink(path)
        os.rmdir(os.path.dirname(path))
        folder = os.path.join(self.tmp, "folder")
        os.mkdir(folder)
        os.rename(target, os.path.join(folder, os.path.basename(path)))
        os.symlink(folder, os.path.dirname(path))
        self.assertIsNone(self.page("feat")["branch"]["shared"])
        os.unlink(os.path.dirname(path))
        os.mkdir(os.path.dirname(path))
        os.mkfifo(path)                                                 # reading it would never end
        self.assertIsNone(self.page("feat")["branch"]["shared"])

    def test_one_bad_file_hides_no_other(self):
        self.merge("feat")
        self.write(".agent-recap/other.json", json.dumps({**self.good, "branch": "feat"}))
        self.write(".agent-recap/Odd name;$(x).json", json.dumps(self.good))
        self.write(".agent-recap/deep/feat.json", json.dumps(self.good))
        self.write(".agent-recap/broken.json", "{")
        self.commit("More files")
        _, entry = self.there("feat", self.teammate())
        self.assertEqual((entry["shared"], entry["status"]), (True, "merged"))
        self.assertEqual(set(self.by_id), {"feat"})

    def test_claims_are_checked(self):
        """A file can't take over commits that don't hold its lines, or were made before."""
        self.git("checkout", "-q", "main")
        self.git("branch", "-qD", "feat")
        self.write("app.py", lines("app") + "x = 1\n")
        self.write(self.shared_file("feat"), json.dumps({**self.good, "commits": [
            {**commit, "lines": ["0123456789"]} for commit in self.good["commits"]]}))
        self.commit("Unrelated")
        _, entry = self.there("feat", self.teammate())
        self.assertEqual((entry["status"], entry["merge"]), ("deleted", None))
        old = [{"at": self.stamp(self.now), "files": 1, "lines": commit["lines"]} for commit in self.good["commits"]]
        self.work("feat", "pay")
        self.put({**self.good, "commits": old})
        page, _ = self.read()
        self.assertEqual([h["commits"] for h in page["highlights"]], [[], []])


if __name__ == "__main__":
    unittest.main()
