# Agent Recap

**See the prompts behind a branch, next to the commits they produced.**

Agent Recap records your Claude Code sessions in the repos you choose. `/agent-recap` then opens a page on your own machine showing the branch's commits, and the prompts, replies and code changes that led to them.

You need Python 3.9 or newer, git, and macOS or Linux. There is nothing else to install.

---

## Install

**With the [skills CLI](https://github.com/vercel-labs/skills):**

```bash
npx skills add amitkverma/agent-recap
```

**As a Claude Code plugin:**

```
/plugin marketplace add amitkverma/agent-recap
/plugin install agent-recap@amit-agent-recap
```

Installing does not start any recording.

---

## Use it

In Claude Code, inside your repo:

```
/agent-recap
```

The first time in each repo, it lists what turning on recording would change and asks before doing it. After that, it opens the page for the branch you are on.

The skill only runs when you call it. You can also ask it for another branch, to delete recordings, or to turn recording off.

### What turning on a repo does

- Copies the recorder to `~/.agent-recap/bin/recap/`.
- Adds nine hook entries to your own Claude Code settings, `~/.claude/settings.json` (or the one in `CLAUDE_CONFIG_DIR`). Your other settings and hooks stay as they are, and the first time a copy of the file is saved beside it as `settings.json.before-agent-recap`.
- Marks this repo as one to record. The hook runs in every repo, but stops straight away in those you haven't turned on.
- Copies in this repo's past sessions, if Claude Code still has their transcripts. By default it deletes them after 30 days.
- Removes the hook that earlier versions of agent-recap put in the repo, if there is one.

No agent-recap files are added to your repo.

### Running it yourself

The skill calls one program, which you can also run from inside a repo. With the skills CLI, a global install is usually here:

```bash
python3 ~/.claude/skills/agent-recap/recap <command>
```

| Command | What it does |
|---|---|
| `on` | Shows what turning on this repo would change. Add `--yes` to do it |
| `open` | Builds and opens the page. Takes `--branch NAME`, `--port N` and `--no-browser` |
| `build` | Writes the page data and prints where it is |
| `recover` | Copies in past sessions from Claude Code's transcripts |
| `delete --branch NAME` | Deletes what was recorded on a branch |
| `delete --all` | Deletes everything recorded for this repo, and turns it off |
| `off` | Stops recording this repo and keeps its recordings |

---

## What is stored, and where

Everything is in `~/.agent-recap/`, in one folder per repo, shared by that repo's worktrees. It stays there until you delete it.

- **Your prompts and the agent's final replies**, in plain, unencrypted files. Only your user account can read them, but so can any program you run, and any backup of your home folder.
- **The code changes each prompt made**, including work you never committed.
- **Facts about each prompt**, such as times, branch, tools used, test counts, model and tokens.

Large files, binary files and files that look like secrets, such as `.env`, are recorded by name only. Files git ignores are skipped.

**Hiding keys is a safety net only.** Text matching known key formats, such as GitHub or AWS keys, is replaced with `[hidden]` before it is saved. Passwords, unusual keys and private business details are not caught. If a repo's conversations are too sensitive to keep in plain files, don't turn it on.

The page is served on `127.0.0.1`, so other machines can't open it. Agent Recap sends nothing anywhere, and only ever reads from git.

---

## Limits

- **Not available yet:** written summaries, highlights, a page for the whole repo, and sharing with teammates. For now a recap is commits and prompts.
- **Recovered sessions can be incomplete.** They may show the wrong branch or miss changes made by shell commands, and they rely on a transcript format that Claude Code can change at any time.
- **Your own edits during a prompt** can't be told apart from changes the agent made with shell commands.
- **Deleting a recording doesn't delete Claude Code's transcript.** agent-recap won't copy a deleted prompt back in, but the original stays in `~/.claude/projects/` until Claude Code removes it.
- **Only Claude Code is supported.** Windows is not.

---

## Coming from an earlier version

Run `/agent-recap` in each repo that used it. It shows the old hook and settings entries it will remove, and warns you if you had edited the hook. If those files are in git, commit the removal.

Your old logs in `.claude/session-logs/` and the `.gitignore` rule for them are left alone. The new page doesn't read those logs, or a `data.json` written for the old one.

---

## Uninstall

1. Run `off` in each repo you turned on. After the last one, it says which entries to delete from your Claude Code settings.
2. Delete those entries.
3. Delete `~/.agent-recap/`. This deletes every recording.
4. Remove the skill or plugin.

---

## Working on it

```bash
git clone https://github.com/amitkverma/agent-recap.git
claude --plugin-dir /path/to/agent-recap
```

```
skills/agent-recap/
├── SKILL.md     what the agent follows
├── recap/       the program: recorder, storage, page data, server
├── page/        the built page, checked in
└── web_ui/      the page's source (see its README)
hooks/hooks.json the plugin's hooks
tests/           run with: PYTHONPATH=tests python3 -m unittest discover -s tests
```

Only changing the page needs Node.

---

## License

MIT. See [LICENSE](LICENSE).
