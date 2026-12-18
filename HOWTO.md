# Test a tutorial in Workshop

## Prerequisites

Use a Linux amd64 host with Workshop 0.9.10+ and configured LXD.
SDKcraft and a checkout of this repository
are not required to use the published SDK.

Include `docstunt` on channel `latest/edge`
alongside `opencode` on `2/stable`.
The optional `gh-cli` SDK provides `gh` for issue upload.
See the [OpenCode SDK documentation](https://github.com/canonical/opencode-sdk)
for its authentication, data persistence, and sharing options;
those are not redefined by this SDK.

## Test your documentation

Copy/adapt [`examples/workshop.yaml`](examples/workshop.yaml)
as that repository's `workshop.yaml`.
Local tutorial and supplemental instructions paths
are relative to that repository,
not to the location of this SDK’s source:

For OpenRouter, securely set `OPENROUTER_API_KEY` in your host environment
before running this example.
Forward it into Workshop by name:

```bash
workshop launch
workshop run --env OPENROUTER_API_KEY -- test-tutorial \
  docs/tutorials/example.md \
  --results-dir .docstunt-results/example \
  --model openrouter/moonshotai/kimi-k3 --timeout 60m
```

Omit `--model` and `--env` to use OpenCode’s default.
Forward the variable by name as shown above.
Omit `--env OPENROUTER_API_KEY` if suitable OpenCode authentication
is already configured inside Workshop.
For paid models, use a provider-side spending-limited key.

No supplemental instructions file is needed for a first run.
DocStunt uses its general tester instructions by default.
Add `--instructions docs/tutorials/example/instructions.md`
for tutorial-specific guidance;
local files must exist inside the documentation checkout.
DocStunt does not automatically discover or generate supplemental instructions.
The file is ordinary Markdown; no particular filename or metadata is required.
OpenCode loads it alongside DocStunt's built-in `DocStunt.md` instructions.

Inspect `report.md`, `transcript.log`, `environment.txt`, and `result.json`.
The transcript can contain tutorial output
and should be treated as potentially sensitive.
Output directories must be new; choose a different name for each run.

Testing creates the results directory and automatically prepares tickets
for WARN/FAIL findings in its `tickets/` subdirectory.
If you omit `--results-dir` when testing,
the tester creates a unique directory and prints its path.
Pass its `tickets/` subdirectory to `upload-ticket` when ready to publish.

The tutorial and optional `--instructions` also accept HTTP(S) URLs
to raw Markdown, not rendered GitHub file pages or HTML documentation pages.

### Use the standalone Workshop

To try DocStunt without adding a Workshop definition to your documentation,
use [`examples/standalone/workshop.yaml`](examples/standalone/workshop.yaml).

The standalone actions use `/home/workshop/documentation`,
which is backed by `$DOCS_DIR` after remounting.
The example below tests `$DOCS_DIR/docs/tutorials/example.md`
and saves results under `$DOCS_DIR/.docstunt-results/example`.
Local input paths are relative to the mounted checkout,
not the directory containing the standalone definition.

```bash
DOCS_DIR=$(realpath /path/to/documentation)
cd /path/to/docstunt-sdk/examples/standalone

workshop launch
workshop stop
workshop remount docstunt-standalone/docstunt:documentation "$DOCS_DIR"
workshop start

workshop run --env OPENROUTER_API_KEY -- test-tutorial \
  docs/tutorials/example.md \
  --results-dir .docstunt-results/example \
  --model openrouter/moonshotai/kimi-k3 --timeout 60m
```

Alternatively, test a raw Markdown URL in the same Workshop:

```bash
workshop run --env OPENROUTER_API_KEY -- test-tutorial \
  https://raw.githubusercontent.com/OWNER/REPO/main/docs/tutorial.md \
  --results-dir .docstunt-results/remote
```

The URL is downloaded; results still go to the mounted checkout,
under `$DOCS_DIR/.docstunt-results/remote`.

The definition adds a `documentation` mount plug to the DocStunt SDK
for this Workshop only.

All three actions use `/home/workshop/documentation` as their working directory.
This places mounted non-hidden files within reach of strict snaps
with the `home` interface connected, subject to file ownership and permissions.
The `home` interface does not generally grant access to hidden paths
such as `.docstunt-results/`.
Use the ticket commands below from the standalone directory as well.
Follow the gh-cli authentication guide before publishing.

### Watch progress

Every run prints startup milestones, the artifact directory,
and the requested model selection.
Add `--verbose` to show elapsed-time-prefixed model steps,
completed tool calls and their output,
and a heartbeat after 30 seconds without a displayed progress event.
Provider errors are displayed even without `--verbose`.
Progress is flushed to stderr; stdout retains the final result.

```bash
workshop run -- test-tutorial \
  docs/tutorials/example.md \
  --verbose
```

Full events is in `transcript.log`.
Reasoning events and raw event JSON are not displayed.
Known injected credentials are redacted before display,
but arbitrary tutorial output can still contain other sensitive information.

For a run already in progress,
follow its raw JSON transcript from another terminal
in the documentation checkout,
substituting its actual output path:

```bash
tail -f .docstunt-results/example/transcript.log
```

## Review findings and write instructions

After a test, use `review-findings` to open an interactive OpenCode session.
It helps you review each finding and write instructions for the next run:

```bash
workshop run --interactive --env OPENROUTER_API_KEY -- review-findings \
  .docstunt-results/example \
  --instructions docs/tutorials/example/instructions.md
```

The reviewer uses the SDK's `config/agents/docstunt-review.md` agent definition
to propose specific, portable guidance
and waits for your agreement before editing the file.
Real tutorial defects need no exemption.
Acceptable variations or predeclared automation adaptations may need guidance;
uncertain findings can be deferred.
It does not rerun the tutorial, repair the environment, or publish issues.
An optional `--model provider/model` selects the review model.
Omit the API-key forwarding if OpenCode authentication is already configured.

The instructions destination must be a local path relative to the documentation
checkout, outside the run's results directory.
Existing instructions are updated incrementally, not replaced wholesale.
In standalone mode, the file is written into the mounted checkout,
so you can inspect its diff and commit it on the host.
If the session ends early, confirmed edits remain saved.
The run's `review.json` records decisions;
repeat the same command to continue from those decisions in a new session.
Original reports, findings, tickets, and result metadata are not changed.

Run the tutorial again with the resulting instructions and a new results directory:

```bash
workshop run --env OPENROUTER_API_KEY -- test-tutorial docs/tutorials/example.md \
  --instructions docs/tutorials/example/instructions.md \
  --results-dir .docstunt-results/next-run
```

Review requires an interactive terminal and is not a CI action.
OpenCode permissions restrict the reviewer to reading the named evidence,
asking questions, fetching HTTP(S) reference pages, and editing the instructions
file and review record.
Reference fetches and edits to the instructions file require approval in OpenCode.
Online references are supporting context, not a replacement for the original
run evidence; their content may have changed since the test.
Shell commands, web search, and tutorial execution remain blocked.
These are tool permissions, not an operating-system sandbox.

## Review and upload tickets

PASS generates no ticket.
The report's `## Issues` section links to numbered Markdown findings
under `findings/`, each with its own observation and suggested changes.
`test-tutorial` prepares one ticket per finding by default,
including clearly identified tester failures.
Add `--single-ticket` to combine all findings into one ticket instead;
the report and individual finding files stay the same.

Generated ticket bodies are stored under `tickets/`.
The `tickets/tickets.json` manifest lists each ticket's title, body file,
and labels.
Review or edit those files before upload;
only entries listed in the manifest will be published.
Existing tickets are never overwritten.
Tester failures are explicitly distinguished from tutorial regressions.

For publication, include `gh-cli` in the Workshop definition and define
`upload-ticket: upload-ticket "$@"` as in
[`examples/workshop.yaml`](examples/workshop.yaml).
Follow the [gh-cli SDK authentication guide](https://github.com/canonical/gh-cli-sdk#authenticate)
to configure authentication.
Tickets use the `docstunt` label by default;
create it in the target repository before publishing,
or select existing labels with repeatable `--label` options to `test-tutorial`.
For tickets already generated, edit the labels in `tickets.json`.
The uploader does not create labels.
Then publish the tickets:

```bash
workshop run -- upload-ticket \
  .docstunt-results/example/tickets --repo OWNER/REPO
```

Publication records each issue URL in `tickets.json`
without changing `result.json`.
If an upload fails, inspect the manifest and rerun the same command.
Entries with recorded URLs are skipped,
so a partially uploaded batch can resume.
Even if `gh` reports an error after printing a URL,
that URL is saved before the uploader stops.

## CI recipe

Use [`canonical/launch-workshop`](https://github.com/canonical/launch-workshop)
to install Workshop and launch the environment on a GitHub-hosted runner.
See the [Workshop CI guide](https://ubuntu.com/workshop/docs/how-to/develop-with-workshops/run-workshops-in-github-actions/)
for setup and caching options.
Supply CI credentials explicitly,
or deliberately provision existing OpenCode authentication in the Workshop.

Both usage patterns below assume a documentation checkout
with the testing/upload forwarding actions and required SDKs
from [`examples/workshop.yaml`](examples/workshop.yaml).
Workshop 0.9.10 or later is required for reliable action exit-code propagation.

### Composite action

Commit the Workshop definition to your documentation repository,
then use this workflow to launch it with `canonical/launch-workshop`.
The DocStunt action reuses the ready Workshop for testing and reporting.

This example enables publication with the default `docstunt` label.
Create that label in the target repository before running the workflow,
or set `issue-labels` to an existing label.

```yaml
name: Test documentation

on:
  workflow_dispatch:

permissions:
  contents: read
  issues: write

jobs:
  tutorial:
    runs-on: ubuntu-26.04
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false

      - uses: canonical/launch-workshop@v1
        with:
          workshop: docstunt

      - uses: canonical/docstunt-sdk@latest
        id: tutorial
        with:
          tutorial-path: docs/tutorials/example.md
          workshop-name: docstunt
          timeout: 60m
          openrouter-api-key: ${{ secrets.OPENROUTER_API_KEY }}
          publish-ticket: 'true'
          github-token: ${{ github.token }}
```

Configure `OPENROUTER_API_KEY` as a repository secret before running the workflow.
The optional `instructions-path` input supplies tutorial-specific guidance.
Both `tutorial-path` and `instructions-path` accept raw Markdown HTTP(S) URLs
as well as local paths.
Leave it unset for a first run with only DocStunt's general instructions.
The optional `model` input selects a `provider/model`;
omit it to use OpenCode's default model selection.

With multiple Workshops,
the name is required and is used for preparation and both commands.
If Workshop was installed another way,
the DocStunt action can also launch an unlaunched Workshop
or start a stopped one.

Secrets are forwarded by environment-variable name,
not passed as command-line values.
The publication token is not forwarded to the tutorial tester.

By default, WARN/FAIL produces local tickets but does not publish them.
Set `single-ticket: 'true'` to combine all findings into one ticket.
Enable publication explicitly with `publish-ticket: 'true'`
and `github-token: ${{ github.token }}`.
The calling job needs `issues: write`, the Workshop needs `gh-cli`,
and `issue-labels` is a comma-separated list of existing labels
(default: `docstunt`).
`repository` defaults to the caller repository;
another repository requires a token with access to that target.
PASS generates no ticket and needs no publication token.

The action defaults to `.docstunt-results/ci`.
`results-dir` can specify a new directory relative to the checkout.
It must not exist or escape the checkout.
The directory is shared across both commands and uploaded in full,
including `result.json`, tickets, and any recorded issue URL.
When calling the action multiple times in one job,
provide a different `results-dir` for each tutorial.
Artifact names are derived from the results directory.

Outputs: `result`, `exit-code`, `results-dir`, and `issue-urls`.
`issue-urls` is a JSON array, including URLs recorded during partial uploads.
The original `result.json` is never reconstructed from the report.
A missing or malformed result is treated as a tester failure;
no ticket is generated from invented metadata.
A partial publication failure still exposes its recorded issue URLs.

Reports are collected before the test exit status is applied.
Set `fail-on-error: 'false'` to make tutorial/tester findings nonblocking;
it does not suppress invalid action configuration or publication errors.
Ticket-generation failures return tester exit code `2`
without changing the original test result.

For custom CI sequencing, use `canonical/launch-workshop`
followed by the individual Workshop commands documented above.

## SDK development

This section is for changing the SDK itself, not for using the published SDK.
Local builds require SDKcraft and a checkout of this repository.

### Build the local SDK

From the repository root:

```bash
git switch latest
sdkcraft try
```

Use `try-docstunt` instead of the published `docstunt` entry
in your development Workshop definition, without a channel.

The repository root is the SDKcraft project root.
Commands live in `scripts/`,
CI composition in `action.yaml`, instructions/configuration in `config/`, and
lifecycle hooks in `hooks/`.
The `main` branch has no `VERSION`, build from `latest`.

### Test SDK changes

Unit tests are independent of building and work on both `main` and `latest`:

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

Run `sdkcraft test` from the repository root for offline SDK smoke tests.
Spread is configured to use an Ubuntu 24.04 LXD VM;
the Workshop under test uses Ubuntu 26.04.
Nested LXD requires separate integration validation.

For a live development test, build the try SDK and enter the fixture project:

```bash
cd tests/fixtures/ripgrep
workshop launch --verbose --wait-on-error
workshop run --timeout 5m -- test-ripgrep --model opencode/big-pickle --timeout 4m --verbose
```

The fixture installs ripgrep, creates search data,
and compares `grep`/`rg` results and timings.
Reports are saved under its `.docstunt-results/` directory.
The first timeout bounds the Workshop invocation; the second bounds the agent.
Big Pickle is a development choice, not the SDK default.
Check model availability and authentication before running;
do not silently substitute a paid model.
