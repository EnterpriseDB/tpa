#!/bin/bash
set -xe

# This asumes it's running inside tpa code, next to the requirements
# files. "/out" is the shared directory between the host and this
# container that can be used

: "${DISTRO:?DISTRO environment variable is required}"
# DISTRO_ARCHITECTURE is the architecture of the target system
: "${DISTRO_ARCHITECTURE:?DISTRO_ARCHITECTURE environment variable is required}"
# FILENAME_SUFFIX is usually empty or "-rh8"
: "${FILENAME_SUFFIX?FILENAME_SUFFIX environment variable is required}"

DEFAULT_EDBPYTHON="edb-python312"
FORCE_REBUILD_PYMODULES="${FORCE_REBUILD_PYMODULES:-0}"
PYTHON="/usr/libexec/${DEFAULT_EDBPYTHON}/bin/python"
PIP_DEST="pip-packages"
VENV="newpip"
PIP="$VENV/bin/pip3"

function install_edbpython_inside_container() {
    case $DISTRO in
        "deb")
            SUFFIX="deb"
            CMD="apt"
	    DEPS=""
	;;
        "el")
            SUFFIX="rpm"
            CMD="yum"
	    DEPS="$DEFAULT_EDBPYTHON-devel openssl-devel"
	;;
        *)
            echo "ERROR: unsupported DISTRO: $DISTRO" >&2
            exit 1
	;;
    esac

    curl --proto "=https" -1sLf "https://downloads.enterprisedb.com/${EDB_SUBSCRIPTION_TOKEN}/dev/setup.${SUFFIX}.sh" | sudo bash
    sudo "$CMD" install -y $DEFAULT_EDBPYTHON $DEPS

    # Install Rust using the installation script to ensure newer version than
    # the one available in package manager's repositories
    if [[ $DISTRO = "el" ]] ; then
        sudo curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
    fi

}

function create_venv_and_prep_stuff {
    # install and setup python venv
    $PYTHON -m venv $VENV
    mkdir -p "$PIP_DEST"
    $PIP install --upgrade pip pip-tools wheel
    #$PIP download --dest "$PIP_DEST" pip wheel
    # Add EDB repositories as index to ensure the already generated wheels for
    # this specific architecture are available as dependencies for the base
    # environment such as cloudsmith cli (needs cryptography)
    #
    # cloudsmith-cli pulls in its own compiled dependencies (cryptography,
    # pycryptodome, argon2-cffi-bindings via keyrings-cryptfile) that have no
    # prebuilt wheel for this architecture, so pip has to build them from
    # source. Building into $PIP_DEST (instead of a plain `pip install`)
    # means those wheels get picked up by check_any_wheel_created_and_upload
    # and published too (when the index does not have them yet), so future
    # runs can reuse them instead of rebuilding from source every time.
    $PIP wheel -w "$PIP_DEST" cloudsmith-cli \
        --extra-index-url=https://dl.cloudsmith.io/public/cloudsmith/cli/python/index/ \
        --extra-index-url="https://downloads.enterprisedb.com/$TPA_PIP_CS_API/build-dependencies/python/simple/"
    $PIP install --no-index --find-links "$PIP_DEST" cloudsmith-cli

    # cloudsmith-cli's dependency tree also drags in plenty of pure-python
    # wheels (e.g. six, certifi, PyJWT) that pip had to build locally only
    # because they're not already sitting in $PIP_DEST -- they aren't tied
    # to $DISTRO_ARCHITECTURE and don't belong in this per-architecture
    # index. A wheel's platform tag (the last "-"-delimited field before
    # ".whl") ends in "_$DISTRO_ARCHITECTURE" only for the actual compiled,
    # arch-specific wheels (cryptography, pycryptodome,
    # argon2-cffi-bindings...) we actually want to publish; drop the rest
    # now that cloudsmith-cli is already installed and doesn't need them
    # in $PIP_DEST any more.
    find "$PIP_DEST" -name '*.whl' ! -name "*_${DISTRO_ARCHITECTURE}.whl" -delete
}

