"""agent-recap: python3 <this folder> <command>

  record                 the hook: reads one event on stdin, prints nothing
  on [--yes]             install the hook and start recording this repo
  off                    stop recording this repo
  recover                copy past sessions of this repo from transcripts
  build [--branch NAME]  write the page data and print its path
  open [--branch NAME]   build, then serve the page on this machine only
  delete --branch NAME | --all
"""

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
    import pagedata
    path = pagedata.build(store, options.repo, options.branch)
    if options.command == "build":
        print(path)
        return 0
    import serve
    return serve.serve(path, options.port, not options.no_browser)


if __name__ == "__main__":
    sys.exit(main())
