import contextlib
import http.client
import io
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

from support import RECAP, RecapTest

import serve
from store import Store

START = ("import sys; sys.path.insert(0, sys.argv[1]); import serve; serve.PAGE = sys.argv[2]; "
         "from store import Store; "
         "sys.exit(serve.serve(Store.at(sys.argv[3]), sys.argv[3], int(sys.argv[4]), False))")


class ServeTest(RecapTest):
    def setUp(self):
        super().setUp()
        self.page = os.path.join(self.tmp, "page")
        self.write("index.html", "<h1>hi</h1>", cwd=self.page)
        self.write("assets/app.js", "1", cwd=self.page)
        self.write("private.txt", "private", cwd=self.tmp)
        self.write("page-other/x.txt", "private", cwd=self.tmp)
        os.symlink(os.path.join(self.tmp, "private.txt"), os.path.join(self.page, "link.txt"))
        self.write("a.txt", "one\n")
        self.commit("First commit")

    def command(self, port=0):
        return [sys.executable, "-c", START, str(RECAP), self.page, self.repo, str(port)]

    def start(self):
        self.server = subprocess.Popen(
            self.command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            # A suite run in the background would otherwise pass on an ignored Ctrl-C.
            preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        self.addCleanup(self.stop)
        line = self.server.stdout.readline()        # hangs here if the URL isn't flushed
        self.port = int(line.split("127.0.0.1:")[1].split("/")[0])

    def stop(self):
        if self.server.poll() is None:
            self.server.kill()
        self.server.communicate()

    def ask(self, path, method="GET", host=None, site=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(connection.close)
        connection.putrequest(method, path, skip_host=True)
        if host != "":
            connection.putheader("Host", host or "127.0.0.1:%d" % self.port)
        if site:
            connection.putheader("Sec-Fetch-Site", site)
        connection.endheaders()
        answer = connection.getresponse()
        return answer.status, answer.read(), answer.headers

    def test_serves_the_page_and_the_data(self):
        self.start()
        self.assertEqual(self.ask("/")[:2], (200, b"<h1>hi</h1>"))
        status, body, headers = self.ask("/assets/app.js?v=1")
        self.assertEqual((status, body), (200, b"1"))
        self.assertIn("javascript", headers["Content-Type"])
        status, body, headers = self.ask("/repo.json?days=7", host="LOCALHOST:%d" % self.port)
        self.assertEqual((status, json.loads(body)["days"]), (200, 7))
        self.assertIn("application/json", headers["Content-Type"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        policy = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertIn("style-src 'self' 'unsafe-inline'", policy)

    def test_refuses_other_hosts(self):
        self.start()
        for host in ("evil.example", "evil.example:%d" % self.port, "127.0.0.1.evil.example", ""):
            with self.subTest(host):
                status, body, _ = self.ask("/repo.json", host=host)
                self.assertEqual(status, 403)
                self.assertNotIn(b"version", body)

    def test_get_and_head_only(self):
        self.start()
        status, body, headers = self.ask("/assets/app.js", method="HEAD")
        self.assertEqual((status, body, headers["Content-Length"]), (200, b"", "1"))
        self.assertEqual(self.ask("/repo.json", method="HEAD")[:2], (200, b""))
        for method in ("POST", "PUT", "DELETE", "OPTIONS"):
            self.assertEqual(self.ask("/repo.json", method=method)[0], 405)

    def test_nothing_outside_the_page_and_no_listings(self):
        self.start()
        for path in ("/../private.txt", "/%2e%2e/private.txt", "/..%2fprivate.txt",
                     "/assets/../../private.txt", "/../page-other/x.txt", "/link.txt",
                     "//" + self.tmp + "/private.txt", "/" + self.tmp + "/private.txt",
                     "/assets/", "/assets", "/missing.js", "/%00", "http://x/private.txt"):
            with self.subTest(path):
                status, body, _ = self.ask(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"private", body)

    def fails(self, path, status, **asked):
        """Ask for data that can't be had. Returns the sentence that says why."""
        got, body, headers = self.ask(path, **asked)
        self.assertEqual(got, status, path)
        self.assertIn("application/json", headers["Content-Type"])
        said = json.loads(body)
        self.assertEqual(list(said), ["error"])
        self.assertNotIn(self.tmp, said["error"])
        self.assertNotIn("Traceback", said["error"])
        self.assertNotIn("\n", said["error"])
        return said["error"]

    def test_only_this_page_can_ask_for_data(self):
        self.start()
        for site in ("cross-site", "same-site", "anything"):
            self.fails("/repo.json", 403, site=site)
            self.fails("/branch.json?id=main", 403, site=site)
        for site in ("same-origin", "none"):
            self.assertEqual(self.ask("/repo.json", site=site)[0], 200)
        self.assertEqual(self.ask("/", site="cross-site")[0], 200, "a link to the page still works")

    def test_bad_input_and_unknown_branches(self):
        self.start()
        self.assertEqual(self.ask("/data.json")[0], 404)
        for days in ("0", "3651", "-1", "x", "", "1.5", "%D9%A3", "7&days=8", "99999999999999999999"):
            self.fails("/repo.json?days=" + days, 400)
        for query in ("", "?id=", "?id=main&id=main", "?" + "&".join(["a=1"] * 40)):
            self.fails("/branch.json" + query, 400)
        for name in ("none", "main~000000000000", "main~1", "HEAD", "main%5E%7Bcommit%7D", "--all", "%00", "a%0Ab",
                     "..%2F..%2Fprivate", "refs%2Fheads%2Fmain", "x" * 9000, "%FF", "*"):
            self.assertIn("No branch called", self.fails("/branch.json?id=" + name, 404))

    def test_a_reload_shows_what_is_new(self):
        self.start()
        self.git("checkout", "-qb", "feat/a+&#%")
        self.write("b.txt", "two\n")
        self.commit("Second commit")
        name = "feat%2Fa%2B%26%23%25"
        page = json.loads(self.ask("/branch.json?id=" + name)[1])
        self.assertEqual((page["branch"]["name"], [c["title"] for c in page["commits"]]),
                         ("feat/a+&#%", ["Second commit"]))
        self.write("c.txt", "three\n")
        self.commit("Third commit")
        self.assertEqual(len(json.loads(self.ask("/branch.json?id=" + name)[1])["commits"]), 2)
        self.assertEqual(json.loads(self.ask("/repo.json")[1])["branches"][0]["commits"], 2)

    def test_a_failed_build_is_explained(self):
        self.start()
        self.git("checkout", "-qb", "broken")
        with open(os.path.join(self.repo, ".git", "refs", "heads", "broken"), "w") as handle:
            handle.write("1" * 40 + "\n")
        self.assertEqual(self.ask("/repo.json")[0], 200)
        os.rename(self.repo, self.repo + "-moved")
        self.fails("/repo.json", 500)
        self.fails("/branch.json?id=main", 500)
        os.rename(self.repo + "-moved", self.repo)
        self.assertEqual(self.ask("/repo.json")[0], 200)

    def test_requests_at_once_are_built_in_turn(self):
        self.start()
        found = []
        asking = [threading.Thread(target=lambda p=path: found.append(self.ask(p)[0]))
                  for path in ("/repo.json", "/branch.json?id=main") * 4]
        for one in asking:
            one.start()
        for one in asking:
            one.join()
        self.assertEqual(found, [200] * 8)

    def test_one_build_at_a_time_and_waiting_ones_are_shared(self):
        running, most, made, go = [], [], [], threading.Event()

        def slow(store, cwd, days):
            running.append(days)
            most.append(len(running))
            made.append(days)
            go.wait(10)
            running.remove(days)
            return {"days": days}
        handler = type("H", (serve.Handler,), {"store": Store.at(self.repo), "cwd": self.repo, "builds": serve.Builds()})
        with mock.patch.object(serve.timeline, "build", slow), serve.Server(("127.0.0.1", 0), handler) as server:
            self.port = server.server_port
            threading.Thread(target=server.serve_forever, daemon=True).start()
            for days in [1] * 8 + [2] * 8:      # reloads that nobody waits for
                gone = socket.create_connection(("127.0.0.1", self.port))
                gone.sendall(b"GET /repo.json?days=%d HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n" % days)
                gone.close()
            until = time.monotonic() + 5
            while not made and time.monotonic() < until:
                time.sleep(.01)
            time.sleep(.3)                      # the others are waiting by now
            go.set()
            self.assertEqual(json.loads(self.ask("/repo.json?days=2")[1]), {"days": 2})
            server.shutdown()
        self.assertEqual(max(most), 1)
        self.assertLessEqual(len(made), 5)

    def bound(self, port=0, repo=None):
        """The address the server would listen on, without serving."""
        seen = []
        with mock.patch.object(serve, "PAGE", self.page), \
                mock.patch.object(serve.Server, "serve_forever", lambda server: seen.append(server.server_address)), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(serve.serve(Store.at(repo or self.repo), self.repo, port, False), 0)
        return seen[0]

    def test_listens_on_this_machine_only(self):
        self.assertEqual(self.bound()[0], "127.0.0.1")

    def test_the_same_repo_gets_the_same_port_when_it_is_free(self):
        first = self.bound()[1]
        self.assertEqual(self.bound()[1], first)
        other = os.path.join(self.tmp, "other")
        self.git("clone", "-q", self.repo, other)
        self.assertNotEqual(self.bound(repo=other)[1], first)
        with socket.socket() as busy:
            busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            busy.bind(("127.0.0.1", first))
            busy.listen()
            self.assertNotEqual(self.bound()[1], first)

    def test_ctrl_c_exits_cleanly(self):
        self.start()
        self.ask("/")
        self.server.send_signal(signal.SIGINT)
        _, errors = self.server.communicate(timeout=5)
        self.assertEqual((self.server.returncode, errors), (0, ""))

    def test_missing_page_and_busy_port_are_explained(self):
        self.start()
        busy = subprocess.run(self.command(self.port), capture_output=True, text=True, timeout=10)
        self.assertEqual(busy.returncode, 1)
        self.assertIn("Can't use port %d" % self.port, busy.stderr)
        os.unlink(os.path.join(self.page, "index.html"))
        missing = subprocess.run(self.command(), capture_output=True, text=True, timeout=10)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("The page is missing", missing.stderr)
        self.assertNotIn("Traceback", missing.stderr + busy.stderr)


if __name__ == "__main__":
    unittest.main()
