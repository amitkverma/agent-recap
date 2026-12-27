import json
import os
import shutil
import subprocess
import sys
import unittest

from support import RECAP, ROOT, RecapTest

import install

SHIPPED = ROOT / "tests" / "fixtures" / "old-session-log.py"
EVENTS = {"UserPromptSubmit", "PostToolUse", "PostToolUseFailure",
          "SubagentStart", "SubagentStop", "Interrupt", "Stop", "StopFailure", "SessionEnd"}
MINE = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}


def old_entry():
    return {"hooks": [{"type": "command", "command": "python3", "timeout": 10,
                       "args": ["${CLAUDE_PROJECT_DIR}/.claude/hooks/session-log.py",
                                "${CLAUDE_PROJECT_DIR}/.claude/session-logs"]}]}


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def tree(folder):
    """{path: contents} under `folder`, without git's files or Python's caches."""
    found = {}
    for base, folders, names in os.walk(folder):
        folders[:] = [f for f in folders if f not in (".git", "__pycache__", "Library")]
        for name in names:
            found[os.path.join(base, name)] = read(os.path.join(base, name))
    return found


class InstallTest(RecapTest):
    def setUp(self):
        super().setUp()
        self.settings = os.path.join(self.home, ".claude", "settings.json")
        self.copy = os.path.join(self.home, ".agent-recap", "bin", "recap")

    def put(self, path, value):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(value if isinstance(value, str) else json.dumps(value, indent=2) + "\n")

    def load(self, path=None):
        return json.loads(read(path or self.settings))

    def handlers(self):
        return {event: [h for g in groups for h in g["hooks"] if self.copy in h.get("args", [])]
                for event, groups in self.load()["hooks"].items()}

    def install_old_hook(self, root=None):
        root = root or self.repo
        os.makedirs(os.path.join(root, ".claude", "hooks"), exist_ok=True)
        shutil.copy(SHIPPED, os.path.join(root, ".claude", "hooks", "session-log.py"))
        self.put(os.path.join(root, ".claude", "settings.json"),
                 {"hooks": {"Stop": [old_entry()], "PostToolUse": [MINE, old_entry()]}})

    # showing the plan

    def test_without_yes_shows_the_plan_and_changes_nothing(self):
        self.install_old_hook()
        self.put(self.settings, {"model": "opus"})
        before = tree(self.tmp)
        out = self.recap("on").stdout
        self.assertEqual(tree(self.tmp), before)
        for expected in (self.copy, self.settings, "session-log.py", "--yes", "Nothing has changed"):
            self.assertIn(expected, out)
        self.assertFalse(self.store.is_on())

    def test_says_when_the_old_hook_was_edited(self):
        self.install_old_hook()
        self.assertNotIn("differs", self.recap("on").stdout)
        with open(os.path.join(self.repo, ".claude/hooks/session-log.py"), "a") as handle:
            handle.write("# mine\n")
        self.assertIn("differs", self.recap("on").stdout)

    # turning on

    def test_installs_every_event_and_turns_the_repo_on(self):
        self.recap("on", "--yes")
        self.assertTrue(self.store.is_on())
        self.assertEqual(set(self.handlers()), EVENTS)
        for found in self.handlers().values():
            self.assertEqual([h["timeout"] for h in found], [10])
        self.assertEqual(set(n for n in os.listdir(self.copy) if n.endswith(".py")),
                         set(p.name for p in RECAP.glob("*.py")))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def run_hook(self, stdin=None):
        handler = self.handlers()["UserPromptSubmit"][0]
        payload = stdin or json.dumps({"session_id": "s1", "cwd": self.repo, "prompt": "hi",
                                       "prompt_id": "p1", "hook_event_name": "UserPromptSubmit",
                                       "transcript_path": "none"})
        return subprocess.run([handler["command"], *handler["args"]], input=payload,
                              capture_output=True, text=True, cwd=self.repo,
                              env={k: v for k, v in os.environ.items() if k != "AGENT_RECAP_DEBUG"})

    def test_the_installed_hook_runs_and_never_blocks(self):
        self.recap("on", "--yes")
        done = self.run_hook()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_a_deleted_private_folder_does_not_block_prompts(self):
        self.recap("on", "--yes")
        shutil.rmtree(os.path.join(self.home, ".agent-recap"))
        done = self.run_hook()
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_keeps_everything_else_in_the_settings(self):
        self.put(self.settings, '{\n\t"model": "opus",\n\t"note": "caf\u00e9",\n'
                                '\t"hooks": {"PreToolUse": [%s], "Stop": [%s]},\n\t"last": 1.0\n}'
                 % (json.dumps(MINE), json.dumps(MINE)))
        os.chmod(self.settings, 0o640)
        original = read(self.settings)
        self.recap("on", "--yes")
        after = self.load()
        self.assertEqual(list(after), ["model", "note", "hooks", "last"])
        self.assertEqual(after["hooks"]["PreToolUse"], [MINE])
        self.assertEqual(after["hooks"]["Stop"][0], MINE)
        text = read(self.settings).decode()
        self.assertIn('\n\t"note": "caf\u00e9"', text)
        self.assertFalse(text.endswith("\n"))
        self.assertEqual(os.stat(self.settings).st_mode & 0o777, 0o640)
        self.assertEqual(read(self.settings + ".before-agent-recap"), original)
        self.assertEqual(os.stat(self.settings + ".before-agent-recap").st_mode & 0o777, 0o640)

    def test_a_second_run_changes_nothing(self):
        self.put(self.settings, {"model": "opus"})
        self.recap("on", "--yes")
        before = tree(self.tmp)
        self.recap("on", "--yes")
        self.assertEqual(tree(self.tmp), before)
        self.assertIn("Nothing to change", self.recap("on").stdout)

    def test_updates_stale_entries_and_a_stale_copy(self):
        self.recap("on", "--yes")
        data = self.load()
        data["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 99
        data["hooks"]["PreToolUse"] = data["hooks"]["Stop"]
        self.put(self.settings, data)
        self.put(os.path.join(self.copy, "store.py"), "old")
        self.recap("on", "--yes")
        self.assertEqual(set(self.handlers()), EVENTS)
        self.assertEqual(self.handlers()["Stop"][0]["timeout"], 10)
        self.assertEqual(read(os.path.join(self.copy, "store.py")), (RECAP / "store.py").read_bytes())
        self.assertEqual(os.listdir(os.path.dirname(self.copy)), ["recap"])

    def test_the_backup_is_made_once(self):
        self.put(self.settings, {"model": "first"})
        self.recap("on", "--yes")
        self.put(self.settings, {"model": "second"})
        self.recap("on", "--yes")
        self.assertEqual(self.load(self.settings + ".before-agent-recap"), {"model": "first"})

    def test_follows_a_linked_settings_file(self):
        real = os.path.join(self.tmp, "dotfiles", "claude.json")
        self.put(real, {"model": "opus"})
        os.symlink(real, self.settings)
        self.recap("on", "--yes")
        self.assertTrue(os.path.islink(self.settings))
        self.assertEqual(set(self.load(real)["hooks"]), EVENTS)

    def test_refuses_broken_settings_before_changing_anything(self):
        for name, broken in (("invalid", "{ // note\n}"), ("shape", '{"hooks": []}'), ("list", "[]")):
            for path in (self.settings, os.path.join(self.repo, ".claude", "settings.local.json")):
                with self.subTest(name, path=path):
                    self.put(path, broken)
                    before = tree(self.tmp)
                    done = self.recap("on", "--yes", check=False)
                    self.assertEqual(done.returncode, 1)
                    self.assertIn(path, done.stderr)
                    self.assertNotIn("Traceback", done.stderr)
                    self.assertEqual(tree(self.tmp), before)
                    os.unlink(path)

    def test_warns_when_all_hooks_are_disabled(self):
        self.put(self.settings, {"disableAllHooks": True})
        self.assertIn("disableAllHooks", self.recap("on", "--yes").stdout)

    # the old hook

    def test_removes_only_the_old_hook(self):
        self.install_old_hook()
        local = os.path.join(self.repo, ".claude", "settings.local.json")
        self.put(local, {"permissions": {"allow": ["Read"]}, "hooks": {"Stop": [old_entry()]}})
        self.write(".claude/session-logs/main.log", "[]")
        self.write(".claude/hooks/other.py", "pass")
        self.write(".gitignore", ".claude/session-logs/\n")
        self.recap("on", "--yes")
        left = {os.path.relpath(p, self.repo) for p in tree(self.repo)}
        self.assertEqual(left, {".claude/settings.json", ".claude/settings.local.json", ".gitignore",
                                ".claude/session-logs/main.log", ".claude/hooks/other.py"})
        self.assertEqual(self.load(os.path.join(self.repo, ".claude", "settings.json")),
                         {"hooks": {"PostToolUse": [MINE]}})
        self.assertEqual(self.load(local), {"permissions": {"allow": ["Read"]}})

    def test_from_a_worktree_also_cleans_the_main_checkout(self):
        self.write("a.txt", "a")
        self.commit("first")
        tree_path = os.path.join(self.tmp, "tree")
        self.git("worktree", "add", "-q", tree_path)
        self.install_old_hook()
        self.recap("on", "--yes", cwd=tree_path)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".claude/hooks/session-log.py")))
        self.assertTrue(self.store.is_on())

    def test_a_repo_in_the_home_folder(self):
        self.git("init", "-q", cwd=self.home)
        self.install_old_hook(self.home)
        self.recap("on", "--yes", cwd=self.home)
        self.assertEqual(set(self.handlers()), EVENTS)
        self.assertNotIn(b"session-log.py", read(self.settings))
        self.assertIn(MINE, self.load()["hooks"]["PostToolUse"])

    # recovery

    def test_failed_recovery_does_not_undo_the_install(self):
        code = ("import sys, types; sys.path.insert(0, %r); import install, store\n"
                "def recover(store, cwd): raise ValueError('bad\\nrow')\n"
                "sys.modules['transcripts'] = types.SimpleNamespace(recover=recover)\n"
                "sys.exit(install.turn_on(store.Store.at('.'), '.', True))" % str(RECAP))
        done = subprocess.run([sys.executable, "-c", code], cwd=self.repo,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("could not be recovered (ValueError: bad row)", done.stdout)
        self.assertTrue(self.store.is_on())

    # turning off

    def test_off_keeps_recordings_and_explains_how_to_remove_the_hook(self):
        self.recap("on", "--yes")
        other = os.path.join(self.tmp, "other")
        os.makedirs(other)
        self.git("init", "-q", cwd=other)
        self.recap("on", "--yes", cwd=other)
        self.store.save_session({"id": "s1", "turns": []})
        before = read(self.settings)
        self.assertNotIn(self.settings, self.recap("off").stdout)
        self.assertFalse(self.store.is_on())
        self.assertEqual(len(self.store.sessions()), 1)
        self.assertIn(self.settings, self.recap("off", cwd=other).stdout)
        self.assertEqual(read(self.settings), before)

    def test_off_in_a_repo_that_was_never_on(self):
        self.assertIn("already off", self.recap("off").stdout)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".agent-recap")))

    # the plugin

    def test_the_plugin_runs_its_own_copy_on_the_same_events(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), EVENTS)
        for groups in hooks.values():
            self.assertEqual(groups[0]["hooks"][0]["args"][1], install.RUN)
            self.assertTrue(os.path.isfile(os.path.join(
                groups[0]["hooks"][0]["args"][-1].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)), "__main__.py")))

    def test_the_plugin_records_and_never_blocks_when_its_folder_is_gone(self):
        self.store.turn_on()
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        for number, root in enumerate((str(ROOT), os.path.join(self.tmp, "gone"))):
            handler = hooks["UserPromptSubmit"][0]["hooks"][0]
            args = [arg.replace("${CLAUDE_PLUGIN_ROOT}", root) for arg in handler["args"]]
            done = subprocess.run([handler["command"], *args], capture_output=True, text=True, input=json.dumps({
                "session_id": "s%d" % number, "cwd": self.repo, "hook_event_name": "UserPromptSubmit",
                "prompt_id": "p", "prompt": "hi"}))
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual([s["id"] for s in self.store.sessions()], ["s0"])


if __name__ == "__main__":
    unittest.main()
