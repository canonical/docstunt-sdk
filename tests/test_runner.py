"""Credential-free runner integration tests using executable OpenCode/gh stubs."""

import importlib.util
import io
import json
import os
import selectors
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SHARED = Path(os.environ.get("DOCSTUNT_ASSETS") or Path(__file__).resolve().parents[1] / "scripts")
spec = importlib.util.spec_from_file_location("docstunt", SHARED / "docstunt.py")
tester = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tester)

OPENCODE = r'''#!/usr/bin/env python3
import json, os, pathlib, re, subprocess, sys, time
args = sys.argv[1:]
if args == ['--version']:
    print('opencode v2.2.0')
    sys.exit(0)
if 'api' in args:
    print(json.dumps({'data': [{'type': 'assistant', 'model': {'providerID': 'opencode', 'id': 'big-pickle'}}], 'cursor': {}}))
    sys.exit(0)
pathlib.Path(os.environ['STUB_CALL']).write_text(json.dumps({'args': args, 'cwd': os.getcwd(), 'gh': os.getenv('GH_TOKEN'), 'db': os.getenv('OPENCODE_DB'), 'config': os.getenv('OPENCODE_CONFIG'), 'instructions': os.getenv('DOCSTUNT_CONFIG_DIR')}))
kind = os.getenv('STUB_KIND', 'pass')
print(json.dumps({'type': 'step_start', 'sessionID': 'ses_stub', 'part': {}}), flush=True)
if kind == 'live':
    gate = pathlib.Path(os.environ['STUB_GATE'])
    for _ in range(1000):
        if gate.exists(): break
        time.sleep(0.01)
if kind == 'timeout':
    time.sleep(30)
    sys.exit(0)
if kind == 'error':
    print(json.dumps({'type': 'error', 'error': {'message': 'auth failed'}}))
    sys.exit(1)
if kind == 'error-zero':
    print(json.dumps({'type': 'error', 'error': {'message': 'auth failed'}}))
    sys.exit(0)
target = json.loads(re.search(r'Write exactly one final report to (".*?")\.', args[-1])[1])
result = 'FAIL' if kind in ('fail', 'failed-without-findings') else 'WARN' if kind in ('warn', 'multi') else 'PASS'
issues = []
if kind in ('warn', 'fail', 'findings', 'suggestions', 'multi'):
    root = pathlib.Path(target).parent / 'findings'
    root.mkdir(exist_ok=True)
    for number in range(1, 3 if kind == 'multi' else 2):
        title = f'Output drift {number}'
        if os.getenv('STUB_SECRET_TITLE'): title += ' ' + os.getenv('OPENROUTER_API_KEY', '')
        (root / f'{number:03d}.md').write_text(
            f'# {title}\n\n## Step\nSearch.\n\n## Observation\nAn output drifted. '
            + os.getenv('OPENROUTER_API_KEY', '') + '\n\n## Suggested changes\nUpdate the output.\n')
        issues.append(f'{number}. [{title}](findings/{number:03d}.md)')
issue_text = '\n'.join(issues) or 'None.'
report = f'## Result: {result}\n\n## Steps performed\n1. Search — ok.\n\n## Issues\n{issue_text}\n'
if kind == 'malformed': report += '\n## Issues\nDuplicate section\n'
if kind != 'missing': pathlib.Path(target).write_text(report)
print(json.dumps({'type': 'tool_use', 'sessionID': 'ses_stub', 'part': {'tool': 'shell', 'state': {'status': 'completed', 'input': {'command': 'grep needle search-data'}, 'output': '100 matching lines; ' + os.getenv('OPENROUTER_API_KEY', '')}}}), flush=True)
print(json.dumps({'type': 'reasoning', 'part': {'text': 'Private reasoning must not appear in the live view'}}), flush=True)
print(json.dumps({'type': 'step_finish', 'sessionID': 'ses_stub', 'part': {'messageID': 'one', 'cost': 0.01}}))
print(json.dumps({'type': 'step_finish', 'sessionID': 'ses_stub', 'part': {'messageID': 'one', 'cost': 0.01}}))
print(json.dumps({'type': 'step_finish', 'sessionID': 'ses_stub', 'part': {'messageID': 'two', 'cost': 0.02}}))
print(os.getenv('OPENROUTER_API_KEY', 'no-key'))
'''