# Succeeds if this exact wheel (name, version and tags) is already published in
# the index. Pushing it again does not fail: Cloudsmith stores it as a
# duplicate in error state.
function wheel_in_index {
    local file name url page status attempt
    file="$(basename "$1")"
    # PEP 503 normalised project name, from the first field of the filename
    name="$(echo -n "${file%%-*}" | tr '[:upper:]' '[:lower:]' | sed -E 's/[-_.]+/-/g')"
    url="https://downloads.enterprisedb.com/$TPA_PIP_CS_API/build-dependencies/python/simple/$name/"
    page="$(mktemp)"

    for attempt in 1 2 3 4 5; do
        status="$(curl -s -o "$page" -w '%{http_code}' "$url")" || status=000
        case "$status" in
            200)
                # the page lists every version of the project, so match the
                # whole filename as it appears in a link, not a substring
                if grep -qF ">$file<" "$page" ||
                   grep -qF "/$file#" "$page" ||
                   grep -qF "/$file\"" "$page"; then
                    rm -f "$page"
                    return 0
                fi
                rm -f "$page"
                return 1
                ;;
            404)
                # project not published yet
                rm -f "$page"
                return 1
                ;;
            *)
                # transient error, retry
                ;;
        esac
        sleep $((attempt * 5))
    done

    # do not guess: a wrong answer here creates a duplicate package
    rm -f "$page"
    echo "ERROR: could not query the index for $name (last status $status)" >&2
    exit 1
}

# Waits until every given wheel is listed by the index. Cloudsmith reports a
# package as synchronised before its simple index page lists it, and
# pip-compile would then fail to find the freshly pushed version.
function wait_for_wheels_in_index {
    local wheel attempt
    for wheel in "$@"; do
        for attempt in $(seq 1 30); do
            if wheel_in_index "$wheel"; then
                continue 2
            fi
            echo "Waiting for $(basename "$wheel") to appear in the index ($attempt/30)"
            sleep 10
        done
        echo "WARNING: $(basename "$wheel") still not listed in the index after 5 minutes" >&2
    done
}

