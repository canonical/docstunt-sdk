"""Offline checks of the standalone Workshop's documentation-root forwarding."""

import json
from pathlib import Path
import subprocess
import unittest

import test_runner


DEFINITION = Path(__file__).resolve().parents[1] / "examples/standalone/workshop.yaml"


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
        for name, command in (("test-documentation", "run"),
                              ("generate-ticket", "generate-ticket"),
                              ("upload-ticket", "upload-ticket")):
            script = self.bin / name
            script.write_text(
                '#!/usr/bin/env bash\nexec python3 "$TEST_RUNNER" '
                + command + ' "$@"\n'
            )
            script.chmod(0o755)
        self.environment["TEST_RUNNER"] = str(test_runner.SHARED / "tutorial_test.py")
        # A conflicting root makes a missing per-action override observable.
        self.environment["TUTORIAL_TEST_PROJECT_DIR"] = str(self.definition_project)

    def invoke(self, action, *args, **environment):
        # Substitute a local directory for the mount target; no LXD mount is made.
        script = action_script(action).replace("/documentation", '"$DOCUMENTATION_DIR"')
        return subprocess.run(
            ["bash", "-eo", "pipefail", "-c", script, action, *args],
            cwd=self.definition_project,
            env={**self.environment, "DOCUMENTATION_DIR": str(self.docs), **environment},
            capture_output=True, text=True, timeout=15,
        )

    def test_testing_generation_and_upload_share_documentation_directory(self):
        response = self.invoke("test-documentation", "--tutorial", "tutorial.md",
                               "--skill", "SKILL.md", "--results-dir", "results",
                               STUB_KIND="warn")
        self.assertEqual(response.returncode, 0, response.stderr)
        results = self.docs / "results"
        original = (results / "result.json").read_bytes()
        self.assertEqual(json.loads(original)["result"], "warn")
        call = json.loads((self.root / "called.json").read_text())
        self.assertFalse(Path(call["cwd"]).is_relative_to(self.docs))
        self.assertIsNone(call["gh"])
        response = self.invoke("generate-ticket", "--results-dir", "results")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertTrue((results / "ticket.json").is_file())
        response = self.invoke("upload-ticket", "--results-dir", "results", "--repo", "example/docs")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual((results / "issue-url.txt").read_text().strip(),
                         "https://github.com/example/docs/issues/123")
        self.assertEqual((results / "result.json").read_bytes(), original)
        self.assertEqual(list(self.definition_project.iterdir()), [])

    def test_inputs_and_results_must_stay_in_documentation_directory(self):
        for tutorial, results in (("../standalone/tutorial.md", "results"),
                                  ("tutorial.md", "../escaped-results")):
            with self.subTest(tutorial=tutorial, results=results):
                response = self.invoke("test-documentation", "--tutorial", tutorial,
                                       "--skill", "SKILL.md", "--results-dir", results)
                self.assertEqual(response.returncode, 2, response.stderr)
        self.assertFalse((self.root / "called.json").exists())
        self.assertFalse((self.root / "escaped-results").exists())

    def test_definition_uses_published_sdk_and_grafts_mount(self):
        definition = DEFINITION.read_text()
        self.assertIn('name: tutorial-test\n    channel: "latest/edge"\n    plugs:', definition)
        self.assertIn("documentation:\n        interface: mount\n        workshop-target: /documentation", definition)
        self.assertNotIn("try-tutorial-test", definition)
        self.assertEqual(definition.count("    cd /documentation"), 3)
        self.assertIn("TUTORIAL_TEST_PROJECT_DIR=/documentation", action_script("test-documentation"))


if __name__ == "__main__":
    unittest.main()
