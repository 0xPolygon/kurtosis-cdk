# Automated Version Matrix System

This document describes the automated version matrix system for Kurtosis CDK, which ensures that version compatibility information is automatically maintained and reliably communicated.

## Overview

The version matrix system automates the process of tracking component versions across different Kurtosis environments and test environments. It provides:

- **Automated extraction** of version information from code and configurations
- **Comprehensive mapping** of versions used in different test environments
- **Status tracking** for versions (latest, deprecated, experimental)
- **Human-readable documentation** generation
- **CI automation** for regular updates

## Architecture

### Components

1. **Version Extraction** (`scripts/version-matrix/extract-versions.py`)
   - Parses `DEFAULT_IMAGES` in `src/package_io/constants.star` for default component versions
   - Scans `.github/tests/` for test environment configurations
   - Parses the `replace` block in `kurtosis.yml` for external Kurtosis package pins
   - Reads the L1 and OP Stack hard fork schedules (`hard_forks.py`)
   - Fetches latest release information from GitHub APIs
   - Generates machine-readable version data (`matrix.json`)

2. **Markdown Generation** (`scripts/version-matrix/generate-markdown.py`)
   - Creates human-readable version matrix documentation
   - Includes status indicators and source links
   - Groups test environments by architecture type
   - Provides comprehensive component details

3. **CI Automation** (`.github/workflows/version-matrix.yml`)
   - Calls the shared `0xPolygon/kurtosis-workflows` version-matrix workflow
   - Runs every Monday and can be triggered manually
   - Regenerates the pages and, when they differ from the committed ones, opens a bump PR

### Data Flow

```
constants.star ─────┐
                    │
.github/tests/ ─────┼─► extract-versions.py ──► matrix.json ──► generate-markdown.py ──► docs/docs/*.md
                    │
kurtosis.yml ───────┤
                    │
GitHub APIs ────────┘
```

## Usage

Run the scripts individually to update the version matrix:

```bash
# Set a Github token to access GitHub API for version information.
export GITHUB_TOKEN="..."
# source .env

# Extract version data
# File saved to scripts/version-matrix/matrix.json
python3 scripts/version-matrix/extract-versions.py

# Generate Markdown documentation
# Files saved to docs/docs/version-matrix.md and docs/docs/hard-forks.md
python3 scripts/version-matrix/generate-markdown.py
```

## CI Integration

The system is automatically integrated with GitHub Actions:

- **Weekly check** every Monday at 04:00 UTC, plus manual runs
- **Drift detection**: the committed pages are regenerated, and any diff means an upstream release moved
- **Bump PR**: Claude bumps the drifted pins and opens or refreshes one PR; merging stays manual

Only commit page changes that come from the repo itself (a pin, a script fix). Committing
upstream drift by hand hides it from the check.

## Version Status System

The system tracks status types for each component version:

| Status | Icon | Description |
|--------|------|-------------|
| **up to date** | ✅ | Current latest release, recommended for use |
| **ahead** | ⚡️ | Newer than latest release, may be pre-release or beta |
| **behind** | 🚨 | Older than latest release and should be bumped |
| **pinned** | 📌 | Deliberately held back — see the reason in the matrix |

### Pinned versions

Some environments cannot track the latest release yet: for example
`cdk-opreth-sovereign-pessimistic` and `cdk-erigon-sovereign-pessimistic` only
support aggkit `0.5.x`, and `cdk-erigon-validium` / `cdk-erigon-zkrollup` are
held on cdk-erigon `2.61.x`. Without a rule for this, those rows show 🚨
permanently, which trains everyone to ignore the alarm and hides real
regressions.

Declare such cases in `PINNED_VERSIONS` in `extract-versions.py`, keyed by
`(environment, component)` with a short reason:

```python
PINNED_VERSIONS = {
    ("cdk-erigon-validium", "cdk-erigon"): "Only supports cdk-erigon 2.61.x so far.",
}
```

Keep every reason in the same short form — `Only supports <component> <line> so
far.` — so the status column reads consistently and stays narrow.

The pin only ever downgrades a `behind` result. Once the pinned
component catches up with (or overtakes) stable, its real status is reported
again — that is the signal to delete the entry. Pins are scoped to a single
environment, so a component pinned in one environment still reports 🚨 in the
others.

## Default Images: Core and Additional

The default images (those not already shown in a test environment) are split in
two tables. The core images are the ones the devnet cannot start without, the L1
clients (`CORE_IMAGES` in `extract-versions.py`); everything else is additional.
The additional images include the databases, the observability stack and the
helper services, declared either in `DEFAULT_IMAGES` or as `*_IMAGE` constants in
`src/additional_services/`. They are listed in `EXTRA_IMAGES`, which says how
each one is tracked: the latest GitHub release of its repository (mind the tag
prefix); for an image tagged with upstream commit shas, the newest of those
commits with a tag in the image's registry (ordered by commit date, so only a
published image is ever proposed); for an official Docker Hub image pinned to a
release line (postgres 17, mongo 7.0, haproxy 3.2), the newest release of that
line in the pinned variant (`-bookworm`); or nothing when there is no upstream
signal (an image tagged `v4fixed`, agglogger).

