#!/usr/bin/env python3
"""
Verify that the kurtosis-pre-run action pre-pulls the ethereum-package default images at the
tags the pinned ethereum-package uses.

The action pulls these images through the Artifact Registry mirror and tags them with the name
Kurtosis looks up. If ethereum-package is bumped to a new default tag and the action is not,
Kurtosis pulls the new tag from Docker Hub, which is rate-limited.

For each image of the action's core image list whose repository appears in ethereum-package's
src/package_io/constants.star at the ref pinned in kurtosis.yml, fail if the tags differ.
Images tagged :latest or pinned by digest are skipped.
"""

import re
import sys
import urllib.request
from pathlib import Path

import yaml

ACTION = Path(".github/actions/kurtosis-pre-run/action.yml")
PACKAGE = "github.com/ethpandaops/ethereum-package"
CONSTANTS_URL = "https://raw.githubusercontent.com/ethpandaops/ethereum-package/{ref}/src/package_io/constants.star"


def package_ref() -> str:
    replace = yaml.safe_load(Path("kurtosis.yml").read_text())["replace"]
    _, _, ref = replace[PACKAGE].partition("@")
    if not ref:
        sys.exit(f"error: no @<ref> for {PACKAGE} in kurtosis.yml")
    return ref


def pulled_images() -> list[str]:
    """The names Kurtosis looks up: the last field of each quoted entry of the `images=(...)` array."""
    block = re.search(r"images=\(\n(.*?)\n\s*\)", ACTION.read_text(), re.DOTALL)
    if not block:
        sys.exit(f"error: no images=(...) array in {ACTION}")
    return [entry.split()[-1] for entry in re.findall(r'"([^"]+)"', block.group(1))]


def main() -> None:
    ref = package_ref()
    with urllib.request.urlopen(CONSTANTS_URL.format(ref=ref), timeout=30) as response:
        upstream = set(re.findall(r'"([^"\s]+:[^"\s]+)"', response.read().decode()))

    errors = []
    for image in pulled_images():
        if "@" in image:
            continue
        repository, _, tag = image.rpartition(":")
        if tag == "latest":
            continue
        for default in upstream:
            if default.rpartition(":")[0] == repository and default != image:
                errors.append(f"{ACTION} pulls {image}, but ethereum-package@{ref[:8]} uses {default}")

    if errors:
        print("\n".join(f"error: {e}" for e in errors))
        print(f"Update {ACTION} to the tags above, or Kurtosis pulls them from Docker Hub.")
        sys.exit(1)
    print(f"{ACTION} matches the ethereum-package@{ref[:8]} default images")


if __name__ == "__main__":
    main()