function check_any_wheel_created_and_upload {
    # upload the wheels missing from the index. $PIP_DEST also holds wheels pip
    # only downloaded from our index, those must not be pushed again.
    local wheel
    local -a pushed=()
    while IFS= read -r wheel; do
        if wheel_in_index "$wheel"; then
            echo "Skipping $wheel, already in the index"
            continue
        fi
        echo "$wheel"
        if $VENV/bin/cloudsmith push python --error-retry-max 5 \
            --api-key "$CLOUDSMITH_BUILD_DEPENDENCIES_API_KEY" -v \
            enterprisedb/build-dependencies "$wheel"; then
            pushed+=("$wheel")
        else
            echo "WARNING: push of $wheel failed"
        fi
    done < <(find "$PIP_DEST" -name '*.whl' | sort)

    if [[ ${#pushed[@]} -gt 0 ]]; then
        wait_for_wheels_in_index "${pushed[@]}"
    fi
}

function generate_new_requirements_file {
    # generate the new txt file using our index repo that holds newly built dependencies for the arch
    requirement_txt_file="$(echo -n "$1" | sed "s/\.in/.txt/g")"

    $VENV/bin/pip-compile --generate-hashes \
	    --index-url="https://downloads.enterprisedb.com/$TPA_PIP_CS_API/build-dependencies/python/simple/" \
	    --no-emit-options \
	    --no-header \
	    --output-file "$requirement_txt_file" \
	    --strip-extras "$1"
}

# Safeguard mode: run on the oldest supported platform (el8) once the wheels
# have been built elsewhere, and fail if any module of the arch specific
# requirements file cannot be found as a compatible binary wheel in our index.
function verify_all_wheels_available {
    requirements_txt_file="requirements-${DISTRO_ARCHITECTURE}${FILENAME_SUFFIX}.txt"

    install_edbpython_inside_container
    $PYTHON -m venv $VENV
    mkdir -p "$PIP_DEST"
    $PIP install --upgrade pip
    $PIP download --dest "$PIP_DEST" --no-deps --only-binary=:all: \
        --index-url="https://downloads.enterprisedb.com/$TPA_PIP_CS_API/build-dependencies/python/simple/" \
        -r "$requirements_txt_file"

    # Wheels built here are not repaired by auditwheel, so they can link
    # against libraries or glibc symbols missing on this platform even when
    # pip accepts their tag. Install them and import every top-level module
    # of the ones shipping compiled extensions.
    $PIP install --no-index --no-deps --find-links "$PIP_DEST" \
        -r "$requirements_txt_file"
    $VENV/bin/python - <<'PYEOF'
import importlib
import importlib.metadata as md
import sys

failed = []
for dist in md.distributions():
    files = dist.files or []
    if not any(f.suffix == ".so" or ".so." in f.name for f in files):
        continue
    top_levels = (dist.read_text("top_level.txt") or "").split()
    if not top_levels:
        top_levels = sorted(
            {f.parts[0] for f in files if f.suffix == ".py" and len(f.parts) > 1}
        )
    for name in top_levels:
        if name.startswith("_") or "." in name:
            continue
        try:
            importlib.import_module(name)
            print(f"OK   {dist.metadata['Name']}: import {name}")
        except Exception as e:
            print(f"FAIL {dist.metadata['Name']}: import {name}: {e!r}")
            failed.append(name)
sys.exit(1 if failed else 0)
PYEOF
}

if [[ "${VERIFY_ONLY:-false}" == "true" ]]; then
    verify_all_wheels_available
    exit 0
fi

# generate the new arch specific requirement files
current_arch_file="requirements-${DISTRO_ARCHITECTURE}${FILENAME_SUFFIX}.in"
output_requirements_include="/out/requirements-${DISTRO_ARCHITECTURE}${FILENAME_SUFFIX}.in"
first_new_detected=0

# read the .in file line by line
while IFS= read -r requirement_line
do
    echo "$requirement_line"
    target_module_name=$(echo -n "$requirement_line" | cut -d '=' -f1)
    target_module_version=$(echo -n "$requirement_line" | cut -d '=' -f3|xargs)
    # shellcheck disable=SC1003
    requirement_module_version=$(grep ^"$target_module_name" requirements${FILENAME_SUFFIX}.txt | cut -d '=' -f3 | cut -d '\' -f1|xargs)

    # only build the listed modules, the others are handled by another job
    if [[ -n "${ONLY_MODULES:-}" && " $ONLY_MODULES " != *" $target_module_name "* ]]; then
        continue
    fi

    # modules this platform cannot build: keep the version required by
    # requirements.txt and rely on the wheel already being in the index
    if [[ " ${SKIP_MODULES:-} " == *" $target_module_name "* ]]; then
        echo "Skipping build of $target_module_name"
        echo "$target_module_name==$requirement_module_version" >> $output_requirements_include
        continue
    fi

    echo "Comparing version of base $requirement_module_version with target arch version $target_module_version"
	if [[ "$FORCE_REBUILD_PYMODULES" == "true" || "$requirement_module_version" != "$target_module_version" ]]; then
    #If module version in requirements.txt is found but different than the one present
    #in target arch file, ie: requirements-ppc64.in then we should build and stick
    #to what requirements.txt needs
        echo "Version ($requirement_module_version) detected for $target_module_name"
        # populate a new arch specific file
        echo "$target_module_name==$requirement_module_version" >> $output_requirements_include
        if [[ $first_new_detected == 0 ]]; then
            first_new_detected=1
            install_edbpython_inside_container
            create_venv_and_prep_stuff
	    fi
        #Asume that we we found is new hence, doesn't exist in our private repo and a new build
	    #if required
        # Adding EDB cloudsmith repo as index here to, ensure that we won't try
        # to build already generated wheel file for a dependency, allowing to
        # cut execution time.
        $PIP wheel -w $PIP_DEST --no-deps \
            --extra-index-url="https://downloads.enterprisedb.com/$TPA_PIP_CS_API/build-dependencies/python/simple/" \
            "$target_module_name==$requirement_module_version"
    else
        # dep is unchanged, add it back to the new file
        echo "$requirement_line" >> $output_requirements_include
    fi
done < $current_arch_file

if [[ $first_new_detected == 0 ]]; then
    echo "No new dependencies detected, nothing to do"
    exit 0
fi

check_any_wheel_created_and_upload
if [[ -n "${ONLY_MODULES:-}" ]]; then
    echo "Only building ${ONLY_MODULES}, requirements file generated by the other jobs"
    exit 0
fi
generate_new_requirements_file $output_requirements_include