The latest version of an OP Stack component is the highest stable
`<component>/vX.Y.Z` tag of the monorepo, not its GitHub releases: a tag can
land days before its release, or never get one. Repositories without releases
(`zkevm-prover`, `zkevm-bridge-service`...) use their highest stable tag too, since
the tags API is not ordered by version. Prereleases (`-rc`, `-beta`, `-pr.N`,
`-dev-test.N`...) never count as latest, and OP Stack tags must be a bare
`X.Y.Z` (the monorepo has one-off tags such as `op-node/v1.13.3-synctest.0`).

A GitHub API or registry error fails the run, except a 404 or 422 that means
a release or ref does not exist. Rendered as `N/A` or "behind", a rate limit
would change the page and set off a bump PR.

A new image that is in neither `EXTRA_IMAGES` nor `SKIPPED_IMAGES`
makes the extractor print a warning, so it cannot be left out silently.

## External Kurtosis Packages

Alongside container images, the matrix tracks the external Kurtosis packages
this package depends on (`ethereum-package`, `optimism-package`, and so on).

Those versions live in exactly one place: the `replace` block of
`kurtosis.yml`. `replace` overrides the version of every matching reference in
the repo — including transitive dependencies — so the `.star` files reference
packages *without* an `@<version>` suffix and a bump only happens once.

```yaml
replace:
  github.com/ethpandaops/ethereum-package: github.com/ethpandaops/ethereum-package@<commit> # <date>
```

`scripts/version-matrix/verify-package-pins.py` runs in CI (offline, no token
needed) and fails if:

- a `.star` file pins a version inline — `replace` silently overrides it, so the
  inline version is misleading rather than effective;
- a referenced package has no `replace` entry, or an entry without a version —
  both resolve at upstream HEAD;
- a `replace` entry is no longer referenced anywhere — stale config.

Status is computed the same way as for images, except commit pins are compared
by *ancestry* rather than by date: the script asks the GitHub compare API
whether the pinned commit is ahead of or behind the latest release, because a
commit can be authored after a release was published while still being an
ancestor of it. The resulting distance (e.g. `14 commits behind 1.0.0`) is shown
in the matrix. The packages are split like the images: `CORE_PACKAGES` (the L1 and
the L2 OP stack) first, the others under Additional. Packages deliberately held back go in `PINNED_PACKAGES`, keyed by
package locator, using the same short reason form as `PINNED_VERSIONS`.

### Release-tracked vs head-tracked packages

What "latest" means follows from how a package is pinned in `kurtosis.yml`:

- A **tag** pin (`@v2.0.0`) is release-tracked: compared against the latest
  release or tag.
- A **commit** pin (`@6dd3f26…`) is head-tracked: compared against the default
  branch tip, and the matrix labels the column `HEAD (<sha>)` so a sha is never
  presented as a stable version. We pin commits when upstream ships faster than
  it tags, so the latest tag would report `⚡️ ahead` forever.

A head-tracked pin reports `🚨 behind` with its commit distance as soon as
HEAD moves past it, so the weekly bump PR follows the branch tip: one refreshed
PR per upstream change rather than a pin drifting unnoticed. A pin ahead of HEAD
(an unmerged or rewritten commit) reports `⚡️ ahead`.

## Hard Forks

`hard_forks.py` compares what the devnet activates with what the pinned clients
support, for two domains. The result is written to its own page,
`docs/docs/hard-forks.md`, by the same `generate-markdown.py`:

| Domain   | Devnet schedule                                                                         | Checked against                                                    |
|----------|-----------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| L1       | ethereum-package `minimal` preset defaults, overridden in `src/l1/ethereum.star`        | geth `params/config.go`, lighthouse built-in mainnet `config.yaml` |
| OP Stack | optimism-package `*_time_offset` defaults, overridden in `src/package_io/op_input_parser.star` | the mainline forks of op-node `op-core/forks/forks.go`             |

Upstream files are read at the refs this repo pins (image tags, the `kurtosis.yml`
package pins), never at upstream HEAD. The tables therefore only change when a
pin or the package config changes: a fork that is merely announced or scheduled
upstream never makes the weekly diff non-empty. A failed fetch fails the script
instead of rendering a fork as unsupported.

| Status                  | Icon | Description                                                               |
|-------------------------|------|---------------------------------------------------------------------------|
| enabled                 | ✅   | Activated by the devnet and known to the pinned clients                   |
| not enabled             | 💤   | Known to the pinned clients, but the devnet leaves it off                 |
| not supported yet       | ⏳   | Exposed by the package, but not known to a pinned client yet              |
| enabled but unsupported | ❌   | Configured by the devnet, but a pinned client ignores the setting         |

An OP Stack fork left unset is omitted from the op-deployer intent, so it is not
scheduled at genesis: set its `*_time_offset` to enable it. The OP Mainnet column
links the block of each activation, computed from the superchain registry (`main`) timestamps. Fork rows never use 🚨, so the bump
workflow leaves them alone: enabling a fork is a decision, not a version bump.
The L1 code is shared with the kurtosis-pos and optimism-package copies of
`hard_forks.py`: keep them in sync. A new L1 fork needs its EL name in
`L1_EL_FORKS`, or its geth column reads `—`. EIP feature forks (`eip8483_fork_epoch`)
are devnet-only experiments and are left out.
