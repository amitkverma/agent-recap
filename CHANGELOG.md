# Changelog

Changes a user would notice, newest first. Versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

- Fixed: with some versions of Python, the hook failed with an error when the folder Claude Code was working in had been deleted. Run `/agent-recap` again in a recorded repo to update the installed hook.
- Added: the licenses of the libraries built into the page.

## 0.2.0

- Sessions are recorded outside the repo, in `~/.agent-recap/`, and prompts are linked to the commits they led to.
- A branch opens with its requirements, design, intent and highlights, written by a helper agent.
- A repo page shows recent branches on a timeline.
- A branch's write-up can be shared with teammates as a file in the repo.
- The page is a new React app, checked in already built.

See "Coming from an earlier version" in the [README](README.md) if you used 0.1.
