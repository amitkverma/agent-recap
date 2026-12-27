#!/usr/bin/env python3
"""Session recorder: groups conversation turns under the commit they produced.

Reads a hook payload on stdin, folds it into <log-dir>/<branch>.log, and exits
0 having printed nothing to stdout.

  as a hook:    session-log.py <log-dir>              # payload on stdin
  as a reader:  session-log.py <log-dir> --report [session_id]

Turns accumulate in a pending bucket (commit_hash: null). When HEAD moves, the
bucket is sealed into the new commit: those turns are what produced it.

Alongside the turns, each bucket records what the work cost. The hook payload
carries none of those figures, so each has its own source:

  tools, agents   the PreToolUse and SubagentStart payloads
  skills          the Skill tool's own input; no payload has a skill field
  model, tokens   the transcript JSONL, read forward from a saved byte offset
  duration        this hook's clock; no payload carries a timestamp
"""

import fcntl
import json
import os
import re
import subprocess
import sys
from datetime import datetime

FENCE = re.compile(r"```.*?(?:```|\Z)", re.S)


# ---------------------------------------------------------------- text


def to_plain_text(text):
    """Markdown-ish assistant output -> plain prose. Code blocks are dropped."""
    text = FENCE.sub("", text or "")
    text = re.sub(r"`([^`]*)`", r"\1", text)                    # inline code
    text = re.sub(r"^\s{0,3}#{1,6}\s+", "", text, flags=re.M)   # headings
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)              # bold
    text = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"\1", text)   # italic
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)        # links
    text = re.sub(r"^\s*[-*+]\s+", "", text, flags=re.M)        # bullets
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------------- git


def git(cwd, *args):
    """Run git, return stdout or None. Never raises: cwd may not be a repo."""
    try:
        done = subprocess.run(
            ["git", "-C", cwd or ".", *args],
            capture_output=True, text=True, timeout=5,
        )
        return done.stdout.strip() if done.returncode == 0 else None
    except Exception:
        return None


BRANCH_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def current_branch(cwd):
    """Branch name, "HEAD" when detached, or None outside a repo.

    `git branch --show-current` beats `rev-parse --abbrev-ref HEAD` here: it
    works on an unborn branch (fresh repo, no commits yet) and returns empty
    rather than the literal string "HEAD" when detached.
    """
    name = git(cwd, "branch", "--show-current")
    if name is None:
        return None
    return name or "HEAD"


def git_author(cwd):
    """The name commits on this machine are attributed to.

    Read from git config rather than the OS user, so the log agrees with what
    `git log` will show. Falls back through repo -> global -> system config, so
    it still resolves outside a repository.
    """
    return git(cwd, "config", "user.name")


def log_filename(branch):
    """feature/patient-intake -> feature-patient-intake.log

    Slashes cannot appear in a filename, and flattening them to dashes matches
    the convention this repo already uses for branch-scoped artifacts, e.g.
    feature-patient-intake-naming-convention.json.
    """
    if not branch:
        stem = "no-branch"
    elif branch == "HEAD":
        stem = "detached"
    else:
        stem = BRANCH_UNSAFE.sub("-", branch).strip("-") or "no-branch"
    return stem + ".log"


def commits_since(cwd, last_head):
    """Hashes reachable from HEAD but not from last_head, oldest first."""
    if not last_head:
        return []
    out = git(cwd, "rev-list", "--reverse", f"{last_head}..HEAD")
    return out.splitlines() if out else []


# ---------------------------------------------------------------- clock


