"""The documents and tickets behind a branch, with links to where they can be read.

Only what git and the recordings already hold is used, and nothing is fetched. A document
counts if the branch changed it, or if a prompt or commit names it by its path. Anything
that can't be linked is still listed, with the reason.
"""

import os
import re
from urllib.parse import quote, urlsplit

import gitread
from gitread import git

KINDS = ("prd", "adr", "spec", "jira")
MOST = 5            # of one kind on the page; the rest are counted
JIRA = "agent-recap.jira"       # the git setting that says where tickets are

_DOC = r"\.(?:md|mdx|markdown|rst|adoc|txt|pdf|docx)"
_IS_DOC = re.compile(_DOC + r"\Z", re.I)
_NAMED = re.compile(r"[\w./~-]{1,300}" + _DOC + r"\b", re.I)
_TOOLING = {"node_modules", "vendor", ".claude", ".agents", ".cursor", ".codex"}
_WORDS = {"prd": "prd", "prds": "prd", "adr": "adr", "adrs": "adr", "decisions": "adr",
          "spec": "spec", "specs": "spec", "rfc": "spec", "rfcs": "spec", "trd": "spec"}
_PHRASES = (("product-requirements", "prd"), ("decision-record", "adr"), ("design-doc", "spec"),
            ("technical-design", "spec"), ("specification", "spec"))

_TICKET = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9_]{1,9}-[1-9]\d{0,6})(?![A-Za-z0-9]|-\d|\.\d)")
_TICKET_URL = re.compile(r"(https?://[\w.:-]{1,253}(?:/[\w-]{1,50}){0,3}?)/browse/([A-Z][A-Z0-9_]{1,9}-[1-9]\d{0,6})\b")
# These look like tickets and are not.
_NOT_PROJECTS = {"UTF", "SHA", "ISO", "RFC", "CVE", "CWE", "GPT", "ADR", "PRD", "AES", "RSA", "MD", "HTTP", "TLS",
                 "COVID", "ES", "PEP", "WCAG", "RS", "HS", "IEEE", "BASE", "ARM", "X", "PHASE", "STEP", "TASK"}


def kind_of(path):
    """"prd", "adr" or "spec" for a document of that kind, else None. The file's own name
    says more than the folder it is in, and a near folder more than a far one."""
    if not _IS_DOC.search(path):
        return None
    *folders, name = path.lower().split("/")
    stem = _IS_DOC.sub("", name)
    if _TOOLING & set(folders) or "template" in stem or stem in ("readme", "index"):
        return None
    for part in (stem, *reversed(folders)):
        words = re.split(r"[^a-z0-9]+", part)
        joined = "-".join(words)
        for phrase, kind in _PHRASES:
            if phrase in joined:
                return kind
        for word in words:
            if word in _WORDS:
                return _WORDS[word]
    return None


def site(remote):
    """(the address of a repo's pages, "github" or "gitlab") for a git remote, or None.
    A name or password in the remote is left out."""
    remote = (remote or "").strip()
    if re.match(r"(?:https?|ssh|git)://", remote):
        try:
            parts = urlsplit(remote)
            host, port, path = parts.hostname or "", parts.port, parts.path
        except ValueError:
            return None
        if port and parts.scheme in ("http", "https"):
            host += ":%d" % port
        scheme = "http" if parts.scheme == "http" else "https"
    else:
        short = re.fullmatch(r"(?:[^@/\s]+@)?([\w.-]+):(?!/)(.+)", remote)
        if not short:
            return None
        host, path, scheme = short.group(1).lower(), short.group(2), "https"
        host = re.sub(r"\A(github|gitlab)\.com-.*", r"\1.com", host)     # an SSH alias for a second account
    kind = next((name for name in ("github", "gitlab") if name in host), None)
    path = re.sub(r"\.git\Z", "", path.strip("/"))
    if not kind or not re.fullmatch(r"[\w.:-]+", host) or path.count("/") < 1:
        return None
    return "%s://%s/%s" % (scheme, host, quote(path)), kind


