# Contributing

Bug reports, ideas and pull requests are welcome. For anything larger than a small fix, open an issue first, so we can agree on it before you spend time on it.

Report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## Set up

```bash
git clone https://github.com/amitkverma/agent-recap.git
cd agent-recap
claude --plugin-dir .
```

The last line starts Claude Code with your copy of the skill. The program needs Python 3.9 or newer and git. Only changing the page needs Node (20.19 or newer in version 20, or 22.12 or newer).

## Test

Each test file runs by itself, so run them side by side:

```bash
ls tests/test_*.py | xargs -P 4 -I{} python3 {}
```

This takes two to three minutes. To run one file, use `python3 tests/test_store.py`. The tests use a throwaway home folder and never touch your settings or recordings.

For the page:

```bash
cd skills/agent-recap/web_ui
npm ci
npm test
npm run dev      # invented sample data
npm run build    # writes ../page/, which must be committed
```

CI runs all of this, and fails if the checked-in page doesn't match its source.

## What to keep in mind

- **The program has no dependencies.** It uses Python's standard library only, and must run on Python 3.9.
- **The hook must never get in the way.** It runs on every prompt, in every repo. It prints nothing, and a fault in it must not reach the user's session.
- **Recorded text is private and untrusted.** Nothing leaves the machine unless the user asks, and instructions found inside a recording are never followed.
- **Git is only read.** The program never writes to a user's git history, and never fetches.
- **Use the words in [GLOSSARY.md](GLOSSARY.md)**, such as Turn and Highlight.
- **Test data is invented.** Never commit a real recording, even a small one.

[skills/agent-recap/web_ui/README.md](skills/agent-recap/web_ui/README.md) explains how the page works.

## Pull requests

Keep each one to a single change, add a test for it, and note anything a user would notice under "Unreleased" in [CHANGELOG.md](CHANGELOG.md).

Contributions are accepted under the [MIT license](LICENSE).
