#!/usr/bin/env python3
"""Report the commits on a git branch as JSON, with per-file stats and diffs.

The report is written to <branch-slug>-commits.json in the repository root
unless --output names another path ("-" prints to stdout instead).

Usage:
    python scripts/branch_commit_report.py feature/patient-intake
    python scripts/branch_commit_report.py feature/patient-intake --base main
    python scripts/branch_commit_report.py main --max-count 5 --no-diff
    python scripts/branch_commit_report.py main --output - | jq '.[0]'
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

NUL = "\0"


class GitCommandError(RuntimeError):
    """A git invocation exited non-zero."""


def run_git(repository_path: str, *arguments: str) -> str:
    """Run git inside `repository_path` and return its stdout."""
    completed = subprocess.run(
        ["git", "-C", repository_path, *arguments],
        capture_output=True,
        text=True,
        errors="replace",
    )
    if completed.returncode != 0:
        raise GitCommandError(
            f"git {' '.join(arguments)} failed ({completed.returncode}): "
            f"{completed.stderr.strip()}"
        )
    return completed.stdout


def resolve_repository_root(start_path: str) -> str:
    return run_git(start_path, "rev-parse", "--show-toplevel").strip()


def resolve_commit(repository_root: str, revision: str) -> str:
    """Return the full hash `revision` points at, or raise if it does not exist."""
    try:
        return run_git(
            repository_root, "rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"
        ).strip()
    except GitCommandError as error:
        raise GitCommandError(f"unknown revision: {revision}") from error


def list_commit_hashes(
    repository_root: str,
    branch: str,
    base: str | None,
    max_count: int | None,
) -> list[str]:
    """List commit hashes on `branch`, newest first, optionally excluding `base`."""
    revision_range = f"{base}..{branch}" if base else branch
    arguments = ["rev-list", revision_range]
    if max_count is not None:
        arguments.append(f"--max-count={max_count}")
    arguments.append("--")
    return run_git(repository_root, *arguments).split()


def read_commit_metadata(repository_root: str, commit_hash: str) -> dict[str, str]:
    """Read hash, full message and author date (ISO 8601) for one commit."""
    record = run_git(
        repository_root, "show", "--no-patch", "--format=%H%x00%B%x00%aI", commit_hash
    )
    full_hash, message, authored_at = record.split(NUL, 2)
    return {
        "commit_hash": full_hash.strip(),
        "commit_message": message.strip(),
        "commit_date": authored_at.strip(),
    }


def build_diff_scope(repository_root: str, commit_hash: str) -> list[str]:
    """Build the git arguments that scope a diff to this commit's own changes.

    Merges are compared against their first parent only; a root commit is
    compared against the empty tree via `--root`.
    """
    parent_hashes = run_git(
        repository_root, "rev-list", "--max-count=1", "--parents", commit_hash, "--"
    ).split()[1:]
    if not parent_hashes:
        return ["--root", commit_hash]
    return [parent_hashes[0], commit_hash]


def parse_numstat(numstat_output: str) -> list[dict[str, Any]]:
    """Parse NUL-delimited `--numstat` records into per-file change entries.

    A plain record is "adds\tdels\tpath"; a rename or copy record ends the
    tab-separated part empty and is followed by the old and new paths.
    """
    fields = [field for field in numstat_output.split(NUL) if field]
    changes: list[dict[str, Any]] = []
    index = 0
    while index < len(fields):
        added_text, deleted_text, path = fields[index].split("\t", 2)
        index += 1
        previous_path = None
        if not path:
            previous_path, path = fields[index], fields[index + 1]
            index += 2
        changes.append(
            {
                # Binary files report "-" instead of a line count.
                "add": int(added_text) if added_text.isdigit() else 0,
                "del": int(deleted_text) if deleted_text.isdigit() else 0,
                "filename": path.rsplit("/", 1)[-1],
                "filepath": path,
                "previous_filepath": previous_path,
            }
        )
    return changes


def read_file_diff(
    repository_root: str, diff_scope: list[str], change: dict[str, Any]
) -> str:
    """Return the unified diff for a single file within one commit."""
    paths = [change["filepath"]]
    if change["previous_filepath"]:
        paths.append(change["previous_filepath"])
    return run_git(
        repository_root,
        "diff-tree",
        "-p",
        "-r",
        "-M",
        "--no-commit-id",
        *diff_scope,
        "--",
        *paths,
    )


def read_file_changes(
    repository_root: str, commit_hash: str, include_diff: bool
) -> list[dict[str, Any]]:
    diff_scope = build_diff_scope(repository_root, commit_hash)
    changes = parse_numstat(
        run_git(
            repository_root,
            "diff-tree",
            "-r",
            "-M",
            "--numstat",
            "-z",
            "--no-commit-id",
            *diff_scope,
        )
    )
    for change in changes:
        change["diff"] = (
            read_file_diff(repository_root, diff_scope, change) if include_diff else ""
        )
        if change["previous_filepath"] is None:
            del change["previous_filepath"]
    return changes


def build_report(
    repository_root: str,
    branch: str,
    base: str | None,
    max_count: int | None,
    include_diff: bool,
) -> list[dict[str, Any]]:
    report = []
    for commit_hash in list_commit_hashes(repository_root, branch, base, max_count):
        commit = read_commit_metadata(repository_root, commit_hash)
        commit["file_changes"] = read_file_changes(
            repository_root, commit_hash, include_diff
        )
        report.append(commit)
    return report


def build_default_output_path(repository_root: str, branch: str) -> Path:
    """Name the report after the branch, e.g. feature/x -> feature-x-commits.json."""
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", branch).strip("-") or "branch"
    return Path(repository_root) / f"{slug}-commits.json"


def write_report(
    report: list[dict[str, Any]], output_path: Path | None, indent: int
) -> None:
    """Write the report to `output_path`, or to stdout when it is None."""
    if output_path is None:
        json.dump(report, sys.stdout, indent=indent or None)
        sys.stdout.write("\n")
        return
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output_file:
        json.dump(report, output_file, indent=indent or None)
        output_file.write("\n")


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Print the commits on a git branch as JSON, "
        "including per-file additions, deletions and diffs."
    )
    parser.add_argument("branch", help="branch (or any revision) to report on")
    parser.add_argument(
        "--base",
        help="report only commits reachable from BRANCH but not from BASE, "
        "e.g. --base main",
    )
    parser.add_argument(
        "--max-count", type=int, help="report at most this many commits, newest first"
    )
    parser.add_argument(
        "--no-diff",
        action="store_true",
        help="leave the per-file diff text empty (much faster on large histories)",
    )
    parser.add_argument(
        "--repo", default=".", help="path inside the repository (default: .)"
    )
    parser.add_argument(
        "-o",
        "--output",
        help="write the JSON here; \"-\" prints to stdout "
        "(default: <branch-slug>-commits.json in the repository root)",
    )
    parser.add_argument(
        "--indent", type=int, default=2, help="JSON indent; 0 for one compact line"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(argv)
    try:
        repository_root = resolve_repository_root(arguments.repo)
        resolve_commit(repository_root, arguments.branch)
        if arguments.base:
            resolve_commit(repository_root, arguments.base)
        report = build_report(
            repository_root,
            arguments.branch,
            arguments.base,
            arguments.max_count,
            include_diff=not arguments.no_diff,
        )
    except GitCommandError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    if arguments.output == "-":
        output_path = None
    elif arguments.output:
        output_path = Path(arguments.output)
    else:
        output_path = build_default_output_path(repository_root, arguments.branch)

    try:
        write_report(report, output_path, arguments.indent)
    except OSError as error:
        print(f"error: could not write report: {error}", file=sys.stderr)
        return 1

    if output_path is not None:
        print(
            f"wrote {len(report)} commit(s) to {output_path}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
