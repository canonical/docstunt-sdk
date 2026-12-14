| Index | SPEC001 |  |  |
| :---- | :---- | :---- | :---- |
| Title | DocStunt SDK for Canonical Workshop |  |  |
| **Type** | **Author(s)** | **Status** | **Created** |
| Standards | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Approved | 2026-12-04 |
|  | **Reviewer(s)** | **Status** | **Date** |
|  | Guillaume Beuzeboc (sole reviewer) | Approved | 2026-12-04 |

# Abstract

Provide a reusable Canonical Workshop SDK for AI-driven documentation tutorial
testing, implemented in the [DocStunt SDK repository](https://github.com/canonical/docstunt-sdk).
Documentation repositories supply their tutorials, optional supplemental instructions,
and Workshop definitions.
The SDK supplies the shared testing behaviour, execution tooling,
report validation, automatic ticket generation, and a separate issue-upload
command. Tests run directly inside Workshop, with OpenCode and optional GitHub CLI
functionality supplied by separately listed SDKs.

# Rationale

Documentation tutorials describe executable workflows, but their correctness can
drift independently of changes to the documentation itself. Tools, package
repositories, dependencies, and external services evolve, often on release
schedules that documentation maintainers do not control. A tutorial that worked
when published may therefore stop working without any change to its source.

Automated tutorial testing helps detect these regressions through periodic checks
and supports migrations between operating system, tool, or dependency versions.
Following the instructions as a reader would also exposes missing prerequisites,
outdated expected output, and ambiguous steps that command-only tests may
overlook. The goal is to give maintainers actionable feedback before readers
encounter problems.

The existing reusable workflow and composite action address this need by running
an AI agent through a tutorial, capturing a structured report, and creating
GitHub issues for actionable results.

However, the testing engine is currently coupled to GitHub Actions through runtime
installation, environment variables, output annotations, and publication steps.
This prevents straightforward local use and makes the CI runner itself the
tutorial execution environment.

Workshop provides the environment and isolation needed to reuse the same testing
logic locally and, subsequently, in CI. Separating testing and ticket preparation
from publication also allows maintainers to inspect results before creating an
issue.

# Specification

## 1. Scope

The initial implementation provides:

- A publishable SDK definition stored in this repository.
- A GitHub-independent tutorial runner.
- Shared tester instructions and OpenCode configuration.
- Structured reports and execution artifacts.
- Automatic WARN/FAIL ticket generation during testing and a separate upload script.
- A reference Workshop definition and usage documentation.
- A quick-start `HOWTO.md` guide covering local tutorial testing and
  noninteractive CI execution with Workshop.
- Automated SDK and runner tests.
- Repository CI for source checks, SDK build/Spread testing, and gated staging
  uploads to `latest/edge` using Canonical's reusable SDK workflows.
- A minimal ripgrep tutorial fixture, its testing instructions, and a Workshop
  definition for real end-to-end testing.

The following are outside the initial scope:

- SDK Store account/name setup, credential provisioning, and production/stable
  publication.
- Adding Workshop definitions to downstream documentation repositories.
- Automatically discovering, scheduling, or running every tutorial.
- Replacing the existing reusable GitHub Actions workflow.
- Supporting agent engines other than OpenCode.

The design must support later CI integration without introducing a second testing
engine.

## 2. Component responsibilities

| Component | Responsibility |
|---|---|
| Documentation repository | Tutorials, supplemental instructions and supporting files, Workshop definition, tutorial selection, environment prerequisites. |
| `opencode` SDK | OpenCode executable and its persistent configuration/data interfaces. |
| DocStunt SDK | Shared instructions, runner configuration, execution, validation, artifacts, automatic ticket generation, and a separate upload command. |
| Optional `gh-cli` SDK | GitHub CLI executable for issue publication inside Workshop. |
| Future CI integration | Workshop lifecycle, secret injection, invocation, artifact collection, and publication policy. |

Consumers must explicitly include the OpenCode SDK in their Workshop definition.
Reference and fixture definitions select its `"2/stable"` channel.
The DocStunt SDK does not bundle OpenCode or install another SDK
transitively.

Issue publication additionally requires `gh` on `PATH`. The reference publishing
configuration uses the community-published `gh-cli` SDK identified by the user.
Its declared platforms, supplied by the user, cover Ubuntu 22.04, 24.04, and
26.04 on both amd64 and arm64, including the initial reference environment.
Declared platform availability does not replace end-to-end integration testing.

## 3. Workshop environment

Tests run **directly inside Workshop**. The runner must not create another
container or VM as its own test environment.

- The existing documentation checkout is available at `/project`.
- Tutorials and supplemental instructions are read directly from that checkout.
- No duplicated documentation checkout is required or recommended.
- Tutorial commands run in a new, empty, workshop-local working directory outside
  `/project`.
- Persistent reports are written to a designated directory under `/project`.

The agent must treat documentation and instructions files as inputs, not edit them to
make a tutorial pass. This is a behavioural instruction, not a read-only mount
guarantee: `/project` remains a shared, writable directory.

Workshop owns environment creation and reset. The runner does not implement a
separate reset mechanism or silently reset the workshop.

Repeated execution in an existing workshop is supported for investigation.
Fresh-environment validation requires an appropriate Workshop lifecycle operation
before execution; creating an empty working directory alone does not reset
installed packages or services.

For tutorials that themselves use LXD, the reference environment uses Workshop’s
VM runtime. Access to the host LXD daemon is not required.

## 4. Platforms

The initial reference environment is:

- Ubuntu 26.04.
- amd64.
- Workshop VM runtime for tutorials requiring LXD.

Ubuntu 26.04 is also the SDK build base. The SDK should omit a runtime `base`
restriction where its payload and dependencies permit reuse across supported
Workshop bases.

Building on 26.04 does not, by itself, prove cross-base compatibility. Additional
bases are documented as supported only after validation.

SDK hooks must avoid installing tutorial-specific software unnecessarily, since
doing so could conceal missing tutorial prerequisites.

## 5. Runner interface

The primary user entry point is a Workshop action named `test-tutorial`:

```bash
workshop run -- test-tutorial \
  docs/tutorials/example.md \
  --results-dir .docstunt-results/example \
  --verbose
```

The SDK provides the `test-tutorial` command. Documentation repositories
expose it as a Workshop action that forwards its arguments:

```yaml
actions:
  test-tutorial: test-tutorial "$@"
```

Use the `--` separator when forwarding action flags so Workshop does not mistake
the action name for a workshop name.

The executable can also be invoked directly inside the workshop. Despite the
broader command name, the documentation input is currently an executable
tutorial, not arbitrary reference or conceptual documentation.
Testing includes ticket generation; upload remains a separate command.

| Input | Requirement |
|---|---|
| `TUTORIAL` | Required positional tutorial file path relative to `/project`, or HTTP(S) URL to raw Markdown. |
| `--instructions` | Optional supplemental Markdown instructions path relative to `/project` or HTTP(S) raw Markdown URL; omitted runs use only `DocStunt.md`, with no automatic discovery or generation of supplemental instructions. |
| `--results-dir` | Optional results directory relative to `/project`; defaults to a unique run directory under `.docstunt-results/`. |
| `--model` | Optional provider/model override; when omitted, let OpenCode resolve its default model. |
| `--timeout` | Optional positive duration; defaults to `60m`. |
| `--verbose` | Show live model steps, completed tool calls and output, and elapsed-time heartbeats on stderr. |
| `--label` | Repeatable label for the automatically generated WARN/FAIL ticket; defaults to `docstunt`. |
| `--single-ticket` | Combine all findings into one ticket; default is one ticket per finding. |

### Interactive instructions authoring

Provide a separate local action:

```bash
workshop run --interactive -- review-findings .docstunt-results/example \
  --instructions docs/example-instructions.md
```

`review-findings RESULTS_DIR --instructions FILE [--model PROVIDER/MODEL]`
opens an interactive OpenCode session with the SDK-shipped Markdown agent
`config/agents/docstunt-review.md`.
Keep its description, primary mode, base permissions, and behavioural prompt
in that file. Use JSON-compatible YAML frontmatter to avoid a YAML runtime
dependency. Place the agent in the private workspace's `.opencode/agents/`
directory, extending its permissions with the run-specific paths.
Keep `review-opencode.json` limited to common settings and agent selection.
Do not load `DocStunt.md` as the reviewer's instructions; it is read-only reference
material for the tester's boundaries.
Read the report, ordered findings, available source snapshots, and existing
instructions. Review one finding at a time and ask the user to classify it as a
defect, acceptable variation, automation adaptation, environment prerequisite,
or deferred item. Only confirmed guidance is written, incrementally, to the
local user-owned destination outside the run artifacts.
Real defects do not become exemptions, and no shell execution, environment
repair, network access, delegation, or publication is permitted by review tools.

The destination stays in `/project`, or the mounted documentation checkout in
standalone mode, so it remains accessible and committable outside Workshop.
Use a private working directory and an explicit review configuration;
tool permissions allow reading named evidence and editing only the instructions
destination (with approval) and the run's `review.json` record.
These permissions are not an OS sandbox.
Do not alter the original report, findings, result metadata, or tickets.
Persist per-finding decisions and source checksums in `review.json` so a new
session can continue an interrupted review without losing confirmed edits.
Reject noninteractive use; when no findings exist, exit without a model session.
Do not add this interactive workflow to the composite CI action.

### Tutorial execution requirements

The tutorial runner must:

1. Validate paths and options before invoking OpenCode.
2. Reject local tutorial or instructions paths resolving outside `/project`.
3. Preserve access to files referenced by local supplemental instructions.
4. Create a unique working directory and avoid overwriting previous outputs.
5. Apply the packaged testing configuration and instructions.
6. Start a new, noninteractive agent session.
7. Capture execution and environment details.
8. Enforce the timeout and terminate the execution session on expiry.
9. Validate and normalize the report.
10. Generate a ticket for WARN/FAIL, including clearly identified tester failures.
11. Print the final result and artifact location.

Remote inputs must be fetched before invoking OpenCode, with a 30-second network
timeout, a 2 MiB limit per file, and a bounded HTTP(S)-only redirect chain.
Accept UTF-8 raw Markdown served as `text/markdown`, `text/x-markdown`, or
`text/plain`; reject HTML pages, binary, empty, and compressed responses.
Keep exact downloaded snapshots under the run's `inputs/` directory,
and record requested/final URLs, snapshot paths, and checksums in `sources`.
Interpret relative links against the final source URL, without crawling or
automatically downloading supporting files.
Download failures must produce tester-failure artifacts with `input_error`,
not be classified as tutorial defects.

The runner must not install or update OpenCode, depend on GitHub Actions
environment variables, or automatically publish an issue.

Record the actual resolved model in the run artifacts, not just the requested
override. OpenCode’s default may depend on the user’s existing configuration;
omitting `--model` does not guarantee that a particular model is selected.

SDK launch, refresh, and health checks must not run a tutorial or make paid model
requests.

### Execution visibility

The runner prints preparation/execution milestones, the artifact location, and
the requested model selection by default. It records and displays the resolved
model separately when available, rather than describing the requested model as
already resolved. Provider errors are surfaced promptly.

With `--verbose`, render OpenCode's structured events as readable, elapsed-time
progress lines, including model steps and completed tool calls with output.
During execution, print a heartbeat after 30 seconds without displayed progress.
Flush progress to stderr immediately, preserving stdout for the final result.
Do not display reasoning events or raw event JSON in the progress view.

Redact known injected credentials before truncating or displaying text and remove
terminal control characters. Bound displayed tool summaries to 240 characters
and each output/text event to 20 lines or 4,000 characters; retain complete events
in the existing transcript. Explain that OpenCode CLI tool events are emitted on
completion, not as individual lines from a still-running command. These notices
come from the runner, not extra commentary requested from the tester agent, and
must not change the report format or result classification.

### Model-usage reporting

Record reported model costs in `result.json` when available, identifying partial,
estimated, or unavailable accounting honestly. This is informational only: the
runner does not enforce a dollar limit. The timeout remains an independent
execution safeguard.

For CI, recommend a dedicated OpenRouter API key with a provider-side spending
limit as an additional protection. That limit applies to the key’s usage, not
automatically to an individual tutorial run; concurrent runs sharing a key share
its allowance. Automated key provisioning and management credentials are outside
the initial scope.

## 6. Authentication

### Local use

Local runs use either `OPENROUTER_API_KEY` supplied to the invocation or existing
OpenCode authentication available through the OpenCode SDK’s data mount. Users
may optionally share an existing host OpenCode data directory through its mount
interface. Initial login, when needed, uses OpenCode’s native authentication
commands directly, as documented in `HOWTO.md`.

The DocStunt SDK must not implement its own credential store.

### CI use

CI explicitly supplies `OPENROUTER_API_KEY` from its secret store for each test
invocation. It must not depend on an existing saved OpenCode login.

The runner must ensure that the OpenCode process handling the request receives
the injected environment, including when OpenCode uses a server process. A stale
background service or saved account must not silently cause CI to use different
credentials.

### General requirements

- Saved OpenCode authentication is valid for local runs; absence of
  `OPENROUTER_API_KEY` alone is not an error.
- Missing or invalid authentication is a tester failure, not a tutorial
  regression.
- No desktop keyring or Workshop secret connection is required.
- Authentication values must not appear in command-line arguments, reports,
  ticket files, or deliberate diagnostic output.
- Refer to the OpenCode SDK documentation for authentication persistence and
  data sharing rather than duplicating its behaviour here.

## 7. Testing behaviour

Preserve the behaviour defined in `config/DocStunt.md`:

- Execute tutorial steps in order, as written.
- Do not silently fix, skip, or reorder broken instructions.
- Record anything that would block or mislead a reader.
- Respect acceptable deviations documented in the supplemental instructions.
- Compare meaningful expected output, allowing incidental variation.
- Produce exactly one final report.

Results retain their existing meaning:

| Result | Meaning |
|---|---|
| `PASS` | Tutorial completes without actionable findings or suggestions. |
| `WARN` | Tutorial completes, but actionable findings or suggestions remain. |
| `FAIL` | Tutorial is broken or blocked. |

Result normalization belongs in the shared runner, not the GitHub publisher. A
nominal `PASS` with actionable findings or suggested changes must become `WARN`,
with the report and structured result kept consistent.

## 8. Artifacts and failure handling

Each run produces:

```text
report.md
transcript.log
environment.txt
result.json
findings/001.md
findings/002.md
tickets/tickets.json
tickets/001.md
tickets/002.md
```

The report summarizes execution and links numbered findings:

```text
## Result: PASS|WARN|FAIL

## Steps performed
...

## Issues
1. [First issue](findings/001.md)
2. [Second issue](findings/002.md)
```

PASS without issues uses `None.` instead of links and produces no tickets.
Each finding has a `# Title` followed by `## Step`, `## Observation`, and
`## Suggested changes`. Reject missing files, duplicate links, nonconsecutive
numbering, remote links, and references escaping `findings/`, including symlinks.
Redact injected credentials from all generated finding files before publication.
The report and finding files do not depend on the selected ticket mode.

Environment information is captured separately and includes the date, Ubuntu
release, architecture, model, input paths, and available tester/OpenCode version
identifiers.

`result.json` provides a versioned machine-readable record containing:

- Schema version.
- Final result.
- Completion status.
- Failure category: `no_failure` for PASS/WARN, otherwise a specific failure
  category rather than `null`.
- Artifact paths.
- Ordered finding titles and paths, and the selected `single_ticket` mode.
- OpenCode exit status, when available.
- Reported cost in USD, including whether accounting is partial, estimated, or
  unavailable.

Distinguish:

- **Tutorial failure:** a valid report identifies a blocking tutorial problem.
- **Tester failure or interruption:** authentication error, timeout, agent
  execution failure, or invalid/missing report.

Tester failures produce an explicit synthetic `FAIL` report without claiming the
tutorial itself is broken. Preserve partial output for diagnosis.

`failure_category` is always a named value in newly generated results:
`no_failure`, `tutorial_failure`, `agent_error`, `invalid_report`, `timeout`,
`interrupted`, `input_error`, or `tester_error`. A WARN assessment can contain actionable
feedback without a failure, so it uses `no_failure`. Ticket rendering accepts
older results containing a null/missing category and derives a display value
from their result and completion status without rewriting those files.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Completed with `PASS` or `WARN`. |
| `1` | Tutorial `FAIL`. |
| `2` | Tester/infrastructure failure. |

## 9. Ticket generation and publication

`test-tutorial` automatically prepares tickets after saving the result and report.
`upload-ticket TICKETS_DIR --repo OWNER/REPO` takes the generated tickets folder.
It reads only the entries explicitly listed in `tickets.json`.

### Generate ticket

As part of `test-tutorial`, consume the normalized result and report, producing:

- `tickets/tickets.json`: a versioned manifest containing a `tickets` array.
- `tickets/001.md`, etc.: self-contained ticket bodies without local report links.

Each entry has a unique `id`, its own `title`, a relative Markdown `body_file`,
and `labels`. Generate one entry per finding by default, or one entry containing
all finding contents when `--single-ticket` is supplied.
The uploader uses the same manifest structure for both modes.

Generation is deterministic, requires neither `gh` nor GitHub authentication,
and does not create an issue. By default, `PASS` produces no ticket.

Tester failures must be clearly identified as testing-infrastructure problems.
Ticket-generation failures must return exit code `2` while preserving the original
report, transcript, and result metadata. Publication must not run implicitly.

### Upload ticket

Consumes the generated files and an explicit target repository, then calls
`gh issue create`.

It must:

- Supply title and body noninteractively.
- Apply the requested labels.
- Validate all manifest entries and contained body paths before creating any issue.
- Return and immediately record each created `issue_url` and target `repository`
  in its manifest entry, using an atomic file replacement.
- Skip entries with recorded URLs on retry; reject a different target repository
  for a batch containing already-published entries.
- Stop on failure while preserving prior progress, including a URL printed by
  `gh` before a nonzero exit. Never scan unlisted Markdown files for publication.
- Report publication errors separately from test results.
- Never rerun the tutorial or invoke the model.
- Create an issue only when explicitly invoked.

`gh-cli` supplies the executable; our upload script supplies the reusable
publication logic.

In CI, pass `GH_TOKEN` only to the upload invocation. The token must have
permission to create issues in the target repository. No interactive GitHub
login is required.

In GitHub Actions, expose the job’s automatically provided `GITHUB_TOKEN` as
`GH_TOKEN` for the upload step and forward it into Workshop using
`--env GH_TOKEN`. GitHub Actions does not automatically export `GH_TOKEN` or
forward it into Workshop. The job requires `issues: write`; no separate personal
access token is needed when publishing to the workflow’s repository. Fork
pull-request workflows and repository or organization policies may restrict
write permissions, so publication must respect those restrictions.

## 10. Repository structure and reuse

Store SDK-specific material under:

```text
docstunt-sdk/
  sdkcraft.yaml
  VERSION
  config/
  examples/workshop.yaml
  scripts/
  hooks/
  tests/
  README.md
  HOWTO.md
```

The repository root is the SDKcraft project root. Shared runner commands and existing
Action adapters live in `scripts/`, tester instructions/configuration in
`config/`, and lifecycle hooks in `hooks/`.
Build and test directly with `sdkcraft pack`,
`sdkcraft try`, and `sdkcraft test` from this directory; no build wrapper is
required. The SDK definition installs only the explicit runtime asset list.

### Release automation

`main` is the template/source branch and does not contain `VERSION`; `latest`
contains its own `VERSION` and is used for SDKcraft builds and releases. Keep
the merge base free of `VERSION` so forward-ports preserve the release version.
The SDK owns its software and has no separate upstream version datasource:
maintain its version manually, and use Renovate only for workflow dependencies
on `main`. Renovate workflows live on `main` only.

Source checks run on main pushes and PRs. PRs into `latest` call the shared
`canonical/sdkcraft-actions` build workflow with tests enabled. Latest pushes
and manual dispatches on that branch run source checks and pack/Spread tests,
then upload the tested commit to staging `latest/edge` only when
`SDKCRAFT_STORE_CREDENTIALS_STAGING` is configured. Without credentials, still
build/test and skip publication with a warning. Never use production credentials
or automatically promote to stable in this initial configuration.

Set `LONG_TERM_BRANCHES` to `["latest"]`. Forward-port main changes through PRs,
skipping branches that already contain main to avoid empty initial PR attempts.

The reference consumer definition lives in `examples/workshop.yaml` and is
copied/adapted into documentation repositories; it is not a root-level Workshop
for the SDK source. The ripgrep fixture retains its separate test definition.

The SDK’s `README.md` links to `HOWTO.md`. The guide covers:

- Shared prerequisites, required OpenCode and DocStunt SDKs, optional
  `gh-cli`, and tutorial/instructions paths under `/project`.
- Local testing: launch Workshop, authenticate with OpenCode, run a test,
  inspect artifacts, generate a ticket, and optionally upload it.
- CI testing: prepare and launch Workshop, inject `OPENROUTER_API_KEY`, run
  without prompts, handle exit codes, collect artifacts, and optionally upload
  the ticket using `GH_TOKEN`.
- Environment lifecycle: distinguish rerunning in an existing workshop from
  testing in a fresh environment.
- Model usage: explain that reported costs are informational, and recommend
  provider-side spending limits on dedicated OpenRouter keys without requiring
  a management credential inside Workshop.

The CI section provides a reference recipe without replacing the existing
reusable workflow, which remains outside the initial scope.

Keep one canonical copy of the runner and ticket scripts in
`scripts/`, with shared instructions and configuration in
`config/`. The SDK build stages commands into `bin/` and
instructions/configuration into `config/` in its immutable payload.

Refactor `scripts/report-to-issue.sh` so report normalization, ticket rendering,
GitHub publication, and Actions-specific summary/output handling are separate
responsibilities.

The existing action’s public contract must remain unchanged unless a separate
migration explicitly changes it.

## 11. Validation and acceptance criteria

### End-to-end tutorial fixture

Include a small, self-contained fixture under:

```text
tests/fixtures/ripgrep/
  tutorial.md
  instructions.md
  workshop.yaml
```

The tutorial documents commands to:

1. Install `ripgrep`.
2. Generate a deterministic set of text files in the workshop-local working
   directory.
3. Search the files with both `grep` and `rg`.
4. Verify that the matching results are equivalent.
5. Measure and display execution times for both searches.

Performance comparisons are observational, not pass/fail thresholds. The tutorial
must explain that caching, startup overhead, and machine load can affect timing;
it must not promise that either tool is always faster.

The fixture Workshop uses Ubuntu 26.04 on amd64 and composes the OpenCode SDK
with the DocStunt SDK under development. It must not preinstall ripgrep:
installation is a tutorial step. Neither `gh-cli` nor a GitHub token is required
for execution or ticket-generation testing.

Keep two distinct test layers:

- Deterministic automated tests stub OpenCode to exercise result handling,
  validation, errors, and ticket generation without API credentials or credits.
- An explicitly invoked real end-to-end smoke test uses OpenCode inside Workshop
  with authentication when required by the selected provider. It verifies
  tutorial installation, searches, output comparison, report validation, and
  artifact generation. It must not run
  automatically as part of credential-free SDK health checks or smoke tests.

For the first development smoke test, try Big Pickle after verifying its model
identifier, availability, and authentication requirements with OpenCode
`"2/stable"`. It may be explicitly selected for this test without becoming the
SDK’s default. If unavailable, record the blocker rather than silently switching
to a paid model. Initial automated tests use stubs and require no live testing
credentials; the reviewer will supply those credentials after a first version
is available for credential-dependent validation.

This fixture validates the basic Workshop integration. Nested LXD remains a
separate capability check.

### Acceptance criteria

The implementation is ready for review when:

- The SDK builds and works through the SDKcraft try → Workshop launch/refresh
  loop.
- The ripgrep fixture completes a real end-to-end run in its Ubuntu 26.04 amd64
  workshop, with search-result equivalence checked and valid report artifacts
  produced; timing differences alone do not fail the test.
- Tutorial and supplemental instructions are used directly from `/project`.
- Stubbed-agent tests cover all results, normalization, malformed reports,
  execution errors, timeouts, path handling, and output preservation.
- Credential-free health checks succeed without calling a model.
- Local native authentication and CI-style environment authentication are
  exercised separately.
- Ticket generation works without GitHub credentials or `gh`.
- Upload tests use a stubbed `gh`, verifying arguments and issue-URL handling
  without creating real issues.
- An explicit integration test verifies issue publication before claiming it
  supported.
- Existing DocStunt action regression coverage remains passing.
- Both the local and CI execution paths documented in `HOWTO.md` have been
  exercised successfully.

### Remaining review items

- Confirm configuration and authentication behaviour with OpenCode from the
  selected `"2/stable"` SDK channel.
- Verify Big Pickle’s identifier, availability, and authentication requirements
  for the first development smoke test.
- Verify the selected OpenCode version’s informational cost reporting, including
  coverage of auxiliary calls and reporting delays.
- Inspect the `gh-cli` SDK’s source, channels, and interfaces, and validate it in
  the Ubuntu 26.04 amd64 reference environment; declared platform availability
  has been confirmed by the user.
- Verify the nested-LXD preparation needed by the reference VM workshop.

# Resources

- [Standalone SDK repository](https://github.com/canonical/docstunt-sdk)
- [Canonical OpenCode SDK](https://github.com/canonical/opencode-sdk)
- `gh-cli` SDK listing supplied by the user: version `2.106.1`, publisher Michael
  Croft-White
- [Workshop SDK concepts](https://ubuntu.com/workshop/docs/explanation/sdks/concepts.md)
- [OpenCode authentication](https://opencode.ai/v2/docs/cli/providers)
- [GitHub CLI issue creation](https://cli.github.com/manual/gh_issue_create)

# Spec History and Changelog {#spec-history-and-changelog}

| Date | Status | Author(s) | Comment |
| :---- | :---- | :---- | :---- |
| 2026-12-04 | Approved | Guillaume Beuzeboc | Approved implementation by requesting “Implement the spec now”. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Consolidated discussion: direct Workshop execution, no duplicated documentation checkout, separate OpenCode SDK, explicit CI authentication, and separate ticket generation/publication using optional `gh-cli`. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Added an explicit quick-start How-to guide requirement for local and CI execution, including validation of both documented paths. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Added a ripgrep-versus-grep tutorial fixture and Workshop definition for real end-to-end testing, separate from credential-free stubbed tests, with observational performance measurements. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Made `workshop run test-tutorial --documentation … --instructions …` the primary interface, backed by an executable without a redundant `run` subcommand. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Standardized the tutorial input to reflect the supported documentation type. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Added optional per-run `--budget-usd`, best-effort cost tracking and cancellation, budget-exhaustion classification, and provider-side spending-limit guidance. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Removed the redundant authentication helper; local runs use an injected API key or existing OpenCode authentication, with native login documented in the How-to guide. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Selected OpenCode SDK channel `2/stable` and recorded user-confirmed `gh-cli` platform availability for Ubuntu 22.04, 24.04, and 26.04 on amd64 and arm64. |
| 2026-12-04 | Drafting | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Assigned Guillaume Beuzeboc as sole reviewer, delegated default model selection to OpenCode, and planned an initial Big Pickle smoke test subject to availability, with live credentials supplied after a first version. |
| 2026-12-04 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Made the repository root the SDKcraft project root, merged SDK and existing Action tests, and removed the temporary-context build wrapper as requested by the reviewer. |
| 2026-12-04 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Grouped runner commands and Actions adapters under `scripts/`, retaining root-level SDKcraft metadata, instructions, and configuration, with lifecycle hooks in `hooks/`. |
| 2026-12-04 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Moved tester instructions and OpenCode configuration into `config/`, installed under the SDK's `config/` directory, with shared source/installed lookup. |
| 2026-12-04 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Added default execution milestones and an opt-in `--verbose` live event view with redacted, bounded output and idle heartbeats, without changing final report semantics. |
| 2026-12-04 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Removed runner-side budget enforcement and `--budget-usd` at the reviewer's request; retained informational cost reporting and provider-side spending-limit guidance. |
| 2026-12-09 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Replaced null failure categories with explicit `no_failure` for PASS/WARN results; preserved specific failure classifications and read compatibility for older artifacts. |
| 2026-12-10 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Standardized testing, ticket generation, and upload on `--results-dir` to name the same run-artifact directory throughout the workflow. |
| 2026-12-10 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Extracted the SDK into the internal `canonical/docstunt-sdk` repository, with the SDKcraft definition at the repository root and the original Action adapters retained. |
| 2026-12-10 | Approved | Guillaume Beuzeboc, GPT-6.1 Sol / opencode | Added the approved main/latest release layout, shared build/test workflows, and credential-gated staging edge publishing, with manual SDK versioning and main-only dependency automation. |
