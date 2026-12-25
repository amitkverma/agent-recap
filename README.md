# Agent Recap

**See the story of a repo and its branches: what was wanted, what was decided, and the prompts behind each commit.**

Agent Recap records your Claude Code sessions in the repos you choose. `/agent-recap` then opens a page on your own machine with the functional requirements the branch meets, its intent and up to seven highlights, followed by the commits, prompts, replies and code changes behind them. One level up, a timeline shows the repo's recent branches: who owns each, and whether it is merged, open or gone quiet.

You need Python 3.9 or newer, git, and macOS or Linux. There is nothing else to install.

![A repo's recent branches on a timeline, with the current branch's requirements and highlights on top](docs/repo-page.png)

*The repo page, with invented sample data.*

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

The first time in each repo, it lists what turning on recording would change and asks before doing it. After that, it opens the page for the branch you are on, starting with its requirements. On the main branch it opens the latest branch with a write-up. The timeline of every branch is one click up, at the start of the path on top.

The skill only runs when you call it. You can also ask it for another branch, to rename or pin a highlight, to start the text over, to delete recordings, or to turn recording off.

### Reading the page

1. **Pick a branch.** On a branch, `/agent-recap` takes you straight to it. On the main branch you get the repo page, with your current or latest branch on top.
2. **Read its story.** The timeline opens with three steps. *Requirements and scope* has the functional and non-functional requirements, the documents, key decisions and ADRs, and marks what isn't finished. *Key technical decisions* has the architecture as a diagram with new and changed parts marked, the changed files as a tree, and the main components and interfaces. *Implementation summary* has the files, the intent, the tools used and the highlights. The highlights come next: the decisions that shaped it, each with a few words of the conversation behind it. The last step on the timeline is the files that changed, where **Close review** takes you back to all branches. Click a commit on the timeline to see its prompts and files.
3. **Check the evidence.** Open a highlight to see the whole conversation, and pick a file to see what changed in it. "Zoom in to every prompt" shows the prompts between the highlights.

Escape goes up one level, and the arrow keys move through prompts and highlights. "How it works" at the top right, or the `?` key, explains the page and lists what you can ask `/agent-recap` to do, ready to copy. The page itself changes nothing.

### The repo page

It shows the last 30 days by default. Up to 12 branches are drawn: yours and recorded ones first, then the most recently active. The rest are in a searchable list below.

- **Merged:** its work is in the main branch. A squashed branch is only recognised if it was recorded; otherwise it shows as one commit on the main branch.
- **Open:** not merged, with a commit or prompt in the last 7 days.
- **Quiet:** not merged, with nothing for more than 7 days.
- **Deleted:** gone from git with no sign of a merge, but its recording remains.

Branches you never recorded appear too, with their commits but no prompts. It reads only what git already has on your machine and never fetches, so it says when the last fetch was. A summary appears once you have run `/agent-recap` for that branch.

### Sharing with teammates

Nothing is shared unless you ask. When you ask `/agent-recap` to share a branch, it shows you exactly what the file would hold, and writes `.agent-recap/<branch>.json` in your repo only after you agree. You review it, commit it and push it yourself. Teammates who have agent-recap then see your summary and highlights beside the commits in their own clone, even after a rebase or squash.

- **Not in the file:** the design, so the non-functional requirements, key decisions, architecture, modules and interfaces stay on your machine.
- **In the file:** the summary, intent, highlights with their reasons, dates, the names of committed files, prompt and test counts, and short fingerprints of some committed lines, used to find the commits.
- **Not in the file:** prompts, replies, code changes, and the names of files that were never committed. You can add an excerpt of a prompt or reply, one at a time.
- **Check it first:** the file is as public as your repo, and an agent wrote the summary, so it may mention something you'd rather keep private, or work you never committed. The fingerprints can also confirm a guess about a line, so push the branch's commits before or together with the file. Known key patterns are hidden, but that is a safety net, not a guarantee.
- **Taking it back:** delete the file and commit that. What was already pushed stays in git's history.

### How the summary gets written

When the branch has prompts that aren't written up yet, `/agent-recap` starts a helper agent before opening the page. With nothing new, the page opens straight away.

