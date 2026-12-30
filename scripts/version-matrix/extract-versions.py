#!/usr/bin/env python3
"""
Automated version matrix extraction tool for Kurtosis CDK.

This script automatically extracts version information from:
1. constants.star (DEFAULT_IMAGES)
2. .github/tests/ configurations
3. Git tags and releases from component repositories
4. The L1 and OP Stack hard fork schedules (see hard_forks.py)

It generates an updated version matrix with status indicators.
"""

import os
import re
import json
import yaml
import requests
import hard_forks
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict, replace
from datetime import datetime


class GitHubError(RuntimeError):
    """A GitHub API call failed. It is never caught: a rate limit or an outage
    read as "no data" would write N/A rows, or a "behind" status, and set off a
    bump PR."""


@dataclass
class ComponentVersion:
    """Represents a version of a component."""
    version: str
    image: str
    latest_version: Optional[str] = None
    version_source_url: Optional[str] = None
    latest_version_source_url: Optional[str] = None
    status: Optional[str] = None
    pin_reason: Optional[str] = None
    core: bool = False


# Components whose upstream release tags carry no "v" prefix, so their release URL must not add
# one (e.g. Besu tags 25.12.0, not v25.12.0).
UNPREFIXED_RELEASE_TAGS = {'besu'}

# Components deliberately held back from the latest stable release, keyed by
# (environment, component). These render as "pinned" instead of "behind"
# so that genuine regressions stay visible in the matrix.
#
# Keep every reason short: "Only supports <component> <line> so far." when we are just
# waiting on support, or what blocks the bump when another pinned component forces it.
PINNED_VERSIONS = {
    ("cdk-erigon-sovereign-pessimistic", "aggkit"): "Only supports aggkit 0.5.x so far.",
    ("cdk-opreth-sovereign-pessimistic", "aggkit"): "Only supports aggkit 0.5.x so far.",
    ("cdk-erigon-sovereign-pessimistic", "agglayer"): "aggkit 0.5.4 signs V2/V3 certs, rejected by agglayer 0.6.1+.",
    ("cdk-opreth-sovereign-pessimistic", "agglayer"): "aggkit 0.5.4 signs V2/V3 certs, rejected by agglayer 0.6.1+.",
    ("cdk-erigon-validium", "cdk-erigon"): "Only supports cdk-erigon 2.61.x so far.",
    ("cdk-erigon-zkrollup", "cdk-erigon"): "Only supports cdk-erigon 2.61.x so far.",
    ("cdk-erigon-validium", "agglayer"): "Only supports agglayer 0.6.0-rc.5 so far.",
    ("cdk-erigon-zkrollup", "agglayer"): "Only supports agglayer 0.6.0-rc.5 so far.",
    # "additional" holds the EXTRA_IMAGES rows of the default images tables.
    ("additional", "assertoor"): "v0.1.2 cannot decode Gloas blocks of the local L1, pinned to a master build until a release does.",
    ("additional", "agglayer-e2e"): "agglayer/e2e no longer publishes images; CI overwrites the runner's /opt/e2e with a fresh checkout of the pinned ref.",
}


@dataclass
class TestEnvironment:
    """Represents a test environment configuration."""
    type: str
    config_file_path: str
    components: Dict[str, ComponentVersion]


@dataclass
class PackageVersion:
    """Represents a pinned external Kurtosis package dependency."""
    pin: str
    pin_date: Optional[str] = None
    pin_source_url: Optional[str] = None
    latest_version: Optional[str] = None
    latest_version_date: Optional[str] = None
    latest_version_source_url: Optional[str] = None
    status: Optional[str] = None
    commit_distance: Optional[str] = None
    tracking_mode: str = "release"
    pin_reason: Optional[str] = None
    core: bool = False


# External Kurtosis packages deliberately held back, keyed by package locator.
# Same convention as PINNED_VERSIONS: these render as "pinned" rather than
# "behind" so real drift stays visible.
PINNED_PACKAGES = {}

# Images the devnet cannot run without: the L1 clients. Everything else listed
# under default images is additional. Keys are component names.
CORE_IMAGES = {"anvil", "geth", "lighthouse", "reth"}

# Packages the devnet cannot run without: the L1 and the L2 OP stack. Keys are
# package locators.
CORE_PACKAGES = {
    "github.com/ethpandaops/ethereum-package",
    "github.com/agglayer/optimism-package",
}

# Images that are not in `component_mapping`: databases, observability, helpers
# and services built outside this repo. Keys are the `DEFAULT_IMAGES` keys of
# constants.star or the `*_IMAGE` constants of src/additional_services/*.star.
#   repo:        GitHub repository whose latest release is the latest version
#   tag_prefix:  prefix of its release tags (the image tag has none)
#   commit_repo: repository the commit-sha image tag points into
#   head:        the image is a build of the commit_repo default branch, so the
#                latest version is that branch's HEAD
#   registry:    the image is tagged with commit_repo commit shas, and the latest
#                version is the newest of those commits with a tag in the image's
#                registry: only a published image can be bumped to
#   line:        an official Docker Hub image pinned to a release line, given as its
#                number of leading version components (postgres 17 is 1, mongo 7.0
#                is 2): the latest version is the newest tag of that line
#   source:      `<image>_SOURCE` of docker/Makefile, a git URL pinned to the commit the
#                image is built from: the deployed version links that commit, for a tag that
#                names no release or commit
#   note:        a remark shown after the status, as (pin suffix it is about, text)
# An image without any of these is listed with no latest version and no status.
EXTRA_IMAGES = {
    "db_image": {"name": "postgres", "line": 1},
    "mongodb_image": {"name": "mongodb", "line": 2},
    "zkevm_bridge_proxy_image": {
        "name": "haproxy", "line": 2,
        "note": ("-bookworm", "Debian bookworm images are frozen since 2025-08-12: newer 3.2 releases are trixie and alpine only."),
    },
    "mitm_image": {"name": "mitmproxy", "repo": "mitmproxy/mitmproxy", "tag_prefix": "v"},
    "test_runner_image": {"name": "agglayer-e2e", "commit_repo": "agglayer/e2e", "registry": True},
    # Built by publish-images at the pinned commit of commit_repo: a new commit is a new build, so
    # these follow the builds in their registry, not the branch HEAD.
    "agglayer_dev_ui_image": {"name": "agglayer-dev-ui", "commit_repo": "agglayer/agglayer-dev-ui",
                              "registry": True},
    "agglayer_dev_ui_aggkit_image": {"name": "agglayer-dev-ui-aggkit", "repo": "agglayer/agglayer-dev-ui",
                                     "tag_prefix": "v"},
    # Built by hand from an internal repository: no upstream signal.
    "agglogger_image": {"name": "agglogger"},
    "bridge_hub_api_image": {"name": "bridge-hub-api", "commit_repo": "agglayer/agglayer-bridge-hub-api",
                             "registry": True},
    "bridge_hub_consumer_image": {"name": "bridge-hub-consumer", "commit_repo": "agglayer/agglayer-bridge-hub-api",
                                  "registry": True},
    "bridge_hub_autoclaim_image": {"name": "bridge-hub-autoclaim", "commit_repo": "agglayer/agglayer-bridge-hub-api",
                                   "registry": True},
    "zkevm_bridge_ui_image": {"name": "zkevm-bridge-ui", "commit_repo": "0xPolygon/zkevm-bridge-ui",
                              "registry": True},
    "PROMETHEUS_IMAGE": {"name": "prometheus", "repo": "prometheus/prometheus", "tag_prefix": "v"},
    "GRAFANA_IMAGE": {"name": "grafana", "repo": "grafana/grafana", "tag_prefix": "v"},
    "PANOPTICHAIN_IMAGE": {"name": "panoptichain", "repo": "0xPolygon/panoptichain", "tag_prefix": "v"},
    "ASSERTOOR_IMAGE": {"name": "assertoor", "commit_repo": "ethpandaops/assertoor",
                        "tag_prefix": "master-", "head": True},
    "ERPC_IMAGE": {"name": "erpc", "repo": "erpc/erpc"},
    "BLUTGANG_IMAGE": {"name": "blutgang", "repo": "rainshowerLabs/blutgang", "tag_prefix": "Blutgang-"},
    "ARPEGGIO_IMAGE": {"name": "arpeggio"},
    # Tagged `v4fixed`, built from xavier-romero/agglayer-dashboard, which has no tag or release:
    # no version to compare.
    "AGGLAYER_DASHBOARD_IMAGE": {"name": "agglayer-dashboard", "source": "agglayer-dashboard"},
}

