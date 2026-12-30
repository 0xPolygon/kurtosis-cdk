# Docker Images

## Publishing

`agglayer-contracts` and `toolbox` are published to GHCR as `ghcr.io/0xpolygon/kurtosis-cdk-<image>`, with the tags set in the [Makefile](Makefile), by the `publish-images` workflow: run it from the Actions tab (`workflow_dispatch`, one image or `all`). It builds and pushes each image with `make publish-<image>` (BuildKit, labelled with this repository as its source) and refuses to overwrite a tag that is already published, so bump the tag in the Makefile first. The publish job runs in the `publish-images` environment: it starts only once a required reviewer of that environment approves the run (Actions tab, the run, Review deployments). A new GHCR package is private until someone with admin rights on the 0xPolygon organisation makes it public in its package settings; Kurtosis cannot pull it before that.

The images listed in `MIRRORED_IMAGES` in the [Makefile](Makefile) are not built here yet: the same workflow's `mirror` choice copies their pinned tags as is from the Google Cloud registry to `ghcr.io/0xpolygon/kurtosis-cdk-<image>`, skipping the tags already there. They are still pushed by hand to the Google Cloud registry first:

1. Authenticate with GCR using your Google account

```bash
gcloud auth login
gcloud config set project prj-polygonlabs-devtools-dev
gcloud auth configure-docker
```

2. Push the image to GCR.

```bash
gcr_registry="europe-west2-docker.pkg.dev/prj-polygonlabs-devtools-dev/public"
gcp_image_name="${gcr_registry}/${image_name}"
docker tag "${image_name}" "${gcp_image_name}"
docker push "${gcp_image_name}"
```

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

TODO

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

Build and create image from here:

Repository: <https://github.com/xavier-romero/agglayer-dashboard>