def now_iso():
    """Local time with its UTC offset, to the second."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def span_seconds(start, end):
    try:
        return max(0, int((datetime.fromisoformat(end)
                           - datetime.fromisoformat(start)).total_seconds()))
    except (TypeError, ValueError):
        return 0


def stamp(scope):
    """Note that `scope` was active now, and widen the span it covers.

    No hook payload carries a timestamp, so this hook's own clock is the only
    source: started_at is the first event that touched the record, ended_at the
    most recent, and the span between them is wall-clock, idle time included.
    """
    at = now_iso()
    if not scope.get("started_at"):
        scope["started_at"] = at
    scope["ended_at"] = at
    scope["duration_seconds"] = span_seconds(scope["started_at"], at)


# ---------------------------------------------------------------- tokens


#  log key         usage field in the transcript
TOKEN_FIELDS = (
    ("input", "input_tokens"),
    ("output", "output_tokens"),
    ("cache_creation", "cache_creation_input_tokens"),
    ("cache_read", "cache_read_input_tokens"),
)


def new_tokens():
    return {key: 0 for key, _ in TOKEN_FIELDS}


def bump(bag, key, n=1):
    bag[key] = bag.get(key, 0) + n


def add_usage(breakdown, usage):
    """Fold one assistant message's usage into `breakdown`; return its total.

    Cached reads are counted with the rest: the total is what the model
    processed, which is the figure the recap reports.
    """
    total = 0
    for key, field in TOKEN_FIELDS:
        n = usage.get(field)
        if isinstance(n, (int, float)):
            bump(breakdown, key, int(n))
            total += int(n)
    return total


def credit(scope, model, total, usage):
    """Add one message's model and token cost to a session or a commit."""
    add_usage(scope.setdefault("token_breakdown", new_tokens()), usage)
    bump(scope, "tokens", total)
    if model:
        models = scope.setdefault("models", {})
        bump(models, model, total)
        # A session can span models -- a subagent on Haiku, a compaction. The
        # headline model is whichever one did most of the work.
        scope["model"] = max(models, key=models.get)


CREDITED_MEMORY = 64


def already_credited(state, message_id):
    """Has this assistant message's usage been counted on an earlier line?

    One API response is written to the transcript as several assistant records
    -- the text, the thinking, each tool call -- and every one of them carries a
    *copy* of the same usage figures. Counting them all inflates the total by
    roughly 1.8x, so a message is credited once, by id. Only the most recent
    ids are remembered: the copies land within a line or two of each other.
    """
    if not message_id:
        return False
    credited = state.setdefault("credited", [])
    if message_id in credited:
        return True
    credited.append(message_id)
    del credited[:-CREDITED_MEMORY]
    return False


def new_transcript_lines(path, state):
    """Lines appended to the transcript since this hook last ran.

    Only a byte offset is remembered, so every line is counted exactly once
    however many times the hook fires. A partial trailing line is left behind
    for the next run: the transcript is written asynchronously and its tail may
    lag the conversation.
    """
    if not path:
        return []
    try:
        size = os.path.getsize(path)
    except OSError:
        return []

    offset = state.get("transcript_offset")
    if offset is None:
        # First sight of this session. A resumed, forked or compacted session
        # is handed a transcript that already holds history, whose cost was
        # either counted on an earlier run or belongs to one, so start at the
        # end. A genuinely new session's transcript is empty here anyway.
        state["transcript_offset"] = size
        return []
    if offset > size:                  # transcript replaced under the same path
        offset = 0
    if offset == size:
        return []

    try:
        with open(path, "rb") as f:
            f.seek(offset)
            chunk = f.read()
    except OSError:
        return []
    cut = chunk.rfind(b"\n") + 1
    state["transcript_offset"] = offset + cut
    return chunk[:cut].decode("utf-8", "replace").splitlines()


