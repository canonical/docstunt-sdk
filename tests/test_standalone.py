"""Offline checks of the standalone Workshop's documentation-root forwarding."""

import json
from pathlib import Path
import subprocess
import unittest

import test_runner


DEFINITION = Path(__file__).resolve().parents[1] / "examples/standalone/workshop.yaml"
MOUNT_TARGET = "/home/workshop/documentation"


def action_script(name):
    lines = DEFINITION.read_text().splitlines()
    start = lines.index(f"  {name}: |") + 1
    end = start
    while end < len(lines) and lines[end].startswith("    "):
        end += 1
    return "\n".join(line[4:] for line in lines[start:end])


class StandaloneTests(unittest.TestCase):
    def setUp(self):
        # Reuse the credential-free OpenCode and gh fixtures, not their test cases.
        test_runner.RunnerTests.setUp(self)
        self.definition_project = self.root / "standalone"
        self.definition_project.mkdir()
        self.docs = self.root / "documentation checkout"
        self.project.rename(self.docs)
        for name, command in (("test-tutorial", "run"),
                              ("review-findings", "review-findings"),
                              ("upload-ticket", "upload-ticket")):
            script = self.bin / name
            script.write_text(
                '#!/usr/bin/env bash\nexec python3 "$TEST_RUNNER" '
                + command + ' "$@"\n'
            )
            script.chmod(0o755)
        self.environment["TEST_RUNNER"] = str(test_runner.SHARED / "docstunt.py")
        # A conflicting root makes a missing per-action override observable.
        self.environment["DOCSTUNT_PROJECT_DIR"] = str(self.definition_project)

    def invoke(self, action, *args, **environment):
        # Substitute a local directory for the mount target; no LXD mount is made.
        script = action_script(action).replace(MOUNT_TARGET, '"$DOCUMENTATION_DIR"')
        return subprocess.run(
            ["bash", "-eo", "pipefail", "-c", script, action, *args],
            cwd=self.definition_project,
            env={**self.environment, "DOCUMENTATION_DIR": str(self.docs), **environment},
            capture_output=True, text=True, timeout=15,
        )

    def test_testing_and_upload_share_documentation_directory(self):
        response = self.invoke("test-tutorial", "tutorial.md",
                               "--instructions", "instructions.md", "--results-dir", "results",
                               STUB_KIND="warn")
        self.assertEqual(response.returncode, 0, response.stderr)
        results = self.docs / "results"
        original = (results / "result.json").read_bytes()
        self.assertEqual(json.loads(original)["result"], "warn")
        call = json.loads((self.root / "called.json").read_text())
        self.assertFalse(Path(call["cwd"]).is_relative_to(self.docs))
        self.assertIsNone(call["gh"])
        self.assertTrue((results / "tickets/tickets.json").is_file())
        response = self.invoke("upload-ticket", "results/tickets", "--repo", "example/docs")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(json.loads((results / "tickets/tickets.json").read_text())["tickets"][0]["issue_url"],
                         "https://github.com/example/docs/issues/123")
        self.assertEqual((results / "result.json").read_bytes(), original)
        self.assertEqual(list(self.definition_project.iterdir()), [])

    def test_inputs_and_results_must_stay_in_documentation_directory(self):
        for tutorial, results in (("../standalone/tutorial.md", "results"),
                                  ("tutorial.md", "../escaped-results")):
            with self.subTest(tutorial=tutorial, results=results):
                response = self.invoke("test-tutorial", tutorial,
                                       "--instructions", "instructions.md", "--results-dir", results)
                self.assertEqual(response.returncode, 2, response.stderr)
        self.assertFalse((self.root / "called.json").exists())
        self.assertFalse((self.root / "escaped-results").exists())

    def test_definition_uses_published_sdk_and_grafts_mount(self):
        definition = DEFINITION.read_text()
        self.assertIn('name: docstunt\n    channel: "latest/edge"\n    plugs:', definition)
        self.assertIn(f"documentation:\n        interface: mount\n        workshop-target: {MOUNT_TARGET}", definition)
        self.assertNotIn("try-docstunt", definition)
        self.assertEqual(definition.count(f"    cd {MOUNT_TARGET}"), 3)
        self.assertIn(f"DOCSTUNT_PROJECT_DIR={MOUNT_TARGET}", action_script("test-tutorial"))
        self.assertIn(f"DOCSTUNT_PROJECT_DIR={MOUNT_TARGET}", action_script("review-findings"))

    def test_review_uses_mounted_run_and_requires_an_interactive_terminal(self):
        response = self.invoke("test-tutorial", "tutorial.md", "--results-dir", "results", STUB_KIND="warn")
        self.assertEqual(response.returncode, 0, response.stderr)
        response = self.invoke("review-findings", "results", "--instructions", "next-run.md")
        self.assertEqual(response.returncode, 2)
        self.assertIn("requires an interactive terminal", response.stderr)
        self.assertFalse((self.docs / "next-run.md").exists())


if __name__ == "__main__":
    unittest.main()
