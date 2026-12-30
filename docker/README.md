# Docker Images

## Publishing

Every image is built and published to GHCR as `ghcr.io/0xpolygon/kurtosis-cdk-<image>`, with the tags set in the [Makefile](Makefile), by the `publish-images` workflow: run it from the Actions tab (`workflow_dispatch`, one image or `all`). It builds and pushes each image with `make publish-<image>` (BuildKit, labelled with this repository as its source) and never overwrites a published tag: a single image with a published tag fails, so bump the tag in the Makefile first, and `all` skips the published ones. Each image builds in its own publish job, in the `publish-images` environment: the jobs start once a required reviewer of that environment approves them, all at once (Actions tab, the run, Review deployments). A new GHCR package is private until someone with admin rights on the 0xPolygon organisation makes it public in its package settings; Kurtosis cannot pull it before that.

`agglayer-contracts`, `toolbox`, `agglogger` and the two UIs are built from a Dockerfile in this folder. The others are built from their upstream repository at the commit pinned in the Makefile, with that repository's own Dockerfile: `agglayer-dashboard` ([xavier-romero/agglayer-dashboard](https://github.com/xavier-romero/agglayer-dashboard)), `aggkit` and `cdk` ([leovct/aggkit](https://github.com/leovct/aggkit), [leovct/cdk](https://github.com/leovct/cdk), patched for Glamsterdam L1 headers), `bridge-hub-*` ([agglayer/agglayer-bridge-hub-api](https://github.com/agglayer/agglayer-bridge-hub-api)) and `op-deployer` ([leovct/optimism](https://github.com/leovct/optimism), see the OP-Deployer section). `agglogger` is the exception: its source, `0xPolygon/jhilliard`, is an internal repository the workflow cannot read without a token, so it is built and pushed by hand from a local checkout with `make publish-agglogger JHILLIARD=<checkout>`, which builds the pinned commit from `git archive` and leaves the checkout as it is.

## Agglayer/ZkEVM Contracts

> Images were previously named `zkevm-contracts`.

Pre-compiled agglayer contracts.

Each image is suffixed with `-fork.<id>` to work properly with Kurtosis CDK. For example, pessimistic tags have been prefixed with `-fork.12`, e.g. the agglayer-contracts tag `v9.0.0-rc.2-pp` corresponds to `europe-west2-docker.pkg.dev/prj-polygonlabs-devtools-dev/public/zkevm-contracts:v9.0.0-rc.2-pp-fork.12`.

Repository: <https://github.com/agglayer/agglayer-contracts>

```bash
image_name="agglayer-contracts:v12.2.3-r3"
docker build --tag $image_name --file agglayer-contracts.Dockerfile .
```

## OP-Deployer

Built from [leovct/optimism](https://github.com/leovct/optimism), which carries the `--predeployed-file` patch on an `op-deployer/<version>-cdk` branch, with the monorepo's `ops/docker/op-stack-go/Dockerfile` (`op-deployer-target`). Its runtime base, `dhi.io/alpine-base` (Docker Hardened Images), needs a registry login, so the build swaps in `alpine` of the same version through a BuildKit named context. amd64 only.

## Utility Images

### Toolbox

This image contains different tools to interact with blockchains such as `polycli` or `cast`. It is published for `linux/amd64` and `linux/arm64` (status-checker builds from it for both).

```bash
image_name="toolbox:0.0.15"
docker build --tag $image_name --file toolbox.Dockerfile .
```

### Status Checker

A lightweight, modular tool for running and persisting status checks across multiple services.

Repository: <https://github.com/0xPolygon/status-checker>

```bash
# from the root of the repository
image_name="status-checker-cdk:v0.2.10"
docker build --tag "${image_name}" --file docker/status-checker-cdk.Dockerfile .
```

### Agglayer Dashboard

Built from <https://github.com/xavier-romero/agglayer-dashboard> (see Publishing).
