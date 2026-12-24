"""agent-recap: python3 <this folder> <command>

  record                 the hook: reads one event on stdin, prints nothing
  on [--yes]             install the hook and start recording this repo
  off                    stop recording this repo
  recover                copy past sessions of this repo from transcripts
  build [--branch NAME]  write the page data and print its path
  open [--branch NAME]   build, then serve the page on this machine only
  delete --branch NAME | --all

The text about a branch. Each takes --branch NAME; the default is the current one.

  brief [--again]        say whether there are new prompts to write about, as JSON,
                         and write what a helper agent needs to read about them
  look P12 [P13 ...]     print prompts, replies, tests and diffs in full
                         [--file PATH] [--brief CODE]
  save [--brief CODE]    check and store the helper's JSON, from that brief's draft
                         file, or from stdin without --brief
  change                 list the highlights, or make the user's own changes:
                         --highlight ID --title TEXT | --reason TEXT | --pin | --unpin
                         --summary TEXT
                         --release lets the agent write the summary again, or with
                         --highlight, that highlight
"""

import json
import os
import sys


def record():
    """Run the hook. Whatever goes wrong, it must not reach the user's session."""
    try:
        import recorder
        recorder.record(sys.stdin.buffer.read().decode("utf-8", "replace"))
    except Exception:
        if os.environ.get("AGENT_RECAP_DEBUG"):
            raise
    return 0


def write(store, options):
    """The commands about a branch's text."""
    import pagedata
    import writing
    for stream in (sys.stdout, sys.stderr):     # recorded text can hold anything
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    branch = pagedata.page_name(options.repo, options.branch)
    if options.command == "brief":
        with open(pagedata.build(store, options.repo, options.branch), encoding="utf-8") as handle:
            return writing.brief(store, branch, json.load(handle), options.again)
    if options.command == "look":
        return writing.look(store, branch, options.turns, pagedata.recorded_turns(store.sessions()),
                            options.file, options.brief)
    if options.command == "save" and options.brief:
        return writing.save_draft(store, branch, options.brief)
    if options.command == "save":
        return writing.save(store, branch, sys.stdin.buffer.read().decode("utf-8", "replace"))
    asked = (options.highlight, options.title, options.reason, options.pin, options.summary, options.release)
    if not any(one not in (None, False) for one in asked) and options.pin is None:
        with open(pagedata.build(store, options.repo, options.branch), encoding="utf-8") as handle:
            return writing.listing(store, branch, json.load(handle)["highlights"])
    return writing.change(store, branch, *asked)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["record"]:      # first, before anything else can fail
        return record()
    import argparse
    parser = argparse.ArgumentParser(prog="recap", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", help="a folder in the repo (default: here)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("record")
    commands.add_parser("on").add_argument("--yes", action="store_true")
    commands.add_parser("off")
    commands.add_parser("recover")
    for name in ("build", "open"):
        command = commands.add_parser(name)
        command.add_argument("--branch")
        if name == "open":
            command.add_argument("--port", type=int, default=0)
            command.add_argument("--no-browser", action="store_true")
    texts = {name: commands.add_parser(name) for name in ("brief", "look", "save", "change")}
    for command in texts.values():
        command.add_argument("--branch")
    texts["brief"].add_argument("--again", action="store_true")
    texts["look"].add_argument("turns", nargs="+")
    texts["look"].add_argument("--file")
    for name in ("look", "save"):
        texts[name].add_argument("--brief")
    for name in ("--highlight", "--title", "--reason", "--summary"):
        texts["change"].add_argument(name)
    texts["change"].add_argument("--release", action="store_true")
    pin = texts["change"].add_mutually_exclusive_group()
    pin.add_argument("--pin", action="store_true", default=None)
    pin.add_argument("--unpin", action="store_false", default=None, dest="pin")
    delete = commands.add_parser("delete")
    which = delete.add_mutually_exclusive_group(required=True)
    which.add_argument("--branch")
    which.add_argument("--all", action="store_true")
    options = parser.parse_args(argv)

    if options.command == "record":
        return record()

    from store import Store
    try:
        options.repo = options.repo or os.getcwd()
    except FileNotFoundError:       # the folder was deleted under us
        options.repo = os.path.sep
    store = Store.at(options.repo)
    if store is None:
        print("Not inside a git repo.", file=sys.stderr)
        return 1
    if options.command in ("on", "off"):
        import install
        return install.turn_on(store, options.repo, options.yes) if options.command == "on" \
            else install.turn_off(store)
    if options.command == "recover":
        import transcripts
        print("Recovered %d sessions." % transcripts.recover(store, options.repo))
        return 0
    if options.command == "delete":
        if options.all:
            store.delete_all()
            print("Deleted every recording of %s. Recording is now off." % store.name)
        else:
            print("Deleted %d prompts recorded on %s." % (store.delete_branch(options.branch), options.branch))
        return 0
    if options.command in texts:
        return write(store, options)
    import pagedata
    path = pagedata.build(store, options.repo, options.branch)
    if options.command == "build":
        print(path)
        return 0
    import serve
    return serve.serve(path, options.port, not options.no_browser)


if __name__ == "__main__":
    sys.exit(main())
