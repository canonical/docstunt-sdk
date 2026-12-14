"""Markdown URL support exercised against a local HTTP server, never the internet."""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

import test_runner


class MarkdownURLTests(unittest.TestCase):
    def setUp(self):
        test_runner.RunnerTests.setUp(self)
        self.requests = []
        requests = self.requests

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                requests.append((self.path, dict(self.headers)))
                if self.path in ("/redirect", "/loop", "/unsafe-redirect"):
                    self.send_response(302)
                    self.send_header("Location", {
                        "/redirect": "/tutorial.md",
                        "/loop": "/loop",
                        "/unsafe-redirect": "file:///etc/passwd",
                    }[self.path])
                    self.end_headers()
                    return
                if self.path == "/slow":
                    threading.Event().wait(0.2)
                bodies = {
                    "/tutorial.md": ("text/markdown", b"# Remote tutorial\n\nRun `echo hello`.\n"),
                    "/notes": ("text/plain", b"# Extra instructions\n\nUse the tutorial verbatim.\n"),
                    "/html": ("text/html", b"<!doctype html><html>Not Markdown</html>"),
                    "/hidden-html.md": ("text/plain", b"<!-- comment --><html>Not Markdown</html>"),
                    "/binary.md": ("text/plain", b"\x00\x01binary"),
                    "/invalid-utf8.md": ("text/markdown", b"\xff\xfe"),
                    "/empty.md": ("text/markdown", b" \n"),
                    "/large.md": ("text/markdown", b"x" * (test_runner.tester.DOWNLOAD_MAX_BYTES + 1)),
                    "/stream.md": ("text/markdown", b"x" * 100),
                    "/truncated.md": ("text/markdown", b"# Incomplete"),
                    "/slow": ("text/markdown", b"# Slow"),
                }
                path = self.path.split("?", 1)[0]
                if path not in bodies:
                    self.send_error(404)
                    return
                content_type, body = bodies[path]
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                if self.path != "/stream.md":
                    self.send_header("Content-Length", str(len(body) + (100 if self.path == "/truncated.md" else 0)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def invoke(self, *args, **environment):
        return test_runner.RunnerTests.invoke(self, *args, **environment)

    def result(self, directory="results"):
        return json.loads((self.project / directory / "result.json").read_text())

    def test_remote_tutorial_and_instructions_are_preserved_with_provenance(self):
        tutorial, instructions = self.base + "/redirect", self.base + "/notes"
        response = self.invoke("run", tutorial, "--instructions", instructions,
                               "--results-dir", "results")
        self.assertEqual(response.returncode, 0, response.stderr)
        info = self.result()
        self.assertEqual(info["tutorial"], tutorial)
        self.assertEqual(info["instructions"], instructions)
        self.assertEqual(info["sources"]["tutorial"]["final_url"], self.base + "/tutorial.md")
        for kind in ("tutorial", "instructions"):
            source = info["sources"][kind]
            snapshot = self.project / "results" / source["file"]
            self.assertTrue(snapshot.is_file())
            self.assertEqual(source["sha256"], hashlib.sha256(snapshot.read_bytes()).hexdigest())
        call = json.loads((self.root / "called.json").read_text())
        config = json.loads(Path(call["config"]).read_text())
        self.assertEqual(config["instructions"][-1], str(self.project / "results/inputs/instructions.md"))
        self.assertIn(self.base + "/tutorial.md", call["args"][-1])
        self.assertIn("Resolve relative links", call["args"][-1])
        self.assertIn("Do not crawl", call["args"][-1])
        self.assertEqual(len(self.requests), 3)
        for _, headers in self.requests:
            self.assertNotIn("Authorization", headers)
            self.assertNotIn("publishing-secret-not-for-agent", str(headers))

    def test_mixed_local_and_remote_inputs(self):
        for index, (tutorial, instructions) in enumerate((
            ("tutorial.md", self.base + "/notes"),
            (self.base + "/tutorial.md", "instructions.md"),
            (self.base + "/tutorial.md", None),
        )):
            with self.subTest(tutorial=tutorial, instructions=instructions):
                args = ["run", tutorial, "--results-dir", f"results-{index}"]
                if instructions:
                    args += ["--instructions", instructions]
                response = self.invoke(*args)
                self.assertEqual(response.returncode, 0, response.stderr)
                self.assertEqual(self.result(f"results-{index}")["instructions"], instructions)

    def test_download_errors_are_tester_failures_with_reports(self):
        for index, path in enumerate(("/missing.md", "/html", "/hidden-html.md", "/binary.md",
                                      "/invalid-utf8.md", "/empty.md", "/large.md", "/loop",
                                      "/unsafe-redirect", "/truncated.md")):
            with self.subTest(path=path):
                directory = f"error-{index}"
                response = self.invoke("run", self.base + path, "--results-dir", directory)
                self.assertEqual(response.returncode, 2, response.stderr)
                info = self.result(directory)
                self.assertEqual(info["completion_status"], "tester_failure")
                self.assertEqual(info["failure_category"], "input_error")
                self.assertIn("Tester failure", (self.project / directory / "report.md").read_text())
                ticket = json.loads((self.project / directory / "tickets/tickets.json").read_text())["tickets"][0]
                self.assertIn("tester failure", ticket["title"])
        self.assertFalse((self.root / "called.json").exists())

    def test_instructions_download_failure_preserves_tutorial_snapshot(self):
        response = self.invoke("run", self.base + "/tutorial.md", "--instructions", self.base + "/html",
                               "--results-dir", "results")
        self.assertEqual(response.returncode, 2)
        self.assertTrue((self.project / "results/inputs/tutorial.md").is_file())
        self.assertEqual(self.result()["sources"]["instructions"]["content_type"], "text/html")

    def test_rejects_unsupported_schemes_and_embedded_credentials(self):
        for index, url in enumerate(("file:///etc/passwd", "ftp://example.com/tutorial.md",
                                     "http://user:password@127.0.0.1/tutorial.md")):
            with self.subTest(url=url):
                response = self.invoke("run", url, "--results-dir", f"invalid-{index}")
                self.assertEqual(response.returncode, 2)
                self.assertEqual(self.result(f"invalid-{index}")["failure_category"], "input_error")
        self.assertEqual(self.requests, [])

    def test_streamed_size_limit_and_timeout(self):
        output = self.root / "downloads"
        output.mkdir()
        with patch.object(test_runner.tester, "DOWNLOAD_MAX_BYTES", 16):
            with self.assertRaisesRegex(ValueError, "size limit"):
                test_runner.tester.download_markdown(self.base + "/stream.md", output, "tutorial", {})
        with patch.object(test_runner.tester, "DOWNLOAD_TIMEOUT", 0.05):
            with self.assertRaisesRegex(ValueError, "timed out"):
                test_runner.tester.download_markdown(self.base + "/slow", output, "tutorial", {})

    def test_remote_run_generates_ticket(self):
        tutorial = self.base + "/tutorial.md?revision=v1.0"
        response = self.invoke("run", tutorial, "--results-dir", "results", STUB_KIND="warn")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertIn(tutorial, (self.project / "results/tickets/001.md").read_text())
        ticket = json.loads((self.project / "results/tickets/tickets.json").read_text())["tickets"][0]
        self.assertEqual(ticket["title"], "DocStunt feedback: Output drift 1")


if __name__ == "__main__":
    unittest.main()
