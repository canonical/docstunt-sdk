# DocStunt SDK for Workshop

Tutorials drift over time: commands stop working, dependencies change,
and tool updates make instructions outdated.
Migrating a tutorial to a new platform or tool version
can introduce further breakage.

DocStunt uses AI to follow a tutorial’s instructions, check what works,
and report failures or suggested changes.
Run it locally in Workshop to validate edits or migrations,
or periodically in CI to catch drift.

`test-tutorial` tests the tutorial and prepares one ticket per finding
for WARN/FAIL results, or one combined ticket with `--single-ticket`.
Publication stays separate through `upload-ticket`,
so you can review findings before publishing them or automate the full pipeline.
Use the interactive `review-findings` action to discuss findings one by one
and write your own instructions for the next run.
`test-tutorial` takes the tutorial path as its required positional argument.
Tutorial-specific guidance can be supplied with the optional `--instructions` flag.
Both inputs accept local files or HTTP(S) URLs to raw Markdown.

## Getting started

See [HOWTO.md](HOWTO.md) for tutorial testing, CI recipes, and SDK development.
The reference definition is in [examples/workshop.yaml](examples/workshop.yaml).
To try it without adding a definition to your documentation checkout,
see [the standalone Workshop](HOWTO.md#use-the-standalone-workshop).
See [reviewing findings](HOWTO.md#review-findings-and-write-instructions)
for the interactive instructions-writing workflow.

## Development and release branches

- `main` contains the shared source and automation templates, without `VERSION`.
- `latest` is the buildable release branch and contains its own `VERSION` file.
  Check out `latest` before running SDKcraft locally.
- Main-branch changes are forwarded to `latest` through reviewable PRs.
  The SDK's own version is maintained manually on the release branch;
  Renovate updates GitHub Actions dependencies on `main`, not this SDK's version.

PRs into `latest` build the SDK and run its isolated Spread tests.
Pushes to `latest` run source checks, build and test,
then publish to staging `latest/edge`
when `SDKCRAFT_STORE_CREDENTIALS_STAGING` is configured.
Without that secret, CI still builds/tests and reports publication as skipped.
Production/stable publication is not enabled.

## Using the SDK

Inputs and output directories are relative to the documentation checkout,
mounted at `/project` by default.
The [standalone Workshop](HOWTO.md#use-the-standalone-workshop)
uses `/home/workshop/documentation` instead.
Tutorial commands run in a unique directory outside the checkout;
the documentation checkout is not copied.
Exit codes: `0` PASS/WARN, `1` tutorial failure, `2` tester failure.
Artifacts default to `.docstunt-results/<unique-run>/`.
Explicit output directories must not already exist.
Preserve this directory to review results.

Testing writes reports, linked Markdown findings under `findings/`,
and generated tickets under `tickets/` in its results directory.
`upload-ticket` takes that tickets folder as a positional argument
and publishes the entries listed in `tickets.json`.
It records each URL in the manifest and skips published entries on retries.

In `result.json`, PASS/WARN results use `"failure_category": "no_failure"`;
failed runs use a specific category such as `tutorial_failure` or `agent_error`.

Startup milestones and errors are shown on stderr.
Add `--verbose` for live model-step and completed-tool output,
with elapsed-time heartbeats during quiet periods.
The full raw transcript is still captured;
tool output appears only after OpenCode reports the tool's completion.
See the [guide](HOWTO.md#watch-progress).

## GitHub Actions

The composite action runs tutorial testing, ticket generation,
and optional publication in CI.
See [the CI guide](HOWTO.md#ci-recipe) for setup and usage.

## SDK contract

- This repository root is the SDKcraft project root.
  Runtime commands live in `scripts/`, the composite action in `action.yaml`,
  tester instructions/configuration in `config/`, lifecycle hooks in `hooks/`,
  and tests in `tests/`.
  Build directly with `sdkcraft try` and test with `sdkcraft test`
  from this directory; no build wrapper is required.
- Ubuntu 26.04 amd64 is the initial validation target;
  the script payload has no runtime base restriction.
  Other bases are not yet integration-validated.
- No plugs or slots are declared by this SDK.
  Results use the documentation checkout (`/project` by default);
  authentication and OpenCode persistence are owned by the OpenCode SDK.
- No daemons, paid requests, or tutorial runs are started by SDK hooks.
- The payload uses distribution Python 3 and its standard library;
  no pip packages or mutable application environment are installed.

## Interfaces

This SDK defines no plugs or slots and requires no manual interface connections.
Consult the prerequisite SDKs' documentation for their own interfaces.

## Current limitations

- With OpenCode 2.5.1 in Workshop, `review-findings` starts with Build
  instead of `docstunt-review` because of an upstream `--prompt` startup race.
  Tracked in [opencode#63192](https://github.com/anomalyco/opencode/issues/63192).
  Select `docstunt-review` before continuing a review;
  the initial request has already run as Build.
- Observed step costs are marked `estimated_main_session_only`,
  not a billing total.
  A resolved model is recorded from assistant messages when available;
  otherwise it is explicitly unavailable rather than inferred from the request.
- **The runner does not enforce spending limits.**
  For paid models, configure a provider-side spending limit
  on a dedicated OpenRouter API key.
  Shared keys share their allowance.
  No management key is required inside Workshop.
  Reported costs are informational, may omit auxiliary calls,
  and are not an enforcement mechanism or a full billing total.
  Provider-side limits and runner timeouts are independent safeguards;
  neither caps paid services invoked by the tutorial.
- A reused Workshop is not a fresh machine.
  `/project` is writable; the agent is instructed not to edit input files,
  but that is not filesystem enforcement.
- Nested LXD, cross-base compatibility,
  and live issue publication require separate validation.
  The ripgrep fixture does not test nested LXD.

## Documentation and guidance

- [How-to guide](HOWTO.md)
- [SPEC001](docs/specs/SPEC001%20-%20DocStunt%20SDK%20for%20Canonical%20Workshop.md)
  — approved design and remaining integration requirements.
