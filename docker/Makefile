# Image names
AGGLAYER_CONTRACTS_IMAGE_NAME := agglayer-contracts:v12.2.3-r3
TOOLBOX_IMAGE_NAME := toolbox:0.0.15
ZKEVM_BRIDGE_UI_IMAGE_NAME := zkevm-bridge-ui:3f1a3a0
AGGLAYER_DEV_UI_IMAGE_NAME := agglayer-dev-ui:844bfbc

# Images built by `publish-<image>` through the generic rule below, with the tag they had on the
# Artifact Registry public repository. <image>_SOURCE is a BuildKit context: a git URL at a pinned commit, built with
# that repository's own Dockerfile (<image>_DOCKERFILE, relative to it), or a folder here.
agglayer-dashboard_IMAGE := agglayer-dashboard:v4fixed
agglayer-dashboard_SOURCE := https://github.com/xavier-romero/agglayer-dashboard.git\#b8bf1ddce07f1a72cd46821d3de577773646480c
agglayer-dashboard_DOCKERFILE := Dockerfile
agglayer-dashboard_PLATFORMS := linux/amd64,linux/arm64

# arm64 fails: a native npm module (bufferutil) needs a Python build toolchain.
agglayer-dev-ui_IMAGE := $(AGGLAYER_DEV_UI_IMAGE_NAME)
agglayer-dev-ui_SOURCE := agglayer-dev-ui
agglayer-dev-ui_DOCKERFILE := agglayer-dev-ui/Dockerfile
agglayer-dev-ui_PLATFORMS := linux/amd64

# Both images' Dockerfiles run their final stage on the build platform: amd64 only. Their builds
# read the version from git, so the context keeps its .git folder.
aggkit_IMAGE := aggkit:v0.5.4-cdk-amsterdam
aggkit_SOURCE := https://github.com/leovct/aggkit.git\#69f9681fc93d0db110374d256bb778ecda98fdaa
aggkit_DOCKERFILE := Dockerfile
aggkit_PLATFORMS := linux/amd64
aggkit_ARGS := --build-arg BUILDKIT_CONTEXT_KEEP_GIT_DIR=1

cdk_IMAGE := cdk:v0.5.4-cdk-amsterdam
cdk_SOURCE := https://github.com/leovct/cdk.git\#ddd7346f30d40e565bcc5a9e5c9a62f653e5ea92
cdk_DOCKERFILE := Dockerfile
cdk_PLATFORMS := linux/amd64
cdk_ARGS := --build-arg BUILDKIT_CONTEXT_KEEP_GIT_DIR=1

BRIDGE_HUB_SOURCE := https://github.com/agglayer/agglayer-bridge-hub-api.git\#2a7190564b8b7c901088fec20c7e356b27eb0b08
bridge-hub-api_IMAGE := bridge-hub-api:2a71905
bridge-hub-api_SOURCE := $(BRIDGE_HUB_SOURCE)
bridge-hub-api_DOCKERFILE := Dockerfile.api
bridge-hub-api_PLATFORMS := linux/amd64,linux/arm64
bridge-hub-consumer_IMAGE := bridge-hub-consumer:2a71905
bridge-hub-consumer_SOURCE := $(BRIDGE_HUB_SOURCE)
bridge-hub-consumer_DOCKERFILE := Dockerfile.consumer
bridge-hub-consumer_PLATFORMS := linux/amd64,linux/arm64
bridge-hub-autoclaim_IMAGE := bridge-hub-autoclaim:2a71905
bridge-hub-autoclaim_SOURCE := $(BRIDGE_HUB_SOURCE)
bridge-hub-autoclaim_DOCKERFILE := Dockerfile.autoclaim
bridge-hub-autoclaim_PLATFORMS := linux/amd64,linux/arm64

# leovct/optimism carries the --predeployed-file patch on op-deployer/<version>-cdk branches.
# Its runtime base (Docker Hardened Images) needs a registry login, so plain alpine replaces it.
# The arm64 build compiles the contracts under emulation: amd64 only.
op-deployer_IMAGE := op-deployer:v0.10.2-cdk
op-deployer_SOURCE := https://github.com/leovct/optimism.git\#d448957e46e547d441c153d0c2eae45d0d0dc442
op-deployer_DOCKERFILE := ops/docker/op-stack-go/Dockerfile
op-deployer_PLATFORMS := linux/amd64
op-deployer_ARGS := --target op-deployer-target --build-arg OP_DEPLOYER_VERSION=v0.10.2 \
	--build-arg GIT_COMMIT=d448957e46e547d441c153d0c2eae45d0d0dc442 --build-arg GIT_DATE=1796401915 \
	--build-context dhi.io/alpine-base:3.23=docker-image://alpine:3.23

zkevm-bridge-ui_IMAGE := $(ZKEVM_BRIDGE_UI_IMAGE_NAME)
zkevm-bridge-ui_SOURCE := zkevm-bridge-ui
zkevm-bridge-ui_DOCKERFILE := zkevm-bridge-ui/Dockerfile
zkevm-bridge-ui_PLATFORMS := linux/amd64,linux/arm64

BUILT_IMAGES := agglayer-dashboard agglayer-dev-ui aggkit bridge-hub-api \
	bridge-hub-autoclaim bridge-hub-consumer cdk op-deployer zkevm-bridge-ui

