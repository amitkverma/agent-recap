import json
import os
import subprocess
import threading
import time
import unittest

from support import RECAP, RecapTest

import install


def turn(name, branch="work", at="2026-01-01T00:00:00Z"):
    return {"id": name, "branch": branch, "started_at": at, "prompt": "p"}


class Deleting(RecapTest):
    def save(self, *turns):
        self.store.save_session({"id": "s1", "started_at": turns[0]["started_at"], "turns": list(turns)})

    def test_a_deleted_branch_stays_deleted(self):
        self.store.turn_on()
        self.save(turn("a"), turn("b", "other"))
        self.store.save_patch("a", {"files": []})
        self.assertIn("1 prompts", self.recap("delete", "--branch", "work").stdout)
        self.assertFalse(os.path.exists(self.store.path("patches", "a.json")))
        self.save(turn("a"), turn("b", "other"))
        self.assertEqual([t["id"] for t in self.store.session("s1")["turns"]], ["b"])

    def test_deleting_everything_stays_deleted_and_turns_recording_off(self):
        self.store.turn_on()
        self.save(turn("a"))
        self.recap("delete", "--all")
        self.assertFalse(self.store.is_on())
        self.store.turn_on()
        self.save(turn("a"))
        self.assertIsNone(self.store.session("s1"))
        self.save(turn("later", at="2999-01-01T00:00:00Z"))
        self.assertEqual(len(self.store.session("s1")["turns"]), 1)


class Hiding(RecapTest):
    TAIL = "MIIEabc+/=\nQwErTy12\n-----END RSA PRIVATE KEY-----"

    def hide(self, text):
        from store import hide_secrets
        return hide_secrets(text)

    def test_a_pgp_key(self):
        self.assertEqual(self.hide("a -----BEGIN PGP PRIVATE KEY BLOCK-----\nv: 1\n\nabc\n"
                                   "-----END PGP PRIVATE KEY BLOCK----- b"), "a [hidden] b")

    def test_the_tail_of_a_key(self):
        for prefix in ("", "+", "-", " ", "    "):
            text = "some words\n" + "\n".join(prefix + line for line in self.TAIL.split("\n")) + "\nafter this"
            self.assertEqual(self.hide(text), "some words\n[hidden]\nafter this", repr(prefix))
        self.assertEqual(self.hide("@@ -1,3 +1,3 @@\n MIIEabc\n-old\n+new\n -----END PRIVATE KEY-----\n x = 1"),
                         "@@ -1,3 +1,3 @@\n[hidden]\n x = 1")
        self.assertEqual(self.hide("the tail is MIIEabc\\nQwE-----END PRIVATE KEY-----"), "the tail is [hidden]")
        whole = "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----"
        self.assertEqual(self.hide(whole + "\nx y\n" + self.TAIL), "[hidden]\nx y\n[hidden]")

    def test_it_is_quick(self):
        started = time.time()
        self.hide("word\n" * 200000 + "PRIVATE KEY")
        self.hide(self.TAIL * 5000)
        self.assertLess(time.time() - started, 3)


class Folders(RecapTest):
    def test_every_folder_is_private(self):
        before = os.umask(0o022)
        self.addCleanup(os.umask, before)
        self.write("a.txt", "x")
        self.commit("first")
        self.recap("build")
        found = [folder for folder, _, _ in os.walk(os.environ["AGENT_RECAP_HOME"])]
        self.assertGreater(len(found), 2)
        for folder in found:
            self.assertEqual(os.stat(folder).st_mode & 0o777, 0o700, folder)

    def test_deleting_everything_during_a_hook(self):
        for number in range(800):
            self.write("d/%d.txt" % number, "PRIVATEROW %d\n" % number * 20)
        self.store.turn_on()
        payload = json.dumps({"session_id": "s1", "cwd": self.repo, "hook_event_name": "UserPromptSubmit",
                              "prompt_id": "t", "prompt": "PRIVATEPROMPT"})
        for delay in (0.05, 0.15, 0.3):
            self.store.turn_on()
            hook = threading.Thread(target=self.recap, args=("record",), kwargs={"stdin": payload})
            hook.start()
            time.sleep(delay)
            self.recap("delete", "--all")
            hook.join()
            left = {os.path.relpath(os.path.join(folder, name), self.store.root)
                    for folder, _, names in os.walk(self.store.root) for name in names}
            self.assertEqual(left, {"repo.json", "deleted.json", "state/lock"})
            self.assertFalse(self.store.is_on())

    def test_an_outside_change_from_before_a_deletion(self):
        self.store.turn_on()
        self.store.delete_all()
        self.store.add_outside({"from": "2020-01-01T00:00:00Z", "to": "2020-01-02T00:00:00Z", "files": []})
        self.assertEqual(self.store.outside(), [])

    def test_a_start_time_that_is_not_text(self):
        self.store.turn_on()
        self.store.delete_all()
        for number, started in enumerate((5, None, "2999-01-01T00:00:00Z")):
            self.store.save_session({"id": "s%d" % number, "started_at": started, "turns": []})
        self.assertEqual([s["id"] for s in self.store.sessions()], ["s0", "s1", "s2"])
        self.assertTrue(self.store.is_deleted({"id": "t", "started_at": 5}))

    def test_the_hook_in_a_deleted_folder(self):
        gone = os.path.join(self.tmp, "gone")
        os.mkdir(gone)
        for payload in ("{}", json.dumps({"session_id": "s", "hook_event_name": "Stop"})):
            done = subprocess.run(["/bin/sh", "-c", 'mkdir -p "$0"; cd "$0"; rmdir "$0"; exec /bin/sh -c "$1" "$2"',
                                   gone, install.RUN, str(RECAP)], input=payload, text=True, capture_output=True)
            self.assertEqual((done.returncode, done.stdout), (0, ""))
            # The shell itself remarks on the missing folder. Nothing else may.
            self.assertEqual([line for line in done.stderr.splitlines() if "getcwd" not in line], [])


if __name__ == "__main__":
    unittest.main()