# DEFAULT_IMAGES entries left out on purpose, with the reason.
SKIPPED_IMAGES = {
    "cdk_erigon_sovereign_image": "reference only, not used by this package",
}


class VersionMatrixExtractor:
    """Extracts and manages version matrix information."""

    def __init__(self, repo_root: Path):
        self.repo_root = repo_root
        # Per-run response caches. Both are keyed by what identifies the request
        # and hold None results too, so a failed lookup is not retried either.
        self._latest_version_cache: Dict[str, Optional[str]] = {}
        self._github_get_cache: Dict[str, object] = {}
        self._url_cache: Dict[str, tuple] = {}
        self._url_locks: Dict[str, threading.Lock] = {}
        self._cache_lock = threading.Lock()
        self.constants_path = repo_root / "src" / "package_io" / "constants.star"
        self.kurtosis_yaml_path = repo_root / "kurtosis.yml"

        cdk_erigon_tests_path = repo_root / ".github" / "tests" / "cdk-erigon"
        op_reth_tests_path = repo_root / ".github" / "tests" / "op-reth"
        op_succinct_tests_path = repo_root / ".github" / "tests" / "op-succinct"
        besu_tests_path = repo_root / ".github" / "tests" / "besu"
        self.test_files_paths = [
            # cdk-erigon
            ("cdk-erigon-zkrollup", cdk_erigon_tests_path / "rollup.yml"),
            ("cdk-erigon-validium", cdk_erigon_tests_path / "validium.yml"),
            ("cdk-erigon-sovereign-pessimistic", cdk_erigon_tests_path / "sovereign-pessimistic.yml"),
            ("cdk-erigon-sovereign-ecdsa-multisig", cdk_erigon_tests_path / "sovereign-ecdsa-multisig.yml"),
            # op-reth
            ("cdk-opreth-sovereign-pessimistic", op_reth_tests_path / "sovereign-pessimistic.yml"),
            ("cdk-opreth-sovereign-ecdsa-multisig", op_reth_tests_path / "sovereign-ecdsa-multisig.yml"),
            ("cdk-opreth-zkrollup", op_succinct_tests_path / "mock-prover.yml"),
            # besu
            ("cdk-besu-sovereign-ecdsa-multisig", besu_tests_path / "sovereign-ecdsa-multisig.yml"),
        ]

        # Component mapping
        self.component_mapping = {
            "aggkit_image": "aggkit",
            "aggkit_prover_image": "aggkit-prover",
            "agglayer_image": "agglayer",
            "agglayer_contracts_image": "agglayer-contracts",
            "anvil_image": "anvil",
            "besu_image": "besu",
            "cdk_erigon_image": "cdk-erigon",
            "cdk_node_image": "cdk-node",
            "status_checker_image": "status-checker",
            "geth_image": "geth",
            "reth_image": "reth",
            "lighthouse_image": "lighthouse",
            "op_batcher_image": "op-batcher",
            "op_contract_deployer_image": "op-deployer",
            "op_reth_image": "op-reth",
            "op_node_image": "op-node",
            "op_proposer_image": "op-proposer",
            "op_succinct_proposer_image": "op-succinct-proposer",
            "cdk_data_availability_image": "cdk-data-availability",
            "zkevm_bridge_service_image": "zkevm-bridge-service",
            "zkevm_pool_manager_image": "zkevm-pool-manager",
            "zkevm_prover_image": "zkevm-prover",
        }

        # Components that should be excluded from default images since they're covered in test environments
        self.cdk_core_components = {
            "aggkit",
            "aggkit-prover", 
            "agglayer",
            "agglayer-contracts",
            "besu",
            "cdk-erigon",
            "cdk-node",
            "op-batcher",
            "op-deployer", 
            "op-reth",
            "op-node",
            "op-proposer",
            "op-succinct-proposer",
            "zkevm-bridge-service",
            "cdk-data-availability",
            "zkevm-pool-manager",
            "zkevm-prover"
        }

        # GitHub repositories for version checking
        self.repos = {
            # polygon cdk components
            "aggkit": "agglayer/aggkit",
            "aggkit-prover": "agglayer/provers",
            "agglayer": "agglayer/agglayer",
            "agglayer-contracts": "agglayer/agglayer-contracts",
            "besu": "hyperledger/besu",
            "cdk-erigon": "0xPolygon/cdk-erigon",
            "cdk-node": "0xPolygon/cdk",
            "status-checker": "0xPolygon/status-checker",
            # legacy zkevm components
            "cdk-data-availability": "0xPolygon/cdk-data-availability",
            "zkevm-bridge-service": "0xPolygon/zkevm-bridge-service",
            "zkevm-pool-manager": "0xPolygon/zkevm-pool-manager",
            "zkevm-prover": "0xPolygon/zkevm-prover",
            # optimism components
            "op-batcher": "ethereum-optimism/optimism",
            "op-deployer": "ethereum-optimism/optimism",
            "op-reth": "ethereum-optimism/optimism",
            "op-node": "ethereum-optimism/optimism",
            "op-proposer": "ethereum-optimism/optimism",
            # succinct components
            "op-succinct-proposer": "succinctlabs/op-succinct",
            # ethereum components
            "anvil": "foundry-rs/foundry",
            "geth": "ethereum/go-ethereum",
            "reth": "paradigmxyz/reth",
            "lighthouse": "sigp/lighthouse",
        }

    def extract_default_images(self) -> Dict[str, ComponentVersion]:
        """Extract default image versions from constants.star."""
        components = {}

        try:
            with open(self.constants_path, 'r') as f:
                content = f.read()

            # Extract DEFAULT_IMAGES dictionary
            default_images_match = re.search(
                r'DEFAULT_IMAGES\s*=\s*\{(.*?)\}',
                content,
                re.DOTALL
            )

            if not default_images_match:
                raise ValueError(
                    "DEFAULT_IMAGES not found in constants.star")

            images_content = default_images_match.group(1)
            self._prewarm_latest_versions(images_content)

            # Parse each image line
            for line in images_content.split('\n'):
                line = line.strip()
                if not line or line.startswith('#'):
                    continue

                match = re.search(r'"([^"]+)":\s*"([^"]+)"', line)
                if match:
                    key, image = match.groups()
                    if key in self.component_mapping:
                        name = self.component_mapping[key]
                        version = self._extract_version_from_image(image)
                        version_source_url = self._get_source_url(
                            name, version)
                        latest_version = self._get_latest_version(name)
                        latest_version_source_url = self._get_source_url(
                            name, latest_version)
                        status = self._determine_status(
                            version, latest_version)

                        components[name] = ComponentVersion(
                            version=version,
                            latest_version=latest_version,
                            image=image,
                            version_source_url=version_source_url,
                            latest_version_source_url=latest_version_source_url,
                            status=status,
                            core=name in CORE_IMAGES,
                        )
                    elif key not in EXTRA_IMAGES and key not in SKIPPED_IMAGES:
                        print(f"Warning: DEFAULT_IMAGES key '{key}' is neither "
                              "tracked nor skipped, add it to EXTRA_IMAGES or SKIPPED_IMAGES.")

        except GitHubError:
            raise
        except Exception as e:
            print(f"Error extracting default images: {e}")
        return components

    def extract_extra_images(self) -> Dict[str, ComponentVersion]:
        """Extract the images listed in EXTRA_IMAGES (see there for how each is tracked)."""
        images = {}
        try:
            default_images = re.search(
                r'DEFAULT_IMAGES\s*=\s*\{(.*?)\}', self.constants_path.read_text(), re.DOTALL)
            if default_images:
                images.update(re.findall(r'"([^"]+)":\s*"([^"]+)"', default_images.group(1)))
            for path in sorted((self.repo_root / "src" / "additional_services").glob("*.star")):
                images.update(re.findall(
                    r'^([A-Z][A-Z_]*_IMAGE)\s*=\s*"([^"]+)"', path.read_text(), re.MULTILINE))
        except Exception as e:
            print(f"Error extracting additional images: {e}")
            return {}

        for key in images:
            if key.endswith("_IMAGE") and key.isupper() and key not in EXTRA_IMAGES:
                print(f"Warning: additional service constant '{key}' is not tracked, "
                      "add it to EXTRA_IMAGES.")

        tracked = {key: image for key, image in images.items() if key in EXTRA_IMAGES}
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = pool.map(lambda item: self._extra_image(*item, EXTRA_IMAGES[item[0]]),
                               tracked.items())
        return {EXTRA_IMAGES[key]["name"]: comp for key, comp in zip(tracked, results)}

    def _extra_image(self, key: str, image: str, spec: dict) -> ComponentVersion:
        tag = image.rpartition(":")[2] if ":" in image.rpartition("/")[2] else "latest"
        prefix = spec.get("tag_prefix", "")
        version = tag[len(prefix):] if prefix and tag.startswith(prefix) else tag.lstrip("v") if prefix else tag
        repo = spec.get("repo")
        version_url = latest = latest_url = None
        if repo:
            version_url = f"https://github.com/{repo}/releases/tag/{prefix}{version}"
            latest = self._get_latest_release(repo, prefix)
            latest_url = f"https://github.com/{repo}/releases/tag/{prefix}{latest}" if latest else None
            status = self._determine_semver_status(version, latest)
        elif spec.get("registry"):
            latest = self._get_newest_published_commit(image, spec["commit_repo"])
            if latest:
                latest_url = f"https://github.com/{spec['commit_repo']}/commit/{latest}"
            status = None if not latest else "up to date" if latest == version else "behind"
        elif spec.get("line"):
            latest, status = self._line_latest(tag, spec["line"],
                                               self._get_docker_hub_tags(image, tag, spec["line"]))
            version_url = f"https://hub.docker.com/_/{image.split(':')[0]}/tags?name={tag}"
            if latest:
                latest_url = f"https://hub.docker.com/_/{image.split(':')[0]}/tags?name={latest}"
        elif spec.get("head"):
            head, _ = self._get_head_version(spec["commit_repo"])
            if head:
                latest = head[:len(version)]
                latest_url = f"https://github.com/{spec['commit_repo']}/commit/{latest}"
            status = ("up to date" if head and head.startswith(version) else
                      self._determine_head_tracked_status(spec["commit_repo"], version, head)[0])
        else:
            status = None
        if spec.get("commit_repo"):
            version_url = f"https://github.com/{spec['commit_repo']}/commit/{version}"
        if spec.get("source"):
            version_url = self._makefile_source_commit_url(spec["source"]) or version_url
        component = ComponentVersion(
            version=version, image=image, latest_version=latest,
            version_source_url=version_url, latest_version_source_url=latest_url,
            status=status, core=False,
        )
        # A pin on the newest published build stays pinned too: there is no newer image to move to.
        self._apply_pins("additional", {spec["name"]: component},
                         head_tracked=bool(spec.get("head") or spec.get("registry")))
        if spec.get("note") and tag.endswith(spec["note"][0]) and not component.pin_reason:
            component.pin_reason = spec["note"][1]
        return component

    def _makefile_source_commit_url(self, image: str) -> Optional[str]:
        """Commit URL of the GitHub git context docker/Makefile builds the image from."""
        makefile = (self.repo_root / "docker" / "Makefile").read_text()
        match = re.search(rf"^{re.escape(image)}_SOURCE := https://github\.com/(\S+?)\.git\\?#([0-9a-f]{{40}})$",
                          makefile, re.MULTILINE)
        return f"https://github.com/{match.group(1)}/commit/{match.group(2)}" if match else None

    def _get_newest_published_commit(self, image: str, repo: str) -> Optional[str]:
        """Newest commit of repo that has a commit-sha tag in the image's registry.

        Sha tags cannot be ordered from the registry, so they are ordered by the
        commit date in repo. A tag that is not a commit of repo is ignored.
        """
        dated = []
        for tag in self._get_registry_tags(image):
            if not re.fullmatch(r"[0-9a-f]{7,40}", tag):
                continue
            commit = self._github_get(f"repos/{repo}/commits/{tag}", allow_missing=True)
            date = (commit or {}).get("commit", {}).get("committer", {}).get("date")
            if date:
                dated.append((date, tag))
        return max(dated)[1] if dated else None

    @staticmethod
    def _get_registry_tags(image: str) -> List[str]:
        """Tags of a public image, read anonymously (Docker Registry v2 API)."""
        host, _, rest = image.partition("/")
        repository = rest.rsplit(":", 1)[0]
        headers = {}
        if host == "ghcr.io":
            # GHCR hands out an anonymous pull token.
            token = requests.get(f"https://{host}/token",
                                 params={"scope": f"repository:{repository}:pull"}, timeout=30)
            token.raise_for_status()
            headers["Authorization"] = f"Bearer {token.json()['token']}"
        # A failure raises, for the same reason as GitHubError.
        response = requests.get(f"https://{host}/v2/{repository}/tags/list",
                                params={"n": 1000}, headers=headers, timeout=30)
        response.raise_for_status()
        return response.json().get("tags") or []

    @staticmethod
    def _line_latest(pinned: str, line: int, tags: List[str]) -> tuple:
        """(latest, status) of an image pinned to a release line, from its tags.

        The line is the pin's first `line` version components, and a variant
        suffix (`-bookworm`) must match: the latest version is the newest tag of
        the line in the pin's variant. Prerelease tags (`-rc1`) are not releases.
        A pin with no more components than the line is a floating tag, always up
        to date; otherwise it is compared with that newest tag.
        """
        match = re.fullmatch(r"(\d+(?:\.\d+)*)(-.+)?", pinned)
        if not match:
            return None, None
        parts, suffix = match.group(1).split("."), match.group(2) or ""
        prefix = re.escape(".".join(parts[:line]))
        versions = []
        for tag in tags:
            found = re.fullmatch(prefix + r"((?:\.\d+)+)" + re.escape(suffix), tag)
            if found and not re.search(r"-(rc|alpha|beta|dev)", tag):
                versions.append(tuple(int(p) for p in tag[:len(tag) - len(suffix)].split(".")))
        if not versions:
            return None, None
        newest = max(versions)
        latest = ".".join(map(str, newest)) + suffix
        if len(parts) <= line:
            return latest, "up to date"
        return latest, "up to date" if tuple(int(p) for p in parts) >= newest else "behind"

    @staticmethod
    def _get_docker_hub_tags(image: str, tag: str, line: int) -> List[str]:
        """Tags of an official Docker Hub image whose name starts with the pin's line."""
        name = image.split(":")[0]
        prefix = ".".join(tag.split("-")[0].split(".")[:line])
        tags = []
        url = f"https://hub.docker.com/v2/repositories/library/{name}/tags"
        params = {"page_size": 100, "name": prefix}
        # A failure raises, for the same reason as GitHubError.
        while url:
            response = requests.get(url, params=params, timeout=30)
            response.raise_for_status()
            body = response.json()
            tags += [result["name"] for result in body.get("results", [])]
            url, params = body.get("next"), None
        return tags

    def _get_latest_release(self, repo: str, tag_prefix: str) -> Optional[str]:
        """Latest stable GitHub release of a repo, without its tag prefix."""
        status_code, release = self._get_json(
            f"https://api.github.com/repos/{repo}/releases/latest")
        if status_code != 200:
            print(f"Error fetching latest release of {repo}: {status_code}")
            return None
        tag = release["tag_name"]
        if tag_prefix and tag.startswith(tag_prefix):
            return tag[len(tag_prefix):]
        return tag.lstrip("v") if tag_prefix else tag

    @staticmethod
    def _determine_semver_status(version: str, latest: Optional[str]) -> Optional[str]:
        """Compare two plain numeric versions; None when either is not one."""
        def key(v):
            try:
                numbers = [int(part) for part in v.partition("-")[0].split(".")]
            except ValueError:
                return None
            return tuple(numbers + [0] * (3 - len(numbers)))
        ours, theirs = key(version), key(latest) if latest else None
        if ours is None or theirs is None:
            return None
        return "ahead" if ours > theirs else "behind" if ours < theirs else "up to date"

    def _prewarm_latest_versions(self, images_content: str):
        """Populate the latest-version cache concurrently.

        The lookups are independent GETs, so the whole run is otherwise bound by
        latency times the number of components rather than by GitHub.
        """
        components = {
            self.component_mapping[key]
            for key, _ in re.findall(r'"([^"]+)":\s*"([^"]+)"', images_content)
            if key in self.component_mapping
        }
        if not components:
            return
        with ThreadPoolExecutor(max_workers=8) as pool:
            # Consume the results so that a worker's GitHubError is raised here.
            list(pool.map(self._get_latest_version, sorted(components)))

    def filter_default_images(self, default_images: Dict[str, ComponentVersion]) -> Dict[str, ComponentVersion]:
        return {
            name: component for name, component in default_images.items()
            if name not in self.cdk_core_components
        }

    def _extract_version_from_image(self, image: str) -> str:
        """Extract version from Docker image tag."""
        if ':' not in image:
            return "latest"

        tag = image.split(':')[-1]

        # Handle various tag formats
        if tag in ['latest', 'main', 'master']:
            return tag

        # Specific handling for agglayer-contracts images
        if 'agglayer-contracts' in image:
            tag = tag.split('-fork')[0]
            # Our image rebuilds (e.g. v12.2.3-r3) have no upstream release tag
            tag = re.sub(r'-r\d+$', '', tag)

        # Specific handling for zkevm-prover images
        if 'zkevm-prover' in image and '-fork.' in tag:
            tag = tag.split('-fork.')[0]
        
        # Our patched builds (e.g. op-deployer v0.8.0-cdk, cdk v0.5.4-cdk-amsterdam) have no upstream release tag
        tag = tag.split('-cdk')[0]

        # Remove common prefixes
        version = re.sub(r'^v?', '', tag)
        return version

    def _get_source_url(self, name: str, version: str) -> Optional[str]:
        """Generate source URL for the component version."""
        # Map image to repository
        if not version:
            return None

        for comp_name, repo in self.repos.items():
            if comp_name.lower() == name.lower():
                if comp_name == 'agglayer' and version == '0.4.4-remove-agglayer-prover':
                    return f"https://github.com/{repo}/tree/38ffe04e71bb6b0eb22a244dbd40d189e1b0d78f"

                if comp_name in ['op-batcher', 'op-deployer', 'op-node', 'op-proposer', 'op-reth']:
                    return f"https://github.com/{repo}/releases/tag/{comp_name}/v{version.lstrip('v')}"

                if version not in ['latest', 'main', 'master']:
                    # Besu tags its releases without the "v" prefix (e.g. 25.12.0).
                    if comp_name in UNPREFIXED_RELEASE_TAGS:
                        return f"https://github.com/{repo}/releases/tag/{version.lstrip('v')}"
                    return f"https://github.com/{repo}/releases/tag/v{version.lstrip('v')}"
                else:
                    return f"https://github.com/{repo}/releases/latest"
        return None

    @staticmethod
    def _is_prerelease(tag_name: str) -> bool:
        """Whether a tag looks like a prerelease rather than a stable version.

        Upstream publishes these as ordinary releases with prerelease=false
        (op-deployer "0.8.0-pr.22965.1"), so the tag name is the only signal.
        A build number is required: a bare "-<word>" suffix marks a *stable*
        release here (agglayer-contracts "v8.0.0-fork.12").
        """
        return re.search(
            r'-(alpha|beta|rc|test|dev|pr|preview)[.\-]?\d|-op-private', tag_name,
            re.IGNORECASE) is not None

    def _get_latest_version(self, component: str) -> Optional[str]:
        """Latest upstream version for a component, fetched once per run.

        Every test environment asks for the same components, so without the cache
        the same endpoint is hit up to seven times.
        """
        with self._cache_lock:
            if component in self._latest_version_cache:
                return self._latest_version_cache[component]
        version = self._fetch_latest_version(component)
        with self._cache_lock:
            self._latest_version_cache[component] = version
        return version

    def _get_json(self, url: str):
        """GET a URL once per run, returning (status_code, parsed JSON).

        A 404 or 422 (a missing repo, release or ref) is an answer and is
        returned; any other failure raises GitHubError.

        Keyed by URL rather than by component because several components can
        read the same page, and the prewarm requests them concurrently. The
        per-URL lock makes the losers of that race wait for the winner's
        response instead of issuing their own.
        """
        with self._cache_lock:
            if url in self._url_cache:
                return self._url_cache[url]
            url_lock = self._url_locks.setdefault(url, threading.Lock())

        with url_lock:
            with self._cache_lock:
                if url in self._url_cache:
                    return self._url_cache[url]
            try:
                response = requests.get(url, timeout=10, headers={
                    'Authorization': f'token {os.getenv("GITHUB_TOKEN")}'})
            except requests.RequestException as e:
                raise GitHubError(f"{url}: {e}") from e
            if response.status_code not in (200, 404, 422):
                raise GitHubError(f"{url}: HTTP {response.status_code}")
            result = (response.status_code,
                      response.json() if response.status_code == 200 else None)
            with self._cache_lock:
                self._url_cache[url] = result
            return result

    def _fetch_latest_version(self, component: str) -> Optional[str]:
        """Fetch the latest version from GitHub releases."""
        repo = self.repos.get(component)
        if not repo:
            return None

        try:
            # Monorepos tag each component as `<component>/vX.Y.Z`, and the tag can
            # land well before its GitHub release (op-deployer/v0.10.2 has none).
            if component in ['op-batcher', 'op-deployer', 'op-node', 'op-proposer', 'op-reth']:
                return self._get_highest_stable_tag(repo, f"{component}/v", strict=True)

            # These components don't have any release, thus we rely on tags
            if component in [
                'zkevm-prover', 'zkevm-bridge-service', 'op-succinct-proposer',
                'zkevm-pool-manager', 'cdk-data-availability'
            ]:
                # Don't consider v9 tags for zkevm-prover
                skip = "v9" if component == 'zkevm-prover' else None
                return self._get_highest_stable_tag(repo, "", skip_prefix=skip)

            url = f"https://api.github.com/repos/{repo}/releases/latest"
            status_code, release_data = self._get_json(url)

            if status_code == 200:
                tag = release_data['tag_name']
                # Some repos mark a prerelease as their latest release.
                if self._is_prerelease(tag):
                    return self._get_highest_stable_tag(repo, "", strict=True)
                version = re.sub(r'^v?', '', tag)
                return version
            else:
                print(f"Error fetching latest version for {component}: {status_code} from {url}")
                return None

        except GitHubError:
            raise
        except Exception as e:
            print(f"Error fetching latest version for {component}: {e}")
            return None

    def _get_highest_stable_tag(self, repo: str, tag_prefix: str,
                                skip_prefix: Optional[str] = None,
                                strict: bool = False,
                                full_tag: bool = False) -> Optional[str]:
        """Highest stable `<tag_prefix>[v]X.Y.Z[-suffix]` tag of a repo, without
        its prefix. The tags API is not ordered by version, so take the max.
        With strict, only a bare X.Y.Z counts: the optimism monorepo has one-off
        tags (op-node/v1.13.3-synctest.0) that no prerelease list keeps up with.
        With full_tag, return the whole tag name instead."""
        url = f"https://api.github.com/repos/{repo}/git/matching-refs/tags/{tag_prefix}"
        status_code, refs = self._get_json(url)
        if status_code != 200:
            print(f"Error fetching tags of {repo}: {status_code} from {url}")
            return None
        candidates = []
        for ref in refs:
            tag = ref["ref"].removeprefix("refs/tags/")
            if (skip_prefix and tag.startswith(skip_prefix)) or self._is_prerelease(tag):
                continue
            version = tag[len(tag_prefix):].removeprefix("v")
            match = re.match(r"(\d+)\.(\d+)\.(\d+)(?![\d.])", version)
            if match and not (strict and match.end() != len(version)):
                # On equal numbers prefer the plain release over a variant
                # (v0.6.3 over v0.6.3-hotfix.1 or v0.0.13-tmp1).
                candidates.append((tuple(map(int, match.groups())), -len(version),
                                   tag if full_tag else version))
        if not candidates:
            print(f"No stable {tag_prefix or 'version'} tag found in {url}")
            return None
        return max(candidates)[2]

    def _determine_status(self, version: str, latest_version: str) -> Optional[str]:
        """Determine the status of a version based on various factors."""
        # Check if version is unknown
        if not latest_version:
            return None

        # Helper function to convert version string to comparable integer
        def version_to_int(v):
            # Remove any non-digit prefix and split by dots
            clean_version = v.split('-')[0]  # Remove suffixes like "-beta1"
            parts = clean_version.split('.')

            # Pad with zeros if less parts available
            while len(parts) < 3:
                parts.append('0')

            try:
                # Convert to integer with larger multipliers to handle big numbers
                # 1000000 for major, 1000 for minor, 1 for patch
                major = int(parts[0]) if parts[0].isdigit() else 0
                minor = int(parts[1]) if parts[1].isdigit() else 0
                patch = int(parts[2]) if parts[2].isdigit() else 0
                return major * 1000000 + minor * 1000 + patch
            except (ValueError, IndexError):
                return 0

        # Check if version is greater than latest (e.g., pre-release)
        try:
            version_float = version_to_int(version)
            version_suffix = version.split('-')[1] if '-' in version else ''
            latest_float = version_to_int(latest_version)
            latest_suffix = latest_version.split('-')[1] if '-' in latest_version else ''

            # special case for agglayer-contracts
            experimental_status = "ahead"
            stable_status = "up to date"
            deprecated_status = "behind"
            
            if version_suffix.endswith("aggchain.multisig"):
                return experimental_status

            if version_float > latest_float:
                return experimental_status
            elif version_float < latest_float:
                return deprecated_status
            else:
                if version_suffix == latest_suffix:
                    return stable_status
                # special case for op-deployer - we use the latest version with a small fix on top, suffixed with `-cdk`
                if version_suffix == "cdk" and not latest_suffix:
                    return stable_status
                # special case for op-succinct-proposer - we use the latest version with a small fix on top, suffixed with `-agglayer`
                if version_suffix == "agglayer" and not latest_suffix:
                    return stable_status

                return experimental_status

        except Exception as e:
            print(f"Error determining status for version {version}: {e}")
            return "unknown"

    def extract_test_environments(self, default_images: Dict[str, str]) -> Dict[str, TestEnvironment]:
        """Extract test environments from .github/tests/ configurations."""
        environments = {}

        try:
            # Walk through test configuration files
            for (environment_type, yaml_file) in self.test_files_paths:
                try:
                    with open(yaml_file, 'r') as f:
                        config = yaml.safe_load(f)

                    if not config:
                        continue

                    environment_file_path = yaml_file.relative_to(
                        self.repo_root)

                    # Extract environment information
                    args = config.get('args', {})

                    # Extract component versions from the config
                    components = self._extract_components_from_config(args)
                    
                    # Also extract OP components from optimism_package section
                    op_components = self._extract_op_components_from_config(config)
                    components.update(op_components)
                    
                    components_with_defaults = {
                        name: comp for name, comp in components.items()
                    }
                    # Copy inherited defaults so per-environment adjustments
                    # (e.g. pinning) don't leak into other environments.
                    components_with_defaults.update({
                        name: replace(comp)
                        for name, comp in default_images.items()
                        if name not in components
                    })

                    # Filter components based on environment type
                    allowed_components = self._get_allowed_components(
                        environment_type)
                    filtered_components = {
                        name: comp for name, comp in components_with_defaults.items()
                        if name in allowed_components
                    }

                    self._apply_pins(environment_type, filtered_components)

                    environments[environment_type] = TestEnvironment(
                        type=environment_type,
                        config_file_path=str(environment_file_path),
                        components=filtered_components,
                    )

                except GitHubError:
                    raise
                except Exception as e:
                    print(f"Error processing {yaml_file}: {e}")
                    continue

        except GitHubError:
            raise
        except Exception as e:
            print(f"Error scanning test environments: {e}")

        return environments

    def _apply_pins(self, environment_name: str, components: Dict[str, ComponentVersion],
                    head_tracked: bool = False):
        """Re-label deliberately held-back components as pinned.

        Downgrades a "behind" status: if a pinned component ever catches
        up with (or overtakes) stable, the real status is kept so that the pin
        can be retired.

        Also covers components held back to an older *pre-release* while the
        default moved ahead (e.g. agglayer pinned to 0.6.0-rc.5 for cdk-node
        environments). Those still read "ahead" against the latest
        stable tag, so the pin would otherwise stay invisible in the matrix.

        A head-tracked pin stays pinned at HEAD too: it waits for a release,
        which reaching HEAD does not bring.
        """
        for name, component in components.items():
            reason = PINNED_VERSIONS.get((environment_name, name))
            if not reason:
                continue
            if component.status == "behind" or (
                    head_tracked and component.status == "up to date"):
                component.status = "pinned"
                component.pin_reason = reason
            elif component.status == "ahead" and component.version in reason:
                component.status = "pinned"
                component.pin_reason = reason

    def _get_allowed_components(self, environment_name: str) -> List[str]:
        """Get list of components allowed for a environment type."""

        environment_components = {
            # cdk-erigon
            "cdk-erigon-zkrollup": [
                'agglayer',
                'agglayer-contracts',
                'cdk-erigon',
                'cdk-node',
                'zkevm-bridge-service',
                'zkevm-pool-manager',
                'zkevm-prover',
            ],
            "cdk-erigon-validium": [
                'agglayer',
                'agglayer-contracts',
                'cdk-erigon',
                # TODO: Check if we should use cdk-validium-node instead.
                'cdk-node',
                # 'cdk-validium-node',  # different from cdk-erigon-zkrollup
                'zkevm-bridge-service',
                'cdk-data-availability',  # specific to validium
                'zkevm-pool-manager',
                'zkevm-prover',
            ],
            "cdk-erigon-sovereign-pessimistic": [
                'aggkit',  # different from cdk-erigon-zkrollup and cdk-erigon-validium
                'agglayer',
                'agglayer-contracts',
                'cdk-erigon',
                'zkevm-bridge-service',
                'zkevm-pool-manager',
            ],
            "cdk-erigon-sovereign-ecdsa-multisig": [
                'aggkit',
                'agglayer',
                'agglayer-contracts',
                'cdk-erigon',
                'zkevm-bridge-service',
                'zkevm-pool-manager',
            ],
            # cdk-opreth
            "cdk-opreth-sovereign-pessimistic": [
                'aggkit',
                'agglayer',
                'agglayer-contracts',
                'op-batcher',
                'op-deployer',
                'op-node',
                'op-reth',
                'op-proposer',
                'zkevm-bridge-service',
            ],
            "cdk-opreth-sovereign-ecdsa-multisig": [
                'aggkit',
                'agglayer',
                'agglayer-contracts',
                'op-batcher',
                'op-deployer',
                'op-node',
                'op-reth',
                'op-proposer',
                'zkevm-bridge-service',
            ],
            "cdk-opreth-zkrollup": [
                'aggkit',
                'aggkit-prover',
                'agglayer',
                'agglayer-contracts',
                'op-batcher',
                'op-deployer',
                'op-node',
                'op-reth',
                'op-succinct-proposer',  # different from cdk-opreth-sovereign
                'zkevm-bridge-service',
            ],
            # besu
            "cdk-besu-sovereign-ecdsa-multisig": [
                'aggkit',
                'agglayer',
                'agglayer-contracts',
                'besu',
                'zkevm-bridge-service',
            ],
        }

        # Find the matching environment pattern
        for pattern, components in environment_components.items():
            if environment_name == pattern:
                return components

        # If no pattern matches, return an empty list
        return []

    def _extract_components_from_config(self, args: dict) -> Dict[str, ComponentVersion]:
        """Extract component versions from test configuration args."""
        components = {}

        # Extract from direct args (e.g., aggkit_image, etc.)
        for key, value in args.items():
            if key.endswith('_image') and key in self.component_mapping:
                name = self.component_mapping[key]
                version = self._extract_version_from_image(value)
                version_source_url = self._get_source_url(name, version)
                latest_version = self._get_latest_version(name)
                latest_version_source_url = self._get_source_url(
                    name, latest_version)

                components[name] = ComponentVersion(
                    image=value,
                    version=version,
                    version_source_url=version_source_url,
                    latest_version=latest_version,
                    latest_version_source_url=latest_version_source_url,
                    status=self._determine_status(version, latest_version)
                )

        return components

    def _extract_op_components_from_config(self, config: dict) -> Dict[str, ComponentVersion]:
        """Extract OP component versions from optimism_package configuration."""
        components = {}
        
        optimism_package = config.get('optimism_package', {})
        if not optimism_package:
            return components
        
        # Extract from chains configuration
        chains = optimism_package.get('chains', {})
        for chain_id, chain_config in chains.items():
            if not isinstance(chain_config, dict):
                continue
                
            # Extract from participants (op-node and op-reth)
            participants = chain_config.get('participants', {})
            for participant_name, participant_config in participants.items():
                if not isinstance(participant_config, dict):
                    continue
                    
                # Extract op-reth from el (execution layer)
                el_config = participant_config.get('el', {})
                if isinstance(el_config, dict) and 'image' in el_config:
                    image = el_config['image']
                    if 'op-reth' in image:
                        name = 'op-reth'
                        version = self._extract_version_from_image(image)
                        version_source_url = self._get_source_url(name, version)
                        latest_version = self._get_latest_version(name)
                        latest_version_source_url = self._get_source_url(name, latest_version)
                        
                        components[name] = ComponentVersion(
                            image=image,
                            version=version,
                            version_source_url=version_source_url,
                            latest_version=latest_version,
                            latest_version_source_url=latest_version_source_url,
                            status=self._determine_status(version, latest_version)
                        )
                
                # Extract op-node from cl (consensus layer)
                cl_config = participant_config.get('cl', {})
                if isinstance(cl_config, dict) and 'image' in cl_config:
                    image = cl_config['image']
                    if 'op-node' in image:
                        name = 'op-node'
                        version = self._extract_version_from_image(image)
                        version_source_url = self._get_source_url(name, version)
                        latest_version = self._get_latest_version(name)
                        latest_version_source_url = self._get_source_url(name, latest_version)
                        
                        components[name] = ComponentVersion(
                            image=image,
                            version=version,
                            version_source_url=version_source_url,
                            latest_version=latest_version,
                            latest_version_source_url=latest_version_source_url,
                            status=self._determine_status(version, latest_version)
                        )
            
            # Extract from batcher_params
            batcher_params = chain_config.get('batcher_params', {})
            if isinstance(batcher_params, dict) and 'image' in batcher_params:
                image = batcher_params['image']
                if 'op-batcher' in image:
                    name = 'op-batcher'
                    version = self._extract_version_from_image(image)
                    version_source_url = self._get_source_url(name, version)
                    latest_version = self._get_latest_version(name)
                    latest_version_source_url = self._get_source_url(name, latest_version)
                    
                    components[name] = ComponentVersion(
                        image=image,
                        version=version,
                        version_source_url=version_source_url,
                        latest_version=latest_version,
                        latest_version_source_url=latest_version_source_url,
                        status=self._determine_status(version, latest_version)
                    )
            
            # Extract from proposer_params
            proposer_params = chain_config.get('proposer_params', {})
            if isinstance(proposer_params, dict) and 'image' in proposer_params:
                image = proposer_params['image']
                if 'op-proposer' in image:
                    name = 'op-proposer'
                    version = self._extract_version_from_image(image)
                    version_source_url = self._get_source_url(name, version)
                    latest_version = self._get_latest_version(name)
                    latest_version_source_url = self._get_source_url(name, latest_version)
                    
                    components[name] = ComponentVersion(
                        image=image,
                        version=version,
                        version_source_url=version_source_url,
                        latest_version=latest_version,
                        latest_version_source_url=latest_version_source_url,
                        status=self._determine_status(version, latest_version)
                    )
        
        # Extract from top-level optimism_package configurations
        # Check for direct image specifications
        for key, value in optimism_package.items():
            if isinstance(value, str) and key.endswith('_image') and key in self.component_mapping:
                name = self.component_mapping[key]
                version = self._extract_version_from_image(value)
                version_source_url = self._get_source_url(name, version)
                latest_version = self._get_latest_version(name)
                latest_version_source_url = self._get_source_url(name, latest_version)
                
                components[name] = ComponentVersion(
                    image=value,
                    version=version,
                    version_source_url=version_source_url,
                    latest_version=latest_version,
                    latest_version_source_url=latest_version_source_url,
                    status=self._determine_status(version, latest_version)
                )
        
        return components

    def generate_version_matrix(self) -> Dict:
        """Generate comprehensive version matrix."""
        print("Extracting default images...")
        default_images = self.extract_default_images()
        filtered_default_images = self.filter_default_images(default_images)
        filtered_default_images.update(self.extract_extra_images())

        print("Extracting test environments...")
        test_environments = self.extract_test_environments(default_images)

        print("Extracting external Kurtosis packages...")
        packages = self.extract_packages()

        print("Extracting hard forks...")
        forks = hard_forks.extract(self.repo_root)

        # Count environments by type
        environment_counts = {
            'total': len(test_environments)
        }
        for environment in test_environments.values():
            architecture = 'unknown'
            if environment.type.startswith('cdk-opreth'):
                architecture = 'cdk-opreth'
            elif environment.type.startswith('cdk-erigon'):
                architecture = 'cdk-erigon'

            environment_counts[architecture] = environment_counts.get(
                architecture, 0) + 1

        # Build comprehensive matrix
        matrix = {
            'generated_at': datetime.now().isoformat(),
            'default_images': {name: asdict(comp) for name, comp in filtered_default_images.items()},
            'test_environments': {name: asdict(environment) for name, environment in test_environments.items()},
            'packages': {name: asdict(package) for name, package in packages.items()},
            'hard_forks': forks,
            'summary': {
                'total_components': len(default_images),
                'total_packages': len(packages),
                'environments': environment_counts,
            }
        }

        return matrix

    def extract_packages(self) -> Dict[str, PackageVersion]:
        """Extract external Kurtosis package pins from the kurtosis.yml replace block."""
        packages = {}

        try:
            with open(self.kurtosis_yaml_path, 'r') as f:
                kurtosis_yaml = yaml.safe_load(f)
        except Exception as e:
            print(f"Error reading {self.kurtosis_yaml_path}: {e}")
            return packages

        replace_options = (kurtosis_yaml or {}).get('replace') or {}
        if not replace_options:
            print("No `replace` block found in kurtosis.yml, skipping packages.")
            return packages

        # Each package needs several dependent lookups, but the packages are
        # independent of one another, so resolve them concurrently.
        with ThreadPoolExecutor(max_workers=8) as pool:
            resolved = pool.map(
                lambda item: (item[0], self._resolve_package(*item)),
                replace_options.items(),
            )
        for package_locator, package in resolved:
            if package:
                packages[package_locator] = package

        return packages

    def _resolve_package(self, package_locator: str, replacement: str) -> Optional[PackageVersion]:
        # A replacement may redirect to a different repo (e.g. a fork) and
        # optionally append `@<tag|branch|commit>`. The pin is what actually
        # gets resolved, so report against the replacement target.
        target, _, pin = replacement.partition('@')
        repo = self._repo_from_locator(target)
        if not repo:
            print(f"Could not derive a GitHub repo from '{target}', skipping.")
            return None

        pin = pin or 'HEAD'
        pin_date = self._get_ref_date(repo, pin)
        # A commit pin means upstream ships faster than it tags: follow its HEAD.
        tracking_mode = ('head' if pin == 'HEAD' or self._is_commit_sha(pin)
                         else 'release')

        if tracking_mode == 'head':
            latest_version, latest_version_date = self._get_head_version(repo)
            status, commit_distance = self._determine_head_tracked_status(
                repo, pin, latest_version)
        else:
            latest_version, latest_version_date = self._get_latest_package_version(repo)
            status, commit_distance = self._determine_package_status(
                repo, pin, pin_date, latest_version, latest_version_date)

        return PackageVersion(
            pin=pin,
            pin_date=pin_date,
            pin_source_url=self._get_package_source_url(repo, pin),
            latest_version=latest_version,
            latest_version_date=latest_version_date,
            latest_version_source_url=(
                self._get_package_source_url(repo, latest_version)
                if latest_version else None
            ),
            status=status,
            commit_distance=commit_distance,
            tracking_mode=tracking_mode,
            pin_reason=PINNED_PACKAGES.get(package_locator),
            core=package_locator in CORE_PACKAGES,
        )

    def _repo_from_locator(self, locator: str) -> Optional[str]:
        """Turn a github.com/org/repo[/sub/path] locator into 'org/repo'."""
        match = re.match(r'(?:https?://)?github\.com/([^/]+)/([^/@]+)', locator)
        return f"{match.group(1)}/{match.group(2)}" if match else None

    def _is_commit_sha(self, ref: str) -> bool:
        return bool(re.fullmatch(r'[0-9a-f]{7,40}', ref or '', re.IGNORECASE))

    def _github_get(self, path: str, allow_missing: bool = False):
        """GET a GitHub API path and return its parsed JSON.

        Set allow_missing for endpoints where a missing object is a legitimate
        answer rather than a failure: a repo that has never cut a release
        returns 404 from /releases/latest, and commits/<ref> returns 422 for a
        ref spelling that does not exist. That call then returns None. Any
        other failure raises GitHubError.
        """
        with self._cache_lock:
            if path in self._github_get_cache:
                return self._github_get_cache[path]
        result = self._github_get_uncached(path, allow_missing)
        with self._cache_lock:
            self._github_get_cache[path] = result
        return result

    def _github_get_uncached(self, path: str, allow_missing: bool = False):
        try:
            response = requests.get(
                f"https://api.github.com/{path}", timeout=10,
                headers={'Authorization': f'token {os.getenv("GITHUB_TOKEN")}'})
        except requests.RequestException as e:
            raise GitHubError(f"{path}: {e}") from e
        if response.status_code in (404, 422) and allow_missing:
            return None
        if response.status_code != 200:
            raise GitHubError(f"{path}: HTTP {response.status_code}")
        return response.json()

    def _get_ref_date(self, repo: str, ref: str) -> Optional[str]:
        """Resolve the commit date (YYYY-MM-DD) of a tag, branch or commit."""
        if not ref:
            return None

        candidates = [ref]
        # Kurtosis pins are often written `@v1.1.0` while the upstream tag is
        # `1.1.0` (or the reverse), so try both spellings before giving up.
        if not self._is_commit_sha(ref):
            stripped = ref.lstrip('v')
            candidates += [stripped, f"v{stripped}"]

        for candidate in dict.fromkeys(candidates):
            data = self._github_get(f"repos/{repo}/commits/{candidate}",
                                    allow_missing=True)
            if data:
                date = data.get('commit', {}).get('committer', {}).get('date')
                return date[:10] if date else None
        return None

    def _get_latest_package_version(self, repo: str) -> tuple:
        """Return (version, date) of the newest release, falling back to tags."""
        # A 404 here just means the repo has never published a release.
        release = self._github_get(
            f"repos/{repo}/releases/latest", allow_missing=True)
        if release and release.get('tag_name'):
            return release['tag_name'], (release.get('published_at') or '')[:10] or None

        tag_name = self._get_highest_stable_tag(repo, "", strict=True, full_tag=True)
        if tag_name:
            return tag_name, self._get_ref_date(repo, tag_name)

        print(f"No releases or tags found for {repo}.")
        return None, None

    def _get_head_version(self, repo: str) -> tuple:
        """Return (sha, date) of the default branch HEAD."""
        commits = self._github_get(f"repos/{repo}/commits?per_page=1")
        if isinstance(commits, list) and commits:
            sha = commits[0].get('sha', '')
            date = commits[0].get('commit', {}).get('committer', {}).get('date')
            return sha or None, date[:10] if date else None
        return None, None

    def _determine_head_tracked_status(self, repo: str, pin: str,
                                       head_version: Optional[str]) -> tuple:
        """Judge a pin that tracks HEAD rather than releases: any pin short of
        the branch tip is behind, so the weekly bump follows HEAD."""
        if not head_version:
            return None, None

        if pin[:12] == head_version[:12]:
            return "up to date", None

        comparison = self._github_get(f"repos/{repo}/compare/{head_version}...{pin}",
                                      allow_missing=True)
        if comparison:
            behind_by = comparison.get('behind_by', 0)
            if behind_by > 0:
                return "behind", f"{behind_by} commits behind HEAD"
            if comparison.get('ahead_by', 0) > 0:
                # Pinned to an unmerged or since-rewritten commit.
                return "ahead", (
                    f"{comparison['ahead_by']} commits ahead of HEAD")

        # Compare API unavailable: the pin differs from HEAD, and bumping to HEAD is safe.
        return "behind", None

    def _get_package_source_url(self, repo: str, ref: str) -> Optional[str]:
        """Build a browsable URL for a package ref."""
        if not ref:
            return None
        if self._is_commit_sha(ref):
            return f"https://github.com/{repo}/tree/{ref}"
        return f"https://github.com/{repo}/releases/tag/{ref}"

    def _determine_package_status(self, repo: str, pin: str, pin_date: Optional[str],
                                  latest_version: Optional[str],
                                  latest_version_date: Optional[str]) -> tuple:
        """Determine whether a package pin is up to date, and how far it has drifted.

        Returns (status, commit_distance) where commit_distance is a short
        human-readable summary like "14 commits behind 1.0.0", or None.
        """
        if not latest_version:
            return None, None

        # A tag pin can be compared directly against the latest release tag.
        if not self._is_commit_sha(pin) and not self._is_commit_sha(latest_version):
            if pin.lstrip('v') == latest_version.lstrip('v'):
                return "up to date", None
            return self._determine_status(
                pin.lstrip('v'), latest_version.lstrip('v')), None

        # A commit pin equal to the latest ref is up to date.
        if pin[:12] == (latest_version or '')[:12]:
            return "up to date", None

        # For a commit pin, ask GitHub where it sits relative to the latest
        # release. Comparing raw dates would be wrong: a commit can be authored
        # after a release was published while still being an ancestor of it.
        comparison = self._github_get(f"repos/{repo}/compare/{latest_version}...{pin}",
                                      allow_missing=True)
        if comparison:
            behind_by = comparison.get('behind_by', 0)
            ahead_by = comparison.get('ahead_by', 0)
            if behind_by > 0:
                return "behind", f"{behind_by} commits behind {latest_version}"
            if ahead_by > 0:
                return "ahead", f"{ahead_by} commits ahead of {latest_version}"
            return "up to date", None

        # Fall back to dates only when the comparison is unavailable.
        if pin_date and latest_version_date:
            if pin_date > latest_version_date:
                return "ahead", None
            if pin_date < latest_version_date:
                return "behind", None
            return "up to date", None

        return None, None

    def save_matrix_json(self, matrix: Dict, output_path: Optional[Path] = None):
        """Save matrix as JSON file."""
        if output_path is None:
            output_path = f"{self.repo_root}/scripts/version-matrix/matrix.json"

        with open(output_path, 'w') as f:
            json.dump(matrix, f, indent=2, sort_keys=True)

        print(f"Version matrix saved to {output_path}")


def main():
    """Main execution function."""
    # Check if GITHUB_TOKEN is set
    if not os.getenv('GITHUB_TOKEN'):
        print("Error: GITHUB_TOKEN environment variable is not set.")
        print("Please set it to access GitHub API for version information.")
        exit(1)

    repo_root = Path(__file__).parent.parent.parent
    extractor = VersionMatrixExtractor(repo_root)

    print("Starting version matrix extraction...")
    matrix = extractor.generate_version_matrix()
    extractor.save_matrix_json(matrix)

    # Print summary
    summary = matrix['summary']
    print(f"\n=== Version Matrix Summary ===")
    print(f"Total Components: {summary['total_components']}")
    print(f"Total Packages: {summary['total_packages']}")
    print(f"Total Test environments: {summary['environments']['total']}")
    print(f"Matrix generated at: {matrix['generated_at']}")


if __name__ == "__main__":
    main()
