"""Execute the composite action's run blocks with offline Workshop/gh stubs."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def action_script(step_id):
    """Extract a literal run block without adding a YAML test dependency."""
    lines = (ROOT / "action.yaml").read_text().splitlines()
    start = lines.index(f"      id: {step_id}")
    run = lines.index("      run: |", start) + 1
    end = run
    while end < len(lines) and (not lines[end] or lines[end].startswith("        ")):
        end += 1
    return "\n".join(line[8:] for line in lines[run:end]) + "\n"

WORKSHOP = '''#!/usr/bin/env python3
import json, os, pathlib, runpy, subprocess, sys
args = sys.argv[1:]
with open(os.environ["CALL_LOG"], "a") as stream:
    stream.write(json.dumps(args) + "\\n")
if args[0] != "run":
    command = args[0]
    if command in ("changes", "tasks"):
        print("Diagnostic " + command)
        sys.exit(0)
    name = [arg for arg in args[1:] if not arg.startswith("--")]
    if os.environ.get("REQUIRE_WORKSHOP") and name != [os.environ["REQUIRE_WORKSHOP"]]:
        print("Workshop name is required for this multi-Workshop project", file=sys.stderr)
        sys.exit(2)
    state_file = pathlib.Path(os.environ["STATE_FILE"])
    state = state_file.read_text() if state_file.exists() else os.environ.get("WORKSHOP_STATE", "off")
    if command == "info":
        if os.environ.get("INFO_ERROR"):
            print(os.environ["INFO_ERROR"], file=sys.stderr)
            sys.exit(1)
        if state == "off":
            print("error: workshop not launched", file=sys.stderr)
            sys.exit(1)
        print("status:   " + state)
        sys.exit(0)
    if command in ("launch", "start"):
        if os.environ.get("LIFECYCLE_FAIL"):
            print("Lifecycle failed", file=sys.stderr)
            sys.exit(1)
        state_file.write_text(os.environ.get("FINAL_STATE", "ready"))
        sys.exit(0)
    raise AssertionError(args)
assert args[0] == "run"
separator = args.index("--")
if os.environ.get("REQUIRE_WORKSHOP") and args[separator - 1] != os.environ["REQUIRE_WORKSHOP"]:
    print("Workshop name is required for this multi-Workshop project", file=sys.stderr)
    sys.exit(2)
action, *rest = args[separator + 1:]
directory = pathlib.Path(rest[rest.index("--results-dir") + 1] if action == "test-tutorial" else rest[0])
if action == "test-tutorial":
    kind = os.environ.get("STUB_RESULT", "pass")
    if kind == "missing":
        sys.exit(2)
    directory.mkdir(parents=True)
    info = {"schema_version": 1, "result": kind,
            "completion_status": "completed", "failure_category": "no_failure",
            "tutorial": "docs/tutorial.md", "started_at": "2026-12-10",
            "resolved_models": ["opencode/test-model"]}
    if kind == "fail":
        info["failure_category"] = os.environ.get("STUB_CATEGORY", "tutorial_failure")
        if info["failure_category"] != "tutorial_failure":
            info["completion_status"] = "tester_failure"
    (directory / "result.json").write_text(json.dumps(info))
    if kind == "malformed":
        (directory / "result.json").write_text("not json")
    issues = []
    if kind in ("warn", "fail", "multi"):
        (directory / "findings").mkdir()
        for number in range(1, 3 if kind == "multi" else 2):
            title = f"Finding {number}"
            (directory / f"findings/{number:03d}.md").write_text(
                f"# {title}\\n\\n## Step\\nTest.\\n\\n## Observation\\nDetails.\\n\\n## Suggested changes\\nFix it.\\n")
            issues.append(f"{number}. [{title}](findings/{number:03d}.md)")
    (directory / "report.md").write_text(
        "## Result: " + ("WARN" if kind == "multi" else kind.upper()) + "\\n\\n## Steps performed\\n1. Test.\\n\\n"
        "## Issues\\n" + ("\\n".join(issues) or "None.") + "\\n")
    (directory / "environment.txt").write_text("Captured environment\\n")
    (directory / "transcript.log").write_text("Captured transcript\\n")
    if kind in ("warn", "fail", "multi"):
        labels = [rest[index + 1] for index, value in enumerate(rest) if value == "--label"]
        info["findings"] = [{"file": f"findings/{number:03d}.md", "title": f"Finding {number}"}
                            for number in range(1, len(issues) + 1)]
        if kind == "multi":
            info["result"] = "warn"
        (directory / "result.json").write_text(json.dumps(info))
        runpy.run_path(os.environ["RUNNER"])["generate_tickets"](directory, labels, "--single-ticket" in rest)
    sys.exit(int(os.environ.get("STUB_EXIT", "0")))
sys.exit(subprocess.run([sys.executable, os.environ["RUNNER"], action, *rest]).returncode)
'''

GH = '''#!/usr/bin/env python3
import os, pathlib, sys
assert sys.argv[1:3] == ["issue", "create"]
assert os.environ["GH_TOKEN"] == "publication-secret"
log = pathlib.Path(os.environ["GH_LOG"])
with log.open("a") as stream: stream.write("upload\\n")
print("https://github.com/example/docs/issues/" + str(122 + len(log.read_text().splitlines())))
sys.exit(int(os.environ.get("UPLOAD_EXIT", "0")))
'''


class ActionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name, text in (("workshop", WORKSHOP), ("gh", GH)):
            path = self.bin / name
            path.write_text(text)
            path.chmod(0o755)
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "GITHUB_WORKSPACE": str(self.project),
                    "GITHUB_OUTPUT": str(self.root / "outputs"),
                    "GITHUB_STEP_SUMMARY": str(self.root / "summary"),
                    "CALL_LOG": str(self.root / "calls"),
                    "GH_LOG": str(self.root / "gh-calls"),
                    "STATE_FILE": str(self.root / "state"),
                    "RUNNER": str(ROOT / "scripts/docstunt.py"),
                    "RESULTS_DIR": "", "WORKSHOP_NAME": "", "MODEL": "", "SINGLE_TICKET": "false",
                    "TUTORIAL_PATH": "docs/tutorial with spaces.md",
                    "INSTRUCTIONS_PATH": "docs/instructions.md", "TEST_TIMEOUT": "60m",
                    "OPENROUTER_API_KEY": "", "GH_TOKEN": "",
                    "TARGET_REPOSITORY": "example/docs", "ISSUE_LABELS": "docstunt"}

    def invoke(self, phase, **environment):
        # GitHub gives each step its own output file and uses bash -e -o pipefail.
        step_output = self.root / "step-output"
        step_output.write_text("")
        response = subprocess.run(
            ["/bin/bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", action_script(phase)],
            env={**self.env, **environment, "GITHUB_OUTPUT": str(step_output)},
            capture_output=True, text=True,
        )
        with open(self.env["GITHUB_OUTPUT"], "a") as stream:
            stream.write(step_output.read_text())
        return response

    def outputs(self):
        return dict(line.split("=", 1) for line in (self.root / "outputs").read_text().splitlines())

    def calls(self):
        return [json.loads(line) for line in (self.root / "calls").read_text().splitlines()]

    def run_test(self, **environment):
        response = self.invoke("test", **environment)
        self.assertEqual(response.returncode, 0, response.stderr)
        self.env["RESULTS_DIR"] = self.outputs()["results-dir"]
        self.env["TEST_EXIT_CODE"] = self.outputs()["exit-code"]
        return self.project / self.env["RESULTS_DIR"]

    def test_default_workshop_pass_without_ticket_or_token(self):
        directory = self.run_test()
        self.assertEqual(self.env["RESULTS_DIR"], ".docstunt-results/ci")
        self.assertEqual(self.outputs()["artifact-name"], "docstunt-ci")
        args = self.calls()[0]
        self.assertEqual(args[:3], ["run", "--", "test-tutorial"])
        self.assertEqual(args[3], self.env["TUTORIAL_PATH"])
        self.assertNotIn("--tutorial", args)
        self.assertEqual(args[args.index("--instructions") + 1], self.env["INSTRUCTIONS_PATH"])
        self.assertNotIn("--model", args)
        self.assertEqual(self.outputs()["result"], "pass")
        self.assertFalse((directory / "tickets").exists())
        self.assertEqual(self.invoke("upload").returncode, 0)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.invoke("report").returncode, 0)
        self.assertIn("**Result:** pass", (self.root / "summary").read_text())

    def test_prepare_launches_starts_or_reuses_workshop(self):
        for state, command in (("off", "launch"), ("stopped", "start"), ("ready", None)):
            for name in ("", "documentation"):
                with self.subTest(state=state, name=name):
                    (self.root / "calls").write_text("")
                    (self.root / "state").unlink(missing_ok=True)
                    response = self.invoke("prepare", WORKSHOP_STATE=state, WORKSHOP_NAME=name)
                    self.assertEqual(response.returncode, 0, response.stderr)
                    commands = [args[0] for args in self.calls()]
                    self.assertEqual(commands, ["info", command, "info"] if command else ["info", "info"])
                    for args in self.calls():
                        self.assertEqual(name in args, bool(name))
                    self.assertIn("status:   ready", response.stdout)

    def test_prepare_refuses_unavailable_states_with_diagnostics(self):
        for state in ("error", "waiting", "pending", "unknown", ""):
            with self.subTest(state=state):
                (self.root / "calls").write_text("")
                response = self.invoke("prepare", WORKSHOP_STATE=state)
                self.assertEqual(response.returncode, 2, response.stderr)
                self.assertEqual([args[0] for args in self.calls()], ["info", "changes", "tasks"])
                self.assertIn("refusing to reset", response.stderr)

    def test_prepare_failure_or_not_ready_stops_with_diagnostics(self):
        for environment in ({"LIFECYCLE_FAIL": "1"}, {"FINAL_STATE": "error"}):
            with self.subTest(environment=environment):
                (self.root / "calls").write_text("")
                (self.root / "state").unlink(missing_ok=True)
                response = self.invoke("prepare", **environment)
                self.assertNotEqual(response.returncode, 0)
                self.assertEqual([args[0] for args in self.calls()][-2:], ["changes", "tasks"])

    def test_prepare_requires_name_with_multiple_workshops(self):
        response = self.invoke("prepare", REQUIRE_WORKSHOP="documentation")
        self.assertEqual(response.returncode, 2, response.stderr)
        self.assertIn("Workshop name is required", response.stderr)
        self.assertEqual([args[0] for args in self.calls()], ["info", "changes", "tasks"])

    def test_prepare_launches_on_real_cli_not_launched_error(self):
        response = self.invoke("prepare", WORKSHOP_STATE="off", WORKSHOP_NAME="docstunt")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(self.calls(), [["info", "docstunt"],
                                       ["launch", "docstunt", "--verbose"],
                                       ["info", "docstunt"]])
        self.assertIn("status:   ready", response.stdout)

    def test_prepare_does_not_launch_on_other_info_errors(self):
        for error in ("error: cannot find workshop definition",
                      "error: invalid workshop definition",
                      "error: cannot connect to workshop daemon",
                      "error: invalid definition: workshop not launched"):
            with self.subTest(error=error):
                (self.root / "calls").write_text("")
                response = self.invoke("prepare", INFO_ERROR=error)
                self.assertEqual(response.returncode, 2, response.stderr)
                self.assertIn(error, response.stderr)
                self.assertEqual([args[0] for args in self.calls()], ["info", "changes", "tasks"])

    def test_named_workshop_warn_generates_and_uploads(self):
        self.env["WORKSHOP_NAME"] = "documentation"
        directory = self.run_test(STUB_RESULT="warn", MODEL="provider/model",
                                  OPENROUTER_API_KEY="model-secret",
                                  ISSUE_LABELS=" docstunt, documentation ")
        original = (directory / "result.json").read_bytes()
        self.assertEqual(json.loads((directory / "tickets/tickets.json").read_text())["tickets"][0]["labels"],
                         ["docstunt", "documentation"])
        response = self.invoke("upload", GH_TOKEN="publication-secret")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(self.invoke("report").returncode, 0)
        self.assertEqual(json.loads(self.outputs()["issue-urls"]), ["https://github.com/example/docs/issues/123"])
        for args in self.calls():
            self.assertEqual(args[args.index("--") - 1], "documentation")
            self.assertNotIn("model-secret", args)
            self.assertNotIn("publication-secret", args)
        self.assertEqual(self.calls()[0][1:3], ["--env", "OPENROUTER_API_KEY"])
        self.assertEqual(self.calls()[1][1:3], ["--env", "GH_TOKEN"])
        self.assertEqual((directory / "result.json").read_bytes(), original)

    def test_failures_still_generate_tickets_and_keep_categories(self):
        for status, category in ((1, "tutorial_failure"), (2, "agent_error")):
            with self.subTest(category=category):
                directory = self.run_test(RESULTS_DIR=f"results/{category}", STUB_RESULT="fail",
                                          STUB_EXIT=str(status), STUB_CATEGORY=category)
                self.assertEqual(self.outputs()["exit-code"], str(status))
                body = (directory / "tickets/001.md").read_text()
                self.assertIn(f"**Failure category:** {category}", body)
                self.assertEqual(self.invoke("report").returncode, 0)
                self.env["RESULTS_DIR"] = ""

    def test_missing_and_malformed_result_are_tester_failures(self):
        for kind in ("missing", "malformed"):
            with self.subTest(kind=kind):
                self.run_test(RESULTS_DIR=f"results/{kind}", STUB_RESULT=kind)
                self.assertEqual(self.outputs()["has-result"], "false")
                self.assertEqual(self.outputs()["exit-code"], "2")
                self.assertEqual(self.outputs()["result"], "fail")
                self.assertEqual(self.invoke("report").returncode, 0)
                self.assertIn("No usable result.json", (self.root / "summary").read_text())
                self.env["RESULTS_DIR"] = ""

    def test_explicit_results_directory_and_model(self):
        directory = self.run_test(RESULTS_DIR="results/first run", MODEL="provider/model")
        self.assertEqual(directory, self.project / "results/first run")
        args = self.calls()[0]
        self.assertEqual(args[args.index("--model") + 1], "provider/model")
        self.assertEqual(args[args.index("--timeout") + 1], "60m")

    def test_instructions_input_is_optional(self):
        self.run_test(INSTRUCTIONS_PATH="")
        self.assertNotIn("--instructions", self.calls()[0])
        action = (ROOT / "action.yaml").read_text()
        instructions_input = action.split("  instructions-path:\n", 1)[1].split("  workshop-name:", 1)[0]
        self.assertIn("required: false", instructions_input)

    def test_markdown_urls_are_forwarded_unchanged(self):
        tutorial = "https://example.com/tutorial.md?revision=one"
        instructions = "https://example.com/notes.md"
        self.run_test(TUTORIAL_PATH=tutorial, INSTRUCTIONS_PATH=instructions)
        args = self.calls()[0]
        self.assertEqual(args[3], tutorial)
        self.assertEqual(args[args.index("--instructions") + 1], instructions)

    def test_multiple_invocations_require_different_results_directories(self):
        self.run_test()
        first_artifact = self.outputs()["artifact-name"]
        response = self.invoke("test")
        self.assertNotEqual(response.returncode, 0)
        self.assertIn("Results directory already exists", response.stderr)
        self.run_test(RESULTS_DIR="results/second-tutorial")
        self.assertNotEqual(first_artifact, self.outputs()["artifact-name"])
        self.assertEqual(len(self.calls()), 2)

    def test_artifact_name_is_derived_from_results_directory(self):
        directory = self.run_test(RESULTS_DIR="results/tutorial")
        first_artifact = self.outputs()["artifact-name"]
        self.assertEqual(first_artifact, "docstunt-results-tutorial")
        # A fresh checkout with the same relative path gets the same artifact name.
        self.project = self.root / "another-project"
        self.project.mkdir()
        self.env["GITHUB_WORKSPACE"] = str(self.project)
        self.run_test(RESULTS_DIR="results/tutorial")
        self.assertEqual(first_artifact, self.outputs()["artifact-name"])
        self.assertTrue(directory.is_dir())

    def test_multiple_workshops_without_name_surfaces_selection_error(self):
        response = self.invoke("test", REQUIRE_WORKSHOP="documentation")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertIn("Workshop name is required", response.stderr)
        self.assertEqual(self.outputs()["has-result"], "false")
        self.assertEqual(self.outputs()["exit-code"], "2")
        self.assertEqual(len(self.calls()), 1)

    def test_missing_workshop_executable_records_tester_failure(self):
        (self.bin / "workshop").unlink()
        (self.bin / "python3").symlink_to(sys.executable)
        (self.bin / "realpath").symlink_to("/usr/bin/realpath")
        (self.bin / "jq").symlink_to(shutil.which("jq"))
        # Keep Python available but prevent finding the host Workshop executable.
        response = self.invoke("test", PATH=str(self.bin))
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(self.outputs()["exit-code"], "2")
        self.assertEqual(self.outputs()["has-result"], "false")

    def test_rejects_existing_and_escaping_results_paths(self):
        (self.project / "existing").mkdir()
        (self.project / "outside").symlink_to(self.root, target_is_directory=True)
        for path in ("existing", "../escape", str(self.root), ".", "outside/results", "results\ninjected=value"):
            with self.subTest(path=path):
                self.assertNotEqual(self.invoke("test", RESULTS_DIR=path).returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_publication_requires_token_only_when_ticket_exists(self):
        self.run_test(STUB_RESULT="warn")
        response = self.invoke("upload")
        self.assertEqual(response.returncode, 2)
        self.assertIn("github-token is required", response.stderr)
        self.assertEqual(len(self.calls()), 1)

    def test_partial_publication_keeps_issue_url(self):
        directory = self.run_test(STUB_RESULT="warn")
        self.assertEqual(self.invoke("upload", GH_TOKEN="publication-secret", UPLOAD_EXIT="1").returncode, 2)
        self.assertEqual(self.invoke("report").returncode, 0)
        self.assertEqual(json.loads(self.outputs()["issue-urls"]), ["https://github.com/example/docs/issues/123"])
        self.assertIn("issue_url", json.loads((directory / "tickets/tickets.json").read_text())["tickets"][0])

    def test_multiple_issue_urls_and_single_ticket_input(self):
        for mode, count in (("false", 2), ("true", 1)):
            with self.subTest(single_ticket=mode):
                self.env["RESULTS_DIR"] = ""
                self.run_test(RESULTS_DIR=f"results/{mode}", STUB_RESULT="multi", SINGLE_TICKET=mode)
                self.assertEqual("--single-ticket" in self.calls()[-1], mode == "true")
                self.assertEqual(self.invoke("upload", GH_TOKEN="publication-secret").returncode, 0)
                self.assertEqual(self.invoke("report").returncode, 0)
                self.assertEqual(len(json.loads(self.outputs()["issue-urls"])), count)
                self.assertIn("## Observation", (self.root / "summary").read_text())

    def test_action_conditions_and_artifact_collection(self):
        action = (ROOT / "action.yaml").read_text()
        self.assertIn("inputs.publish-ticket == 'true'", action)
        self.assertNotIn("id: generate", action)
        self.assertIn("steps.test.outputs.has-result == 'true'", action)
        self.assertIn("inputs.fail-on-error == 'true'", action)
        self.assertIn("include-hidden-files: true", action)
        self.assertNotIn("continue-on-error: true", action)
        self.assertLess(action.index("uses: actions/upload-artifact"), action.index("run: exit"))
        self.assertEqual(action.count("WORKSHOP_NAME: ${{ inputs.workshop-name }}"), 3)
        self.assertLess(action.index("id: prepare"), action.index("id: test"))


if __name__ == "__main__":
    unittest.main()
