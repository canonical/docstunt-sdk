# Tutorial Test SDK for Workshop

This SDK provides a tutorial runner, report validation, and separate ticket
generation and publication commands. Include the OpenCode SDK alongside this SDK
in your Workshop definition. Results are saved in the project directory.

## Reference workshop

See [HOWTO.md](HOWTO.md) for SDK development, local testing, and CI recipes.
Include the `opencode` SDK on channel `2/stable` alongside `try-tutorial-test` in your
Workshop definition. Add `gh-cli` on `latest/stable` only for issue publication.
This SDK is not yet published to the Store.

Copy/adapt [examples/workshop.yaml](examples/workshop.yaml) into the documentation
repository being tested. It includes optional GitHub issue publication; the
minimal testing-only definition is:

```yaml
name: tutorial-test
base: ubuntu@26.04
sdks:
  - name: opencode
    channel: "2/stable"
  - name: try-tutorial-test
actions:
  test-documentation: test-documentation "$@"
  generate-ticket: generate-ticket "$@"
```

```bash
workshop run -- test-documentation --tutorial docs/example.md --skill docs/SKILL.md
```

## Development and release branches

- `main` contains the shared source and automation templates, without `VERSION`.
- `latest` is the buildable release branch and contains its own `VERSION` file.
  Check out `latest` before running SDKcraft locally.
- Main-branch changes are forwarded to `latest` through reviewable PRs.
  The SDK's own version is maintained manually on the release branch; Renovate
  updates GitHub Actions dependencies on `main`, not this SDK's version.

PRs into `latest` build the SDK and run its isolated Spread tests. Pushes to
`latest` run source checks, build and test, then publish to staging `latest/edge`
when `SDKCRAFT_STORE_CREDENTIALS_STAGING` is configured. Without that secret,
CI still builds/tests and reports publication as skipped. Production/stable
publication is not enabled. See [CI and publishing](HOWTO.md#sdk-ci-and-publishing).

## Using the SDK

Inputs and output directories are relative to `/project`. Tutorial commands run
in a unique directory outside `/project`; the documentation checkout is not
copied. Exit codes: `0` PASS/WARN, `1` tutorial failure, `2` tester failure.
Artifacts default to `.tutorial-test-results/<unique-run>/`. Explicit output
directories must not already exist. Preserve this directory to review results.

All three commands use `--results-dir`: testing creates it, ticket generation
adds ticket files, and upload reads those files and records the issue URL.
Testing can choose a unique default; generation and upload require the flag.

In `result.json`, PASS/WARN results use `"failure_category": "no_failure"`;
failed runs use a specific category such as `tutorial_failure` or `agent_error`.

Startup milestones and errors are shown on stderr. Add `--verbose` for live
model-step and completed-tool output, with elapsed-time heartbeats during quiet
periods. The full raw transcript is still captured; tool output appears only
after OpenCode reports the tool's completion. See the [guide](HOWTO.md#watch-progress).

## SDK contract

- This repository root is the SDKcraft project root. Runtime commands and Actions
  adapters live in `scripts/`, tester instructions/configuration in `config/`,
  lifecycle hooks in `hooks/`, and tests in `tests/`.
  Build directly with `sdkcraft try` and test with `sdkcraft test` from this
  directory; no build wrapper is required.
- Ubuntu 26.04 amd64 is the initial validation target; the script payload has no
  runtime base restriction. Other bases are not yet integration-validated.
- No plugs or slots are declared by this SDK. Results use `/project`;
  authentication and OpenCode persistence are owned by the OpenCode SDK.
- No daemons, paid requests, or tutorial runs are started by SDK hooks.
- The payload uses distribution Python 3 and its standard library; no pip
  packages or mutable application environment are installed.

## Interfaces

This SDK defines no plugs or slots and requires no manual interface connections.
Consult the prerequisite SDKs' documentation for their own interfaces.

## Current limitations

- Observed step costs are marked `estimated_main_session_only`, not a billing
  total. A resolved model is recorded from assistant messages when available;
  otherwise it is explicitly unavailable rather than inferred from the request.
- **The runner does not enforce spending limits.** For paid models, configure a
  spending limit on the OpenRouter API key. Any reported cost is informational
  and is not an enforcement mechanism.
- A reused Workshop is not a fresh machine. `/project` is writable; the agent is
  instructed not to edit input files, but that is not filesystem enforcement.
- Nested LXD, cross-base compatibility, and live issue publication require
  separate validation. The ripgrep fixture does not test nested LXD.

## Documentation and guidance

- [How-to guide](HOWTO.md)
- [SPEC001](docs/specs/SPEC001%20-%20Tutorial%20Testing%20SDK%20for%20Canonical%20Workshop.md)
  — approved design and remaining integration requirements.
