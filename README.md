# Agent Recap

**A branch recap page — commits, file changes, and the AI session that produced them, on one timeline.**

Run one command at the end of a branch and get a page: the commits in order, and for each one its intent, the files it touched, the diff, and the slice of the Claude Code session that wrote it. It answers the question a `git log` can't — not *what* changed, but *what you asked for*.

```
Branch created ──● ── ● ── ● ── ● ── ●  feature/patient-intake
                 │    │    │    │    └── intent · files · stats · session · diff
                 └────┴────┴────┴─────── each commit, with the prompts behind it
```

---

## Install

**Any agent — the [skills CLI](https://github.com/vercel-labs/skills):**

```bash
npx skills add amitkverma/agent-recap
```

**Claude Code — as a plugin** (this route wires the session hook up for you):

```
/plugin marketplace add amitkverma/agent-recap
/plugin install agent-recap@amit-agent-recap
```

**Local development:**

```bash
git clone https://github.com/amitkverma/agent-recap.git
claude --plugin-dir /path/to/agent-recap
```

---

## Set up the hook — required

The recap reads two sources: git, which every repo already has, and a **per-branch session log**, which only exists if a hook records it. Installing the skill does not install the hook, because a skill cannot ask to be run on every turn.

If you installed via `npx skills add`, wire it up once per repo:

```bash
cd your-repo
python3 ~/.claude/skills/agent-recap/scripts/install_hooks.py
```

It does three things, all idempotent and all safe to re-run:

| | |
|---|---|
| `.claude/hooks/session-log.py` | the recorder, copied from the skill |
| `.claude/settings.json` | eight hook entries merged in, your existing hooks kept |
| `.gitignore` | `.claude/session-logs/` excluded — a log holds the prompt and response text of every turn, and plenty of repos commit their `.claude/` directory |

Pass `--check` to see what it would do first. Restart Claude Code afterwards.

If you installed as a Claude Code plugin, the hooks wire themselves via `hooks/hooks.json` — but still run the script once with `--check`, since only it can add the `.gitignore` rule.

Either way the log only fills from the **next** session onward. There is nothing to recap on a branch that predates the hook.

---

## Use it

```
/agent-recap
```

The skill is invoke-only (`disable-model-invocation: true`) — it won't fire on its own. It resolves the branch, builds `web_ui/data.json`, serves the folder over HTTP and opens it.

Want to see the page before you've recorded anything? The sample needs no repo behind it:

```bash
python3 -m http.server 8080 -d ~/.claude/skills/agent-recap/web_ui
open 'http://localhost:8080/?data=sample-data.json'
```

---

## What's in here

```
skills/agent-recap/
├── SKILL.md                        the workflow the agent follows
├── hooks/session-log.py            the recorder (installed into your repo)
├── scripts/
│   ├── install_hooks.py            wires the hook into a repo, idempotent
│   ├── branch_commit_report.py     branch → <slug>-commits.json
│   └── build_ui_data.py            commits + session log → data.json
└── web_ui/
    ├── index.html                  the page and its renderer
    ├── styles.css                  built Tailwind output
    ├── sample-data.json            a demo branch, no repo required
    └── README.md                   the data format, key by key
```

`web_ui/README.md` documents the JSON the page consumes — ten top-level keys, all optional. You can hand-write one and skip the scripts entirely.

---

## Notes

**`data.json` is never committed.** It holds one branch's real commit messages, diffs and session transcript. It is gitignored here and should stay that way in your repo too.

**`styles.css` is generated.** The Tailwind source isn't distributed with the skill. Override in `index.html` rather than editing it.

**Python 3.9+, no dependencies.** Every script uses the standard library and `git`.

---

## License

MIT — see [LICENSE](LICENSE).
