#!/usr/bin/env python3
"""Merge a branch's Claude sessions and its commits into one commit-keyed UI JSON.

Reads the two per-branch reports produced by the session and commit tooling
(<branch-slug>-claude-sessions.json and <branch-slug>-commits.json) and writes
the JSON the recap page consumes: a short branch header and a timeline whose
entries are the branch's commits, oldest first.

Everything that describes work hangs off the commit it belongs to. Each
timeline entry carries its own intent, files, stats, session excerpt and
representative diff, so selecting a commit in the page swaps every panel to
that commit. Only branch-level facts — branch, status, summary, repo, updated
and the whole-branch session — stay at the top level.

A session's conversation turns and its tool-call counts reach a commit by the
commit hash they were recorded against, landing in that entry's `transcript`
and its `session.tools`. Work recorded against no commit, or against a commit
the commit report does not cover, is left out and counted on stderr.

Usage:
    python scripts/build_ui_data.py
    python scripts/build_ui_data.py --branch feature/patient-intake
    python scripts/build_ui_data.py --status "in review" --repo acme/web
    python scripts/build_ui_data.py --output - | jq '.timeline[1]'
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

MONTH_ABBREVIATIONS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)
TIMELINE_LABEL_LENGTH = 72
BRANCH_CREATED_LABEL = "Branch created"
SEED_TONE = "seed"
AI_MARK = "ai"
DEFAULT_STATUS = "open"
DEFAULT_BASE_BRANCH = "main"
SESSION_TOOL = "claude_code"
BULLET_PREFIXES = ("- ", "* ", "• ")
TRAILER_PATTERN = re.compile(r"^[A-Za-z][A-Za-z-]*:\s")
CO_AUTHOR_TRAILER = "co-authored-by:"
AI_CO_AUTHOR = "claude"


class InputDataError(RuntimeError):
    """An input report is missing, malformed, or empty."""


def read_json_report(report_path: Path) -> Any:
    try:
        with report_path.open(encoding="utf-8") as report_file:
            return json.load(report_file)
    except OSError as error:
        raise InputDataError(f"could not read {report_path}: {error}") from error
    except json.JSONDecodeError as error:
        raise InputDataError(f"{report_path} is not valid JSON: {error}") from error


def parse_commit_date(commit: dict[str, Any]) -> datetime:
    """Parse one commit's ISO 8601 date, keeping the offset it was authored in."""
    date_text = commit.get("commit_date")
    if not date_text:
        raise InputDataError(
            f"commit {commit.get('commit_hash', '?')} has no commit_date"
        )
    try:
        return datetime.fromisoformat(date_text)
    except ValueError as error:
        raise InputDataError(f"unparseable commit_date {date_text!r}") from error


