#!/usr/bin/env bash
# Tests cache-images.sh against a fake docker that records its calls.
set -euo pipefail

script="$(cd "$(dirname "$0")" && pwd)/cache-images.sh"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

mkdir -p "${work}/bin" "${work}/images"
export IMAGE_DIR="${work}/images"
export PULL_RETRY_DELAY=0
export DOCKER_LOG="${work}/docker.log"
export DOCKER_PRESENT="${work}/present"

# present: one image name per line that `docker image inspect` finds; ids: "<name> <id>".
cat > "${work}/bin/docker" << 'EOF'
#!/usr/bin/env bash
echo "$*" >> "${DOCKER_LOG}"
case "$1 $2" in
  "image inspect")
    name="${@: -1}"
    grep -qxF -- "${name}" "${DOCKER_PRESENT}" || exit 1
    if [[ "$3" == "--format" ]]; then
      # Two names share an id, to check that they are saved once.
      case "${name}" in
        alpine:3.24 | reg/alpine:3.24) echo sha256:aaaa ;;
        *) echo "sha256:id-${name//[^a-z0-9]/-}" ;;
      esac
    fi
    ;;
  "pull "*)
    [[ "${FAIL_PULL:-}" == "$2" ]] && exit 1
    echo "$2" >> "${DOCKER_PRESENT}"
    ;;
esac
case "$1" in
  save)
    while [[ "$1" != "-o" ]]; do shift; done
    echo tar > "$2"
    ;;
esac
exit 0
EOF
chmod +x "${work}/bin/docker"
export PATH="${work}/bin:${PATH}"

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

reset() {
  : > "${DOCKER_LOG}"
  : > "${DOCKER_PRESENT}"
  printf '%s\n' 'reg/postgres:17' > "${IMAGE_DIR}/package.txt"
  printf '%s\n' 'reg/alpine:3.24 alpine:3.24' 'reg/digest@sha256:abc' > "${IMAGE_DIR}/core.txt"
  printf '%s\n' 'reg/public/toolbox:1' > "${IMAGE_DIR}/public.txt"
}

# pull: fetches every missing image, adds the alias, and skips what is present (core ones by alias).
reset
echo 'alpine:3.24' >> "${DOCKER_PRESENT}"
echo 'reg/postgres:17' >> "${DOCKER_PRESENT}"
"${script}" pull
grep -qxF 'pull reg/public/toolbox:1' "${DOCKER_LOG}" || fail "toolbox not pulled"
grep -qxF 'pull reg/digest@sha256:abc' "${DOCKER_LOG}" || fail "digest image not pulled"
grep -qF 'pull reg/postgres:17' "${DOCKER_LOG}" && fail "present package image pulled"
grep -qF 'pull reg/alpine:3.24' "${DOCKER_LOG}" && fail "present core image pulled again"
grep -qxF 'tag reg/digest@sha256:abc' "${DOCKER_LOG}" && fail "digest image tagged"

# pull: tags a pulled core image with its alias.
reset
"${script}" pull
grep -qxF 'tag reg/alpine:3.24 alpine:3.24' "${DOCKER_LOG}" || fail "alias not added"

# pull: a failing image fails the step.
reset
FAIL_PULL='reg/public/toolbox:1' "${script}" pull && fail "pull should have failed"

# save: one tar per image id, carrying every name of the image, and only the listed images.
reset
printf '%s\n' 'reg/postgres:17' 'reg/alpine:3.24' 'alpine:3.24' 'reg/digest@sha256:abc' 'reg/public/toolbox:1' 'local/built:dev' > "${DOCKER_PRESENT}"
"${script}" save
[[ "$(find "${IMAGE_DIR}/tars" -name '*.tar' | wc -l)" -eq 4 ]] || fail "expected 4 tars"
grep -qF 'save reg/alpine:3.24 alpine:3.24 -o' "${DOCKER_LOG}" || fail "alias tag not saved with its image"
grep -qF 'local/built' "${DOCKER_LOG}" && fail "unlisted image saved"

# save: fails when a listed image is missing.
reset
"${script}" save && fail "save should fail on a missing image"

# load: loads every tar.
reset
mkdir -p "${IMAGE_DIR}/tars"
touch "${IMAGE_DIR}/tars/a.tar" "${IMAGE_DIR}/tars/b.tar"
"${script}" load
[[ "$(grep -c '^load -i' "${DOCKER_LOG}")" -eq 2 ]] || fail "expected 2 loads"

echo "cache-images.sh: all tests passed"
