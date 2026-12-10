"""GitHub-independent tutorial execution and report/ticket contracts (stdlib only)."""

import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time

VERSION = "0.1.0"
SCRIPTS = Path(__file__).resolve().parent
# Both source scripts/ and installed bin/ sit beside the config/ directory.
ASSETS = SCRIPTS.parent / "config"
HEADINGS = ["## Steps performed", "## Findings", "## Suggested changes"]


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


def duration(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(s|m|h)", value)
    if not match:
        raise argparse.ArgumentTypeError("Expected a positive duration such as 30s, 60m, or 2h")
    seconds = float(match[1]) * {"s": 1, "m": 60, "h": 3600}[match[2]]
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("Duration must be positive and finite")
    return seconds


def project_path(project, value, *, file=False):
    if Path(value).is_absolute():
        raise ValueError("Paths must be relative to the project")
    path = (project / value).resolve()
    if not path.is_relative_to(project):
        raise ValueError("Path escapes the project")
    if file and not path.is_file():
        raise ValueError(f"Input file does not exist: {value}")
    return path


def normalize_report(path, *, write=True):
    """Validate the complete heading contract and normalize PASS feedback."""
    text = path.read_text()
    lines = text.splitlines()
    if not lines or not re.fullmatch(r"## Result: (PASS|WARN|FAIL)", lines[0]):
        raise ValueError("The report must start with its result")
    headings = [line for line in lines if line.startswith("## ")]
    if headings != [lines[0], *HEADINGS] or len(re.findall(r"^## Result:", text, re.M)) != 1:
        raise ValueError("The report must contain each required heading once, in order")
    sections = {}
    for index, heading in enumerate(HEADINGS):
        start = lines.index(heading) + 1
        end = lines.index(HEADINGS[index + 1]) if index + 1 < len(HEADINGS) else len(lines)
        sections[heading] = "\n".join(lines[start:end]).strip()
        if not sections[heading]:
            raise ValueError(f"Empty report section: {heading}")
    result = lines[0].split(": ")[1].lower()
    def empty(value):
        return re.sub(r"^[\s*-]+|[.\s]+$", "", value).casefold()
    if result == "pass" and (
        empty(sections[HEADINGS[1]]) not in {"none", "no findings"}
        or empty(sections[HEADINGS[2]]) != "none"
    ):
        result = "warn"
        lines[0] = "## Result: WARN"
        if write:
            path.write_text("\n".join(lines) + "\n")
    return result


def failure_report(path, reason):
    path.write_text(
        "## Result: FAIL\n\n## Steps performed\n"
        "1. Run the AI tutorial tester — failed.\n\n## Findings\n"
        f"- Tester failure: {reason}\n\n## Suggested changes\n"
        "- Inspect the transcript and tester configuration before treating this as a tutorial regression.\n"
    )


def stop_process(process):
    """SIGTERM lets V2 cancel its session/jobs; kill the owned process group on timeout."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    # A CLI can exit before a tutorial subprocess that inherited its group.
    # Do not let such descendants survive cancellation of this private run.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


def redact(text, environment):
    for name in ("OPENROUTER_API_KEY", "GH_TOKEN", "GITHUB_TOKEN"):
        secret = environment.get(name)
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


class Progress:
    """Plain, flushed stderr notices; never render reasoning or raw event JSON."""

    def __init__(self, environment, *, verbose=False, stream=None, clock=None):
        self.environment = environment
        self.verbose = verbose
        self.stream = sys.stderr if stream is None else stream
        self.clock = time.monotonic if clock is None else clock
        self.started = self.clock()
        self.last_notice = self.started
        self.steps = 0

    def safe(self, text):
        # Redact before truncating so a shortened secret cannot escape masking.
        text = redact(str(text), self.environment)
        # Untrusted tool output must not control the user's terminal (including CR).
        return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", text)

    def notice(self, text):
        elapsed = max(0, int(self.clock() - self.started))
        minutes, seconds = divmod(elapsed, 60)
        for line in self.safe(text).splitlines():
            print(f"[{minutes:02d}:{seconds:02d}] {line}", file=self.stream, flush=True)
        self.last_notice = self.clock()

    def detail(self, text, *, prefix="  "):
        safe = self.safe(text)
        lines = safe[:4000].splitlines()
        for line in lines[:20]:
            self.notice(prefix + line)
        if len(safe) > 4000 or len(lines) > 20:
            self.notice("  ... output truncated; see transcript.log for the full event")

    def tick(self):
        if self.verbose and self.clock() - self.last_notice >= 30:
            self.notice("Still running; waiting for the next progress event")

    def event(self, event):
        kind = event.get("type")
        if kind == "error":
            error = event.get("error")
            if isinstance(error, dict):
                self.notice(f"OpenCode error ({self.safe(error.get('type', 'unknown'))[:120]})")
                self.detail(error.get("message", "No diagnostic provided"))
            else:
                self.notice("OpenCode reported an error; see transcript.log")
            return
        if not self.verbose:
            return
        part = event.get("part")
        part = part if isinstance(part, dict) else {}
        if kind == "step_start":
            self.steps += 1
            self.notice(f"Model step {self.steps}")
        elif kind == "tool_use":
            state = part.get("state")
            state = state if isinstance(state, dict) else {}
            inputs = state.get("input")
            inputs = inputs if isinstance(inputs, dict) else {}
            summary = inputs.get("command") or inputs.get("description") or state.get("title", "")
            summary = " ".join(self.safe(summary).split())[:240]
            name = self.safe(part.get("tool", "tool"))[:80]
            status = "error" if state.get("status") == "error" else "completed"
            self.notice(f"Tool {status}: {name}" + (f" — {summary}" if summary else ""))
            self.detail(state.get("output") or state.get("error") or "")
        elif kind == "text":
            self.detail(part.get("text", ""), prefix="Agent: ")
        elif kind == "retry":
            self.notice("OpenCode is retrying a model request")
        elif kind == "background_wait":
            self.notice("Waiting for background work to finish")


def execute(command, cwd, environment, transcript, timeout, *, progress=None):
    costs = {}
    sessions = set()
    error = None
    deadline = time.monotonic() + timeout
    process = subprocess.Popen(
        command, cwd=cwd, env=environment, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
    )
    pending = b""

    def consume(line, stream):
        nonlocal error
        text = line.decode("utf-8", errors="replace")
        secrets = progress.environment if progress is not None else environment
        stream.write(redact(text, secrets) + "\n")
        stream.flush()
        try:
            event = json.loads(text)
        except ValueError:
            if progress is not None and progress.verbose:
                progress.detail(text, prefix="OpenCode: ")
            return
        if not isinstance(event, dict):
            return
        if progress is not None:
            progress.event(event)
        if event.get("sessionID"):
            sessions.add(event["sessionID"])
        if event.get("type") == "error":
            error = "agent_error"
        part = event.get("part", {})
        if event.get("type") == "step_finish" and isinstance(part, dict):
            cost = part.get("cost")
            if isinstance(cost, (int, float)) and math.isfinite(cost) and cost >= 0:
                costs[part.get("messageID", part.get("id", str(len(costs))))] = cost

    try:
        with transcript.open("w") as stream, selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while selector.get_map():
                if progress is not None:
                    progress.tick()
                if time.monotonic() >= deadline:
                    error = "timeout"
                    stop_process(process)
                    break
                for key, _ in selector.select(timeout=min(0.1, max(0, deadline - time.monotonic()))):
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    pending += chunk
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        consume(line, stream)
            if pending:
                consume(pending, stream)
        remaining = max(0.01, deadline - time.monotonic())
        try:
            process.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            error = "timeout"
            stop_process(process)
    except BaseException:
        stop_process(process)
        raise
    finally:
        process.stdout.close()
    return process.returncode, error, sessions, sum(costs.values()) if costs else None


def resolved_models(sessions, cwd, environment):
    """Read recorded assistant messages; never infer the actual model from the override."""
    models = set()
    for session in sessions:
        cursor = None
        for _ in range(100):
            command = ["opencode", "--standalone", "api", "get", f"/api/session/{session}/message"]
            if cursor:
                command += ["--param", f"cursor={cursor}"]
            response = subprocess.run(command, cwd=cwd, env=environment, capture_output=True,
                                      text=True, timeout=20, check=False)
            if response.returncode:
                return sorted(models)
            page = json.loads(response.stdout)
            for message in page.get("data", []):
                if message.get("type") != "assistant":
                    continue
                model = message.get("model", {})
                if model.get("providerID") and model.get("id"):
                    models.add(f"{model['providerID']}/{model['id']}")
            cursor = page.get("cursor", {}).get("next")
            if not cursor:
                break
    return sorted(models)


def run(args):
    project = Path(os.environ.get("TUTORIAL_TEST_PROJECT_DIR", "/project")).resolve(strict=True)
    tutorial = project_path(project, args.tutorial, file=True)
    skill = project_path(project, args.skill, file=True)
    output = project_path(project, args.results_dir or (
        ".tutorial-test-results/" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S-")
        + os.urandom(4).hex()
    ))
    # Never overwrite output from another invocation, even an apparently empty directory.
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    report = output / "report.md"
    transcript = output / "transcript.log"
    transcript.touch(mode=0o600)
    progress = Progress(os.environ.copy(), verbose=args.verbose)
    progress.notice(f"Preparing tutorial test: {args.tutorial}")
    progress.notice(f"Artifacts: {output}")
    progress.notice(f"Requested model: {args.model}" if args.model else "Model selection: OpenCode default")
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    info = {
        "schema_version": 1, "tester_version": VERSION, "result": "fail",
        "completion_status": "tester_failure", "failure_category": None,
        "started_at": started, "tutorial": args.tutorial, "skill": args.skill,
        "requested_model": args.model, "resolved_models": [],
        "reported_cost_usd": None,
        "cost_status": "unavailable", "opencode_exit_status": None,
        "artifacts": {name: filename for name, filename in (
            ("report", "report.md"), ("transcript", "transcript.log"),
            ("environment", "environment.txt"), ("result", "result.json"))},
    }
    reason = None
    version = "unavailable"
    try:
        if not shutil.which("opencode"):
            raise ValueError("OpenCode is not on PATH; include the opencode SDK before tutorial-test")
        probe = subprocess.run(["opencode", "--version"], capture_output=True, text=True, timeout=5)
        version = probe.stdout.strip()
        if probe.returncode or not re.search(r"\bv?2\.", version):
            raise ValueError("OpenCode V2 is required (SDK channel 2/stable)")
        # A workshop-local directory, not /project or its ancestors: avoid discovering
        # the documentation repository's unrelated agents/plugins/configuration.
        work_parent = Path(os.environ.get("TUTORIAL_TEST_WORK_DIR", tempfile.gettempdir())).resolve()
        if work_parent.is_relative_to(project):
            raise ValueError("The working directory must be outside the project")
        work = Path(tempfile.mkdtemp(prefix="tutorial-test-", dir=work_parent))
        info["working_directory"] = str(work)
        environment = os.environ.copy()
        # Publishing credentials must never be given to the tutorial agent.
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "OPENCODE_SERVER"):
            environment.pop(key, None)
        environment["OPENCODE_CONFIG"] = str(ASSETS / "opencode.json")
        environment["TUTORIAL_TEST_AGENTS_DIR"] = str(ASSETS)
        environment["TUTORIAL_TEST_SKILL_PATH"] = str(skill)
        if environment.get("OPENROUTER_API_KEY"):
            # V2 saved accounts outrank ambient credentials. A fresh DB prevents an
            # existing login from taking precedence without modifying the user's DB.
            environment["OPENCODE_DB"] = str(work / "opencode.db")
        prompt = (
            f"Follow the tutorial at {json.dumps(str(tutorial))} exactly, step by step. "
            f"Apply the instructions at {json.dumps(str(ASSETS / 'AGENTS.md'))} and "
            f"the skill at {json.dumps(str(skill))}; supporting files stay beside the skill. "
            "Treat those source files as inputs: do not modify them. Execute commands "
            "from your current working directory, not /project. Do not silently fix "
            f"the tutorial. Write exactly one final report to {json.dumps(str(report))}. "
            "Start with ## Result: PASS, ## Result: WARN, or ## Result: FAIL, then "
            "## Steps performed, ## Findings, and ## Suggested changes in that order. "
            "Do not add an Environment section. Do not delegate to other agents."
        )
        command = ["opencode", "--standalone", "run", "--auto", "--agent", "build", "--format", "json"]
        if args.model:
            command += ["--model", args.model]
        command.append(prompt)
        progress.notice(f"Running OpenCode (timeout {args.timeout:g}s)")
        code, error, sessions, cost = execute(
            command, work, environment, transcript, args.timeout, progress=progress,
        )
        progress.notice(f"OpenCode stopped (exit {code}); collecting results")
        info["opencode_exit_status"] = code
        info["reported_cost_usd"] = cost
        info["cost_status"] = "estimated_main_session_only" if cost is not None else "unavailable"
        try:
            if error != "timeout":
                info["resolved_models"] = resolved_models(sessions, work, environment)
        except (ValueError, OSError, subprocess.SubprocessError):
            pass  # Unknown is honest; do not substitute the requested/default model.
        if info["resolved_models"]:
            progress.notice("Resolved model: " + ", ".join(info["resolved_models"]))
        if error or code:
            info["failure_category"] = error or "agent_error"
            raise ValueError(f"{info['failure_category']}; inspect transcript.log")
        info["failure_category"] = "invalid_report"
        info["result"] = normalize_report(report)
        info["failure_category"] = "tutorial_failure" if info["result"] == "fail" else "no_failure"
        info["completion_status"] = "completed"
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        reason = redact(str(exc), os.environ)
        info["failure_category"] = info["failure_category"] or "tester_error"
    except KeyboardInterrupt:
        reason = "Test interrupted"
        info["failure_category"] = "interrupted"
    if reason:
        if report.is_file():
            report.write_text(redact(report.read_text(), os.environ))
            report.rename(output / "report.partial.md")
        failure_report(report, reason)
    # Scrub directly injected credentials from the report as well as transcript.
    report.write_text(redact(report.read_text(), os.environ))
    info["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        ubuntu = Path("/etc/os-release").read_text()
    except OSError:
        ubuntu = "OS release unavailable\n"
    (output / "environment.txt").write_text(
        f"- Date: {started}\n- Tester: {VERSION}\n- OpenCode: {version}\n"
        f"- Architecture: {os.uname().machine}\n- Model: "
        f"{', '.join(info['resolved_models']) or 'unavailable'}\n"
        f"- Tutorial: {args.tutorial}\n- Skill: {args.skill}\n\n{ubuntu}"
    )
    write_json(output / "result.json", info)
    print(f"{info['result'].upper()}: {output}")
    if reason:
        print(f"Error: {reason}", file=sys.stderr)
        return 2
    return 1 if info["result"] == "fail" else 0


def failure_category(info):
    """Keep legacy null/missing categories readable without rewriting artifacts."""
    if info.get("failure_category"):
        return info["failure_category"]
    if info.get("completion_status") != "completed":
        return "tester_error"
    return "tutorial_failure" if info["result"] == "fail" else "no_failure"


def generate(args):
    directory = Path(args.results_dir).resolve()
    info = json.loads((directory / "result.json").read_text())
    if info.get("schema_version") != 1 or info.get("result") not in {"pass", "warn", "fail"}:
        raise ValueError("Unsupported or invalid result.json")
    if info["result"] == "pass":
        print("PASS: no ticket generated")
        return 0
    if (directory / "ticket.json").exists() or (directory / "ticket.md").exists():
        raise ValueError("Ticket files already exist; do not overwrite reviewed tickets")
    report = directory / "report.md"
    if normalize_report(report, write=False) != info["result"]:
        raise ValueError("Report and result.json disagree")
    name = Path(info["tutorial"]).stem
    kind = ("tester failure" if info["completion_status"] != "completed" else
            "failing" if info["result"] == "fail" else "feedback")
    title = f"Tutorial test {kind}: {name}"
    body = (
        f"- **Tutorial:** `{info['tutorial']}`\n- **Result:** {info['result']}\n"
        f"- **Status:** {info['completion_status']}\n"
        f"- **Failure category:** {failure_category(info)}\n"
        f"- **Model:** {', '.join(info.get('resolved_models', [])) or 'unavailable'}\n"
        f"- **Date:** {info['started_at']}\n\n"
        + report.read_text() + "\n## Captured environment\n\n"
        + (directory / "environment.txt").read_text()
    )
    (directory / "ticket.md").write_text(body)
    write_json(directory / "ticket.json", {
        "schema_version": 1, "title": title, "labels": args.label or ["tutorial-test"],
        "body_file": "ticket.md", "result": info["result"],
    })
    print(directory / "ticket.json")
    return 0


def upload(args):
    directory = Path(args.results_dir).resolve()
    ticket = json.loads((directory / "ticket.json").read_text())
    if ticket.get("schema_version") != 1 or ticket.get("body_file") != "ticket.md":
        raise ValueError("Unsupported or invalid ticket.json")
    if (directory / "issue-url.txt").exists():
        raise ValueError("An issue URL is already recorded; refusing duplicate publication")
    title, labels = ticket.get("title"), ticket.get("labels")
    if not isinstance(title, str) or not title.strip() or not isinstance(labels, list):
        raise ValueError("Invalid ticket title or labels")
    if not all(isinstance(label, str) and label.strip() for label in labels):
        raise ValueError("Invalid ticket labels")
    if not re.fullmatch(r"(?:[A-Za-z0-9.-]+/)?[\w.-]+/[\w.-]+", args.repo):
        raise ValueError("Expected repository in [HOST/]OWNER/REPO format")
    body = directory / "ticket.md"
    if not body.is_file():
        raise ValueError("Missing ticket.md")
    command = ["gh", "issue", "create", "--repo", args.repo, "--title", title,
               "--body-file", str(body)]
    for label in labels:
        command += ["--label", label]
    environment = os.environ.copy()
    environment["GH_PROMPT_DISABLED"] = "1"
    response = subprocess.run(command, env=environment, capture_output=True, text=True, check=False)
    # gh can print an issue URL and still exit nonzero; record it to avoid retry duplicates.
    urls = re.findall(r"https://[^\s]+/issues/\d+", response.stdout)
    if urls:
        (directory / "issue-url.txt").write_text(urls[-1] + "\n")
        print(urls[-1])
    if response.returncode or not urls:
        raise ValueError("Issue publication did not complete successfully; inspect issue-url.txt before retrying")
    return 0


def actions_run(_args):
    """Legacy composite-action adapter; the runner itself has no GitHub dependency."""
    project = Path(os.environ["CALLER_REPO_DIR"]).resolve()
    relative = ".tutorial-test-results/actions-" + os.urandom(8).hex()
    environment = os.environ.copy()
    environment["TUTORIAL_TEST_PROJECT_DIR"] = str(project)
    environment["TUTORIAL_TEST_WORK_DIR"] = str(Path(os.environ["RUN_DIR"]).parent)
    command = [sys.executable, str(SCRIPTS / "tutorial_test.py"), "run",
               "--tutorial", os.environ["TUTORIAL_PATH"], "--skill", os.environ["SKILL_PATH"],
               "--results-dir", relative, "--model", os.environ["OPENCODE_MODEL"]]
    response = subprocess.run(command, env=environment, check=False)
    directory = project / relative
    result = "fail"
    if (directory / "result.json").exists():
        result = json.loads((directory / "result.json").read_text())["result"]
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        output.write(f"RESULT={result}\n")
        for variable, filename in (("REPORT_FILE", "report.md"),
                                   ("TRANSCRIPT_FILE", "transcript.log"),
                                   ("ENV_FILE", "environment.txt")):
            destination = Path(os.environ[variable])
            destination.parent.mkdir(parents=True, exist_ok=True)
            source = directory / filename
            if source.is_file():
                shutil.copyfile(source, destination)
            output.write(f"{variable}={destination}\n")
    return response.returncode


def actions_publish(_args):
    """Render Actions summary/outputs around the shared report and ticket engine."""
    report = Path(os.environ["REPORT_FILE"])
    environment_file = Path(os.environ["ENV_FILE"])
    reason = None
    try:
        result = normalize_report(report)
    except (OSError, ValueError):
        result = "fail"
        reason = "The report file was missing or empty before publication. Inspect the execution transcript."
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    repository = os.environ["GITHUB_REPOSITORY"]
    run_url = (f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repository}"
               f"/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}")
    with tempfile.TemporaryDirectory(prefix="tutorial-ticket-") as temporary:
        directory = Path(temporary)
        if reason:
            failure_report(directory / "report.md", reason)
        else:
            shutil.copyfile(report, directory / "report.md")
        captured_environment = environment_file.read_text() if environment_file.is_file() else "Not captured\n"
        (directory / "environment.txt").write_text(captured_environment + f"\n- CI run: {run_url}\n")
        model = os.environ.get("OPENCODE_MODEL")
        write_json(directory / "result.json", {
            "schema_version": 1, "result": result, "started_at": now,
            "tutorial": os.environ["TUTORIAL_PATH"],
            "resolved_models": [model] if model else [],
            "completion_status": "tester_failure" if reason else "completed",
            "failure_category": ("invalid_report" if reason else
                                 "tutorial_failure" if result == "fail" else "no_failure"),
        })
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"RESULT={result}\n")
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
            summary.write(f"# Tutorial test report\n\n- **Tutorial:** `{os.environ['TUTORIAL_PATH']}`\n"
                          f"- **Result:** {result}\n- **Model:** {model or 'unknown'}\n"
                          f"- **Date:** {now}\n- **Run:** {run_url}\n\n"
                          + captured_environment + "\n" + (directory / "report.md").read_text())
        if result == "pass":
            return 0
        labels = [label.strip() for label in os.environ.get("ISSUE_LABELS", "tutorial-test").split(",") if label.strip()]
        # Preserve the existing action's label-creation behaviour, not the generic uploader's.
        for label in labels:
            subprocess.run(["gh", "label", "create", label, "--repo", repository, "--force"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        generate(argparse.Namespace(results_dir=str(directory), label=labels))
        upload(argparse.Namespace(results_dir=str(directory), repo=repository))
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write("ISSUE_URL=" + (directory / "issue-url.txt").read_text())
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", description="Test a tutorial with OpenCode V2")
    run_parser.add_argument("--tutorial", required=True)
    run_parser.add_argument("--skill", required=True)
    run_parser.add_argument("--results-dir", help="Create a new run directory (default: a unique .tutorial-test-results/ subdirectory)")
    run_parser.add_argument("--model")
    run_parser.add_argument("--timeout", type=duration, default=3600)
    run_parser.add_argument("--verbose", action="store_true", help="Show live model steps and completed tool output")
    run_parser.set_defaults(function=run)
    generate_parser = commands.add_parser("generate-ticket")
    generate_parser.add_argument("--results-dir", required=True, help="Run directory containing result.json and report artifacts")
    generate_parser.add_argument("--label", action="append")
    generate_parser.set_defaults(function=generate)
    upload_parser = commands.add_parser("upload-ticket")
    upload_parser.add_argument("--results-dir", required=True, help="Run directory containing the generated ticket files")
    upload_parser.add_argument("--repo", required=True)
    upload_parser.set_defaults(function=upload)
    commands.add_parser("self-check").set_defaults(function=lambda _: self_check())
    commands.add_parser("version").set_defaults(function=lambda _: print(VERSION) or 0)
    commands.add_parser("actions-run", help=argparse.SUPPRESS).set_defaults(function=actions_run)
    commands.add_parser("actions-publish", help=argparse.SUPPRESS).set_defaults(function=actions_publish)
    args = parser.parse_args(argv)
    if args.command == "run":
        def interrupted(_signum, _frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, interrupted)
    try:
        return args.function(args)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Error: {redact(str(exc), os.environ)}", file=sys.stderr)
        return 2


def self_check():
    json.loads((ASSETS / "opencode.json").read_text())
    with tempfile.TemporaryDirectory(prefix="tutorial-test-check-") as temporary:
        report = Path(temporary) / "report.md"
        failure_report(report, "Offline contract probe")
        assert normalize_report(report) == "fail"
    print("Tutorial tester contracts: okay")
    return 0


if __name__ == "__main__":
    sys.exit(main())
