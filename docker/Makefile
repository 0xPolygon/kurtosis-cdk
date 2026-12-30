# Image names
AGGLAYER_CONTRACTS_IMAGE_NAME := agglayer-contracts:v12.2.3-r3
TOOLBOX_IMAGE_NAME := toolbox:0.0.15
ZKEVM_BRIDGE_UI_IMAGE_NAME := zkevm-bridge-ui:3f1a3a0
AGGLAYER_DEV_UI_IMAGE_NAME := agglayer-dev-ui:844bfbc

# Registries: agglayer-contracts and toolbox are published to GHCR by the publish-images workflow,
# the UI images still go to the GCR registry by hand.
GHCR_PREFIX := ghcr.io/0xpolygon/kurtosis-cdk-
# Links the GHCR packages to this repository.
GHCR_SOURCE_LABEL := org.opencontainers.image.source=https://github.com/0xPolygon/kurtosis-cdk
GCR_REGISTRY := europe-west2-docker.pkg.dev/prj-polygonlabs-devtools-dev/public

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

.PHONY: auth
auth: ## Authenticate with Google Cloud Registry
	gcloud auth login
	gcloud config set project prj-polygonlabs-devtools-dev
	gcloud auth configure-docker europe-west2-docker.pkg.dev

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

.PHONY: ghcr-ref-agglayer-contracts
ghcr-ref-agglayer-contracts: ## Print the GHCR reference of the agglayer contracts image
	@echo $(GHCR_PREFIX)$(AGGLAYER_CONTRACTS_IMAGE_NAME)

.PHONY: ghcr-ref-toolbox
ghcr-ref-toolbox: ## Print the GHCR reference of the toolbox image
	@echo $(GHCR_PREFIX)$(TOOLBOX_IMAGE_NAME)

.PHONY: push-zkevm-bridge-ui
push-zkevm-bridge-ui: ## Push zkevm-bridge-ui image to GCR
	docker tag $(ZKEVM_BRIDGE_UI_IMAGE_NAME) $(GCR_REGISTRY)/$(ZKEVM_BRIDGE_UI_IMAGE_NAME)
	docker push $(GCR_REGISTRY)/$(ZKEVM_BRIDGE_UI_IMAGE_NAME)

.PHONY: push-agglayer-dev-ui
push-agglayer-dev-ui: ## Push agglayer-dev-ui image to GCR
	docker tag $(AGGLAYER_DEV_UI_IMAGE_NAME) $(GCR_REGISTRY)/$(AGGLAYER_DEV_UI_IMAGE_NAME)
	docker push $(GCR_REGISTRY)/$(AGGLAYER_DEV_UI_IMAGE_NAME)