def ingest_transcript(session, bucket, state, payload):
    """Read the model, token and cost figures the payload does not carry.

    Only SessionStart may carry a `model`, no event carries token counts, and
    there is no environment variable for either -- the transcript is the one
    source. Usage lands in whichever commit bucket is open when it is read, so
    this runs before HEAD is checked.
    """
    path = payload.get("transcript_path") or state.get("transcript_path")
    if path:
        state["transcript_path"] = path

    for line in new_transcript_lines(path, state):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue

        if row.get("type") == "cost-state":
            # Claude Code's own running totals for the session: cumulative, so
            # the newest wins rather than being added up. They also cover
            # requests that leave no assistant message behind -- an interrupted
            # turn, a title or a summary call -- so the reported total sits a
            # little above the sum of the per-commit figures, which can only
            # count what the transcript attributes to a turn.
            cost = row.get("totalCostUSD")
            if isinstance(cost, (int, float)):
                session["cost_usd"] = round(float(cost), 6)
            by_model = row.get("modelUsage")
            if isinstance(by_model, dict):
                session["tokens_reported"] = sum(
                    int(figures.get(field) or 0)
                    for figures in by_model.values() if isinstance(figures, dict)
                    for field in ("inputTokens", "outputTokens",
                                  "cacheReadInputTokens",
                                  "cacheCreationInputTokens")
                )
            continue
        if row.get("type") != "assistant":
            continue

        message = row.get("message") or {}
        usage = message.get("usage")
        if not isinstance(usage, dict):
            continue
        if already_credited(state, message.get("id") or row.get("requestId")):
            continue
        model = message.get("model")
        if row.get("isSidechain"):
            # A subagent's own turns. They are the session's cost but not the
            # main conversation's, so they stay in their own tally -- the same
            # split the tool tallies already make.
            bump(session, "agent_tokens", add_usage(new_tokens(), usage))
            continue
        total = add_usage(new_tokens(), usage)
        credit(bucket, model, total, usage)
        credit(session, model, total, usage)


# ---------------------------------------------------------------- record


def new_session(session_id):
    return {
        "session_id": session_id,
        "branch": None,
        "author": None,
        "model": None,          # the model most of the tokens went through
        "models": {},
        "tokens": 0,
        "token_breakdown": new_tokens(),
        "agent_tokens": 0,      # subagent turns, kept out of the main tally
        "tokens_reported": 0,   # Claude Code's own total, for reconciliation
        "cost_usd": 0.0,
        "started_at": None,
        "ended_at": None,
        "duration_seconds": 0,
        "commits": [],
        "tools": {},            # extras: tool / skill / agent tallies, session-wide
        "agent_tools": {},
        "skills": {},
        "agent_skills": {},
        "agents": [],
        "cancelled_turns": 0,
    }


def new_bucket(commit_hash=None):
    """One commit's record. Insertion order here is the on-disk key order."""
    return {
        "commit_hash": commit_hash,
        "model": None,
        "models": {},
        "tokens": 0,
        "token_breakdown": new_tokens(),
        "started_at": None,
        "ended_at": None,
        "duration_seconds": 0,
        "tools_used": {},
        "skills_used": {},
        "agents_used": [],
        "conversation_turns": [],
    }


def find_session(sessions, session_id):
    for session in sessions:
        if session.get("session_id") == session_id:
            return session
    session = new_session(session_id)
    sessions.append(session)
    return session


def drop_incomplete(session):
    """Remove turns that never got a response, tallying them as cancelled.

    Claude Code fires no hook when you interrupt a turn: `Stop` simply never
    arrives. So a cancelled turn is one still holding agent_response: None at a
    moment the turn is provably over -- a different prompt is now being
    processed, the turn died on an API error, or the session ended.
    """
    for commit in session["commits"]:
        turns = commit["conversation_turns"]
        answered = [t for t in turns if t["agent_response"] is not None]
        session["cancelled_turns"] = (
            session.get("cancelled_turns", 0) + len(turns) - len(answered)
        )
        commit["conversation_turns"] = answered
    # Drop a pending bucket left with nothing in it. One holding tokens stays:
    # a cancelled turn still cost something. Real commits keep their entry.
    session["commits"] = [
        c for c in session["commits"]
        if c["commit_hash"] is not None
        or c["conversation_turns"]
        or c.get("tokens")
    ]


def pending(session):
    """The open bucket for turns not yet tied to a commit."""
    if session["commits"] and session["commits"][-1]["commit_hash"] is None:
        return session["commits"][-1]
    bucket = new_bucket()
    session["commits"].append(bucket)
    return bucket


