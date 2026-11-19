---
description: The command that reads config.yml, changes the cluster in various ways and outputs a new config.yml.
---

# tpaexec reconfigure

The `tpaexec reconfigure` command reads config.yml and generates a
revised version of it that changes the cluster in various ways according
to its arguments.

## Arguments

As with other tpaexec commands, the cluster directory must always be
given.

## Changing a cluster's architecture

The following arguments enable the cluster's architecture to be changed:

-   `--architecture <architecture>`(required)<br>
    The new architecture for the cluster. Accepts `PGD-Always-ON` and
    `PGD-X` as valid arguments

-   `--pgd-proxy-routing <global|local>`(required for `PGD-Always-ON`,
    and for `PGD-X` when starting from a BDR-Always-ON cluster)<br>
    How connections are routed to a write leader: globally across the
    whole cluster, or within each node's own location. See
    [the PGD-Always-ON documentation](architecture-PGD-Always-ON.md) for more
    information about the meaning of this argument.

-   `--edb-repositories <repositories>`(optional)<br>
    A space-separated list of EDB package repositories. It is usually
    unnecessary to specify this; `tpaexec configure` will choose a suitable
    repository based on the postgres flavour in use in the cluster.

-   `--bdr-package-version <version>`(optional)<br>
    Pins the BDR/PGD package version to install on the next `tpaexec
    upgrade`. If omitted, any existing `bdr_package_version` pin from a
    previous major-version line is removed, so the upgrade installs
    the latest available version instead of silently doing nothing
    because the old pin is already satisfied. The option can also be
    given without a value (`--bdr-package-version` on its own) to remove
    the pin without changing the architecture, for example before a
    minor upgrade to the latest version. On a PGD-Always-ON cluster that
    uses pgd-proxy, this also adds `read_listen_port` to
    `default_pgd_proxy_options` if it is missing, because PGD 5.5 and
    later require it.

`--architecture PGD-X` accepts two starting points: a cluster already
reconfigured to `PGD-Always-ON` with Connection Manager enabled (via
`--enable-connection-manager`, below), or a `BDR-Always-ON` cluster
running BDR 4.4 or later, which this command converts straight to
`PGD-X` in one step, skipping the intermediate `PGD-Always-ON` and
Connection Manager migration stops.

After changing the architecture, run [tpaexec
upgrade](tpaexec-upgrade.md) to make the required changes to the
cluster.

## Changing a cluster from PGD-Proxy to Connection Manager in PGD-Always-ON

-   `--enable-connection-manager(required)`
    The option to allow migration from PGD-Proxy on an [EDB Postgres® AI Distributed](https://www.enterprisedb.com/docs/pgd/latest/) (PGD) 5.9+ cluster to
    the new builtin Connection Manager.

## Changing a cluster from 2q to EDB repositories

The `--replace-2q-repositories` argument removes any 2ndQuadrant
repositories the cluster uses and adds EDB repositories as required to
replace them.

After reconfiguring with this argument, run [tpaexec
deploy)(tpaexec-deploy.md) to make the required changes to the cluster.

## Output format

The following options control the form of the output:

-   `--describe`<br>
    Shows a description of what would be changed, without changing
    anything.

-   `--check`<br>
    Validates the changes that would be made and shows any errors any
    errors or warnings that result from validation, without changing
    anything.

-   `--output <filename>`<br>
    Writes the output to a file other than config.yml.

## Sample invocation

```shell
tpaexec reconfigure ~/clusters/speedy\
  --architecture PGD-Always-ON\
  --pgd-proxy-routing local
```
