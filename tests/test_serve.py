import contextlib
import http.client
import io
import os
import signal
import socket
import subprocess
import sys
import unittest
from unittest import mock

from support import RECAP, RecapTest

import serve

START = ("import sys; sys.path.insert(0, sys.argv[1]); import serve; serve.PAGE = sys.argv[2]; "
         "sys.exit(serve.serve(sys.argv[3], int(sys.argv[4]), False))")


class ServeTest(RecapTest):
    def setUp(self):
        super().setUp()
        self.page = os.path.join(self.tmp, "page")
        self.write("index.html", "<h1>hi</h1>", cwd=self.page)
        self.write("assets/app.js", "1", cwd=self.page)
        self.write("private.txt", "private", cwd=self.tmp)
        self.write("page-other/x.txt", "private", cwd=self.tmp)
        os.symlink(os.path.join(self.tmp, "private.txt"), os.path.join(self.page, "link.txt"))
        self.data = os.path.join(self.tmp, "store", "data.json")
        self.write("store/data.json", '{"version": 2}', cwd=self.tmp)

    def command(self, port=0):
        return [sys.executable, "-c", START, str(RECAP), self.page, self.data, str(port)]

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

    def ask(self, path, method="GET", host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        connection.putrequest(method, path, skip_host=True)
        if host != "":
            connection.putheader("Host", host or "127.0.0.1:%d" % self.port)
        connection.endheaders()
        answer = connection.getresponse()
        return answer.status, answer.read(), answer.headers

    def test_serves_the_page_and_the_data(self):
        self.start()
        self.assertEqual(self.ask("/")[:2], (200, b"<h1>hi</h1>"))
        status, body, headers = self.ask("/assets/app.js?v=1")
        self.assertEqual((status, body), (200, b"1"))
        self.assertIn("javascript", headers["Content-Type"])
        status, body, headers = self.ask("/data.json", host="LOCALHOST:%d" % self.port)
        self.assertEqual((status, body), (200, b'{"version": 2}'))
        self.assertEqual(headers["Cache-Control"], "no-store")
        policy = headers["Content-Security-Policy"]
        self.assertIn("default-src 'none'", policy)
        self.assertIn("script-src 'self';", policy)
        self.assertIn("style-src 'self' 'unsafe-inline'", policy)

    def test_refuses_other_hosts(self):
        self.start()
        for host in ("evil.example", "evil.example:%d" % self.port, "127.0.0.1.evil.example", ""):
            with self.subTest(host):
                status, body, _ = self.ask("/data.json", host=host)
                self.assertEqual(status, 403)
                self.assertNotIn(b"version", body)

    def test_get_and_head_only(self):
        self.start()
        status, body, headers = self.ask("/data.json", method="HEAD")
        self.assertEqual((status, body, headers["Content-Length"]), (200, b"", "14"))
        for method in ("POST", "PUT", "DELETE", "OPTIONS"):
            self.assertEqual(self.ask("/data.json", method=method)[0], 405)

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

    def test_missing_data_is_not_found(self):
        os.unlink(self.data)
        self.start()
        self.assertEqual(self.ask("/data.json")[0], 404)

    def bound(self, port=0, data=None):
        """The address the server would listen on, without serving."""
        seen = []
        with mock.patch.object(serve, "PAGE", self.page), \
                mock.patch.object(serve.Server, "serve_forever", lambda server: seen.append(server.server_address)), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(serve.serve(data or self.data, port, False), 0)
        return seen[0]

    def test_listens_on_this_machine_only(self):
        self.assertEqual(self.bound()[0], "127.0.0.1")

    def test_the_same_page_gets_the_same_port_when_it_is_free(self):
        first = self.bound()[1]
        self.assertEqual(self.bound()[1], first)
        self.assertNotEqual(self.bound(data=self.data + "2")[1], first)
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