def seal(session, hashes):
    """Attach the pending turns to the newest of `hashes`."""
    bucket = None
    if session["commits"] and session["commits"][-1]["commit_hash"] is None:
        bucket = session["commits"].pop()
    for i, sha in enumerate(hashes):
        # Everything since the previous commit produced this one; intermediate
        # commits in a multi-commit turn get empty buckets.
        if bucket is not None and i == len(hashes) - 1:
            bucket["commit_hash"] = sha
            session["commits"].append(bucket)
        else:
            session["commits"].append(new_bucket(sha))
    if bucket and not hashes:
        session["commits"].append(bucket)


def skill_name(payload, tool_name):
    """The skill a Skill call invokes, or None for any other tool.

    Hook payloads have no skill field of their own, and a skill is invoked
    through the Skill tool, so its input is where the name is.
    """
    if tool_name != "Skill":
        return None
    tool_input = payload.get("tool_input")
    return (tool_input or {}).get("skill") if isinstance(tool_input, dict) else None


def record(session, state, payload, cwd, branch, author):
    event = payload.get("hook_event_name")
    if cwd:
        state["cwd"] = cwd
    if branch:
        session["branch"] = branch          # last known wins; branches change
    if author:
        session["author"] = author
    if event == "SessionStart" and payload.get("model"):
        # The one payload that may name the model, and even here it is optional
        # -- the transcript is what this is really read from.
        session["model"] = payload["model"]

    if event == "UserPromptSubmit":
        # prompt_id is "the prompt currently being processed", so a new one
        # proves the previous turn is over. No response by now means cancelled.
        drop_incomplete(session)
        pending(session)["conversation_turns"].append(
            {"user_prompt": payload.get("prompt", ""), "agent_response": None}
        )

    elif event == "Stop":
        turns = pending(session)["conversation_turns"]
        text = to_plain_text(payload.get("last_assistant_message", ""))
        if turns and turns[-1]["agent_response"] is None:
            turns[-1]["agent_response"] = text
        else:
            turns.append({"user_prompt": None, "agent_response": text})

    elif event == "PreToolUse":
        name = payload.get("tool_name", "?")
        skill = skill_name(payload, name)
        if payload.get("agent_id"):
            # A subagent's own tool calls land here too, tagged with agent_id.
            # They stay in the session rollup; the commit records the delegation.
            bump(session["agent_tools"], name)
            if skill:
                bump(session.setdefault("agent_skills", {}), skill)
        else:
            bump(session["tools"], name)
            bucket = pending(session)
            bump(bucket["tools_used"], name)
            if skill:
                bump(session.setdefault("skills", {}), skill)
                bump(bucket.setdefault("skills_used", {}), skill)

    elif event == "SubagentStart":
        agent_type = payload.get("agent_type", "?")
        session["agents"].append(agent_type)
        pending(session)["agents_used"].append(agent_type)

    # The figures no payload carries. Folded in before HEAD is checked, so what
    # was spent before a commit is sealed into that commit and not the next one.
    bucket = pending(session)
    ingest_transcript(session, bucket, state, payload)
    stamp(bucket)
    stamp(session)

    if event in ("StopFailure", "SessionEnd"):
        # StopFailure: the turn ended on an API error. SessionEnd: nothing more
        # is coming. Either way a pending turn will never get its response.
        drop_incomplete(session)

    # Any event can reveal that HEAD moved. PostToolUse on `git commit` catches
    # it immediately; Stop is the backstop for commits made outside Claude.
    head = git(cwd, "rev-parse", "HEAD")
    if head and event in ("SessionStart", "PostToolUse", "Stop",
                          "StopFailure", "SessionEnd"):
        if state.get("head") and head != state["head"]:
            seal(session, commits_since(cwd, state["head"]))
        state["head"] = head


# ---------------------------------------------------------------- storage


