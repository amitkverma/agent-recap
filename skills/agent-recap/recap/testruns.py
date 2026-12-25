"""Test results read from what a command printed.

Never from its success flag: `pytest | tail` succeeds when tests fail.
"""

import re

from store import hide_secrets


def read(command, output):
    """{"command", "passed", "failed"}, or None if this ran no tests or printed no counts."""
    if not isinstance(command, str) or not _runs_tests(command):
        return None
    counts = _counts(command, output or "")
    return counts and {"command": hide_secrets(command)[:500], "passed": counts[0], "failed": counts[1]}


# One piece of a shell command: a separator, a comment, or a word with its quotes.
_PIECE = re.compile(r"""(?P<end>[;|&()\n]+)|(?P<comment>\#[^\n]*)|[ \t\r]+"""
                    r"""|(?P<word>(?:\\.|'[^']*'|"(?:\\.|[^"\\])*"|[^\s;|&()'"\\])+)|.""", re.S)
_HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*['\"]?([A-Za-z_]\w*)")
_BEFORE = {"sudo", "time", "command", "exec", "npx", "bunx", "env", "nice", "xvfb-run",
           "!", "{", "if", "then", "else", "do", "while", "until"}
_BEFORE_PAIRS = {("uv", "run"), ("poetry", "run"), ("pipenv", "run"), ("pdm", "run"), ("hatch", "run"),
                 ("rye", "run"), ("bundle", "exec"), ("coverage", "run"), ("pnpm", "exec"), ("yarn", "exec"),
                 ("npm", "exec"), ("pnpm", "dlx")}
_RUNNERS = {"pytest", "py.test", "jest", "vitest", "tox", "nox", "mocha", "rspec"}


def _without_heredocs(command):
    """`command` without files written inline: their text is not a command."""
    lines = command.replace("\\\n", " ").split("\n")
    last = {line.strip(): number for number, line in enumerate(lines)}
    kept, waiting = [], []
    for number, line in enumerate(lines):
        if waiting:
            if line.strip() == waiting[0]:
                waiting.pop(0)
            continue
        kept.append(line)
        waiting = [word for word in _HEREDOC.findall(line) if last.get(word, -1) > number]
    return "\n".join(kept)


_REDIRECT = re.compile(r"\s*(?:&|\d*)>{1,2}\s*(?:&\s*\d|[^\s;|&()]+)")


def same_command(command):
    """`command` without a leading `cd`, redirects and what its output is piped to, so
    that two runs of one command are equal however they were shown."""
    parts, words = [], []       # commands and the marks between them, in turn
    for piece in [*_PIECE.finditer(_REDIRECT.sub("", command)), None]:
        if piece and piece.lastgroup == "word":
            words.append(piece.group())
        elif piece is None or piece.lastgroup == "end":
            mark = piece.group().strip("()\n") or ";" if piece else ""
            if words and not (words[0] == "cd" and not parts):
                parts += [" ".join(words), mark]
            if mark == "|" and _runs_tests(" ".join(parts[:-1])):
                break
            words = []
    return " ".join(parts[:-1])


def _runs_tests(command):
    """Whether any part of a shell command starts a test runner, as opposed to
    mentioning one in an argument."""
    words = []
    for piece in _PIECE.finditer(_without_heredocs(command)):
        if piece.lastgroup == "word":
            words.append(re.sub(r"['\"\\]", "", piece.group()))
        elif piece.lastgroup == "end":
            if _starts_tests(words):
                return True
            words = []
    return _starts_tests(words)


def _starts_tests(words):
    at = 0
    while at < len(words):
        word = words[at]
        if tuple(words[at:at + 2]) in _BEFORE_PAIRS:
            at += 2
        elif word == "timeout":
            at += 1
            while at < len(words) and (words[at][:1] == "-" or words[at][:1].isdigit()):
                at += 1
        elif word in _BEFORE or word[:1] == "-" or re.match(r"\w+=", word):
            at += 1
        else:
            break
    if at == len(words):
        return False
    program, rest = words[at].rpartition("/")[2], words[at + 1:]
    plain = [word for word in rest if word[:1] != "-"]
    first = plain[0] if plain else ""
    if program in _RUNNERS:
        return True
    if re.fullmatch(r"python[\d.]*", program):
        if "-m" in rest and rest[rest.index("-m") + 1:][:1] in (["pytest"], ["unittest"]):
            return True
        return first.endswith(("test.py", "tests.py", "manage.py")) or \
            re.fullmatch(r"test_\w+\.py", first.rpartition("/")[2]) is not None
    if program == "node":
        return "--test" in rest
    if program in ("go", "flutter", "dart", "playwright"):
        return first == "test"
    if program == "cargo":
        return next((word for word in plain if word[:1] != "+"), "") in ("test", "nextest")
    if program in ("make", "just", "task"):
        return "test" in first or "check" in first
    if program in ("npm", "pnpm", "yarn", "bun"):
        script = next((word for word in plain if word != "run"), "")
        return script in ("t", "tst", *_RUNNERS) or "test" in script
    return False


def _sum(pattern, text):
    return sum(int(n) for n in re.findall(pattern, text, re.M))


def _counts(command, output):
    """(passed, failed) as printed by the test runner, or None if it printed neither."""
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", output).replace("\r\n", "\n").replace("\r", "\n")
    passed = failed = 0
    found = False

    # pytest: "== 1 failed, 2 passed, 1 error in 0.1s ==". Playwright: "2 passed (3s)".
    for line in re.findall(r"^[= ]*(\d+ (?:failed|passed|errors?|skipped|xfailed|xpassed|deselected|warnings?|"
                           r"rerun|flaky)\b.*)$", text, re.M):
        if re.search(r"\b\d+ (?:failed|passed|errors?)\b", line):
            found = True
            passed += _sum(r"\b(\d+) passed\b", line)
            failed += _sum(r"\b(\d+) (?:failed|errors?)\b", line)

    # unittest: "Ran 5 tests in 0.1s", then "OK" or "FAILED (failures=1, errors=1)"
    ran = 0
    for line in re.findall(r"^(?:Ran \d+ tests? in .*|OK(?: \(.*\))?|FAILED \(.*\))$", text, re.M):
        if line.startswith("Ran"):
            ran = int(line.split()[1])
            continue
        bad = _sum(r"(?:\bfailures|errors|unexpected successes)=(\d+)", line)
        if ran or bad:
            found = True
            failed += bad
            passed += max(0, ran - bad - _sum(r"(?:skipped|expected failures)=(\d+)", line))
        ran = 0

    # jest: "Tests: 1 failed, 2 passed, 3 total". vitest: "Tests  1 failed | 2 passed (3)"
    for line in re.findall(r"^[ \t]*Tests:?[ \t]+(\d+ .*)$", text, re.M):
        found = True
        passed += _sum(r"\b(\d+) passed\b", line)
        failed += _sum(r"\b(\d+) failed\b", line)

    # node --test: "# pass 2" and "# fail 1", or the same after an "i" sign
    if re.search(r"^(?:#|\u2139) (?:pass|fail) \d+$", text, re.M):
        found = True
        passed += _sum(r"^(?:#|\u2139) pass (\d+)$", text)
        failed += _sum(r"^(?:#|\u2139) (?:fail|cancelled) (\d+)$", text)

    # cargo: "test result: FAILED. 3 passed; 1 failed; ..."
    for line in re.findall(r"^test result: .*$", text, re.M):
        found = True
        passed += _sum(r"\b(\d+) passed\b", line)
        failed += _sum(r"\b(\d+) failed\b", line)

    # go: names each test only with -v. Without it, a passing package counts as one.
    packages = re.findall(r"^(ok|FAIL)[ \t]+\S+[ \t]+(?:[\d.]+s|\(cached\)|\[build failed\]|\[setup failed\])(.*)$",
                          text, re.M)
    good = len(re.findall(r"^--- PASS: ", text, re.M))
    bad = len(re.findall(r"^--- FAIL: ", text, re.M))
    if packages or good or bad:
        found = True
        passed += good or sum(state == "ok" and "no tests to run" not in rest for state, rest in packages)
        failed += bad or sum(state == "FAIL" for state, _ in packages)

    # flutter and dart rewrite one "+5 -1: ..." line, so the last is the tally
    if re.search(r"\b(?:flutter|dart)\b", command):
        for good, bad in re.findall(r" \+(\d+)(?: ~\d+)?(?: -(\d+))?: ", text)[-1:]:
            found = True
            passed += int(good)
            failed += int(bad or 0)

    # mocha: "5 passing (8ms)" and "1 failing"
    if re.search(r"^[ \t]*\d+ passing\b", text, re.M):
        found = True
        passed += _sum(r"^[ \t]*(\d+) passing\b", text)
        failed += _sum(r"^[ \t]*(\d+) failing\b", text)

    # rspec: "5 examples, 1 failure"
    for ran, bad in re.findall(r"^(\d+) examples?, (\d+) failures?", text, re.M):
        found = True
        passed += int(ran) - int(bad)
        failed += int(bad)
    return (passed, failed) if found and passed + failed else None


def skill_name(tool, given):
    """The skill a Skill tool call runs, or None. Its arguments are never kept."""
    name = given.get("skill") if tool == "Skill" and isinstance(given, dict) else None
    return name if isinstance(name, str) and re.fullmatch(r"[\w:.-]{1,100}", name) else None
