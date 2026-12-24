---
name: agent-recap
description: Opens a local page for the current branch showing its commits and the prompts, replies and code changes behind them. Also turns recording on or off for a repo and deletes recordings. Use when the user runs /agent-recap.
license: MIT
disable-model-invocation: true
---

# Agent recap

One program does all the work. Run it from anywhere inside the user's repo:

```bash
python3 "$SKILL_DIR/recap" <command>
```

`$SKILL_DIR` is the folder holding this file; you were given its path when the skill loaded. It is usually not inside the user's repo.

`/agent-recap` on its own means steps 1 and 2. If the user asked to delete recordings or turn recording off, go straight to that section.

## 1. Check that the repo is on

```bash
python3 "$SKILL_DIR/recap" on
```

This changes nothing. It prints either that the repo is already on, or a list of what turning it on would do.

- **"Nothing to change":** go to step 2.
- **A list:** show it to the user in full and ask whether to go ahead. It names every file that would be edited or deleted. If it says the old hook was edited, point that out.
  - **Yes:** run `python3 "$SKILL_DIR/recap" on --yes`, then tell the user what it printed. This also copies in past sessions that Claude Code still has.
  - **No:** go to step 2. The page still shows the branch's commits, without any prompts that were not recorded.
- **"Stopped":** tell the user the reason. Do not repair a settings file unless they ask.

Never run `on --yes` before the user has seen the list and agreed.

## 2. Open the page

```bash
python3 "$SKILL_DIR/recap" open
```

This keeps running, so start it in the background. It builds the page data, prints `Recap at http://127.0.0.1:<port>/` and opens the browser. Give the user that address, and tell them the page is only reachable while the program runs. If it exits with an error instead, report the message.

- Another branch: add `--branch NAME`.
- No browser on this machine: add `--no-browser`.
- Newer prompts or commits: stop the program you started and run it again. The page does not update itself.

`python3 "$SKILL_DIR/recap" build` writes the page data and prints its path, without opening anything. The program is the only thing that writes that file. Never write or edit it by hand, even to fill in something that looks empty.

## Delete recordings

```bash
python3 "$SKILL_DIR/recap" delete --branch NAME
python3 "$SKILL_DIR/recap" delete --all
```

Deleting can't be undone, so confirm the branch or repo with the user first. `--all` deletes everything recorded for this repo and turns recording off.

Neither touches Claude Code's own transcripts, which stay in `~/.claude/projects/` until Claude Code removes them. agent-recap won't copy a deleted prompt back in. Tell the user this if they are deleting something private.

## Turn recording off

```bash
python3 "$SKILL_DIR/recap" off
```

This keeps what was recorded. When no repo is left on, it also prints how to remove the hook. Pass that on; remove the hook only if the user asks.

## Not available yet

- a written summary, the intent, or highlights of a branch
- a page covering the whole repo
- sharing a recap with teammates

If the user asks for one of these, say it isn't available yet. Do not produce a substitute by editing the page data.
