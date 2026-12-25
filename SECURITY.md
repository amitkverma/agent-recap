# Security

## Report a problem

Please don't open a public issue. Use **Report a vulnerability** on the repo's [Security tab](https://github.com/amitkverma/agent-recap/security), which only the maintainer can see. Say what an attacker could do, and how to reproduce it. Don't include real recordings.

Fixes go into the latest version only.

## What matters most here

Agent Recap keeps prompts, replies and code changes on your machine, so these are the reports that matter most:

- Recorded text reaching another machine, website or user account without being asked for.
- Text in a recording, a git repo or a teammate's shared file that runs as code in the page or the program.
- A shared file holding something its preview didn't show.
- The hook or installer damaging Claude Code's settings, or files outside `~/.agent-recap/`.

## Known limits

These are described in the [README](README.md#what-is-stored-and-where) and are not vulnerabilities in themselves:

- Recordings are plain, unencrypted files. Any program you run can read them.
- Only known key formats are hidden. A new format worth adding is welcome as a normal issue.
- Writing a summary sends recorded text to the model, through your own Claude Code.
