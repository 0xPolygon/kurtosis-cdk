#!/usr/bin/env python3
"""
Verify that the kurtosis-pre-run action pre-pulls the ethereum-package default images at the
tags the pinned ethereum-package uses.

The action pulls these images through the Artifact Registry mirror and tags them with the name
Kurtosis looks up. If ethereum-package is bumped to a new default tag and the action is not,
Kurtosis pulls the new tag from Docker Hub, which is rate-limited.

At the refs pinned in kurtosis.yml, fail when:
- an image of the action's core image list has its repository in ethereum-package's
  src/package_io/constants.star with another tag (images tagged :latest or pinned by digest
  are skipped);
- no .star file of ethereum-package or optimism-package uses an image's repository any more,
  but one uses an image with the same name under another repository, whatever the tag or digest
  (e.g. protolambda/eth2-val-tools replaced by ethpandaops/eth2-val-tools). optimism-package is
  read for mslipper/deployment-utils. The images Kurtosis itself runs (KURTOSIS) are skipped. A
  repository dropped upstream with no same-name replacement passes on purpose: a stale pre-pull
  costs nothing.

Image strings are matched as quoted "<repository>:<tag>" or "<repository>@sha256:<digest>":
host:port strings are read as images too (harmless unless the host has the name of a dropped
repository), and registry:port references are not parsed.
"""

import io
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

import yaml

ACTION = Path(".github/actions/kurtosis-pre-run/action.yml")
ETHEREUM_PACKAGE = "github.com/ethpandaops/ethereum-package"
OPTIMISM_PACKAGE = "github.com/agglayer/optimism-package"
TARBALL_URL = "https://codeload.github.com/{repo}/tar.gz/{ref}"
CONSTANTS = "src/package_io/constants.star"
KURTOSIS = ("kurtosistech/", "timberio/vector", "traefik")
IMAGE = re.compile(r'"([a-z0-9][a-z0-9._/-]*(?::[A-Za-z0-9._-]+|@sha256:[0-9a-f]{64}))"')


def package_ref(package: str) -> str:
    replace = yaml.safe_load(Path("kurtosis.yml").read_text())["replace"]
    _, _, ref = replace[package].partition("@")
    if not ref:
        sys.exit(f"error: no @<ref> for {package} in kurtosis.yml")
    return ref


def pulled_images() -> list[str]:
    """The names Kurtosis looks up: the last field of each quoted entry of the `images=(...)` array."""
    block = re.search(r"images=\(\n(.*?)\n\s*\)", ACTION.read_text(), re.DOTALL)
    if not block:
        sys.exit(f"error: no images=(...) array in {ACTION}")
    return [entry.split()[-1] for entry in re.findall(r'"([^"]+)"', block.group(1))]


def repository(image: str) -> str:
    if "@" in image:
        return image.partition("@")[0]
    return image.rpartition(":")[0]


def package_images(package: str, ref: str) -> dict[str, set[str]]:
    """The image strings of every .star file of package at ref, by path in the package."""
    url = TARBALL_URL.format(repo=package.removeprefix("github.com/"), ref=ref)
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = tarfile.open(fileobj=io.BytesIO(response.read()), mode="r:gz")
    images = {}
    for member in archive.getmembers():
        if member.isfile() and member.name.endswith(".star"):
            # Members are prefixed with "<repo>-<ref>/".
            path = member.name.split("/", 1)[-1]
            images[path] = set(IMAGE.findall(archive.extractfile(member).read().decode()))
    if not any(images.values()):
        sys.exit(f"error: no image found in {package}@{ref[:8]}")
    return images


def main() -> None:
    ethereum_ref = package_ref(ETHEREUM_PACKAGE)
    optimism_ref = package_ref(OPTIMISM_PACKAGE)
    ethereum = package_images(ETHEREUM_PACKAGE, ethereum_ref)
    constants = ethereum.get(CONSTANTS, set())
    if not constants:
        sys.exit(f"error: no image found in {CONSTANTS} at ethereum-package@{ethereum_ref[:8]}")
    everywhere = {}
    for label, images in (
        (f"ethereum-package@{ethereum_ref[:8]}", ethereum),
        (f"optimism-package@{optimism_ref[:8]}", package_images(OPTIMISM_PACKAGE, optimism_ref)),
    ):
        for used in set().union(*images.values()):
            everywhere.setdefault(used, label)
    used_repositories = {repository(used) for used in everywhere}

    errors = []
    for image in pulled_images():
        repo = repository(image)
        if "@" not in image and not image.endswith(":latest"):
            for default in constants:
                if repository(default) == repo and default != image:
                    errors.append(f"{ACTION} pulls {image}, but ethereum-package@{ethereum_ref[:8]} uses {default}")
        if repo in used_repositories or repo.startswith(KURTOSIS):
            continue
        name = repo.rsplit("/", 1)[-1]
        renamed = sorted(used for used in everywhere if repository(used).rsplit("/", 1)[-1] == name)
        if renamed:
            uses = ", ".join(f"{used} ({everywhere[used]})" for used in renamed)
            errors.append(f"{ACTION} pulls {image}, but the pinned packages use {uses}")

    if errors:
        print("\n".join(f"error: {e}" for e in errors))
        print(f"Update {ACTION} to the images above, or Kurtosis pulls them from Docker Hub.")
        sys.exit(1)
    print(f"{ACTION} matches the ethereum-package@{ethereum_ref[:8]} and optimism-package@{optimism_ref[:8]} images")


if __name__ == "__main__":
    main()