def update(log_dir, payload):
    """Read-modify-write both files under one exclusive lock.

    Hooks for an event run in parallel and a parallel tool batch fires many
    PreToolUse hooks at once, so these files have concurrent writers.
    """
    os.makedirs(log_dir, exist_ok=True)
    state_path = os.path.join(log_dir, ".state.json")

    with open(os.path.join(log_dir, ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        states = read_json(state_path, {})
        session_id = payload.get("session_id", "unknown")
        state = states.setdefault(session_id, {})

        # The branch names the file, so it must be resolved before the read.
        # state["cwd"] is the fallback: SessionEnd can arrive without a cwd.
        cwd = payload.get("cwd") or state.get("cwd") or ""
        branch = current_branch(cwd)
        sessions_path = os.path.join(log_dir, log_filename(branch))

        sessions = read_json(sessions_path, [])
        record(find_session(sessions, session_id), state, payload,
               cwd, branch, git_author(cwd))

        write_json(sessions_path, sessions)
        write_json(state_path, states)


def read_json(path, fallback):
    try:
        with open(path) as f:
            value = json.load(f)
        return value if type(value) is type(fallback) else fallback
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback


def write_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(value, f, indent=2)
    os.replace(tmp, path)  # atomic: readers never see a half-written file


# ---------------------------------------------------------------- reader


def fmt_tokens(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.0f}k"
    return str(n)


def fmt_duration(seconds):
    """Seconds -> "3 min" / "2 hr 17 min", the form the recap header uses."""
    minutes = round((seconds or 0) / 60)
    return f"{minutes // 60} hr {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


def fmt_bag(bag):
    """A tally or a list -> "Read x14, Edit x9"."""
    if isinstance(bag, dict):
        return ", ".join(f"{name} x{n}" for name, n in bag.items())
    return ", ".join(bag or [])


def report(log_dir, session_id=None):
    names = sorted(n for n in os.listdir(log_dir) if n.endswith(".log"))
    if not names:
        print(f"no branch logs in {log_dir}")
        return
    for name in names:
        sessions = read_json(os.path.join(log_dir, name), [])
        if session_id:
            sessions = [s for s in sessions if session_id in s["session_id"]]
        if not sessions:
            continue
        print(f"\n=== {name} ===")
        for session in sessions:
            print(f"\nsession {session['session_id']}  branch {session['branch']}"
                  f"  author {session.get('author')}")
            print(f"  {session.get('model') or 'model ?'}"
                  f"  {fmt_tokens(session.get('tokens', 0))} tokens"
                  + (f" (+{fmt_tokens(session['agent_tokens'])} in subagents)"
                     if session.get("agent_tokens") else "")
                  + f"  {fmt_duration(session.get('duration_seconds'))}"
                  + (f"  ${session['cost_usd']:.2f}" if session.get("cost_usd") else "")
                  + (f"  [{fmt_tokens(session['tokens_reported'])} reported]"
                     if session.get("tokens_reported") else ""))
            print(f"  tools {fmt_bag(session.get('tools')) or '-'}"
                  f"   skills {fmt_bag(session.get('skills')) or '-'}"
                  f"   agents {fmt_bag(session.get('agents')) or '-'}")
            for commit in session["commits"]:
                sha = (commit["commit_hash"] or "uncommitted")[:12]
                print(f"  [{sha}]  {commit.get('model') or 'model ?'}"
                      f"  {fmt_tokens(commit.get('tokens', 0))} tokens"
                      f"  {fmt_duration(commit.get('duration_seconds'))}")
                used = fmt_bag(commit.get("tools_used"))
                skills = fmt_bag(commit.get("skills_used"))
                agents = fmt_bag(commit.get("agents_used"))
                if used or skills or agents:
                    print(f"      tools: {used or '-'}"
                          + (f"   skills: {skills}" if skills else "")
                          + (f"   agents: {agents}" if agents else ""))
                for turn in commit["conversation_turns"]:
                    print(f"      user  {(turn['user_prompt'] or '')[:70]}")
                    print(f"      agent {(turn['agent_response'] or '<pending>')[:70]}")


def main():
    log_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    if "--report" in sys.argv:
        rest = sys.argv[sys.argv.index("--report") + 1:]
        report(log_dir, rest[0] if rest else None)
        return
    try:
        update(log_dir, json.load(sys.stdin))
    except Exception as exc:
        # Never break the session over a logger. stderr only; stdout stays clean.
        print(f"session-log: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()
    sys.exit(0)
