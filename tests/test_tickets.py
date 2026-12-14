"""Linked findings, ticket modes, and resumable publication without GitHub access."""

import copy
import json
from pathlib import Path
import unittest

import test_runner


class TicketTests(unittest.TestCase):
    def setUp(self):
        test_runner.RunnerTests.setUp(self)

    def invoke(self, *args, **environment):
        return test_runner.RunnerTests.invoke(self, *args, **environment)

    def run_multi(self, directory="results", *args):
        response = self.invoke("run", "tutorial.md", "--results-dir", directory, *args, STUB_KIND="multi")
        self.assertEqual(response.returncode, 0, response.stderr)
        return self.project / directory

    def manifest(self, directory):
        return json.loads((directory / "tickets/tickets.json").read_text())

    def upload(self, directory, **environment):
        return self.invoke("upload-ticket", str(directory / "tickets"), "--repo", "example/docs", **environment)

    def calls(self):
        log = self.root / "gh.json.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def test_default_generates_one_self_contained_ticket_per_finding(self):
        directory = self.run_multi()
        manifest = self.manifest(directory)
        self.assertEqual(len(manifest["tickets"]), 2)
        info = json.loads((directory / "result.json").read_text())
        self.assertEqual([finding["file"] for finding in info["findings"]],
                         ["findings/001.md", "findings/002.md"])
        self.assertFalse(info["single_ticket"])
        for index, ticket in enumerate(manifest["tickets"], 1):
            self.assertEqual(ticket["id"], f"{index:03d}")
            self.assertEqual(ticket["title"], f"DocStunt feedback: Output drift {index}")
            body = (directory / "tickets" / ticket["body_file"]).read_text()
            self.assertIn(f"# Output drift {index}", body)
            self.assertNotIn(f"# Output drift {3 - index}", body)
            self.assertIn("## Suggested changes", body)
            self.assertNotIn("](findings/", body)
            for path in (directory / f"findings/{index:03d}.md", directory / "tickets" / ticket["body_file"]):
                self.assertNotIn(self.environment["OPENROUTER_API_KEY"], path.read_text())
                self.assertIn("[REDACTED]", path.read_text())
        self.assertEqual(self.calls(), [])

    def test_single_ticket_keeps_the_same_report_and_individual_findings(self):
        multiple = self.run_multi("multiple")
        single = self.run_multi("single", "--single-ticket")
        self.assertEqual((multiple / "report.md").read_bytes(), (single / "report.md").read_bytes())
        for name in ("001.md", "002.md"):
            self.assertEqual((multiple / "findings" / name).read_bytes(), (single / "findings" / name).read_bytes())
        self.assertTrue(json.loads((single / "result.json").read_text())["single_ticket"])
        tickets = self.manifest(single)["tickets"]
        self.assertEqual(len(tickets), 1)
        self.assertEqual(tickets[0]["findings"], ["findings/001.md", "findings/002.md"])
        body = (single / "tickets" / tickets[0]["body_file"]).read_text()
        self.assertIn("# Output drift 1", body)
        self.assertIn("# Output drift 2", body)
        response = self.upload(single)
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_batch_upload_and_repeat_upload_do_not_duplicate_issues(self):
        directory = self.run_multi()
        original = (directory / "result.json").read_bytes()
        (directory / "tickets/unlisted.md").write_text("Do not publish this file")
        response = self.upload(directory)
        self.assertEqual(response.returncode, 0, response.stderr)
        entries = self.manifest(directory)["tickets"]
        self.assertEqual([ticket["issue_url"] for ticket in entries],
                         ["https://github.com/example/docs/issues/123", "https://github.com/example/docs/issues/124"])
        self.assertTrue(all(ticket["repository"] == "example/docs" for ticket in entries))
        self.assertEqual(self.upload(directory).returncode, 0)
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(original, (directory / "result.json").read_bytes())
        response = self.invoke("upload-ticket", str(directory / "tickets"), "--repo", "other/repo")
        self.assertEqual(response.returncode, 2)
        self.assertEqual(len(self.calls()), 2)

    def test_batch_resumes_after_partial_failure(self):
        directory = self.run_multi()
        response = self.upload(directory, GH_STUB_FAIL_AT="2")
        self.assertEqual(response.returncode, 2, response.stderr)
        entries = self.manifest(directory)["tickets"]
        self.assertIn("issue_url", entries[0])
        self.assertNotIn("issue_url", entries[1])
        self.assertEqual(self.upload(directory).returncode, 0)
        self.assertEqual(len(self.calls()), 3)
        entries = self.manifest(directory)["tickets"]
        self.assertEqual(entries[0]["issue_url"], "https://github.com/example/docs/issues/123")
        self.assertEqual(entries[1]["issue_url"], "https://github.com/example/docs/issues/125")

    def test_nonzero_upload_with_url_is_saved_before_stopping(self):
        directory = self.run_multi()
        self.assertEqual(self.upload(directory, GH_STUB_EXIT="1").returncode, 2)
        self.assertEqual(len(self.calls()), 1)
        self.assertIn("issue_url", self.manifest(directory)["tickets"][0])
        self.assertEqual(self.upload(directory).returncode, 0)
        self.assertEqual(len(self.calls()), 2)

    def test_uncommitted_publication_progress_blocks_an_unsafe_retry(self):
        directory = self.run_multi()
        (directory / "tickets/tickets.json.tmp").write_text(json.dumps(self.manifest(directory)))
        response = self.upload(directory)
        self.assertEqual(response.returncode, 2)
        self.assertIn("Uncommitted publication progress", response.stderr)
        self.assertEqual(self.calls(), [])

    def test_validate_entire_manifest_before_creating_any_issues(self):
        directory = self.run_multi()
        manifest = self.manifest(directory)
        outside = self.root / "private.md"
        outside.write_text("Private host file")
        (directory / "tickets/escape.md").symlink_to(outside)
        patches = [
            {"id": "001"}, {"title": ""}, {"title": "title\ninjected"},
            {"labels": "not a list"}, {"labels": [""]},
            {"body_file": "../report.md"}, {"body_file": str(outside)},
            {"body_file": "escape.md"}, {"body_file": "missing.md"}, {"body_file": "001.md"},
            {"issue_url": "invalid"},
        ]
        for changes in patches:
            with self.subTest(changes=changes):
                invalid = copy.deepcopy(manifest)
                invalid["tickets"][1].update(changes)
                (directory / "tickets/tickets.json").write_text(json.dumps(invalid))
                self.assertEqual(self.upload(directory).returncode, 2)
                self.assertEqual(self.calls(), [])

    def test_report_rejects_missing_duplicate_or_escaping_finding_links(self):
        directory = self.run_multi()
        report = directory / "report.md"
        original = report.read_text()
        for text in (
            original.replace("findings/002.md", "findings/missing.md"),
            original.replace("findings/002.md", "findings/001.md"),
            original.replace("findings/002.md", "../private.md"),
            original.replace("findings/002.md", "https://example.com/finding.md"),
            original.replace("2. [", "4. ["),
            original.replace("2. [", "- ["),
        ):
            with self.subTest(text=text):
                report.write_text(text)
                with self.assertRaises((ValueError, OSError)):
                    test_runner.tester.normalize_report(report)
        report.write_text(original)
        (directory / "findings/002.md").unlink()
        (directory / "findings/002.md").symlink_to(self.project / "instructions.md")
        with self.assertRaises(ValueError):
            test_runner.tester.normalize_report(report)

    def test_finding_code_blocks_can_include_markdown_headings(self):
        directory = self.run_multi()
        finding = directory / "findings/001.md"
        finding.write_text(finding.read_text().replace("An output drifted.",
                           "An output drifted.\n```markdown\n## Example heading\n```"))
        self.assertEqual(test_runner.tester.normalize_report(directory / "report.md"), "warn")

    def test_credentials_in_finding_titles_are_redacted_without_breaking_links(self):
        response = self.invoke("run", "tutorial.md", "--results-dir", "results",
                               STUB_KIND="multi", STUB_SECRET_TITLE="1")
        self.assertEqual(response.returncode, 0, response.stderr)
        directory = self.project / "results"
        for path in directory.rglob("*"):
            if path.is_file():
                self.assertNotIn(self.environment["OPENROUTER_API_KEY"], path.read_text())
        self.assertEqual(len(self.manifest(directory)["tickets"]), 2)


if __name__ == "__main__":
    unittest.main()