def find(cwd, name, commits, turns, patches, everyone):
    """[{"kind", "items": [{"name", "path", "url", "why"}], "more"}], one for each of KINDS.
    `turns` are the branch's own; `everyone` is every Turn of the repo, read only for the
    address of its Jira."""
    paths = [f["path"] for c in reversed(commits) for f in c["files"]]
    paths += [f["path"] for turn in reversed(turns) for f in patches[turn["id"]]["files"]]
    said = [text for c in reversed(commits) for text in (c["title"], c["body"])]
    asked = [turn.get("prompt") or "" for turn in reversed(turns)]
    for text in said + asked:
        for match in _NAMED.findall(text.replace(cwd + "/", "")):
            paths.append(os.path.normpath(match))
    wanted = {path: kind_of(path) for path in paths if not path.startswith(("/", "~", "../"))}
    wanted = {path: kind for path, kind in wanted.items() if kind}
    found = {"jira": _tickets(cwd, name, said, asked, everyone), "prd": [], "adr": [], "spec": []}
    for path, item in _placed(cwd, name, list(wanted)):
        found[wanted[path]].append(item)
    return [{"kind": kind, "items": found[kind][:MOST], "more": max(0, len(found[kind]) - MOST)} for kind in KINDS]


def _placed(cwd, name, paths):
    """(path, item) for each of `paths` that still exists somewhere."""
    if not paths:
        return
    main = gitread.main_branch(cwd)
    on_main = main if main and main.startswith("origin/") else None
    pushed = "origin/" + name if name else None
    main_has = _files(cwd, on_main and "refs/remotes/" + on_main, paths)
    branch_has = _files(cwd, pushed and "refs/remotes/" + pushed, paths)
    here = _files(cwd, gitread.tip(cwd, name) if name else gitread.head(cwd), paths)
    current = name == gitread.current_branch(cwd)
    remote = (git(cwd, "remote", "get-url", "origin") or "").strip()
    pages = site(remote)
    for path in paths:
        # The main branch stays when a merged branch is deleted.
        where = on_main if path in main_has and branch_has.get(path, main_has[path]) == main_has[path] \
            else pushed if path in branch_has else None
        if not where and path not in here and not (current and os.path.isfile(os.path.join(cwd, path))):
            continue
        url = why = None
        if not pages:
            why = "unknown_host" if remote else "no_remote"
        elif not where:
            why = "not_pushed"
        else:
            url = "%s%s/blob/%s/%s" % (pages[0], "/-" if pages[1] == "gitlab" else "",
                                       quote(where[len("origin/"):]), quote(path))
        yield path, {"name": path.rpartition("/")[2], "path": path, "url": url, "why": why}


def _files(cwd, ref, paths):
    """{path: blob} for those of `paths` that `ref` holds."""
    held = {}
    for at in range(0, len(paths) if ref else 0, 500):
        out = git(cwd, "ls-tree", "-z", "--full-tree", ref, "--", *paths[at:at + 500],
                  env={"GIT_LITERAL_PATHSPECS": "1"}) or ""
        for row in filter(None, out.split("\0")):
            about, _, path = row.partition("\t")
            if " blob " in about:
                held[path] = about.split()[2]
    return held


def _tickets(cwd, name, said, asked, everyone):
    """The Jira tickets the branch's name, commits and prompts give, in that order. In a
    prompt only a link counts, or a key of a project already known: other text there is
    too often something else in capitals."""
    chosen = (git(cwd, "config", "--get", JIRA) or "").strip().rstrip("/")
    chosen = chosen if re.fullmatch(r"https?://[\w.:-]+(?:/[\w-]+)*", chosen) else None
    links = {}
    for text in said + asked:
        for base, key in _TICKET_URL.findall(text):
            if base == chosen or _is_jira(base):
                links.setdefault(key, base)
    base = chosen or next(iter(links.values()), None) or next(
        (base for turn in reversed(everyone) for base, _ in _TICKET_URL.findall(turn.get("prompt") or "")
         if _is_jira(base)), None)
    keys = [key for text in [name or "", *said] for key in _TICKET.findall(text)
            if key.partition("-")[0] not in _NOT_PROJECTS]
    keys += links
    projects = {key.partition("-")[0] for key in keys}
    keys += [key for text in asked for key in _TICKET.findall(text) if key.partition("-")[0] in projects]
    return [{"name": key, "path": None, "url": "%s/browse/%s" % (links.get(key) or base, key) if base else None,
             "why": None if base else "no_jira"} for key in dict.fromkeys(keys)]


def _is_jira(base):
    host = (urlsplit(base).netloc or "").lower().partition(":")[0]
    return host.endswith(".atlassian.net") or host.startswith("jira.")
