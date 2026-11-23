#!/bin/bash
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

# Update the pinned RHEL base image of the TPA execution environment.
#
# Reads the labels of the newest ubi9/python-312 image on registry.redhat.io,
# builds the "<version>-<release>" tag from them, and rewrites the pin in
# tpa-ee/aap24/rhel/execution-environment.yml when the tag is different.
# The caller must be logged in to registry.redhat.io.
#
# Usage: refresh_ee_base_image.sh [path/to/execution-environment.yml]

set -euo pipefail

repo=registry.redhat.io/ubi9/python-312
file=${1:-tpa-ee/aap24/rhel/execution-environment.yml}

current=$(sed -nE "s|^[[:space:]]*name:[[:space:]]*'${repo}:([^']+)'.*|\1|p" "$file")
if [[ -z $current ]]; then
    echo "::error::No pinned ${repo} tag found in ${file}" >&2
    exit 1
fi

labels=$(skopeo inspect --config "docker://${repo}:latest" |
    jq -r '.config.Labels | "\(.version)-\(.release)"')
if [[ ! $labels =~ ^[0-9]+\.[0-9]+-[0-9]+$ ]]; then
    echo "::error::Unexpected version-release value: ${labels}" >&2
    exit 1
fi
latest=$labels

echo "current: ${current}"
echo "latest:  ${latest}"

if [[ $latest == "$current" ]]; then
    echo "Base image is up to date."
    exit 0
fi

# Never move to an older tag. sort -V orders "9.8-1781023618" correctly.
newest=$(printf '%s\n%s\n' "$current" "$latest" | sort -V | tail -n 1)
if [[ $newest != "$latest" ]]; then
    echo "Registry tag ${latest} is older than the pin ${current}. No change."
    exit 0
fi

sed -i "s|${repo}:${current}|${repo}:${latest}|" "$file"
echo "Updated ${file}: ${current} -> ${latest}"

if [[ -n ${GITHUB_OUTPUT:-} ]]; then
    {
        echo "old=${current}"
        echo "new=${latest}"
    } >>"$GITHUB_OUTPUT"
fi
