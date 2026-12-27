"""Serves the built page and one repo's data, to this machine only. The data is built
when it is asked for, so a reload shows what is new."""

import hashlib
import http.server
import json
import os
import re
import socketserver
import sys
import threading
import urllib.parse
import webbrowser

import pagedata
import timeline

# Beside this package in the skill's folder. The hook's installed copy has no
# page: it only ever records, and `open` is run from the skill.
PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "page")

TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
         ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon",
         ".woff2": "font/woff2", ".woff": "font/woff", ".txt": "text/plain; charset=utf-8"}

HEADERS = {
    # Styles may be inline because React and Astryx set them. Scripts may not.
    "Content-Security-Policy":
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class Builds:
    """Builds one thing at a time. Requests for the same thing that are still waiting
    share one build, so reloads that were given up don't queue. One that has started is
    not shared: it may have missed what the newer request is asking about."""

    def __init__(self):
        self.running, self.lock, self.waiting = threading.Lock(), threading.Lock(), {}

    def get(self, key, make):
        with self.lock:
            asked = self.waiting.get(key)
            first = asked is None
            if first:
                asked = self.waiting[key] = {"done": threading.Event()}
        if first:
            with self.running:
                with self.lock:
                    del self.waiting[key]
                try:
                    asked["answer"] = make()
                finally:
                    asked["done"].set()
        asked["done"].wait()
        return asked["answer"]


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer looks up the machine's name here, which can hang for seconds.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):      # a closed tab is not an error
            super().handle_error(request, client_address)


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 30
    store = cwd = builds = None

    def do_GET(self):
        # Another site can point its own name at 127.0.0.1 and read us through the
        # user's browser. The Host header still carries that name.
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].partition(":")[0].lower() not in ("localhost", "127.0.0.1"):
            return self.reply(403, "Open this page as localhost or 127.0.0.1.")
        address, _, query = self.path.partition("?")
        path = urllib.parse.unquote(address)
        if path in ("/repo.json", "/branch.json"):
            return self.data(path, query)
        target = page_file(path)
        try:
            with open(target or "", "rb") as handle:
                body = handle.read()
        except OSError:
            return self.reply(404, "Not found.")
        kind = TYPES.get(os.path.splitext(target)[1].lower(), "application/octet-stream")
        return self.reply(200, body, kind)

    do_HEAD = do_GET

    def data(self, path, query):
        # Another site can't read the answer, but could make us build again and again.
        if any(site not in ("same-origin", "none") for site in self.headers.get_all("Sec-Fetch-Site") or ()):
            return self.fail(403, "Only this page can ask for its data.")
        try:
            asked = urllib.parse.parse_qs(query, keep_blank_values=True, max_num_fields=20)
        except ValueError:
            asked = {}
        if path == "/repo.json":
            days = asked.get("days", ["30"])
            if len(days) != 1 or not re.fullmatch(r"[0-9]{1,4}", days[0]) or not 1 <= int(days[0]) <= 3650:
                return self.fail(400, "The number of days must be from 1 to 3650.")
        elif len(asked.get("id", ())) != 1 or not asked["id"][0]:
            return self.fail(400, "Say which branch, as one id.")
        wanted = int(days[0]) if path == "/repo.json" else asked["id"][0]
        self.reply(*self.builds.get((path, wanted), lambda: self.build(path, wanted)), TYPES[".json"])

    def build(self, path, wanted):
        """(status, body) for one request."""
        try:
            if path == "/repo.json":
                data = timeline.build(self.store, self.cwd, wanted)
                return 200, json.dumps(data, ensure_ascii=False).encode("utf-8", "replace")
            with open(pagedata.build(self.store, self.cwd, wanted), "rb") as handle:
                return 200, handle.read()
        except pagedata.NoBranch as fault:
            return 404, error(str(fault))
        except SystemExit as fault:         # how the builders say what went wrong
            return 500, error(str(fault))
        except Exception as fault:
            if os.environ.get("AGENT_RECAP_DEBUG"):
                print("Could not build %s: %r" % (path, fault), file=sys.stderr)
            return 500, error("The data could not be built. Try again, or run `recap build` to see why.")

    def fail(self, status, sentence):
        self.reply(status, error(sentence), TYPES[".json"])

    def not_allowed(self):
        self.reply(405, "Only GET and HEAD are allowed.")

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = not_allowed

    def reply(self, status, body, kind="text/plain; charset=utf-8"):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        for name, value in HEADERS.items():
            self.send_header(name, value)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if status == 405:
            self.send_header("Allow", "GET, HEAD")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def version_string(self):
        return "agent-recap"

    def log_message(self, *args):
        pass


def error(sentence):
    return json.dumps({"error": sentence})


def page_file(path):
    """The file in the page's folder that `path` names, or None."""
    if not path.startswith("/") or "\0" in path:
        return None
    root = os.path.realpath(PAGE)
    target = os.path.realpath(os.path.join(root, path.lstrip("/") or "index.html"))
    return target if target.startswith(root + os.sep) and os.path.isfile(target) else None


def open_server(store, port, handler):
    if port == 0:
        # The same port each time, so a link to a page still works tomorrow. This range
        # is below the one systems hand out to other programs.
        usual = 20000 + int(hashlib.sha256(store.root.encode()).hexdigest(), 16) % 10000
        try:
            return Server(("127.0.0.1", usual), handler)
        except OSError:
            pass
    return Server(("127.0.0.1", port), handler)


def serve(store, cwd, port, open_browser, link="#/"):
    """Serve the page of the repo at `cwd`, opening it at `link`. With none, the page picks a branch."""
    if not page_file("/"):
        print("The page is missing: there is no index.html in %s.\n"
              "It comes with the skill, so reinstall the skill, or build it if this is a clone "
              "(see web_ui/README.md)." % PAGE, file=sys.stderr)
        return 1
    handler = type("PageHandler", (Handler,), {
        "store": store, "cwd": cwd, "builds": Builds()})
    try:
        server = open_server(store, port, handler)
    except (OSError, OverflowError) as error:
        print("Can't use port %d: %s. Leave out --port to use any free one." % (port, error),
              file=sys.stderr)
        return 1
    with server:
        url = "http://127.0.0.1:%d/%s" % (server.server_port, link)
        try:
            print("Recap at %s (Ctrl-C to stop)" % url, flush=True)
            if open_browser:
                # Some browsers hold the call until they close.
                threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0
