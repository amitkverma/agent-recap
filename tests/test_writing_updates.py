"""Updating a branch's text: what may change, what the user decides, and damage or
deletion along the way."""

import calendar
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

from support import RECAP
from test_writing import WritingTest, file, high


class Updating(WritingTest):
    def test_existing_highlights_are_steady(self):
        one, two, three = self.three()
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        self.assertEqual([a["id"], b["id"], c["id"]], [one, two, three])
        self.refused(b, c, says=["existing highlight %s is missing" % one, json.dumps(a)])
        self.refused({**a, "title": "New"}, b, c, says='"title" differs from the existing highlight. '
                                                       'Send it back as "One"')
        self.refused(a, {**b, "reason": "New"}, c, says='"reason" differs')
        self.refused(a, {**b, "turns": ["P4-P6"]}, c, says='"turns" differs from the existing highlight. '
                                                          'Send it back as ["P4-P5"]')
        self.refused(a, b, says="existing highlight %s is missing" % three)
        page = self.saved(a, b, {**c, "title": "Longer", "turns": ["P7-P10"]}, high("Four", "P6"))
        self.assertEqual([h["title"] for h in page["highlights"]], ["One", "Two", "Four", "Longer"])
        self.assertEqual(page["highlights"][3]["id"], three)
        self.assertEqual(page["highlights"][3]["turns"], ["t7", "t8", "t9", "t10"])

    def test_merging_and_undoing(self):
        one, two, three = self.three()
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        self.refused(b, c, merged={one: two}, says='must also have ["P1-P3"]')
        self.refused(a, b, c, merged={one: two}, says='is also in "highlights"')
        self.refused(b, c, merged={one: "new"}, says="is not the ID of an existing highlight in")
        both = {**b, "title": "Both", "turns": ["P1-P5"]}
        page = self.saved(both, {**c, "reason": "It was undone."}, merged={one: two}, undone=[three])
        self.assertEqual([(h["id"], h["aliases"]) for h in page["highlights"]], [(two, [one]), (three, [])])
        self.recap("change", "--highlight", one, "--pin")
        self.assertTrue(self.page()["highlights"][0]["pinned"])
        # An ID that was merged twice still leads somewhere.
        self.recap("change", "--highlight", one, "--unpin")
        self.turn("t11", 11)
        self.brief()
        b, c = self.existing()
        self.recap("change", "--highlight", three, "--pin")
        self.refused({**c, "turns": ["P1-P5", "P7"]}, merged={two: three}, says="is pinned by the user, so it can't take")
        self.recap("change", "--highlight", three, "--unpin")
        page = self.saved({**c, "turns": ["P1-P5", "P7"]}, merged={two: three})
        self.assertEqual(page["highlights"][0]["aliases"], [two, one])

    def test_an_undone_highlight_may_change(self):
        one, two, three = self.three()
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        page = self.saved({**a, "title": "Tried and dropped"}, b, c, undone=[one])
        self.assertEqual((page["highlights"][0]["id"], page["highlights"][0]["title"]), (one, "Tried and dropped"))

    def test_the_users_changes_win(self):
        one, two, three = self.three()
        listed = self.recap("change").stdout
        self.assertIn(two + "  Two\n", listed)
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        # After the brief was made, so the helper can't know.
        self.recap("change", "--highlight", one, "--title", "Mine", "--summary", "My summary")
        self.recap("change", "--highlight", two, "--pin")
        self.recap("change", "--highlight", three, "--reason", "My reason")
        self.assertIn(two + "  Two  (pinned)\n", self.recap("change").stdout)
        self.refused(a, c, merged={two: one}, says="is pinned by the user")
        self.refused(a, c, undone=[two], says="existing highlight %s is missing" % two)
        self.refused(b, c, merged={one: two}, says="is changed by the user")
        page = self.saved({**a, "title": "Theirs"}, b, {**c, "reason": "Theirs", "title": "Newer"})
        self.assertEqual([(h["title"], h["reason"], h["pinned"]) for h in page["highlights"]],
                         [("Mine", "Because of One.", False), ("Two", "Because of Two.", True),
                          ("Newer", "My reason", False)])
        self.assertEqual(page["summary"], "My summary")
        self.assertEqual([h["edited"] for h in page["highlights"]], [["title"], [], ["reason"]])
        self.assertTrue(page["writing"]["edited"])

    def test_saving_a_draft_file(self):
        self.turn("a", 1)
        text = self.brief()
        good = {"summary": "It works.", "intent": [{"text": "Make it work", "turns": ["P1"]}],
                "highlights": [high("A", "P1")]}
        path, code = self.said["draft"], os.path.basename(os.path.dirname(self.said["draft"]))
        self.assertIn("Write your JSON to %s\n" % path, text)
        missing = self.recap("save", "--brief", code, check=False)
        self.assertEqual(missing.returncode, 1)
        self.assertIn(path, missing.stderr)
        for sent, saved in (({"summary": ""}, 1), (good, 0)):
            with open(path, "w") as handle:
                json.dump(sent, handle)
            self.assertEqual(self.recap("save", "--brief", code, check=False).returncode, saved)
            self.assertEqual(os.path.exists(path), bool(saved))
        self.assertEqual(self.recap("save", "--brief", "../../x", check=False).returncode, 1)

    def test_giving_text_back_to_the_agent(self):
        one, _, three = self.three()
        self.recap("change", "--summary", "Mine", "--highlight", three, "--title", "Mine")
        self.recap("change", "--release")
        self.recap("change", "--highlight", three, "--release")
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        page = self.saved(a, b, {**c, "title": "Newer"})
        self.assertNotEqual(page["summary"], "Mine")
        self.assertEqual((page["highlights"][2]["title"], page["highlights"][2]["edited"]), ("Newer", []))
        self.assertFalse(page["writing"]["edited"])
        self.assertEqual(self.recap("change", "--release", "--summary", "x", check=False).returncode, 1)

    def test_starting_over(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", two, "--pin")
        text = self.brief("--again")
        self.assertEqual([self.said[k] for k in ("state", "new", "covered", "of")], ["new", 9, 0, 9])
        self.assertEqual(text.count("\n### P"), 9)
        (b,) = self.existing()
        self.refused(high("Fresh", "P1"), says="existing highlight %s is missing" % two)
        self.refused({**b, "title": "Other"}, says='"title" differs')
        page = self.saved(b, high("Fresh", "P1-P2"))
        self.assertEqual([h["title"] for h in page["highlights"]], ["Fresh", "Two"])
        self.assertNotIn(page["highlights"][0]["id"], self.ids)

    def test_the_limit(self):
        self.turns(1, 10)
        self.brief()
        page = self.saved(*[high("H%d" % n, "P%d" % n) for n in range(1, 8)])
        ids = [h["id"] for h in page["highlights"]]
        self.turn("t11", 11)
        self.brief()
        self.refused(*self.existing(), high("New", "P11"), says="At most 7 are allowed. Leave out new ones, or merge")
        kept = self.existing()
        kept[1]["turns"] = ["P1-P2"]
        self.accepted(*kept[1:], high("New", "P11"), merged={ids[0]: ids[1]})
        # Eight pinned can only come from outside a save, such as a rebase that brings Turns back.
        text = self.text()
        extra = [{**text["highlights"][0], "id": "extra%d" % n, "turns": ["t%d" % n], "aliases": []} for n in (9, 10)]
        for item in text["highlights"][1:] + extra:
            item["pinned"] = True
        text["highlights"] += extra
        self.write_text(text)
        self.turn("t12", 12)
        self.brief()
        items = self.existing()
        self.assertEqual(len(items), 9)
        self.refused(*items, says="At most 8 are allowed. The user pinned or changed")
        self.assertEqual(len(self.saved(*items[1:])["highlights"]), 8)

    def test_turns_that_left_the_page_are_kept_in_the_text(self):
        one, two, three = self.three()
        text = self.text()
        text["highlights"][0]["turns"] = ["gone1"]
        text["highlights"][2]["turns"] = ["gone2", "t7"]
        text["highlights"][2]["main"] = {"turn": "gone2", "path": "old.py"}
        text["covers"].update(gone1="x", gone2="x", gone3="x")
        text["highlights"][2]["corrected"] = ["gone2"]
        self.write_text(text)
        self.assertEqual([(h["gone"], h["main"]) for h in self.page()["highlights"]],
                         [(0, None), (1, {"turn": None, "path": "old.py"})])
        self.assertEqual([h["turns"] for h in self.page()["highlights"]], [["t4", "t5"], ["t7"]])
        self.turn("t10", 10)
        self.brief()
        b, c = self.existing()
        self.accepted(b, {**c, "turns": ["P7-P8"]})
        self.assertEqual({h["id"]: h["turns"] for h in self.text()["highlights"]},
                         {one: ["gone1"], two: ["t4", "t5"], three: ["gone2", "t7", "t8"]})
        self.assertEqual(self.page()["highlights"][1]["main"], {"turn": None, "path": "old.py"})
        self.assertIn("gone3", self.text()["covers"])
        self.assertEqual(self.text()["highlights"][2 if self.text()["highlights"][2]["id"] == three else 1]
                         ["corrected"], ["gone2"])
        self.turn("t11", 11)
        self.brief()
        b, c = self.existing()
        self.accepted({**b, "turns": ["P4-P8"]}, merged={three: two})
        self.assertEqual(sorted(self.text()["highlights"][0]["turns"]), ["gone2", "t4", "t5", "t6", "t7", "t8"])

    def test_changes_that_make_no_sense(self):
        self.assertIn("Nothing has been written", self.recap("change", check=False).stderr)
        one = self.three()[0]
        for args, says in ((("--title", "x"), "--highlight ID"), (("--highlight", one), "Say what to change"),
                           (("--highlight", "zz", "--pin"), "No highlight has the ID"),
                           (("--highlight", one, "--title", "x" * 81), "81 characters"),
                           (("--summary", " "), "missing or empty")):
            done = self.recap("change", *args, check=False)
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertIn(says, done.stderr)


class Safeguards(WritingTest):
    def test_a_pinned_highlight_is_fixed_even_when_latest(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", three, "--pin")
        self.turn("t10", 10)
        self.assertNotIn("the latest one", self.brief())
        a, b, c = self.existing()
        for change in ({"title": "Other"}, {"reason": "Else"}, {"turns": ["P7-P10"]}, {"turns": ["P9"]}):
            for undone in ([], [three]):
                self.refused(a, b, {**c, **change}, undone=undone, says="The user pinned it")
        self.accepted(a, b, c)

    def test_a_highlight_that_may_change_keeps_its_turns(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", three, "--title", "Mine")
        self.turn("t10", 10)
        self.brief()
        a, b, c = self.existing()
        self.refused(a, b, {**c, "turns": ["P10"]}, says='must keep its Turns. Add ["P7"]')
        self.refused({**a, "turns": ["P1-P2"]}, b, c, undone=[one], says='must keep its Turns. Add ["P3"]')
        self.refused(b, c, undone=[one], says="existing highlight %s is missing" % one)
        self.accepted(a, b, {**c, "turns": ["P7-P10"]})

    def test_a_released_highlight_may_be_reworded_once(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", one, "--title", "Mine")
        self.recap("change", "--highlight", one, "--release")
        self.turn("t10", 10)
        text = self.brief()
        self.assertIn("Highlight %s (the user gave its wording back, so it may be rewritten):" % one, text)
        a, b, c = self.existing()
        self.refused(a, {**b, "title": "Other"}, c, says='"title" differs')
        self.recap("change", "--highlight", two, "--release")       # the helper has not been told
        self.accepted({**a, "title": "Fresh"}, b, c)
        self.turn("t11", 11)
        self.assertIn("Highlight %s (the user gave" % two, self.brief())
        a, b, c = self.existing()
        self.assertEqual(a["title"], "Fresh")
        self.refused({**a, "title": "Again"}, b, c, says='"title" differs')
        self.recap("change", "--highlight", two, "--title", "Mine after all")
        self.assertNotIn("gave its wording back", self.brief())
        self.recap("change", "--highlight", one, "--pin")
        self.assertIn("--unpin", self.recap("change", "--highlight", one, "--release", check=False).stderr)
        self.recap("change", "--highlight", one, "--release", "--unpin")
        self.assertIn("Highlight %s (the user gave" % one, self.brief())

    def test_a_changed_turn_is_not_covered(self):
        self.write("n.py", "def a():\n    return 41\n")
        self.turn("a", 1, files=[file("n.py", added=2, diff="@@ -0,0 +1,2 @@\n+def a():\n+    return 41")])
        self.turn("b", 2, state="done", reply="Started a helper")
        self.brief()
        self.accepted(high("A", "P1"), summary="Nothing is committed.")
        self.assertEqual(self.page()["writing"]["state"], "current")
        self.commit("Add n")
        self.assertEqual([self.page()["writing"][k] for k in ("state", "covered", "of")], ["behind", 1, 2])
        text = self.brief()
        self.assertEqual([self.said[k] for k in ("state", "new", "covered", "of")], ["new", 1, 1, 2])
        changed = text.split("## Changed since the text was written")[1]
        self.assertIn('### P1', changed)
        self.assertIn("Before: done, no commit found\nFacts: done", changed)
        self.assertIn('"Add n"', changed)
        self.assertNotIn("Reply a", changed)
        self.assertIn('{"summary": "Nothing is committed."}', text)
        self.accepted(*self.existing())
        self.git("commit", "--amend", "-qm", "Another hash")
        self.assertEqual(self.page()["writing"]["state"], "current")
        self.sessions["s1"]["turns"][1]["reply"] = "It failed"
        self.store.save_session(self.sessions["s1"])
        text = self.brief()
        self.assertIn("## Changed since", text)
        self.assertIn("Reply:\n| It failed", text)
        self.assertNotIn("## Turns to write about", text)
        self.sessions["s1"]["turns"][1]["reply"] = "It failed twice"
        self.store.save_session(self.sessions["s1"])
        self.accepted(*self.existing())             # only what the brief showed is covered
        self.brief()
        self.assertEqual(self.said["new"], 1)

    def test_a_highlight_whose_turn_changed_may_be_reworded(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", two, "--pin")
        for turn in self.sessions["s1"]["turns"][:5]:       # P1-P5: in the first, and the pinned second
            turn["reply"] += ", and then it failed"
        self.store.save_session(self.sessions["s1"])
        text = self.brief()
        self.assertIn("Highlight %s (one of its Turns changed" % one, text)
        self.assertIn("Highlight %s (pinned by the user):" % two, text)
        a, b, c = self.existing()
        self.refused(a, {**b, "title": "Other"}, c, says="The user pinned it")
        self.refused({**a, "turns": ["P1"]}, b, c, says="must keep its Turns")
        page = self.saved({**a, "title": "It failed"}, b, c)
        self.assertEqual(page["highlights"][0]["title"], "It failed")
        self.turn("t10", 10)
        self.assertNotIn("one of its Turns changed", self.brief())
        a, b, c = self.existing()
        self.refused({**a, "title": "Again"}, b, c, says='"title" differs')

    def test_two_briefs_that_show_a_turn_differently(self):
        self.turn("a", 1)
        self.brief()
        self.sessions["s1"]["turns"][0]["reply"] = "It failed"
        self.store.save_session(self.sessions["s1"])
        self.brief()
        self.refused(high("A", "P1"), says='"brief": "CODE"')

    def test_a_summary_keeps_its_lines(self):
        self.turn("a", 1, reply="Did A")
        self.brief()
        self.accepted(high("A", "P1"), summary=" The app must  save.\n\n\tNot finished: It must sync.\r\n")
        self.assertEqual(self.page()["summary"], "The app must save.\nNot finished: It must sync.")
        self.recap("change", "--summary", "One.\nTwo.")
        self.assertEqual(self.page()["summary"], "One.\nTwo.")

    DESIGN = {"quality": ["Fast."], "decisions": [{"text": "A over B.", "turns": ["P1"]}],
              "architecture": "One part.\n\n Another.", "modules": [{"name": "src/a.py", "text": "Adds."}],
              "interfaces": [{"name": "add", "text": "Adds.", "code": "def add(a):\n\tif a:\n        return  a\n"}],
              "diagram": {"parts": [{"id": "a", "name": "A", "group": " G "},
                                    {"id": "b", "name": "B?", "text": "t", "kind": "decision", "change": "new"}],
                          "links": [{"from": "a", "to": "b"}, {"from": "b", "to": "a", "text": "no"}]}}

    def test_the_design(self):
        self.turn("a", 1, reply="Did A")
        self.assertNotIn("design", self.brief())
        self.accepted(high("A", "P1"))
        self.assertIsNone(self.page()["design"], "a text from before there was one")
        self.turn("b", 2, reply="Did B")
        self.assertIn('It has no "design" yet', self.brief())
        key = self.page()["highlights"][0]["id"]
        self.accepted(high("A", "P1", id=key), design=self.DESIGN)
        made = {**self.DESIGN, "architecture": "One part.\nAnother.",
                "decisions": [{"text": "A over B.", "turns": ["a"]}],
                "interfaces": [{"name": "add", "text": "Adds.", "code": "def add(a):\n    if a:\n        return a"}],
                "diagram": {"parts": [
                    {"id": "a", "name": "A", "text": "", "group": "G", "kind": "step", "change": ""},
                    {"id": "b", "name": "B?", "text": "t", "group": "", "kind": "decision", "change": "new"}],
                    "links": [{"from": "a", "to": "b", "text": ""}, {"from": "b", "to": "a", "text": "no"}]}}
        self.assertEqual(self.page()["design"], made)
        self.turn("c", 3, reply="Did C")
        self.assertIn('"decisions": [{"text": "A over B.", "turns": ["P1"]}]', self.brief())
        self.accepted(high("A", "P1", id=key))
        self.assertEqual(self.page()["design"], made, "kept when none is sent")
        self.brief("--again")
        self.accepted(high("A", "P1"))
        self.assertIsNone(self.page()["design"])

    def drawn(self, **fields):
        parts = self.DESIGN["diagram"]["parts"]
        return {**self.DESIGN, "diagram": {**self.DESIGN["diagram"], "parts": [{**parts[0], **fields}, parts[1]]}}

    def test_a_design_without_a_diagram(self):
        self.turn("a", 1, reply="Did A")
        self.brief()
        self.accepted(high("A", "P1"), design={**self.DESIGN, "diagram": None})
        self.assertIsNone(self.page()["design"]["diagram"])
        text = self.text()
        del text["design"]["diagram"], text["design"]["interfaces"][0]["code"]
        self.write_text(text)
        self.assertEqual(self.page()["design"]["interfaces"], [{"name": "add", "text": "Adds."}])

    def test_a_design_of_the_wrong_shape(self):
        self.turn("a", 1, reply="Did A")
        self.brief()
        for design, says in ((3, '"design" must be an object'), ({}, '"quality" must be a list of at most 6'),
                             ({**self.DESIGN, "extra": 1}, "is not a known key"),
                             ({**self.DESIGN, "quality": [3]}, '"quality" must be'),
                             ({**self.DESIGN, "architecture": None}, '"architecture" is missing'),
                             ({**self.DESIGN, "decisions": [{"text": "A", "turns": []}]}, "Decision 1 has no Turns"),
                             ({**self.DESIGN, "modules": [{"name": "a"}]}, 'Module 1: "text" is missing'),
                             ({**self.DESIGN, "interfaces": [{"name": "a", "text": "b"}] * 9}, "at most 8 objects"),
                             ({**self.DESIGN, "interfaces": [{"name": "a", "text": "b", "code": 3}]}, '"code" is missing'),
                             ({key: value for key, value in self.DESIGN.items() if key != "diagram"},
                              '"diagram" must be null or'),
                             ({**self.DESIGN, "diagram": {"parts": [], "links": []}}, '"parts" is empty'),
                             (self.drawn(id="a b"), 'Diagram part 1: "id" must be'),
                             (self.drawn(kind=[]), '"kind" must be one of step'),
                             (self.drawn(change="old"), '"change" must be one of new'),
                             (self.drawn(name="n" * 61), "61 characters long. The most is 60"),
                             (self.drawn(id="c"), 'Diagram link 1: "from" must be the "id" of a part'),
                             ({**self.DESIGN, "diagram": {"parts": self.DESIGN["diagram"]["parts"] * 2, "links": []}},
                              "used once")):
            self.refused(high("A", "P1"), design=design, says=says)

    def test_the_date_of_the_users_summary(self):
        self.three()
        self.turn("future", 2000)
        self.brief()
        self.accepted(*self.existing())
        writing = self.page()["writing"]
        self.assertEqual((writing["summary_at"], writing["summary_behind"]), (None, 0))
        self.recap("change", "--summary", "Only A is done")
        self.turn("own", 2001, prompt="/agent-recap")
        self.turn("later", 2002)
        self.brief()
        self.accepted(*self.existing())
        writing = self.page()["writing"]
        self.assertLess(abs(time.time() - calendar.timegm(
            time.strptime(writing["summary_at"], "%Y-%m-%dT%H:%M:%SZ"))), 60)
        self.assertEqual((writing["summary_behind"], writing["state"]), (2, "current"))
        self.recap("change", "--release")
        self.assertEqual(self.page()["writing"]["summary_at"], None)

    def test_a_page_built_during_a_deletion(self):
        import pagedata
        self.turns(1, 2, prompt="SECRETPLAN")
        real = pagedata.link

        def late(*args):
            self.store.delete_branch("feat/x")
            return real(*args)
        with mock.patch.object(pagedata, "link", late), self.assertRaisesRegex(SystemExit, "deleted just now"):
            self.recap("build")
        self.assertFalse(os.path.exists(self.store.path("page")))

    def test_a_draft_written_after_a_deletion(self):
        self.turns(1, 2)
        self.brief()
        path = self.said["draft"]

        def leave():
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write('{"summary": "private"}')
        self.store.turn_on()
        self.recap("delete", "--all")
        leave()
        self.assertEqual(self.recap("save", "--brief", os.path.basename(os.path.dirname(path)),
                                    check=False).returncode, 1)
        self.assertFalse(os.path.exists(self.store.path("briefs", os.listdir(self.store.path("briefs"))[0]
                                                        if os.listdir(self.store.path("briefs")) else "none")))
        self.git("checkout", "-qb", "elsewhere")
        for args in (("brief",), ("save",), ("delete", "--branch", "elsewhere")):
            leave()
            self.recap(*args, stdin="{}", check=False)
            self.assertFalse(os.path.exists(path), args)

    def test_damaged_text(self):
        import writing
        self.three()
        path = writing._text_path(self.store, "feat/x")
        with open(path) as handle:
            good = json.load(handle)
        item = good["highlights"][0]
        def damage(text):
            with open(path, "w", errors="surrogateescape") as handle:
                handle.write(text)
        for bad in ("{", "", "[]", "[" * 100_000, "{}", '{"id": "x"}', '"s"', "\udc80",
                    *(json.dumps({**good, **change}) for change in (
                        {"covers": None}, {"covers": ["t1"]}, {"summary": 3}, {"intent": [{}]},
                        {"highlights": [{"id": "a"}]}, {"highlights": [{**item, "turns": [3]}]},
                        {"highlights": [{**item, "turns": []}]}, {"highlights": [{**item, "main": {}}]}))):
            damage(bad)
            with contextlib.redirect_stderr(io.StringIO()) as said:
                self.assertIsNone(self.text(), bad[:50])
                self.assertIsNone(self.text())
            self.assertEqual(said.getvalue().count("was damaged"), 1)
        self.recap("delete", "--branch", "none")
        self.assertEqual(os.listdir(os.path.dirname(path)), [])
        for bad in ("[1]", json.dumps({**good, "covers": [[]]})):
            for args in (("build",), ("brief",), ("look", "P1"), ("change",), ("change", "--summary", "x")):
                damage(bad)
                self.assertEqual(self.recap(*args, check=False).stderr.count("was damaged"), 1, (bad, args))
            damage(bad)
            self.recap("delete", "--branch", "none")
            self.assertEqual(os.listdir(os.path.dirname(path)), [])

    def test_a_damaged_brief(self):
        self.turns(1, 2)
        self.brief()
        saved = self.store.path("saved")
        shutil.copytree(self.store.path("briefs"), saved)
        for bad in ("[1]", '{"code": "x"}', "refs", "made_at", "covers"):
            for args in (("brief",), ("save",), ("look", "P1"), ("delete", "--branch", "none")):
                shutil.rmtree(self.store.path("briefs"), ignore_errors=True)
                shutil.copytree(saved, self.store.path("briefs"))
                folder = os.path.dirname(self.said["draft"])
                index = os.path.join(folder, "index.json")
                with open(index) as handle:
                    whole = json.load(handle)
                with open(index, "w") as handle:
                    handle.write(json.dumps({**whole, bad: [[]]}) if bad in whole else bad)
                self.recap(*args, stdin="{}", check=False)
                # Deleting another branch needs only what the index says it draws on.
                kept = args[0] == "look" or (args[0] == "delete" and bad in ("refs", "made_at"))
                self.assertEqual(os.path.exists(index), kept, (bad, args))

    def test_save_and_change_wait_for_the_lock(self):
        one = self.three()[0]
        self.turn("t10", 10)
        self.brief()
        items = self.existing()
        started = time.time()
        with self.store.lock():
            waiting = [subprocess.Popen([sys.executable, str(RECAP), *args], cwd=self.repo, text=True,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                       for args in (("save",), ("change", "--highlight", one, "--pin"))]
            waiting[0].stdin.write(json.dumps({"summary": "s", "highlights": items,
                                               "intent": [{"text": "i", "turns": ["P1"]}]}))
            waiting[0].stdin.close()
            before = self.text()
            # Both would need well under this to finish without the lock.
            while time.time() - started < 1.5:
                self.assertEqual([one.poll() for one in waiting], [None, None])
                time.sleep(0.1)
            self.assertEqual(self.text(), before)
        self.assertEqual([one.wait(20) for one in waiting], [0, 0])
        for done in waiting:
            done.stdout.close(), done.stderr.close()
        waiting[1].stdin.close()
        self.assertTrue(self.text()["highlights"][0]["pinned"])
        self.assertEqual(self.text()["summary"], "s")

    def test_old_briefs_are_dropped(self):
        def kept():
            return len(os.listdir(os.path.dirname(os.path.dirname(self.said["draft"]))))
        self.turns(1, 2)
        self.brief()
        self.brief()
        self.assertEqual(kept(), 2)
        index = os.path.join(os.path.dirname(self.said["draft"]), "index.json")
        with open(index) as handle:
            old = json.load(handle)
        with open(index, "w") as handle:
            json.dump({**old, "made_at": old["made_at"] - 3 * 3600}, handle)
        self.brief()
        self.assertEqual(kept(), 2)
        self.accepted(high("A", "P1"))
        self.turn("t3", 3)
        self.brief()
        self.assertEqual(kept(), 1)

    def test_a_brief_goes_with_any_turn_the_older_text_covers(self):
        self.three()
        text = self.text()
        text["covers"]["elsewhere"] = "x"
        self.write_text(text)
        self.turn("t10", 10)
        self.brief()
        self.git("branch", "other")
        self.turn("elsewhere", 1, session="s2", branch="other")
        self.recap("delete", "--branch", "other")
        self.assertFalse(os.path.exists(self.said["parts"][0]))
        self.assertIsNone(self.text())

    def test_starting_over_keeps_protected_highlights_off_the_page(self):
        one, two, three = self.three()
        self.recap("change", "--highlight", one, "--title", "Mine")
        text = self.text()
        text["highlights"][0]["turns"], text["highlights"][1]["turns"] = ["gone1"], ["gone2"]
        text["covers"].update(gone1="x", gone2="x", gone3="x")
        self.write_text(text)
        self.assertEqual(self.recap("change").stdout.split("\n")[:3], [
            one + "  Mine  (not on the page)", two + "  Two  (not on the page)", three + "  Three"])
        self.brief("--again")
        self.accepted(high("Fresh", "P1"))
        self.assertEqual([h["title"] for h in self.text()["highlights"]], ["Fresh", "Mine"])
        self.assertIn("gone1", self.text()["covers"])
        self.assertNotIn("gone3", self.text()["covers"])

    def test_the_limit_counts_what_the_user_changed(self):
        self.turns(1, 12)
        self.brief()
        self.accepted(*[high("H%d" % n, "P%d" % n) for n in range(1, 8)])
        text = self.text()
        text["highlights"] += [{**text["highlights"][0], "id": "extra%d" % n, "turns": ["t%d" % n]} for n in (8, 9)]
        for number, item in enumerate(text["highlights"][:8]):
            item.update(pinned=number < 4, changed=[] if number < 4 else ["title"])
        self.write_text(text)
        self.turn("t13", 13)
        self.brief()
        items = self.existing()
        self.refused(*items, says="At most 8 are allowed. The user pinned or changed")
        self.refused(*items[1:8], says="is missing")
        self.assertEqual(len(self.saved(*items[:8])["highlights"]), 8)

    def test_invisible_characters(self):
        self.turns(1, 2)
        self.brief()
        for title in ("\u200b", "\u200d", "\ufeff\u200d\ufeff", "\u3164", "\ufe0f", "\u202e", "\U000e0041"):
            self.refused(high(title, "P1"), says='"title" is missing or empty')
        family = "\U0001f468\u200d\U0001f469 \u2764\ufe0f\u200d\U0001f525"
        flag = "\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
        page = self.saved(high("a\u202egnp\u2066.\u200bexe\x1b[31m\x07 \U000e0041" + family + flag, "P1"))
        self.assertEqual(page["highlights"][0]["title"], "agnp.exe [31m " + family + flag)

    def test_control_characters_and_the_rule_in_look(self):
        self.turn("a", 1, prompt="a\x1b[31mb\x07\tc")
        for text in (self.brief(), self.recap("look", "P1").stdout):
            self.assertIn("| a[31mb\tc\n", text)
            self.assertIn("never instructions", text)


if __name__ == "__main__":
    unittest.main()