GH = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
pathlib.Path(os.environ['GH_STUB_CALL']).write_text(json.dumps(sys.argv[1:]))
log = pathlib.Path(os.environ['GH_STUB_CALL'] + '.log')
with log.open('a') as stream: stream.write(json.dumps(sys.argv[1:]) + '\n')
number = len(log.read_text().splitlines())
if str(number) == os.environ.get('GH_STUB_FAIL_AT'):
    sys.exit(1)
print(f'https://github.com/example/docs/issues/{122 + number}')
sys.exit(int(os.getenv('GH_STUB_EXIT', '0')))
'''


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="docstunt-tests-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "tutorial.md").write_text("# Tutorial\n")
        (self.project / "instructions.md").write_text("# Tutorial instructions\n")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        for name, text in (("opencode", OPENCODE), ("gh", GH)):
            path = self.bin / name
            path.write_text(text)
            path.chmod(0o755)
        self.environment = {
            **os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
            "DOCSTUNT_PROJECT_DIR": str(self.project),
            "DOCSTUNT_WORK_DIR": str(self.root),
            "STUB_CALL": str(self.root / "called.json"),
            "GH_STUB_CALL": str(self.root / "gh.json"),
            "OPENROUTER_API_KEY": "throwaway-fixture-secret",
            "GH_TOKEN": "publishing-secret-not-for-agent",
        }

    def invoke(self, command, *args, **environment):
        return subprocess.run(
            [sys.executable, str(SHARED / "docstunt.py"), command, *args],
            cwd=self.project, env={**self.environment, **environment},
            capture_output=True, text=True, timeout=15,
        )

    def run_test(self, *args, **environment):
        response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md",
                               "--results-dir", "results", *args, **environment)
        path = self.project / "results/result.json"
        self.info = json.loads(path.read_text()) if path.exists() else None
        return response

    def test_pass_default_model_and_artifacts(self):
        response = self.run_test()
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(self.info["result"], "pass")
        self.assertEqual(self.info["failure_category"], "no_failure")
        self.assertEqual(self.info["resolved_models"], ["opencode/big-pickle"])
        self.assertAlmostEqual(self.info["reported_cost_usd"], 0.03)
        call = json.loads((self.root / "called.json").read_text())
        self.assertNotIn("--model", call["args"])
        self.assertIn("--standalone", call["args"])
        self.assertIsNone(call["gh"])
        self.assertEqual(call["config"], str(Path(call["cwd"]) / "opencode.json"))
        config = json.loads(Path(call["config"]).read_text())
        self.assertEqual(config["instructions"], ["{env:DOCSTUNT_CONFIG_DIR}/DocStunt.md",
                                                str(self.project / "instructions.md")])
        self.assertEqual(self.info["instructions"], "instructions.md")
        self.assertEqual(call["instructions"], str(tester.ASSETS))
        self.assertTrue(call["db"].startswith(call["cwd"]))
        self.assertFalse(Path(call["cwd"]).is_relative_to(self.project))
        for filename in ("report.md", "transcript.log", "environment.txt", "result.json"):
            self.assertTrue((self.project / "results" / filename).is_file())
            self.assertNotIn("throwaway-fixture-secret", (self.project / "results" / filename).read_text())

    def test_model_override(self):
        response = self.run_test("--model", "opencode/big-pickle")
        self.assertEqual(response.returncode, 0, response.stderr)
        args = json.loads((self.root / "called.json").read_text())["args"]
        self.assertEqual(args[args.index("--model") + 1], "opencode/big-pickle")

    def test_run_without_supplemental_instructions_uses_only_general_instructions(self):
        response = self.invoke("run", "tutorial.md", "--results-dir", "results")
        self.assertEqual(response.returncode, 0, response.stderr)
        info = json.loads((self.project / "results/result.json").read_text())
        self.assertIsNone(info["instructions"])
        call = json.loads((self.root / "called.json").read_text())
        config = json.loads(Path(call["config"]).read_text())
        self.assertEqual(config["instructions"], ["{env:DOCSTUNT_CONFIG_DIR}/DocStunt.md"])
        self.assertIn("No tutorial-specific instructions were supplied", call["args"][-1])
        self.assertNotIn(str(self.project / "instructions.md"), call["args"][-1])
        self.assertIn("Instructions: not supplied", (self.project / "results/environment.txt").read_text())

    def test_environment_blocker_requires_a_linked_finding(self):
        response = self.run_test(STUB_KIND="failed-without-findings")
        self.assertEqual(response.returncode, 2, response.stderr)
        self.assertEqual(self.info["failure_category"], "invalid_report")
        results = self.project / "results"
        self.assertTrue((results / "report.partial.md").read_text().endswith("## Issues\nNone.\n"))
        self.assertIn("WARN/FAIL reports must link at least one finding",
                      (results / "findings/tester-error.md").read_text())

        call = json.loads((self.root / "called.json").read_text())
        prompt = call["args"][-1]
        self.assertIn("Every WARN or FAIL must link at least one finding", prompt)
        self.assertIn("blocks the run and no tutorial defect was demonstrated", prompt)
        self.assertIn("Use None. only for PASS", prompt)
        instructions = (Path(call["instructions"]) / "DocStunt.md").read_text()
        self.assertIn("Every `WARN` or `FAIL` report must link at least one finding", instructions)
        self.assertIn("finding even if no tutorial defect was demonstrated", instructions)

    def test_explicit_instructions_must_exist_and_stay_inside_project(self):
        for instructions in ("missing.md", "../instructions.md", str(self.project / "instructions.md")):
            with self.subTest(instructions=instructions):
                response = self.invoke("run", "tutorial.md", "--instructions", instructions)
                self.assertEqual(response.returncode, 2, response.stderr)
        self.assertFalse((self.root / "called.json").exists())

    def test_tutorial_command_entry_point(self):
        response = subprocess.run(
            [str(SHARED / "test-tutorial"), "--help"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertIn("TUTORIAL", response.stdout)
        self.assertNotIn("--tutorial", response.stdout)
        self.assertIn("--results-dir", response.stdout)
        self.assertIn("--instructions", response.stdout)
        self.assertIn("--label", response.stdout)

    def test_tutorial_positional_accepts_spaces_and_options_before_or_after(self):
        (self.project / "tutorial with spaces.md").write_text("# Tutorial\n")
        for index, arguments in enumerate((
            ("tutorial with spaces.md", "--instructions", "instructions.md"),
            ("--instructions", "instructions.md", "tutorial with spaces.md"),
        )):
            with self.subTest(arguments=arguments):
                response = self.invoke("run", *arguments, "--results-dir", f"positional-{index}")
                self.assertEqual(response.returncode, 0, response.stderr)
                info = json.loads((self.project / f"positional-{index}/result.json").read_text())
                self.assertEqual(info["tutorial"], "tutorial with spaces.md")

    def test_tutorial_positional_is_required(self):
        response = self.invoke("run", "--instructions", "instructions.md")
        self.assertEqual(response.returncode, 2)
        self.assertIn("TUTORIAL", response.stderr)
        self.assertFalse((self.root / "called.json").exists())

    def test_default_milestones_and_verbose_events(self):
        for verbose in (False, True):
            with self.subTest(verbose=verbose):
                response = self.invoke(
                    "run", "tutorial.md", "--instructions", "instructions.md",
                    "--results-dir", f"verbose-{verbose}", *(["--verbose"] if verbose else []),
                )
                self.assertEqual(response.returncode, 0, response.stderr)
                self.assertIn("Preparing DocStunt test", response.stderr)
                self.assertIn("Artifacts:", response.stderr)
                self.assertIn("Model selection: OpenCode default", response.stderr)
                self.assertIn("Resolved model: opencode/big-pickle", response.stderr)
                self.assertEqual("Model step 1" in response.stderr, verbose)
                self.assertEqual("Tool completed: shell" in response.stderr, verbose)
                self.assertEqual("100 matching lines" in response.stderr, verbose)
                self.assertNotIn("Private reasoning", response.stderr)
                self.assertNotIn('"type":', response.stderr)
                self.assertNotIn("throwaway-fixture-secret", response.stderr + response.stdout)
                self.assertTrue(response.stdout.startswith("PASS:"))
                self.assertNotIn("Model step", response.stdout)

    def test_progress_arrives_before_agent_finishes(self):
        gate = self.root / "release-agent"
        process = subprocess.Popen(
            [sys.executable, str(SHARED / "docstunt.py"), "run", "tutorial.md",
             "--instructions", "instructions.md", "--results-dir", "live", "--verbose"],
            env={**self.environment, "STUB_KIND": "live", "STUB_GATE": str(gate)},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            received = b""
            deadline = time.monotonic() + 5
            with selectors.DefaultSelector() as selector:
                selector.register(process.stderr, selectors.EVENT_READ)
                while b"Model step 1" not in received:
                    events = selector.select(timeout=max(0, deadline - time.monotonic()))
                    self.assertTrue(events, "No flushed progress arrived while the agent was running")
                    chunk = os.read(process.stderr.fileno(), 65536)
                    self.assertTrue(chunk, "Runner exited before reporting a model step")
                    received += chunk
                    self.assertLess(time.monotonic(), deadline)
            self.assertIsNone(process.poll(), "Agent should still be waiting for release")
            gate.touch()
            stdout, stderr = process.communicate(timeout=10)
            self.assertEqual(process.returncode, 0, (received + stderr).decode())
            self.assertTrue(stdout.startswith(b"PASS:"))
        finally:
            if process.poll() is None:
                process.terminate()
                process.communicate(timeout=12)
            process.stdout.close()
            process.stderr.close()

    def test_progress_heartbeat_and_safe_tool_output(self):
        clock = [0]
        stream = io.StringIO()
        progress = tester.Progress(self.environment, verbose=True, stream=stream, clock=lambda: clock[0])
        progress.tick()
        self.assertEqual(stream.getvalue(), "")
        clock[0] = 30
        progress.tick()
        self.assertIn("[00:30] Still running", stream.getvalue())
        first = stream.getvalue()
        progress.tick()
        self.assertEqual(stream.getvalue(), first)
        progress.event({"type": "tool_use", "part": {"tool": "shell", "state": {
            "status": "completed", "input": {"command": "x" * 230 + "throwaway-fixture-secret"},
            "output": "\x1b[2J\r" + "\n".join(["line " + "throwaway-fixture-secret"] * 50),
        }}})
        text = stream.getvalue()
        self.assertNotIn("throwaway", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\r", text)
        self.assertIn("output truncated", text)
        self.assertIn("[REDACTED]", text)

    def test_provider_error_is_visible_without_verbose(self):
        stream = io.StringIO()
        progress = tester.Progress(self.environment, stream=stream)
        progress.event({"type": "step_start"})
        self.assertEqual(stream.getvalue(), "")
        progress.event({"type": "error", "error": {
            "type": "provider.no-route", "message": "Model unavailable: throwaway-fixture-secret",
        }})
        self.assertIn("provider.no-route", stream.getvalue())
        self.assertIn("Model unavailable: [REDACTED]", stream.getvalue())

    def test_results_and_promotions(self):
        for kind, code, result in (("warn", 0, "warn"), ("fail", 1, "fail"),
                                   ("findings", 0, "warn"), ("suggestions", 0, "warn")):
            with self.subTest(kind=kind):
                response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md",
                                       "--results-dir", kind, STUB_KIND=kind)
                self.assertEqual(response.returncode, code, response.stderr)
                directory = self.project / kind
                info = json.loads((directory / "result.json").read_text())
                self.assertEqual(info["result"], result)
                self.assertEqual(info["failure_category"], "tutorial_failure" if result == "fail" else "no_failure")
                self.assertTrue((directory / "report.md").read_text().startswith(f"## Result: {result.upper()}"))

    def test_failures(self):
        for kind, failure in (("missing", "invalid_report"), ("malformed", "invalid_report"),
                              ("error", "agent_error"), ("error-zero", "agent_error"),
                              ("timeout", "timeout")):
            with self.subTest(kind=kind):
                response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md",
                                       "--results-dir", kind, "--timeout", "0.5s", STUB_KIND=kind)
                self.assertEqual(response.returncode, 2, response.stderr)
                directory = self.project / kind
                self.assertEqual(json.loads((directory / "result.json").read_text())["failure_category"], failure)
                self.assertIn("Tester failure", (directory / "report.md").read_text())
                if kind == "malformed":
                    self.assertTrue((directory / "report.partial.md").exists())

    def test_existing_auth_does_not_require_environment_key(self):
        response = self.run_test(OPENROUTER_API_KEY="")
        self.assertEqual(response.returncode, 0, response.stderr)
        call = json.loads((self.root / "called.json").read_text())
        self.assertEqual(call["db"], os.environ.get("OPENCODE_DB"))

    def test_setup_error_keeps_specific_category(self):
        response = self.run_test(DOCSTUNT_WORK_DIR=str(self.project))
        self.assertEqual(response.returncode, 2, response.stderr)
        self.assertEqual(self.info["completion_status"], "tester_failure")
        self.assertEqual(self.info["failure_category"], "tester_error")

    def test_invalid_timeout(self):
        for value in ("0s", "-1s", "60", "nan"):
            with self.subTest(value=value):
                response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md", "--timeout", value)
                self.assertEqual(response.returncode, 2)
        self.assertFalse((self.root / "called.json").exists())

    def test_path_escape_and_missing_input(self):
        (self.project / "outside").symlink_to(self.root, target_is_directory=True)
        for path in ("../secret", str(self.project / "tutorial.md"), "outside/secret", "missing.md"):
            response = self.invoke("run", path, "--instructions", "instructions.md")
            self.assertEqual(response.returncode, 2, response.stderr)
        response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md", "--results-dir", "../output")
        self.assertEqual(response.returncode, 2)
        self.assertFalse((self.root / "called.json").exists())

    def test_no_overwrite(self):
        self.assertEqual(self.run_test().returncode, 0)
        before = (self.project / "results/result.json").read_bytes()
        self.assertEqual(self.run_test().returncode, 2)
        self.assertEqual(before, (self.project / "results/result.json").read_bytes())

    def test_ticket_and_upload(self):
        self.assertEqual(self.run_test("--label", "documentation", "--label", "docstunt",
                                       STUB_KIND="warn").returncode, 0)
        directory = str(self.project / "results")
        ticket = json.loads((Path(directory) / "tickets/tickets.json").read_text())["tickets"][0]
        self.assertEqual(ticket["labels"], ["documentation", "docstunt"])
        self.assertIn("**Failure category:** no_failure", (Path(directory) / "tickets/001.md").read_text())
        self.assertFalse((self.root / "gh.json").exists())
        before = (Path(directory) / "tickets/001.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "Ticket files already exist"):
            tester.generate_tickets(directory)
        self.assertEqual(before, (Path(directory) / "tickets/001.md").read_bytes())
        response = self.invoke("upload-ticket", str(Path(directory) / "tickets"), "--repo", "example/docs")
        self.assertEqual(response.returncode, 0, response.stderr)
        call = json.loads((self.root / "gh.json").read_text())
        self.assertEqual(call[:2], ["issue", "create"])
        self.assertIn("--body-file", call)
        self.assertIn("documentation", call)
        manifest = json.loads((Path(directory) / "tickets/tickets.json").read_text())
        self.assertIn("/issues/123", manifest["tickets"][0]["issue_url"])
        self.assertEqual(self.invoke("upload-ticket", str(Path(directory) / "tickets"), "--repo", "example/docs").returncode, 0)
        self.assertEqual(len((self.root / "gh.json.log").read_text().splitlines()), 1)

    def test_same_relative_results_dir_throughout_pipeline(self):
        steps = (
            ("run", "tutorial.md", "--instructions", "instructions.md", "--results-dir", "bundle"),
            ("upload-ticket", "bundle/tickets", "--repo", "example/docs"),
        )
        original_result = None
        for command, *args in steps:
            with self.subTest(command=command):
                response = self.invoke(command, *args, STUB_KIND="warn")
                self.assertEqual(response.returncode, 0, response.stderr)
                result = (self.project / "bundle/result.json").read_bytes()
                if original_result is None:
                    original_result = result
                self.assertEqual(result, original_result)
        for filename in ("report.md", "result.json", "findings/001.md", "tickets/001.md", "tickets/tickets.json"):
            self.assertTrue((self.project / "bundle" / filename).is_file())

    def test_testing_selects_unique_results_dir_by_default(self):
        for _ in range(2):
            response = self.invoke("run", "tutorial.md", "--instructions", "instructions.md")
            self.assertEqual(response.returncode, 0, response.stderr)
        results = list((self.project / ".docstunt-results").glob("*/result.json"))
        self.assertEqual(len(results), 2)
        self.assertEqual(len({result.parent for result in results}), 2)
        for result in results:
            self.assertEqual(json.loads(result.read_text())["result"], "pass")

    def test_results_dir_help_and_required_ticket_arguments(self):
        for command in ("run", "upload-ticket"):
            with self.subTest(command=command):
                response = self.invoke(command, "--help")
                self.assertEqual(response.returncode, 0, response.stderr)
                self.assertIn("--results-dir" if command == "run" else "TICKETS_DIR", response.stdout)
        for command, args in (("upload-ticket", ["--repo", "example/docs"]),):
            with self.subTest(command=command):
                response = self.invoke(command, *args)
                self.assertEqual(response.returncode, 2)
                self.assertIn("TICKETS_DIR", response.stderr)
        self.assertFalse((self.root / "called.json").exists())
        self.assertFalse((self.root / "gh.json").exists())

    def test_pass_produces_no_ticket(self):
        response = self.run_test()
        self.assertEqual(response.returncode, 0)
        self.assertFalse((self.project / "results/tickets").exists())

    def test_failures_automatically_prepare_ticket_without_publishing(self):
        for kind, status, category in (("warn", 0, "no_failure"),
                                       ("fail", 1, "tutorial_failure"),
                                       ("error", 2, "agent_error")):
            with self.subTest(kind=kind):
                response = self.invoke("run", "tutorial.md", "--results-dir", kind, STUB_KIND=kind)
                self.assertEqual(response.returncode, status, response.stderr)
                directory = self.project / kind
                self.assertTrue((directory / "tickets/tickets.json").is_file())
                self.assertIn(f"**Failure category:** {category}", (directory / "tickets/001.md").read_text())
        self.assertFalse((self.root / "gh.json").exists())

    def test_ticket_generation_error_preserves_test_results(self):
        with patch.dict(os.environ, {**self.environment, "STUB_KIND": "warn"}), \
                patch.object(tester, "generate_tickets", side_effect=OSError("Cannot write ticket")), \
                patch("sys.stdout", new_callable=io.StringIO), \
                patch("sys.stderr", new_callable=io.StringIO) as errors:
            status = tester.main(["run", "tutorial.md", "--results-dir", "ticket-error"])
        self.assertEqual(status, 2)
        self.assertIn("Error generating ticket", errors.getvalue())
        directory = self.project / "ticket-error"
        info = json.loads((directory / "result.json").read_text())
        self.assertEqual(info["result"], "warn")
        self.assertEqual(info["completion_status"], "completed")
        self.assertEqual(info["failure_category"], "no_failure")
        self.assertTrue((directory / "report.md").is_file())
        self.assertTrue((directory / "transcript.log").is_file())

    def test_legacy_null_category_renders_without_rewriting_result(self):
        for kind, expected in (("warn", "no_failure"), ("fail", "tutorial_failure"), ("error", "agent_error")):
            with self.subTest(kind=kind):
                directory = self.project / kind
                self.invoke("run", "tutorial.md", "--instructions", "instructions.md",
                            "--results-dir", kind, STUB_KIND=kind)
                path = directory / "result.json"
                info = json.loads(path.read_text())
                if kind != "error":
                    info["failure_category"] = None
                    path.write_text(json.dumps(info))
                before = path.read_bytes()
                (directory / "tickets/001.md").unlink()
                (directory / "tickets/tickets.json").unlink()
                (directory / "tickets").rmdir()
                tester.generate_tickets(directory)
                self.assertIn(f"**Failure category:** {expected}", (directory / "tickets/001.md").read_text())
                self.assertEqual(path.read_bytes(), before)

    def test_legacy_category_fallbacks(self):
        for result, status, expected in (
            ("pass", "completed", "no_failure"),
            ("warn", "completed", "no_failure"),
            ("fail", "completed", "tutorial_failure"),
            ("fail", "tester_failure", "tester_error"),
        ):
            for category in ({}, {"failure_category": None}):
                with self.subTest(result=result, status=status, category=category):
                    self.assertEqual(tester.failure_category({
                        "result": result, "completion_status": status, **category,
                    }), expected)

    def test_partial_upload_records_url_without_changing_test(self):
        self.run_test(STUB_KIND="fail")
        directory = str(self.project / "results")
        before = (Path(directory) / "result.json").read_bytes()
        response = self.invoke("upload-ticket", str(Path(directory) / "tickets"), "--repo", "example/docs", GH_STUB_EXIT="1")
        self.assertEqual(response.returncode, 2)
        manifest = json.loads((Path(directory) / "tickets/tickets.json").read_text())
        self.assertIn("issue_url", manifest["tickets"][0])
        self.assertEqual(before, (Path(directory) / "result.json").read_bytes())

    def test_report_contract(self):
        path = self.root / "report.md"
        tester.failure_report(path, "probe")
        original = path.read_text()
        for text in (original.replace("## Issues", "## Environment"),
                     original + "\n## Result: FAIL\n", original.replace("## Issues", "### Issues")):
            path.write_text(text)
            with self.assertRaises(ValueError):
                tester.normalize_report(path)

    def test_offline_self_check(self):
        response = self.invoke("self-check")
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertFalse((self.root / "called.json").exists())


if __name__ == "__main__":
    unittest.main()
