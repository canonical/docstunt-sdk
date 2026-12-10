# Test a tutorial in Workshop

## Prerequisites

Use a Linux amd64 host with Workshop 0.9.10+, configured LXD, and SDKcraft.
The reference base is Ubuntu 26.04. Network access is required for downloading
SDKs, installing tutorial packages, and contacting the model provider.

Include the `opencode` SDK on channel `2/stable` alongside Tutorial Test. The
optional `gh-cli` SDK provides `gh` for issue upload. See the
[OpenCode SDK documentation](https://github.com/canonical/opencode-sdk) for its
authentication, data persistence, and sharing options; those are not redefined
by this SDK.

## Build the local SDK

From the repository root:

```bash
git switch latest
python3 -m unittest discover -s tests -p 'test_*.py' -v
bash tests/test-tutorial-test.sh
sdkcraft try
```

This repository root is the SDKcraft project root. The definition packages only the
explicitly listed runner commands, module, instructions, and configuration;
tests, Actions adapters, reports, and build outputs are not installed in the SDK.
Commands and Actions adapters are maintained under `scripts/`; instructions and
configuration live in `config/`, and lifecycle hooks remain in `hooks/`. The SDK
installs commands in `bin/` and instructions/configuration in `config/`.
No build wrapper or temporary project assembly is required. For a clean rebuild,
run `sdkcraft clean` followed by `sdkcraft try` from this directory.

The `main` branch is the template/source branch and deliberately has no `VERSION`.
Use the `latest` release branch for SDKcraft builds; source-only unit tests also
work on `main`.

For SDK smoke tests, run `sdkcraft test` from the repository root. Spread runs a
`main/launch` job against an Ubuntu 26.04 Workshop and makes no model calls.
Spread provisions an Ubuntu 24.04 LXD VM as the outer test host; the Workshop
inside it is an Ubuntu 26.04 container, matching the OpenCode SDK CI topology.

## Local test using the fixture

From the repository root, enter the fixture project:

```bash
cd tests/fixtures/ripgrep
workshop launch --verbose --wait-on-error
workshop info
workshop run --timeout 5m -- test-ripgrep --model opencode/big-pickle --timeout 4m --verbose
```

The first timeout bounds the Workshop invocation; the second bounds the agent.
The `--` separates Workshop options from the action and its forwarded arguments.
Big Pickle is an explicit development choice, not a hardcoded SDK default.
Check that it is available in your installed OpenCode catalog; do not silently
substitute a paid model. If the provider requires authentication, configure it
through OpenCode, or supply an API key to the invocation as described below.

The fixture installs ripgrep itself, creates deterministic search data, compares
sorted `grep`/`rg` results, and displays timings. Either tool may be faster.
Reports appear under `.tutorial-test-results/` in this fixture directory, which
is `/project` inside this Workshop. The tutorial is not copied elsewhere.

For another documentation repository, copy/adapt
[`examples/workshop.yaml`](examples/workshop.yaml)
as that repository's `workshop.yaml`. Tutorial and skill paths are relative to that
repository, not to the location of this SDK’s source:

```bash
workshop run -- test-documentation \
  --tutorial docs/tutorials/example.md \
  --skill docs/tutorials/example/SKILL.md \
  --results-dir .tutorial-test-results/example \
  --timeout 60m
```

Omit `--model` to use OpenCode’s default, or supply `--model provider/model`.
Inspect `report.md`, `transcript.log`, `environment.txt`, and `result.json`.
The transcript can contain tutorial output and should be treated as potentially
sensitive. Output directories must be new; choose a different name for each run.
Add `.tutorial-test-results/` to the documentation repository’s `.gitignore`.

Use the same `--results-dir` for testing, ticket generation, and ticket upload.
Testing creates the directory; the other commands read and add files there.
Omitting the flag selects a unique directory for testing, while ticket generation
and upload require an explicit results directory.

### Watch progress

Every run prints startup milestones, the artifact directory, and the requested
model selection. Add `--verbose` to show elapsed-time-prefixed model steps,
completed tool calls and their output, and a heartbeat after 30 seconds without
a displayed progress event. Provider errors are displayed even without
`--verbose`. Progress is flushed to stderr; stdout retains the final result.

```bash
workshop run -- test-documentation \
  --tutorial docs/tutorials/example.md \
  --skill docs/tutorials/example/SKILL.md --verbose
```

OpenCode emits tool events on completion, so this is not a line-by-line stream
of a still-running shell command. Tool summaries are capped at 240 characters;
displayed text/output is capped at 20 lines or 4,000 characters per event. Full
events remain in `transcript.log`. Reasoning events and raw event JSON are not
displayed. Known injected credentials are redacted before display, but arbitrary
tutorial output can still contain other sensitive information.

For a run already in progress, follow its raw JSON transcript from another
terminal in the documentation checkout, substituting its actual output path:

```bash
tail -f .tutorial-test-results/example/transcript.log
```

After rebuilding the try SDK, refresh a consumer Workshop only after its current
test has finished. Refreshing a running tutorial's Workshop would interrupt it;
the new live view cannot be attached retroactively to the old runner process.

### Paid-model use

The runner does not enforce a dollar limit. Reported model costs are
informational and may omit auxiliary calls; they are not a full billing total.

For paid CI runs, provision a dedicated OpenRouter key with a provider-side
spending limit before execution. Shared keys share their allowance. No management
key is required inside Workshop. Provider-side limits and runner timeouts are
independent safeguards; neither caps paid services invoked by the tutorial.

## Generate and upload a ticket

```bash
workshop run -- generate-ticket --results-dir .tutorial-test-results/example
```

PASS generates no ticket. WARN/FAIL generates `ticket.md` and `ticket.json` in
the result directory. Review or edit these files before upload. Existing tickets
are never overwritten. Tester failures are explicitly distinguished from
tutorial regressions.

For publication, include `gh-cli` in the Workshop definition and define
`upload-ticket: upload-ticket "$@"` as in
[`examples/workshop.yaml`](examples/workshop.yaml). Provide
`GH_TOKEN` only for the publishing invocation, never for the tutorial test:

```bash
workshop run --env GH_TOKEN -- upload-ticket \
  --results-dir .tutorial-test-results/example --repo OWNER/REPO
```

The example assumes `GH_TOKEN` is already securely set in the host environment.
Use an existing label or override generation with repeatable `--label` options;
the generic uploader does not create labels. Publication records `issue-url.txt`
without changing `result.json`. If `gh` reports an error, inspect the URL file
before retrying: issue creation may already have succeeded. A recorded URL blocks
automatic duplicate upload. Actual issue creation requires explicit user approval
when validating this SDK; unit tests use a stub.

## CI recipe

Use a runner with Workshop/LXD already configured. CI credentials are always
supplied explicitly, never assumed to exist in saved OpenCode authentication.
Ensure `try-tutorial-test` is populated on that host by building this source as
above from the `latest` branch; a try artifact is host-local. Downstream CI must
check out this SDK source separately for the build until a Store release exists. The Workshop project
itself remains the documentation checkout.

The following steps assume a documentation checkout with `workshop.yaml`, the
three forwarding actions, and the required SDKs. This is a reference recipe,
not a replacement for the existing reusable workflow:

```yaml
permissions:
  contents: read
  issues: write

steps:
  - uses: actions/checkout@v7
    with:
      persist-credentials: false

  # Provision Workshop/LXD and populate the try SDK before these steps.
  - name: Launch tutorial environment
    run: |
      workshop launch --verbose
      workshop info

  - name: Test documentation
    id: test
    env:
      OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY }}
    shell: bash
    run: |
      set +e
      workshop run --env OPENROUTER_API_KEY -- test-documentation \
        --tutorial docs/tutorials/example.md \
        --skill docs/tutorials/example/SKILL.md \
        --results-dir .tutorial-test-results/ci \
        --model openrouter/moonshotai/kimi-k3 --timeout 60m
      status=$?
      echo "exit-code=$status" >> "$GITHUB_OUTPUT"
      # Continue so reports can be collected even on tutorial/tester failure.
      exit 0

  - name: Generate ticket
    if: always() && steps.test.outcome == 'success'
    run: workshop run -- generate-ticket --results-dir .tutorial-test-results/ci

  - name: Upload ticket
    if: always() && hashFiles('.tutorial-test-results/ci/ticket.json') != ''
    env:
      GH_TOKEN: ${{ github.token }}
    run: |
      workshop run --env GH_TOKEN -- upload-ticket \
        --results-dir .tutorial-test-results/ci --repo "$GITHUB_REPOSITORY"

  - name: Collect reports
    if: always()
    uses: actions/upload-artifact@v7
    with:
      name: tutorial-test
      path: .tutorial-test-results/ci/

  - name: Apply test exit status
    if: always() && steps.test.outputs.exit-code != ''
    env:
      TEST_EXIT_CODE: ${{ steps.test.outputs.exit-code }}
    run: exit "$TEST_EXIT_CODE"
```

The paid-model example should use a provider-side spending-limited key.

Exit codes are `0` for PASS/WARN, `1` for tutorial FAIL, and `2` for tester failure
or interruption. A pipeline may choose nonblocking findings, but should preserve
the recorded exit code and `result.json`. Authentication failures, malformed
reports, and timeouts are not tutorial bugs.
GitHub provides a job token but does not automatically export `GH_TOKEN` or
forward it into Workshop. Fork/policy restrictions may prohibit issue writes.

## SDK CI and publishing

Repository automation delegates SDK builds and publishing to
`canonical/sdkcraft-actions`:

- Source checks run on pushes to `main` and PRs into `main`/`latest`.
- PRs into `latest` pack the SDK and run `sdkcraft test`.
- Pushes to `latest` run source checks and pack/test the SDK. With staging Store
  credentials available, the tested commit is uploaded to staging `latest/edge`;
  without credentials, publication is skipped with a warning and pack/test still
  run. The upload workflow explicitly enables tests before upload.
- Uploads can also be requested manually by selecting `latest` as the workflow
  branch: `gh workflow run upload.yml --ref latest`. Other branches are rejected.
- The `LONG_TERM_BRANCHES` repository variable is `["latest"]`. Forward-porting
  opens PRs from `main` only when commits are missing from the release branch.
- Renovate runs only from `main` and updates workflow dependencies there. This
  repository owns its software; there is no separate upstream version datasource.
  Bump `VERSION` manually through a PR into `latest`.

Publishing requires the `tutorial-test` SDK name to be registered for the
appropriate Store account and a repository/organization secret named
`SDKCRAFT_STORE_CREDENTIALS_STAGING`. Store registration, credential provisioning,
and production/stable promotion require separate setup; no credentials are
included in this repository. Do not use the tutorial model's OpenRouter key as a
Store credential. Production credentials are not used by these workflows.

## Reruns, refresh, and cleanup

To pick up a newly built try SDK, run `workshop refresh --wait-on-error`, then
`workshop info`. If launch/refresh fails, inspect `workshop changes` and
`workshop tasks <ID>`; do not delete the environment as an error-recovery shortcut.

A rerun in the same Workshop retains packages and services. For a fresh test,
archive results and explicitly reset/recreate the disposable test Workshop;
review mounts and reconnect any required manual interfaces. Never reset or remove
a user's Workshop automatically. `workshop remove` destroys its local state;
files under `/project` remain in the checkout.

For tutorials that run LXD, use `runtime: lxd-vm` in their Workshop definition and
document LXD installation/initialization as an explicit prerequisite or tutorial
step. This fixture needs neither VM runtime nor nested LXD. Nested LXD and live
GitHub publication remain separate integration checks.
