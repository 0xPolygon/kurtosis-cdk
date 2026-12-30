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
  load)
    [[ -n "${FAIL_LOAD:-}" ]] && exit 1
    ;;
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
  rm -rf "${IMAGE_DIR}/tars"
  printf '%s\n' 'reg/alpine:3.24 alpine:3.24' 'reg/digest@sha256:abc digest@sha256:abc' 'reg/postgres:17' > "${IMAGE_DIR}/base.txt"
  printf '%s\n' 'reg/public/agglogger:1' > "${IMAGE_DIR}/extra.txt"
}

# pull: fetches every missing image of both lists, and skips what is present (by alias if any).
reset
echo 'alpine:3.24' >> "${DOCKER_PRESENT}"
echo 'reg/postgres:17' >> "${DOCKER_PRESENT}"
"${script}" pull
grep -qxF 'pull reg/public/agglogger:1' "${DOCKER_LOG}" || fail "extra image not pulled"
grep -qxF 'pull reg/digest@sha256:abc' "${DOCKER_LOG}" || fail "digest image not pulled"
grep -qF 'pull reg/postgres:17' "${DOCKER_LOG}" && fail "present package image pulled"
grep -qF 'pull reg/alpine:3.24' "${DOCKER_LOG}" && fail "present core image pulled again"

# pull: tags a pulled image with its alias, and names a digest image by pulling its reference.
reset
"${script}" pull
grep -qxF 'tag reg/alpine:3.24 alpine:3.24' "${DOCKER_LOG}" || fail "alias not added"
grep -qxF 'pull digest@sha256:abc' "${DOCKER_LOG}" || fail "digest reference not pulled"
grep -qF 'tag reg/digest@sha256:abc' "${DOCKER_LOG}" && fail "digest image tagged"

# pull: a failing image fails the step.
reset
FAIL_PULL='reg/public/agglogger:1' "${script}" pull && fail "pull should have failed"

# save: one tar per image id of the given list only, carrying every name but a digest alias.
reset
printf '%s\n' 'reg/postgres:17' 'reg/alpine:3.24' 'alpine:3.24' 'reg/digest@sha256:abc' 'reg/public/agglogger:1' 'local/built:dev' > "${DOCKER_PRESENT}"
"${script}" save base
[[ "$(find "${IMAGE_DIR}/tars/base" -name '*.tar' | wc -l)" -eq 3 ]] || fail "expected 3 base tars"
[[ -d "${IMAGE_DIR}/tars/extra" ]] && fail "save base wrote the extra entry"
grep -qF 'save reg/alpine:3.24 alpine:3.24 -o' "${DOCKER_LOG}" || fail "alias tag not saved with its image"
grep -qF 'save reg/digest@sha256:abc -o' "${DOCKER_LOG}" || fail "digest image not saved by its source"
grep -qF 'agglogger' "${DOCKER_LOG}" && fail "extra image saved with the base"
grep -qF 'local/built' "${DOCKER_LOG}" && fail "unlisted image saved"
"${script}" save extra
[[ "$(find "${IMAGE_DIR}/tars/extra" -name '*.tar' | wc -l)" -eq 1 ]] || fail "expected 1 extra tar"

# save: fails when a listed image is missing, or on an unknown list.
reset
"${script}" save base && fail "save should fail on a missing image"
"${script}" save other 2> /dev/null && fail "save should fail on an unknown list"

# load: loads the tars of every entry.
reset
mkdir -p "${IMAGE_DIR}/tars/base" "${IMAGE_DIR}/tars/extra"
touch "${IMAGE_DIR}/tars/base/a.tar" "${IMAGE_DIR}/tars/base/b.tar" "${IMAGE_DIR}/tars/extra/c.tar"
"${script}" load
[[ "$(grep -c '^load -i' "${DOCKER_LOG}")" -eq 3 ]] || fail "expected 3 loads"
[[ -z "$(find "${IMAGE_DIR}/tars" -name '*.tar')" ]] || fail "loaded tars left on disk"

# load: a tar that fails to load is kept, and the step still succeeds.
reset
mkdir -p "${IMAGE_DIR}/tars/base"
touch "${IMAGE_DIR}/tars/base/bad.tar"
FAIL_LOAD=1 "${script}" load > /dev/null
[[ -f "${IMAGE_DIR}/tars/base/bad.tar" ]] || fail "a tar that failed to load was deleted"

echo "cache-images.sh: all tests passed"
