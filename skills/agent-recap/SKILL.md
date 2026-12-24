---
name: agent-recap
description: Launches the recap UI for the current branch — its commits, file changes and session prompts.
license: MIT
disable-model-invocation: true
---

# Agent recap

Builds one JSON describing the current branch and serves it as the recap page in `web_ui/`: a branch header and a commit timeline, where each commit carries its own intent, files, stats, session excerpt and diff.

Two directories matter and they are rarely the same one, so hold both:

- **`$SKILL_DIR`** — where this skill is installed. It is the directory holding the SKILL.md you are reading; you were given that path when the skill loaded. Every script and the `web_ui/` folder live under it.
- **`$REPO_ROOT`** — `git rev-parse --show-toplevel`. The reports, the session log and every relative path below are rooted here, and every command runs from here.

Do not assume `$SKILL_DIR` sits inside `$REPO_ROOT`. Installed globally it lives under `~/.claude/skills/`, and each agent has its own directory; only a project-scoped install puts it in the repo.

The **slug** is the branch with unsafe characters flattened to dashes — `feature/patient-intake` becomes `feature-patient-intake`. It names the session log and every report in the run, so resolve it in step 1 and reuse it.

## 1. Resolve the branch

```bash
git branch --show-current
```

Empty output is a detached HEAD: stop and say so, because the log and both reports are branch-named.

Done when you hold the branch and its slug.

## 2. Find the session log

`$REPO_ROOT/.claude/session-logs/<slug>.log` — a `.log` extension holding a JSON array, one entry per session, appended by the `session-log.py` hook.

The transcript and the prompt and response counts all come from it, so a missing file stops the run. Which of two things is missing decides what you tell the user:

- **No `.claude/session-logs/` directory, or no hook in `.claude/settings.json`.** The hook was never installed in this repo. Offer to run it, and stop — the log only fills from the next session onward, so there is nothing to recap yet:

  ```bash
  python3 "$SKILL_DIR/scripts/install_hooks.py"
  ```

- **The directory exists but holds no `<slug>.log`.** The hook is installed and no session was recorded on this branch. Say so and stop.

Done when that path exists.

## 3. Report the commits

```bash
python3 "$SKILL_DIR/scripts/branch_commit_report.py" <branch> --base main
```

Writes `<slug>-commits.json` to `$REPO_ROOT`. On `main` itself, drop `--base main`: a branch compared against itself yields no commits, and step 4 fails on an empty report.

Done when the report holds at least one commit.

## 4. Build the UI data

```bash
python3 "$SKILL_DIR/scripts/build_ui_data.py" \
  --branch <branch> \
  --sessions .claude/session-logs/<slug>.log \
  --commits <slug>-commits.json \
  -o "$SKILL_DIR/web_ui/public/data.json"
```

Pass all four. `--branch` otherwise defaults to one fixture branch, `--sessions` defaults to a `<slug>-claude-sessions.json` name the hook never writes, and `web_ui/public/data.json` is copied to the built app as the one file it fetches without a query string.

Everything about a commit lives on its own timeline entry — `intent`, `files`, `stats`, `session`, `transcript` and `diff` — so the page can swap panels as the rail moves. Only `branch`, `status`, `summary`, `repo`, `updated` and the whole-branch `session` sit at the top level.

An entry's `session` holds `duration` — the gap since the previous commit — and `tools`, the tool calls the session log recorded against that commit under `tools_used`, busiest tool first. Either half is dropped when the reports cannot supply it: the oldest commit has no previous commit to measure from, and a log written without `tools_used` yields no `tools`.

`--base` (default `main`) dates the leading "Branch created" entry off the merge base. Where git cannot name that commit, the entry is dropped and the oldest commit carries the seed tone instead.

Two things the builder cannot read off a diff:

- `summary` comes out `""`, which leaves the page's lede blank. Write one sentence into `web_ui/public/data.json` yourself: what this branch set out to do.
- Each entry's `intent` is derived from that commit's message body, one entry per paragraph or bullet, with `ref` set to a file the block names. A commit with no message body gets no intent; edit or add entries of `{"text": "...", "ref": "..."}` where the derivation is thin, using either a path from that entry's `files` or `session #N`.

Turns recorded against no commit are left out, and the builder says how many on stderr.

Done when `web_ui/public/data.json` parses and `summary` carries a sentence.

## 5. Build, serve and open

Install the pinned frontend dependencies, build the Astryx app, then serve its static output:

```bash
npm install --prefix "$SKILL_DIR/web_ui"
npm run build --prefix "$SKILL_DIR/web_ui"
python3 -m http.server 8080 -d "$SKILL_DIR/web_ui/dist"
```

Run the server in the background, poll `http://localhost:8080/` until both `/` and `/data.json` answer, then `open` the root URL. Take the next free port if 8080 is busy, and report the URL you actually served.

Done when the page and data return 200 and the browser is open.

## The UI folder

`web_ui/` is a React 19 + Vite application built with the Astryx Design System. `src/` holds the UI and data derivation, while `public/` holds files copied to the built app root. `public/data.json` is generated for the current branch, and `?data=other.json` selects another file from `public/`. `public/sample-data.json` ships with the skill and needs no repo behind it, so `?data=sample-data.json` works before step 4 has run.

Run `npm run doctor --prefix "$SKILL_DIR/web_ui"` after dependency or theme changes, and keep styling within Astryx components and design tokens.
