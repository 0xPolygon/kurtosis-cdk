#!/usr/bin/env bash
# Load, pull and save the docker images of the kurtosis-pre-run action.
#
# Usage: cache-images.sh load|pull|save <list>
#
# IMAGE_DIR holds the image lists, one file per cache entry (base.txt, extra.txt). Each line is
# "<source> [<alias>]": the reference to pull and, when Kurtosis looks the image up under another
# name, that name. The tars of an entry live in IMAGE_DIR/tars/<list>, one per image id.
set -euo pipefail

: "${IMAGE_DIR:?IMAGE_DIR must be set}"
TARS="${IMAGE_DIR}/tars"

# The Artifact Registry mirror intermittently 404s a layer blob of an entry built from a mutable
# tag even though the digest exists upstream, which fails the whole job. The mirror cannot be
# repaired from CI, so retry each pull a bounded number of times.
pull_with_retry() {
  local image="$1" attempt
  for attempt in 1 2 3; do
    docker pull "${image}" && return 0
    echo "::warning::docker pull ${image} failed (attempt ${attempt}/3)"
    if ((attempt < 3)); then
      sleep "${PULL_RETRY_DELAY:-5}"
    fi
  done
  echo "::error::docker pull ${image} failed after 3 attempts"
  return 1
}

LISTS=(base extra)

# Prints "<source> <alias>" per line of the given lists, every list by default; the alias is empty
# when there is none.
list_images() {
  local list source alias
  for list in "${@:-${LISTS[@]}}"; do
    [[ -f "${IMAGE_DIR}/${list}.txt" ]] || continue
    while read -r source alias; do
      [[ -n "${source}" ]] && echo "${source} ${alias:-}"
    done < "${IMAGE_DIR}/${list}.txt"
  done
}

# Waits on every pid: a bare `wait` returns 0 even when a background job failed.
wait_all() {
  local failed=0 pid
  for pid in "$@"; do
    wait "${pid}" || failed=1
  done
  return "${failed}"
}

load() {
  local pids=() tar
  shopt -s nullglob
  # A loaded tar only takes disk space: a later save recreates its folder from the docker store.
  for tar in "${TARS}"/*/*.tar; do
    { docker load -i "${tar}" > /dev/null && rm -f "${tar}"; } &
    pids+=($!)
  done
  # A tar that does not load is not fatal: the pull step fetches whatever is still missing.
  wait_all "${pids[@]}" || echo "::warning::some cached images failed to load, pulling them instead"
}

pull() {
  local pids=() source alias
  while read -r source alias; do
    # Core images are looked up by their alias, so that is the name to find.
    if docker image inspect "${alias:-${source}}" > /dev/null 2>&1; then
      echo "${alias:-${source}} is already present"
      continue
    fi
    (
      pull_with_retry "${source}" || exit 1
      if [[ "${alias}" == *@sha256:* ]]; then
        # Docker cannot tag a digest reference, and a loaded image loses its repository digests.
        # With the content already present, pulling the reference fetches only its manifest.
        pull_with_retry "${alias}" || exit 1
      elif [[ -n "${alias}" ]]; then
        docker tag "${source}" "${alias}"
      fi
    ) &
    pids+=($!)
    # Same parallelism as the xargs -P 8 this replaces.
    while (($(jobs -rp | wc -l) >= 8)); do
      sleep 0.2
    done
  done < <(list_images)
  if ((${#pids[@]})); then
    wait_all "${pids[@]}" || {
      echo "::error::One or more images could not be pulled"
      return 1
    }
  fi
}

# Saves exactly the images of one list, under every name they carry, one tar per image id so an
# image with two tags is stored once. Images built locally never enter: they are not in the lists.
save() {
  local list="$1" source alias id ids=() pids=() dir
  declare -A tags
  dir="${TARS}/${list}"
  rm -rf "${dir}"
  mkdir -p "${dir}"
  while read -r source alias; do
    id=$(docker image inspect --format '{{.Id}}' "${source}")
    id="${id#sha256:}"
    if [[ -z "${tags[${id}]:-}" ]]; then
      ids+=("${id}")
    fi
    tags[${id}]="${tags[${id}]:-} ${source}"
    # A digest reference is not kept by docker load, so the pull step names the image again.
    if [[ -n "${alias}" && "${alias}" != *@sha256:* ]]; then
      tags[${id}]="${tags[${id}]} ${alias}"
    fi
  done < <(list_images "${list}")
  for id in "${ids[@]}"; do
    # shellcheck disable=SC2086 # the tags never contain whitespace
    docker save ${tags[${id}]} -o "${dir}/${id}.tar" &
    pids+=($!)
  done
  wait_all "${pids[@]}"
  du -sh "${dir}"
}

case "${1:-}" in
  load) load ;;
  pull) pull ;;
  save)
    [[ " ${LISTS[*]} " == *" ${2:-} "* ]] || {
      echo "usage: $0 save base|extra" >&2
      exit 2
    }
    save "$2"
    ;;
  *)
    echo "usage: $0 load|pull|save <list>" >&2
    exit 2
    ;;
esac