- **What it reads:** the branch's prompts and replies, shortened, with facts such as files changed and test counts. It can look up a full prompt, reply or code change when it needs to.
- **Where that goes:** to the model, through your own Claude Code, so your prompts and replies are **sent to the model again**. Nothing else receives them.
- **What it costs:** in trials on branches of 2 to 39 prompts, a run took 15 seconds to a minute and used roughly 40,000 to 370,000 tokens, most of them cheap re-reads from cache. With Sonnet that is about $0.05 to $0.32 at API prices, or part of your plan's usage. Longer branches cost more, and later updates cost less because only new prompts are read in detail.
- **How far to trust it:** an agent wrote it, so it can be wrong. Every highlight and intent item links to the prompts it came from. The program checks that those prompts exist, not that the text is right.
- **Your changes win:** a title or summary you had changed, and a highlight you pinned, are never overwritten. A summary you changed therefore stays as it is while the branch moves on, until you ask to release it.

If the helper fails, the page still opens, with commit titles in place of the summary.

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
| `open` | Builds and opens the page. Takes `--branch NAME`, `--overview` for the whole repo, `--port N` and `--no-browser` |
| `build` | Writes the page data and prints where it is |
| `brief` | Prepares what the helper reads. Takes `--branch NAME`, and `--again` to start over |
| `look P12` | Prints a prompt, its reply and its changes in full |
| `save` | Checks and stores the helper's text |
| `change` | Lists the highlights, or renames, rewords or pins one |
| `recover` | Copies in past sessions from Claude Code's transcripts |
| `share` | Shows what a file for teammates would hold. It prints a code; `share --yes CODE` writes exactly that. Takes `--branch NAME`, `--without ID` and `--excerpt 'P12: words'` |
| `delete --branch NAME` | Deletes what was recorded on a branch |
| `delete --all` | Deletes everything recorded for this repo, and turns it off |
| `off` | Stops recording this repo and keeps its recordings |

### Documents and tickets

A branch's page lists its PRD, ADRs, technical spec and Jira tickets. It finds documents by their file or folder name, such as `docs/prd/`, `docs/adr/`, `docs/decisions/`, `specs/` or `tech-spec.md`, if the branch changed them or a prompt or commit names their path. They link to GitHub or GitLab once pushed. Tickets come from the branch's name, commit messages and prompts, such as `SHOP-12`. If the page can't tell where your Jira is, say so once in the repo:

```bash
git config agent-recap.jira https://your-company.atlassian.net
```

---

## What is stored, and where

Everything is in `~/.agent-recap/`, in one folder per repo, shared by that repo's worktrees. It stays there until you delete it.

- **Your prompts and the agent's final replies**, in plain, unencrypted files. Only your user account can read them, but so can any program you run, and any backup of your home folder.
- **The code changes each prompt made**, including work you never committed.
- **Facts about each prompt**, such as times, branch, tools and skills used, test counts, model and tokens.
- **The written summary, design, intent and highlights**, and the shortened text the helper read.

Large files, binary files and files that look like secrets, such as `.env`, are recorded by name only. Files git ignores are skipped.

**Hiding keys is a safety net only.** Text matching known key formats, such as GitHub or AWS keys, is replaced with `[hidden]` before it is saved. Passwords, unusual keys and private business details are not caught. If a repo's conversations are too sensitive to keep in plain files, don't turn it on.

The page is served on `127.0.0.1`, so other machines can't open it. The program itself sends nothing anywhere, and only ever reads from git. The helper that writes the summary does send recorded text to the model, as described above.

---

## Limits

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
├── writer.md    what the helper that writes the summary follows
├── recap/       the program: recorder, storage, page data, server
├── page/        the built page, checked in
└── web_ui/      the page's source (see its README)
hooks/hooks.json the plugin's hooks
tests/           the program's tests
```

Only changing the page needs Node. [CONTRIBUTING.md](CONTRIBUTING.md) has the setup, the tests and what to keep in mind, and [CHANGELOG.md](CHANGELOG.md) what changed. Please report security problems privately, as [SECURITY.md](SECURITY.md) says.

---

## License

MIT. See [LICENSE](LICENSE). The built page includes other open source libraries, whose licenses are in [THIRD-PARTY-LICENSES.md](skills/agent-recap/page/THIRD-PARTY-LICENSES.md).
