#!/bin/bash
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

# Update the pinned RHEL base image of the TPA execution environment.
#
# Lists the tags of ubi9/python-312 on registry.redhat.io, takes the newest
# "<version>-<release>" tag, and rewrites the pin in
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

# Tags look like "9.8-1781023618". The image labels do not carry the minor
# version, so pick the newest tag of that form from the tag list.
tags=$(skopeo list-tags "docker://${repo}" |
    jq -r '.Tags[]' |
    { grep -E '^[0-9]+\.[0-9]+-[0-9]+$' || true; } |
    sort -V)
latest=$(tail -n 1 <<<"$tags")
if [[ -z $latest ]]; then
    echo "::error::No <version>-<release> tag found for ${repo}" >&2
    exit 1
fi

echo "Newest <version>-<release> tags in the registry (oldest first):"
tail -n 5 <<<"$tags" | sed 's/^/  /'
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