def sort_commits_oldest_first(commits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not commits:
        raise InputDataError("the commit report contains no commits")
    return sorted(commits, key=parse_commit_date)


def precedes(moment: datetime, other: datetime) -> bool:
    """True when `moment` is strictly earlier than `other`.

    False when the two cannot be compared, which happens if one date carries a
    UTC offset and the other does not.
    """
    try:
        return moment < other
    except TypeError:
        return False


def format_header_date(moment: datetime) -> str:
    """Format a commit date for the header, e.g. "Aug 26, 2026 · 4:56 PM"."""
    month = MONTH_ABBREVIATIONS[moment.month - 1]
    hour = moment.hour % 12 or 12
    meridiem = "AM" if moment.hour < 12 else "PM"
    return f"{month} {moment.day}, {moment.year} · {hour}:{moment.minute:02d} {meridiem}"


def format_timeline_date(moment: datetime) -> str:
    """Format a commit date for a timeline entry, e.g. "2026-08-26T16:56"."""
    return moment.strftime("%Y-%m-%dT%H:%M")


def format_duration(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} hr {minutes % 60} min"


def minutes_between(start: datetime, end: datetime) -> int:
    return max(0, int((end - start).total_seconds() // 60))


def collapse_whitespace(text: str) -> str:
    """Fold a wrapped commit-message block onto one line."""
    return " ".join(text.split())


def is_trailer_paragraph(paragraph: str) -> bool:
    """True when every line reads "Key: value", as a block of git trailers does."""
    lines = [line for line in paragraph.splitlines() if line.strip()]
    return bool(lines) and all(TRAILER_PATTERN.match(line) for line in lines)


def is_bulleted(paragraph: str) -> bool:
    lines = paragraph.strip().splitlines()
    return bool(lines) and lines[0].lstrip().startswith(BULLET_PREFIXES)


def split_paragraph_items(paragraph: str) -> list[str]:
    """Split a paragraph into one string per bullet; unbulleted prose stays whole."""
    items: list[str] = []
    for line in paragraph.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(BULLET_PREFIXES):
            items.append(stripped[2:].strip())
        elif items:
            items[-1] = f"{items[-1]} {stripped}"
        else:
            items.append(stripped)
    return [collapse_whitespace(item) for item in items if item.strip()]


def split_commit_message(commit_message: str) -> tuple[str, str, list[str]]:
    """Split a commit message into its subject, its lead paragraph and its detail.

    The lead paragraph is the first body paragraph when that paragraph is prose;
    a body opening straight into bullets has no lead, and every bullet becomes
    detail. Trailer paragraphs such as Co-Authored-By are dropped from both.
    """
    subject, _, body = commit_message.strip().partition("\n")
    paragraphs = [
        paragraph
        for paragraph in re.split(r"\n\s*\n", body.strip())
        if paragraph.strip() and not is_trailer_paragraph(paragraph)
    ]
    lead = ""
    if paragraphs and not is_bulleted(paragraphs[0]):
        lead = collapse_whitespace(paragraphs.pop(0))
    detail: list[str] = []
    for paragraph in paragraphs:
        detail.extend(split_paragraph_items(paragraph))
    return subject.strip(), lead, detail


def has_ai_co_author(commit_message: str) -> bool:
    """True when a Co-Authored-By trailer credits Claude."""
    for line in commit_message.splitlines():
        lowered = line.strip().lower()
        if lowered.startswith(CO_AUTHOR_TRAILER) and AI_CO_AUTHOR in lowered:
            return True
    return False


@dataclass
class CommitSession:
    """What the session log recorded against one commit."""

    turns: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: dict[str, int] = field(default_factory=dict)


def collect_commit_sessions(
    sessions: list[dict[str, Any]],
) -> dict[str | None, CommitSession]:
    """Collect what the session log recorded against each commit hash.

    Sessions are read in file order, so a commit worked on across two sessions
    keeps its turns in the order they happened and sums its tool calls. Work
    recorded against no commit — work that was never committed — collects
    under None.

    A session records its tool calls per commit as `tools_used`; a commit the
    log wrote without that field simply has no tool calls to show.
    """
    commit_sessions: dict[str | None, CommitSession] = {}
    for session in sessions:
        for commit in session.get("commits", []):
            commit_hash = commit.get("commit_hash") or None
            recorded = commit_sessions.setdefault(commit_hash, CommitSession())
            recorded.turns.extend(commit.get("conversation_turns") or [])
            for tool_name, call_count in (commit.get("tools_used") or {}).items():
                recorded.tool_calls[tool_name] = (
                    recorded.tool_calls.get(tool_name, 0) + call_count
                )
    return commit_sessions


def count_unattached_turns(
    commit_sessions: dict[str | None, CommitSession],
    commits: list[dict[str, Any]],
) -> int:
    """Count turns no timeline entry will carry: uncommitted, or off this branch."""
    reported_hashes = {commit.get("commit_hash") for commit in commits}
    return sum(
        len(recorded.turns)
        for commit_hash, recorded in commit_sessions.items()
        if commit_hash not in reported_hashes
    )


def order_tool_calls(tool_calls: dict[str, int]) -> dict[str, int]:
    """Order tool counts busiest first, then by name so ties stay stable."""
    return {
        tool_name: tool_calls[tool_name]
        for tool_name in sorted(tool_calls, key=lambda name: (-tool_calls[name], name))
    }


def build_entry_session(
    previous_moment: datetime | None, moment: datetime, tool_calls: dict[str, int]
) -> dict[str, Any]:
    """Summarise one commit's session: the span it took, and the tools it took.

    Either half can be missing — the oldest commit has no previous commit to
    measure from, and a log written without `tools_used` carries no counts — so
    an empty summary means the entry should carry no session at all.
    """
    session: dict[str, Any] = {}
    if previous_moment is not None:
        session["duration"] = format_duration(minutes_between(previous_moment, moment))
    if tool_calls:
        session["tools"] = order_tool_calls(tool_calls)
    return session


def count_lines_by_file(commit: dict[str, Any]) -> dict[str, list[int]]:
    """Lines added and removed per file in one commit, busiest file first."""
    totals: dict[str, list[int]] = {}
    for change in commit.get("file_changes", []):
        filepath = change["filepath"]
        added, removed = totals.setdefault(filepath, [0, 0])
        totals[filepath] = [added + change.get("add", 0), removed + change.get("del", 0)]
    ordered_paths = sorted(
        totals, key=lambda path: (-totals[path][0], -totals[path][1], path)
    )
    return {path: totals[path] for path in ordered_paths}


def list_branch_filepaths(commits: list[dict[str, Any]]) -> list[str]:
    """Every file the branch touches, busiest first, for resolving refs against."""
    totals: dict[str, int] = {}
    for commit in commits:
        for change in commit.get("file_changes", []):
            touched = change.get("add", 0) + change.get("del", 0)
            totals[change["filepath"]] = totals.get(change["filepath"], 0) + touched
    return sorted(totals, key=lambda path: (-totals[path], path))


def count_conversation(turns: list[dict[str, Any]]) -> tuple[int, int]:
    """Count the prompts and responses in one commit's conversation."""
    prompts = sum(1 for turn in turns if turn.get("user_prompt"))
    responses = sum(1 for turn in turns if turn.get("agent_response"))
    return prompts, responses


def build_commit_stats(
    lines_by_file: dict[str, list[int]], turns: list[dict[str, Any]]
) -> dict[str, int]:
    prompts, responses = count_conversation(turns)
    return {
        "added": sum(added for added, _ in lines_by_file.values()),
        "removed": sum(removed for _, removed in lines_by_file.values()),
        "files": len(lines_by_file),
        "prompts": prompts,
        "responses": responses,
    }


def find_referenced_files(text: str, known_filepaths: list[str]) -> list[str]:
    return [filepath for filepath in known_filepaths if filepath in text]


def build_intent(
    detail_blocks: list[str], known_filepaths: list[str]
) -> list[dict[str, str]]:
    """Turn a commit message's detail blocks into intent entries.

    A block naming a file the branch touches carries that path as `ref`, which
    the page renders as a chip.
    """
    intent: list[dict[str, str]] = []
    for block in detail_blocks:
        entry = {"text": block}
        references = find_referenced_files(block, known_filepaths)
        if references:
            entry["ref"] = references[0]
        intent.append(entry)
    return intent


def build_transcript(
    turns: list[dict[str, Any]], known_filepaths: list[str]
) -> list[dict[str, Any]]:
    """Turn one commit's conversation into alternating user and claude entries."""
    transcript: list[dict[str, Any]] = []
    for turn in turns:
        user_prompt = turn.get("user_prompt")
        if user_prompt:
            transcript.append({"user": user_prompt})
        agent_response = turn.get("agent_response")
        if agent_response:
            entry: dict[str, Any] = {"claude": agent_response}
            references = find_referenced_files(agent_response, known_filepaths)
            if references:
                entry["refs"] = references
            transcript.append(entry)
    return transcript


def select_commit_diff(
    commit: dict[str, Any], commit_filepaths: list[str]
) -> dict[str, str]:
    """Return the diff of the commit's most-changed file."""
    diffs = {
        change["filepath"]: change["diff"]
        for change in commit.get("file_changes", [])
        if change.get("diff")
    }
    for filepath in commit_filepaths:
        if filepath in diffs:
            return {"file": filepath, "code": diffs[filepath]}
    return {}


def build_commit_entry(
    commit: dict[str, Any],
    moment: datetime,
    previous_moment: datetime | None,
    commit_session: CommitSession,
    known_filepaths: list[str],
    tone: str | None,
    label_length: int,
) -> dict[str, Any]:
    """Build one timeline entry: a commit, and everything recorded about it.

    `session.duration` is the gap since the previous commit — the only span the
    reports can account for — so the oldest commit carries no duration.
    `session.tools` counts the tool calls the log recorded against this commit,
    busiest tool first.
    """
    commit_message = commit.get("commit_message", "")
    subject, lead_paragraph, detail_blocks = split_commit_message(commit_message)
    lines_by_file = count_lines_by_file(commit)

    entry: dict[str, Any] = {"label": subject[:label_length].rstrip()}
    if lead_paragraph:
        entry["description"] = lead_paragraph
    entry["at"] = format_timeline_date(moment)
    if tone:
        entry["tone"] = tone
    if commit_session.turns or has_ai_co_author(commit_message):
        entry["mark"] = AI_MARK
    session = build_entry_session(previous_moment, moment, commit_session.tool_calls)
    if session:
        entry["session"] = session
    entry["stats"] = build_commit_stats(lines_by_file, commit_session.turns)

    intent = build_intent(detail_blocks, known_filepaths)
    if intent:
        entry["intent"] = intent
    if lines_by_file:
        entry["files"] = lines_by_file
    transcript = build_transcript(commit_session.turns, known_filepaths)
    if transcript:
        entry["transcript"] = transcript
    diff = select_commit_diff(commit, list(lines_by_file))
    if diff:
        entry["diff"] = diff
    return entry


def build_timeline(
    commits_oldest_first: list[dict[str, Any]],
    commit_sessions: dict[str | None, CommitSession],
    branch_point: datetime | None,
    label_length: int,
) -> list[dict[str, Any]]:
    """Build the timeline: the branch point, then one entry per commit, oldest first.

    The branch point leads as a bare seed entry. Where git could not name it,
    the oldest commit carries the seed tone in its place.
    """
    timeline: list[dict[str, Any]] = []
    known_filepaths = list_branch_filepaths(commits_oldest_first)
    if branch_point is not None:
        timeline.append(
            {
                "label": BRANCH_CREATED_LABEL,
                "at": format_timeline_date(branch_point),
                "tone": SEED_TONE,
            }
        )
    previous_moment: datetime | None = None
    for commit in commits_oldest_first:
        moment = parse_commit_date(commit)
        leads_the_rail = branch_point is None and not timeline
        timeline.append(
            build_commit_entry(
                commit,
                moment,
                previous_moment,
                commit_sessions.get(commit.get("commit_hash")) or CommitSession(),
                known_filepaths,
                SEED_TONE if leads_the_rail else None,
                label_length,
            )
        )
        previous_moment = moment
    return timeline


def build_session_summary(commits_oldest_first: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarise the branch's session; its span is the first-to-last commit span."""
    span_minutes = minutes_between(
        parse_commit_date(commits_oldest_first[0]),
        parse_commit_date(commits_oldest_first[-1]),
    )
    return {"tool": SESSION_TOOL, "duration": format_duration(span_minutes)}


def resolve_branch(sessions: list[dict[str, Any]], requested_branch: str | None) -> str:
    if requested_branch:
        return requested_branch
    for session in sessions:
        if session.get("branch"):
            return session["branch"]
    raise InputDataError("no branch in the session report; pass --branch")


def run_git(repository_path: str, *arguments: str) -> str | None:
    """Run git inside `repository_path`; return its stdout, or None if it failed."""
    try:
        completed = subprocess.run(
            ["git", "-C", repository_path, *arguments],
            capture_output=True,
            text=True,
            errors="replace",
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip() or None


def resolve_repository_name(repository_path: str) -> str:
    """Name the repository as owner/name, from its origin remote where there is one."""
    remote_url = run_git(repository_path, "remote", "get-url", "origin")
    if remote_url:
        owner_and_name = re.split(r"[:/]", remote_url.removesuffix(".git"))[-2:]
        return "/".join(part for part in owner_and_name if part)
    return Path(repository_path).resolve().name


def resolve_branch_point(
    repository_path: str, branch: str, base: str
) -> datetime | None:
    """Date of the commit `branch` was cut from `base`, or None if git cannot say."""
    merge_base = run_git(repository_path, "merge-base", base, branch)
    if not merge_base:
        return None
    authored_at = run_git(
        repository_path, "show", "--no-patch", "--format=%aI", merge_base
    )
    if not authored_at:
        return None
    try:
        return datetime.fromisoformat(authored_at)
    except ValueError:
        return None


def build_ui_data(
    commits: list[dict[str, Any]],
    commit_sessions: dict[str | None, CommitSession],
    branch: str,
    status: str,
    repository_name: str,
    branch_point: datetime | None,
    label_length: int,
) -> dict[str, Any]:
    commits_oldest_first = sort_commits_oldest_first(commits)
    oldest_moment = parse_commit_date(commits_oldest_first[0])
    if branch_point is not None and not precedes(branch_point, oldest_moment):
        branch_point = None
    return {
        "branch": branch,
        "status": status,
        "summary": "",
        "repo": repository_name,
        "updated": format_header_date(parse_commit_date(commits_oldest_first[-1])),
        "session": build_session_summary(commits_oldest_first),
        "timeline": build_timeline(
            commits_oldest_first, commit_sessions, branch_point, label_length
        ),
    }


def build_default_input_path(branch: str, suffix: str) -> Path:
    """Name a report after the branch, e.g. feature/x -> feature-x-commits.json."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", branch).strip("-") or "branch"
    return Path(f"{slug}-{suffix}.json")


def write_ui_data(
    ui_data: dict[str, Any], output_path: Path | None, indent: int
) -> None:
    """Write the UI JSON to `output_path`, or to stdout when it is None."""
    if output_path is None:
        json.dump(ui_data, sys.stdout, indent=indent or None, ensure_ascii=False)
        sys.stdout.write("\n")
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output_file:
        json.dump(ui_data, output_file, indent=indent or None, ensure_ascii=False)
        output_file.write("\n")


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Merge a branch's Claude session and commit reports into one "
        "commit-keyed JSON for the recap page."
    )
    parser.add_argument(
        "--branch",
        default="feature/patient-intake",
        help="branch the reports describe; also names the default input files "
        "(default: feature/patient-intake)",
    )
    parser.add_argument("--sessions", help="path to the Claude sessions report")
    parser.add_argument("--commits", help="path to the commit report")
    parser.add_argument(
        "--status",
        default=DEFAULT_STATUS,
        help=f"branch status for the header (default: {DEFAULT_STATUS})",
    )
    parser.add_argument(
        "--repo",
        help="repository name for the header (default: read from the origin remote)",
    )
    parser.add_argument(
        "--base",
        default=DEFAULT_BASE_BRANCH,
        help="branch this one was cut from, which dates the leading "
        f'"{BRANCH_CREATED_LABEL}" entry (default: {DEFAULT_BASE_BRANCH})',
    )
    parser.add_argument(
        "--label-length",
        type=int,
        default=TIMELINE_LABEL_LENGTH,
        help="characters of the commit subject kept as a timeline label "
        f"(default: {TIMELINE_LABEL_LENGTH})",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="sample-data.json",
        help='write the JSON here; "-" prints to stdout (default: sample-data.json)',
    )
    parser.add_argument(
        "--indent", type=int, default=2, help="JSON indent; 0 for one compact line"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    sessions_path = Path(
        arguments.sessions
        or build_default_input_path(arguments.branch, "claude-sessions")
    )
    commits_path = Path(
        arguments.commits or build_default_input_path(arguments.branch, "commits")
    )

    try:
        sessions = read_json_report(sessions_path)
        commits = read_json_report(commits_path)
        branch = resolve_branch(sessions, arguments.branch)
        commit_sessions = collect_commit_sessions(sessions)
        ui_data = build_ui_data(
            commits,
            commit_sessions,
            branch,
            arguments.status,
            arguments.repo or resolve_repository_name("."),
            resolve_branch_point(".", branch, arguments.base),
            arguments.label_length,
        )
    except InputDataError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    output_path = None if arguments.output == "-" else Path(arguments.output)
    try:
        write_ui_data(ui_data, output_path, arguments.indent)
    except OSError as error:
        print(f"error: could not write the UI data: {error}", file=sys.stderr)
        return 1

    if output_path is not None:
        print(
            f"wrote {len(ui_data['timeline'])} timeline entr(ies) from "
            f"{len(sessions)} session(s) to {output_path}",
            file=sys.stderr,
        )
    unattached = count_unattached_turns(commit_sessions, commits)
    if unattached:
        print(
            f"note: {unattached} conversation turn(s) belong to no commit in the "
            "report and were left out",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
