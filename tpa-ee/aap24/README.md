# Build an Execution Environment image using script.sh

## choice of base image

TPA provides execution-environment.yml files for ubi9/python-312, python3.12-alpine and
reg.echohq.com/python:3.12-slim base images depending on your needs.

- rhel9 base image is a RedHat generated image including python 3.12.
  Its tag is pinned in `rhel/execution-environment.yml`. The weekly workflow
  `.github/workflows/refresh_ee_base_image.yml` opens a draft PR when a newer image exists.

- python3.12-alpine image is lightweight, minimalist and benefits from alpine's focus on security and docker oriented environment.

- echo base image ("Echo Linux", a Debian-derivative) uses a glibc base so most python dependencies
  install from prebuilt manylinux wheels rather than compiling from source. See `echo/README.md`
  for details.

## tpa repos ref

Ensure that tpa ref matches the version of TPA in use for your clusters. Using different version will result in unpredictable outcome during cluster deployments.

## build script

TPA provides the build.sh script to help generate EE images based on one of the base image described above.

run the following command to build a RedHat based EE:

```bash
./build.sh --tag tpa-ee:vA.B.C --base-image rhel -v
```

run the following command to build an Alpine based EE:

```bash
./build.sh --tag tpa-ee-alpine:vA.B.C --base-image alpine -v
```

run the following command to build an Echo based EE:

```bash
./build.sh --tag tpa-ee-echo:vA.B.C --base-image echo -v
```

this script will create a python venv, install the build requirements, run ansible-builder that will use the corresponding execution-environment.yml file to generate a docker image usable on AAP 2.4 for TPA deployment.
