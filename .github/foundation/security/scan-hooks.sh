#!/bin/bash

set -eu

# The shared scan runner is Ubuntu 22.04 with Python 3.10, but requirements.txt
# and tox need Python 3.12. Install 3.12 from deadsnakes and work in a venv, so
# plain `pip` never resolves to the system Python, and put the venv on PATH so
# the steps that follow (the Black Duck Detect scan) use the same Python.
use_python312() {
    if ! command -v python3.12 >/dev/null 2>&1; then
        sudo add-apt-repository ppa:deadsnakes/ppa -y
        sudo apt-get update
        sudo apt-get install -y python3.12 python3.12-venv python3.12-dev
    fi
    PY_VENV="${RUNNER_TEMP:-/tmp}/py312"
    python3.12 -m venv "$PY_VENV"
    # shellcheck disable=SC1091
    . "$PY_VENV/bin/activate"
    echo "$PY_VENV/bin" >> "$GITHUB_PATH"
    echo "Python version: $(python --version)"
    echo "Pip version: $(pip --version)"
    # Upgrade setuptools so it doesn't get flagged as an old, vulnerable
    # component (pip alone won't do this: it manages its own version, not
    # setuptools')
    pip install --upgrade pip setuptools
}

if [ "${FS_SCANNER}" = "blackduck" ]; then
    case "${FS_SCANNER_STAGE}" in
    "pre")
        echo "Setup for BlackDuck pre stage"
        use_python312
        # install ansible requirements for community use case only
        pip install -r requirements.txt
        echo DETECT_PIP_REQUIREMENTS_PATH="./source/requirements.txt" >> "$GITHUB_ENV"
        echo DETECT_PYTHON_PATH="$PY_VENV/bin/python" >> "$GITHUB_ENV"
        ;;
    "post")
        echo "Nothing to do for BlackDuck post stage"
        ;;
    *)
        echo "Stage not found"
        exit 1
        ;;
    esac
fi
if [[ "${FS_SCANNER}" = "sonarqube" ]]; then
    case "${FS_SCANNER_STAGE}" in
        "pre")
            echo "--- Setting up Python 3.12 ---"
            use_python312

            pip install tox

            echo "--- Running Tox py312-test ---"
            tox -e py312-test
            ;;
        "post")
            echo "Nothing to do for SQ post stage"
            ;;
        *)
            echo "Stage not found"
            exit 1
    esac
fi
