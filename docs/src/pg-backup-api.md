---
description: Enabling the pg-backup-api and configuring client cert authentication.
---

# PG Backup API

If you set `enable_pg_backup_api: true` in `config.yml` or use the
`--enable-pg-backup-api` command line option during configure, instances
with the `barman` role will install pg-backup-api and set up an
apache proxy for client cert authentication. This apache proxy will use
an SSL CA generated for the cluster to generate its server and client
certificates.

```yaml
cluster_vars:
  enable_pg_backup_api: true
```

Note that pg-backup-api is only available via EDB's package repositories
and therefore requires a valid subscription.

## PG Backup API listen port

The apache proxy listens on port 443 by default. If the same instance
also has the `pem-server` role, PEM's own apache configuration
(`pem_server_ssl_port`, also 443 by default) would otherwise collide
with it, so pg-backup-api defaults to port 8443 instead in that case.

You can set `pg_backup_api_ssl_port` explicitly under `cluster_vars` (or
per-instance `vars`) to use a different port:

```yaml
cluster_vars:
  enable_pg_backup_api: true
  pg_backup_api_ssl_port: 8443
```

## PG Backup API package version

By default, TPA installs the latest available version of pg-backup-api.

The version of the pg-backup-api package that is installed can be specified
by including `pg_backup_api_package_version: xxx` under the `cluster_vars`
section of the `config.yml` file.

```yaml
cluster_vars:
    …
    pg_backup_api_package_version: '2.0.0-1.el8'
    …
```

You may use any version specifier that apt or yum would accept.

If your version does not match, try appending a `*` wildcard. This
is often necessary when the package version has an epoch qualifier
like `2:...`.

## Installation Options

pg-backup-api will be installed via packages by default, but you can
also install from a git branch or a local directory. See
[configure-source.md](configure-source.md) and
[install_from_source.md](install_from_source.md) for more details.

## Verify Setup

Run `pg-backup-api status` on the barman node running pg-backup-api - if
you get "OK" back, the pg-backup-api service is running.

To test that the proxy is working, run

```shell
curl --cert /etc/tpa/pg-backup-api/pg-backup-user.crt \
     --key /etc/tpa/pg-backup-api/pg-backup-user.key \
     -X GET https://{hostname}/diagnose
```

If it's working, you'll get a large json output. You can compare this
with the output of `barman diagnose`, they should match exactly.

## SSL Certificates

The root certificate will be copied to
`/etc/tpa/pg-backup-api/` by default.

A client certificate and key (`pg-backup-user.crt`and
`pg-backup-user.key`) will be generated for testing (through
`tpaexec test`) or command line from the barman host. See
[Testing](tpaexec-test).

An apache proxy server certificate and key (`pg-backup-api.crt` and
`pg-backup-api.key`) will also be generated

Each service needing to query the api will need to generate its own
client certificate separately. PEM agent role, for instance, generates a
client certificate during it's setup when both `--enable-pem` and
`--enable-pg-backup-api` (or config.yml equivalent) are used.

## Minor update for pg backup api using `tpaexec upgrade`

When trying to upgrade to a specific package version, ensure the `pg_backup_api_package_version` in
`config.yml` is updated to reflect the desired version.

The desired version can also be passed as an extra argument to the `tpaexec upgrade` command with:

```shell
tpaexec upgrade <cluster_dir> -e pg_backup_api_package_version="<desired version>"
  --components=pg-backup-api
```

Refer to the section on
[package version selection and upgrade](tpaexec-upgrade.md#package-version-selection) for more
information.

To select PG Backup API for upgrade, ensure the `--components` flag passed to the `tpaexec upgrade`
command contains `pg-backup-api` (or `all`)

Refer to the section on [component selection for upgrade](tpaexec-upgrade.md#component-selection)
for more information.