# agglogger comes from the internal 0xPolygon/jhilliard repository, so it is built and pushed by
# hand (publish-agglogger), not by the publish-images workflow.
AGGLOGGER_IMAGE_NAME := agglogger:bf1f8c1
AGGLOGGER_COMMIT := bf1f8c1bcd9b0a1c36edc0b9e096b31267cbfe9b

# Registry: every other image is built and published to GHCR by the publish-images workflow.
GHCR_PREFIX := ghcr.io/0xpolygon/kurtosis-cdk-
# Links the GHCR packages to this repository.
GHCR_SOURCE_LABEL := org.opencontainers.image.source=https://github.com/0xPolygon/kurtosis-cdk

.PHONY: help
help: ## Display this help.
	@awk 'BEGIN {FS = ":.*##"; printf "Usage:\n  make \033[36m<target>\033[0m\n"} /^[a-zA-Z_0-9-]+:.*?##/ { printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2 } /^##@/ { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } ' $(MAKEFILE_LIST)

##@ Build

.PHONY: build-agglayer-contracts
build-agglayer-contracts: ## Build agglayer contracts image
	docker build --tag $(AGGLAYER_CONTRACTS_IMAGE_NAME) --file agglayer-contracts.Dockerfile .

.PHONY: build-toolbox
build-toolbox: ## Build toolbox image
	docker build --tag $(TOOLBOX_IMAGE_NAME) --file toolbox.Dockerfile .

.PHONY: build-zkevm-bridge-ui
build-zkevm-bridge-ui: ## Build zkevm-bridge-ui image
	docker build --tag $(ZKEVM_BRIDGE_UI_IMAGE_NAME) --file zkevm-bridge-ui/Dockerfile zkevm-bridge-ui

.PHONY: build-agglayer-dev-ui
build-agglayer-dev-ui: ## Build agglayer-dev-ui image
	docker build --tag $(AGGLAYER_DEV_UI_IMAGE_NAME) --file agglayer-dev-ui/Dockerfile agglayer-dev-ui

##@ Push

.PHONY: push-agglayer-contracts
push-agglayer-contracts: ## Push agglayer contracts image to GHCR
	docker tag $(AGGLAYER_CONTRACTS_IMAGE_NAME) $(GHCR_PREFIX)$(AGGLAYER_CONTRACTS_IMAGE_NAME)
	docker push $(GHCR_PREFIX)$(AGGLAYER_CONTRACTS_IMAGE_NAME)

.PHONY: push-toolbox
push-toolbox: ## Push toolbox image to GHCR
	docker tag $(TOOLBOX_IMAGE_NAME) $(GHCR_PREFIX)$(TOOLBOX_IMAGE_NAME)
	docker push $(GHCR_PREFIX)$(TOOLBOX_IMAGE_NAME)

.PHONY: publish-agglayer-contracts
publish-agglayer-contracts: ## Build and push agglayer contracts image to GHCR with BuildKit
	docker buildx build --push --platform linux/amd64 --label $(GHCR_SOURCE_LABEL) --tag $(GHCR_PREFIX)$(AGGLAYER_CONTRACTS_IMAGE_NAME) --file agglayer-contracts.Dockerfile .

.PHONY: publish-toolbox
publish-toolbox: ## Build and push toolbox image to GHCR with BuildKit
	docker buildx build --push --platform linux/amd64,linux/arm64 --label $(GHCR_SOURCE_LABEL) --tag $(GHCR_PREFIX)$(TOOLBOX_IMAGE_NAME) --file toolbox.Dockerfile .

.PHONY: $(addprefix publish-,$(BUILT_IMAGES))
$(addprefix publish-,$(BUILT_IMAGES)): publish-%:
	docker buildx build --push --platform $($*_PLATFORMS) --label $(GHCR_SOURCE_LABEL) $($*_ARGS) \
		--tag $(GHCR_PREFIX)$($*_IMAGE) --file $($*_DOCKERFILE) $($*_SOURCE)

.PHONY: publish-agglogger
publish-agglogger: ## Build and push the agglogger image by hand (JHILLIARD=<checkout of 0xPolygon/jhilliard>)
	@test -n "$(JHILLIARD)" || { echo "Set JHILLIARD to a checkout of 0xPolygon/jhilliard"; exit 1; }
	git -C "$(JHILLIARD)" fetch origin $(AGGLOGGER_COMMIT)
	src=$$(mktemp -d) && trap 'rm -rf "$$src"' EXIT && \
	git -C "$(JHILLIARD)" archive $(AGGLOGGER_COMMIT) agglogger | tar -x -C "$$src" && \
	docker buildx build --push --platform linux/amd64,linux/arm64 --label $(GHCR_SOURCE_LABEL) \
		--tag $(GHCR_PREFIX)$(AGGLOGGER_IMAGE_NAME) --file agglogger/Dockerfile "$$src/agglogger"

.PHONY: $(addprefix ghcr-ref-,$(BUILT_IMAGES))
$(addprefix ghcr-ref-,$(BUILT_IMAGES)): ghcr-ref-%:
	@echo $(GHCR_PREFIX)$($*_IMAGE)

.PHONY: ghcr-ref-agglayer-contracts
ghcr-ref-agglayer-contracts: ## Print the GHCR reference of the agglayer contracts image
	@echo $(GHCR_PREFIX)$(AGGLAYER_CONTRACTS_IMAGE_NAME)

.PHONY: ghcr-ref-toolbox
ghcr-ref-toolbox: ## Print the GHCR reference of the toolbox image
	@echo $(GHCR_PREFIX)$(TOOLBOX_IMAGE_NAME)
