# Image names
AGGLAYER_CONTRACTS_IMAGE_NAME := agglayer-contracts:v12.2.3-r3
TOOLBOX_IMAGE_NAME := toolbox:0.0.15
ZKEVM_BRIDGE_UI_IMAGE_NAME := zkevm-bridge-ui:3f1a3a0
AGGLAYER_DEV_UI_IMAGE_NAME := agglayer-dev-ui:844bfbc

# Images copied as is from the GCR public registry to GHCR, until each gets its own build here. The
# image manifests are unchanged; a single-manifest image comes out wrapped in a one-entry list, so its
# tag resolves to a new digest. The publish-images workflow runs `make mirror-public-images`.
MIRRORED_IMAGES := agglayer-dashboard:v4fixed $(AGGLAYER_DEV_UI_IMAGE_NAME) agglogger:bf1f8c1 \
	aggkit:v0.5.4-cdk-amsterdam bridge-hub-api:2a71905 bridge-hub-autoclaim:2a71905 \
	bridge-hub-consumer:2a71905 cdk:v0.5.4-cdk-amsterdam op-deployer:v0.10.2-cdk \
	$(ZKEVM_BRIDGE_UI_IMAGE_NAME)

# Registries: agglayer-contracts and toolbox are built and published to GHCR by the publish-images
# workflow, which also copies the MIRRORED_IMAGES there from the GCR public registry.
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

.PHONY: mirror-public-images
mirror-public-images: ## Copy the MIRRORED_IMAGES from the GCR public registry to GHCR, skipping those already there
	@for image in $(MIRRORED_IMAGES); do \
		if docker buildx imagetools inspect "$(GHCR_PREFIX)$${image}" > /dev/null 2>&1; then \
			echo "$(GHCR_PREFIX)$${image} is already published, skipped"; \
			continue; \
		fi; \
		docker buildx imagetools create --tag "$(GHCR_PREFIX)$${image}" "$(GCR_REGISTRY)/$${image}" || exit 1; \
	done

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
