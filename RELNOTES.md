# TPA release notes

© Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.

## v23.46.0 (2026-12-17)

### Notable changes

- Support upgrading a subset of nodes with update_hosts when moving BDR 4 to PGD 6

  The direct BDR 4 to PGD 6 upgrade of a PGD-X cluster (`tpaexec upgrade`
  after `tpaexec reconfigure`) can now be run in several batches with
  `-e update_hosts=<nodes>`. Previously, the first batch failed as soon as
  the cluster-wide PGD 6 configuration step ran on a node that was still on
  BDR 4, and the HARP cleanup step could remove HARP from nodes that still
  depended on it.

  The move from HARP to Connection Manager now waits until every BDR node
  reports PGD 6 (checked with `bdr.bdr_version()` on each node, never
  inferred from `update_hosts`). Until then, each batch only upgrades the
  selected nodes, HARP keeps routing, and the run prints which steps are
  deferred. The batch that upgrades the last node creates the node groups,
  enables routing, retires harp-proxy, removes HARP and runs the final
  health check. A node that cannot be reached counts as not upgraded.

  The check that a cluster starts from BDR 4.4 or later now ignores nodes
  that already run PGD 6, so the second and later batches no longer fail
  with a version comparison error.

  When `enable_proxy_monitoring` is set, the proxy monitor no longer runs
  its `create table if not exists` statement if the table already exists.
  That statement is DDL, which PGD rejects on a PGD 6 node while a BDR 4
  node is still in the group, so in a later batch the monitor spent up to
  a minute retrying and logging errors.

  The upgrade now stops with a clear error if the nodes do not agree on
  the Raft protocol version within the timeout, or if the query that
  checks it fails. Previously the failure was ignored and the upgrade went
  on to enable Connection Manager.

  References: TPA-1501, TPA-1720.

- Add PEM monitoring profile options for agents and monitored servers

  TPA can now pass a PEM monitoring profile to `pemworker` when it registers
  a PEM agent or a Postgres server for monitoring.

  Set `monitoring_agent_profile_name` or `monitoring_agent_profile_id` on an
  instance to pass `--profile-name` or `--profile-id` when its PEM agent is
  registered. Set `monitoring_profile_name` or `monitoring_profile_id` to
  pass the same options when the Postgres server is registered.

  Each option is passed only when its variable is set, so existing clusters
  register as before. The profile applies when the agent or server is first
  registered, not to ones that are already registered.

  References: TPA-1707.

- Add direct upgrade path from PGD 4 to PGD 6

  Clusters running BDR/PGD version 4 with HARP can now be upgraded
  straight to PGD 6, migrating the proxy layer from HARP to the
  built-in Connection Manager in a single `tpaexec upgrade` run,
  without stopping at PGD 5 as an intermediate step.

  References: TPA-1568.

- Add ec2_vpc_routes to set the routes of the AWS route table that TPA creates

  On AWS, `tpaexec provision` makes the route table that TPA creates for the
  cluster match its own routes, and removes any other route. A route added
  by hand, for example to a VPC peering connection, was therefore removed
  by the next provision, and the instances lost connectivity through it.

  You can now declare extra routes in `ec2_vpc_routes`, either for every
  region or per region. TPA adds them to the default route to the internet
  gateway and keeps them on every provision. You can also set
  `ec2_vpc_routes_replace_defaults: yes` to use only your own routes. With no
  new settings, the route table is unchanged.

  These settings apply when `ec2_instance_reachability` is `public`. Setting
  them with `private` now stops `tpaexec provision` with an error, because
  no route table is created in that case.

  References: TPA-1706, CP67594.

- Add reconfigure support for upgrading PGD 4 clusters straight to PGD 6

  `tpaexec reconfigure --architecture PGD-X` now accepts a
  BDR-Always-ON cluster running BDR 4.4 or later as a starting point,
  in addition to the already-supported PGD-Always-ON cluster.
  Previously, moving a BDR-Always-ON cluster to PGD-X required three
  separate `tpaexec reconfigure` commands (`--architecture
  PGD-Always-ON`, then `--enable-connection-manager`, then
  `--architecture PGD-X`). This one command now produces the same
  config.yml changes in a single step: the bdr_node_groups hierarchy
  with Connection Manager routing, the Connection Manager GUC, and
  the conversion of any legacy CAMO pairings to commit-scope CAMO.

  `--pgd-proxy-routing` is required when starting from a
  BDR-Always-ON cluster, the same as for the existing
  `--architecture PGD-Always-ON` path.

  Also, `--bdr-package-version` on `tpaexec reconfigure` now removes
  any existing `bdr_package_version` pin from config.yml when the
  option is not given, instead of leaving it in place. A pin left
  over from a previous major-version line otherwise made the next
  `tpaexec upgrade` a silent no-op, since the already-installed
  package appeared to already satisfy the stale pin.

  References: TPA-1597.

- Support standalone pgd-proxy topologies in switch2cm

  The `tpaexec switch2cm` command now accepts a `--standalone-proxy` flag
  for PGD 5.9+ clusters where `pgd-proxy` runs on nodes separate from the
  `bdr` nodes, rather than co-hosted on the same instances. In this mode,
  the command does not require `tpaexec reconfigure` or any change to
  `config.yml`, works only on nodes with the `bdr` role, restarts each
  node only once, and assumes the default Connection Manager ports
  (`<postgres_port>+1000`, `+1001`, `+1002`). Nodes still running
  `pgd-proxy` separately are left untouched.

  This flag does not by itself lead to PGD 6: a cluster with `pgd-proxy`
  on separate nodes does not fit the PGD-X architecture out of the box,
  since PGD 6's Connection Manager runs on the bdr nodes themselves.
  Customers should not use `--standalone-proxy` without first agreeing
  a migration plan with EDB.

  `switch2cm` now also re-encrypts login role passwords and confirms
  replication before enabling Connection Manager, in both modes, as
  required by the official Connection Manager migration procedure.

  References: TPA-1647.

- Default to EFM 5.5 instead of 5.1 (or 4.9)

  TPA now installs EFM 5.5 by default. Previously `tpaexec configure`
  defaulted to EFM 5.1 and the role default was 4.9 (5.0 on Ubuntu 24.04),
  none of which are packaged for every supported platform; in particular
  EFM 5.1 is not available for RHEL 10 and Debian 13, so a default
  M1 + EFM deployment failed there with "No package edb-efm51 available".

  EFM 5.5 is available for all fully supported platforms on x86. Existing
  clusters keep the `efm_version` already set in their `config.yml`. To
  keep another version for a new cluster, use `--efm-version`.

  References: TPA-1649.

- Allow tpaexec upgrade on clusters that use a shared Barman or PEM server

  `tpaexec upgrade` previously refused to run at all on a cluster whose
  config.yml declares a Barman server with `barman_shared: true` or a PEM
  server with `pem_shared: true`. Such an instance is deployed and
  managed by another cluster, and the upgrade now treats it as read-only
  instead of refusing the whole cluster:

  - Postgres and every other component on the cluster's own instances
    are upgraded as before.
  - The `barman`, `pg-backup-api` and `pem-server` components are never
    upgraded on a shared instance. Naming one of them explicitly in
    `--components` aborts before anything is changed, with a message
    saying to run that upgrade from the cluster that deployed the
    shared server; `--components=all` skips them with a warning.
  - On a shared Barman server only this cluster's scheduled backups are
    paused during the upgrade, and the Barman health checks cover only
    the servers that back up this cluster, so other clusters using the
    same Barman server are not affected.
  - PEM is upgraded agents first, then server, as EDB's PEM upgrade
    instructions require: upgrade the `pem-agent` component in each
    cluster that uses the shared PEM server, then upgrade the PEM
    server from the cluster that deployed it.

  References: TPA-1689.

### Minor changes

- Barman's Python client package is not available for Debian 11 via apt

  Since Barman 3.20, EDB's own repository ships Barman's Python client
  library under the new package name `edb-python312-barman` instead of
  `python3-barman` (see TPA-1654). That package is published for
  Ubuntu 22.04 (jammy) and resolves correctly via dnf on the RedHat
  family, but is not currently published for Debian 11 (bullseye) --
  any install that needs Barman >= 3.20 on Debian 11 via EDB's apt
  repository will fail with "Unable to locate package
  edb-python312-barman". This is a known, current limitation of
  Debian 11 support, not a TPA defect; a decision on whether EDB will
  publish the package for bullseye is tracked under this ticket.

  References: TPA-1669.

- Add pgaudit and postgis extension support for Postgres 19

  The postgis extension now defaults to postgis 3.7 on Postgres 19
  and later, which is the version PGDG publishes for Postgres 19
  (there is no postgis 3.6 package for it). The pgaudit package name
  lookup also includes Postgres 19. You can still set
  `default_postgis_version` to another supported version.

  References: TPA-1710.

- Document the package epoch needed for version pins on SLES

  On SLES, zypper filters packages by version only if the value includes
  the package epoch. The PGD (`edb-pgd6-expanded-*`) packages on SLES
  currently have epoch `4`, so `bdr_package_version` must be written as
  `'4:*6.1.1*'` and not `'*6.1.1*'`. The configure documentation now
  explains this and how to find the epoch of a package.

  References: TPA-1673.

- Add support for Postgres 19 in tpaexec configure

  `tpaexec configure` now accepts 19 as a Postgres version for all
  flavours, through `--postgres-version 19` or the flavour options such
  as `--postgresql 19`, `--epas 19`, `--edbpge 19` and `--pgextended 19`.

  Postgres 19 is available for architectures that do not use BDR/PGD,
  such as M1. The BDR and PGD architectures do not support Postgres
  19, and configure stops with an error if it is requested for them.

  References: TPA-1709.

- Confirm Raft consensus convergence when upgrading PGD 5 to PGD 6

  Once every node in the cluster runs PGD 6, the PGD 5-to-6 major upgrade
  playbook now waits for the top-level group's Raft consensus protocol
  version (`bdr.group_raft_details`) to converge on a PGD 6 version, matching
  the last step of EDB's documented "Moving to Connection Manager" upgrade
  procedure. The upgrade fails if the cluster does not converge. When only
  some nodes have been upgraded, for example after a partial upgrade with
  `update_hosts`, the check is skipped with a message, because the protocol
  version does not change until the last node is upgraded.

  References: TPA-1662.

- Allow reconfigure to remove a BDR package pin without a version

  `tpaexec reconfigure --bdr-package-version` can now be given without a
  value. This removes the `bdr_package_version` pin from config.yml so the
  next `tpaexec upgrade` installs the latest version, without changing the
  architecture. On a PGD-Always-ON cluster that uses pgd-proxy, it also adds
  the `read_listen_port` option that PGD 5.5 and later require, so a cluster
  pinned to an older version (for example 5.3) no longer fails the
  `read_listen_port` check when it is upgraded to the latest version.

  References: TPA-1675.

- Add command journal to record tpaexec invocation history

  Every tpaexec command now automatically appends an entry to
  `tpaexec.log` in the cluster directory, recording the command name,
  timestamp, exit code, duration, and a config.yml hash for change
  detection.  Values that look like secrets in `-e` and `-a` options
  are masked in the recorded arguments.  A new `tpaexec journal`
  command displays a filtered, human-readable summary of the command
  history for a cluster.  The cluster's git repository lists
  `tpaexec.log` in its `.gitignore`, so the journal is not committed
  or pushed to a Tower remote.
  See [Command journal](tpaexec-journal.md) for details.

  References: TPA-1493.

- Set the Postgres `timezone` and `log_timezone` with cluster variables

  The `timezone` cluster variable sets the server's default time zone
  for displaying and interpreting `timestamp with time zone` values,
  and `log_timezone` sets the time zone of timestamps in the server
  log (previously fixed at `UTC`). Both are written to TPA's
  `conf.d/0000-tpa.conf` and take effect with a reload, so they no
  longer need `postgres_conf_settings`, which restarts Postgres on
  every change.

  References: TPA-1703.

### Bugfixes

- Fix start-postgres and stop-postgres on EFM clusters

  `tpaexec start-postgres` and `tpaexec stop-postgres` tried to start or
  stop the `repmgr` service on every non-BDR primary and replica,
  whatever the cluster's `failover_manager`, so on an EFM cluster both
  commands failed with "Could not find the requested service repmgr".
  They now manage repmgr only when `failover_manager` is `repmgr`, and
  on EFM clusters stop the EFM agent before stopping Postgres and start
  it again after Postgres is up, so EFM does not treat the stopped
  primary as a failure.

  References: TPA-1697.

- Fix pg-backup-api using the wrong TLS certificate on a Postgres node

  On an instance that runs both Postgres and Barman with pg-backup-api
  enabled, pg-backup-api's apache proxy could pick up the cluster's
  generic legacy certificate instead of its own, causing client
  certificate validation to fail. pg-backup-api now always uses its own
  certificate.

  References: TPA-1645.

- Fix download-packages leaving the --download-dir directory empty

  `tpaexec download-packages --download-dir <path>` reported success but
  left `<path>` empty, because the packages were downloaded inside the
  temporary container and discarded with it. Packages and repository
  metadata are now written to the given directory. A relative path is
  now taken relative to the cluster directory; previously, Docker
  treated it as the name of a volume.

  References: TPA-1733.

- Fix CAMO reconfigure miscounting a read-only node as a data node

  When reconfiguring a BDR4 cluster to PGD-Always-ON, converting a CAMO
  pair to a commit scope incorrectly counted a bdr+readonly (logical
  standby) node sharing the CAMO pair's subgroup as a third data node.
  This caused reconfigure to fail with "Cannot enable CAMO for subgroup
  ... Group must contain exactly 2 data nodes + 1 optional witness only"
  even though the CAMO pair itself was valid. Read-only nodes are now
  excluded from the data node count. Read-only nodes also now get the
  correct `standby` node_kind on the PGD side at deploy/create-node
  time, instead of silently being recorded as `data` there too.

  References: TPA-1663.

- Fix pemagent_registration_opts values to be present in PEM agent.cfg

  When configuring a PEM agent, TPA runs `pemworker --register-agent`,
  which writes an initial `agent.cfg`, and then templates over that
  file with the settings TPA wants. 
  Any `-o key=value` defined via `pemagent_registration_opts` were written
  to `agent.cfg` by `pemworker`, but never merged into the final configuration
  template.

  This fix ensures that any `-o key=value` options are merged into the final
  `agent.cfg` template, so that the agent will use those values when it starts, 
  and can be overridden by the user via `pemagent_registration_opts` in the TPA config.

  In addition, this fix adds support for three new PEM agent configuration options, previously
  not supported by TPA, which are now available to be set via `pemagent_registration_opts` 
  (batch_script_user, batch_script_dir, enable_heartbeat_connection).

  References: TPA-1376, CP57852, CP59309.

- Fix PEM agent password update failing when the PEM server holds duplicate server entries

  `tpaexec deploy` no longer fails with "more than one row returned by a
  subquery used as an expression" at the task "Update the agent-server
  binding password for the monitoring server" when the PEM server has more
  than one `pem.server` entry with the same host and port for a node. TPA
  now finds the server through the agent-server binding of the agent it
  registered (the `agent_id` in the agent's `agent.cfg`), and updates only
  that binding. Other server entries, and bindings that belong to other
  agents, are left unchanged.

  References: TPA-1692.

- Keep the PEM web server's TLS private key readable only by root

  Every deploy after the first left the PEM web server's TLS private key
  (server-pem.key, or the file named by pem_server_ssl_key) world-readable,
  because TPA recursively set owner pem and mode 0755 on everything under
  /usr/edb/pem. A user-provided key was also copied with mode 0644.

  TPA no longer changes ownership or permissions under /usr/edb/pem, which
  stays as the PEM packages install it. The key is now owned by root with
  mode 0600, and the next deploy fixes keys exposed by earlier deploys.

  References: TPA-1702.

- Fix `tpaexec upgrade --components=efm` failing or switching over needlessly

  Upgrading EFM on an M1 cluster (for example from 4.9 to 5.5) could fail in
  three ways, and now completes without these problems:

  - The EFM health check that runs before the upgrade looked for the status
    field of the new EFM version in the output of the old one, so it retried
    until it timed out.
  - An EFM-only upgrade started a switchover between the Postgres nodes even
    though Postgres was not being upgraded. The switchover now runs only when
    Postgres is part of the upgrade.
  - The EFM health check that runs after the upgrade read stale status data
    from before the upgrade and failed on a healthy cluster.

  References: TPA-1726.

- Stop logging a Postgres ERROR during cluster discovery on non-PGD clusters

  Cluster discovery ran `SHOW bdr.enable_builtin_connection_manager` on
  every instance so that the PGD upgrade playbooks could inspect the
  setting. On clusters without BDR the parameter does not exist, and
  although TPA ignored the resulting error, Postgres still logged an
  ERROR and STATEMENT pair in its log several times per deploy. The
  setting is now read with `current_setting(..., true)`, which returns
  NULL for an unknown parameter without logging anything.

  References: TPA-1694.

- Retry repository package downloads that fail on network errors

  On RedHat-family systems, TPA installs the EPEL, PGDG, and EDB
  repository packages from a URL. A short network failure, such as
  `dl.fedoraproject.org` being briefly unreachable, made the deploy
  fail at this step. TPA now retries the download up to five times,
  ten seconds apart, before it fails.

  References: TPA-1679.

- Raise the default Postgres worker, slot and WAL sender limits to the PGD 6 minimums

  For PGD 6 clusters, TPA now calculates the default values of
  `max_worker_processes`, `max_replication_slots`, `max_wal_senders` and
  (on PostgreSQL 18 and later) `max_active_replication_origins` from the
  minimums that PGD 6 itself computes
  (`bdr.get_min_required_settings()`). The previous defaults fell below
  those minimums as the cluster grew: `max_worker_processes` from three
  nodes, and `max_replication_slots` and `max_wal_senders` from five nodes
  with the default of two writers per subscription. As a result
  `pgd cluster verify --settings`, and therefore `tpaexec test`, reported
  critical settings on clusters that were deployed or upgraded with PGD
  6.5.1.

  **WARNING: running `tpaexec deploy` can restart Postgres.** These
  settings only take effect after a restart. On an existing PGD 6
  cluster, `tpaexec deploy` with this version writes the new values and
  restarts Postgres on every node where they went up, which means a
  short interruption on each of those nodes.

  - Who is affected: every PGD 6 cluster that relies on the default
    values, whatever its size. `max_replication_slots` and
    `max_wal_senders` go up at every size, and `max_worker_processes`
    from two nodes. The defaults never go down.
  - Who is not affected: clusters on BDR 4 or PGD 5, and settings you
    define yourself in `config.yml`, which are never changed.
  - What to do: plan the deploy for a maintenance window, or set the four
    values yourself in `cluster_vars` to what the cluster runs today if
    you want to postpone the restart.

  Physical replicas now raise `max_wal_senders` and
  `max_replication_slots` to at least the values of their upstream, as a
  hot standby requires.

  References: TPA-1719.

- Fix pg-backup-api being unreachable when co-located with a PEM server

  On a barman instance that also runs a PEM server, pg-backup-api's apache
  proxy and PEM's own web server both defaulted to port 443, so PEM's
  certificate was served for pg-backup-api requests and client certificate
  validation failed. pg-backup-api now defaults to a different port
  automatically in this case, and the port is configurable via
  pg_backup_api_ssl_port.

  References: TPA-1644.

- Fix PGD-X minor upgrade on clusters that use global routing

  `tpaexec upgrade` no longer aborts with "Invalid empty host name
  provided" when it runs a minor upgrade on a PGD-X cluster configured
  with `--pgd-routing global`. The upgrade now looks for the write leader
  in the first node group that has routing enabled, instead of assuming
  it is the second group in the list. It also stops with a clear message
  if no write leader can be found.

  References: TPA-1621.

- Preserve `bdr_node_groups` entries from `--overrides-from` on PGD-X

  When `tpaexec configure` was given a Connection Manager option such as
  `--read-write-port` for a PGD-X, the generated
  `bdr_node_groups` list replaced any `bdr_node_groups` entries supplied
  through `--overrides-from`, so extra node groups were silently dropped.
  The architecture's top-level group options are now merged into the
  existing list, and the override's other groups are kept. For PGD-X, an
  override subgroup with the same name as a location subgroup is now merged
  with it instead of creating a duplicate entry.

  References: TPA-1590, CP63306.

- Fix deploy failing when search_path has no usable schema

  When `search_path` was set to only `"$user"` in
  `postgres_conf_settings`, the deploy failed at the step that creates
  the default extensions with `no schema has been selected to create
  in`, because no schema is named after the superuser in the
  `postgres` and `template1` databases. This happened whenever an
  extension had to be created: on a first deploy, on a new node, or
  during an upgrade. TPA now checks each database for a schema on the
  `search_path` and, where there is none, creates the extensions in
  `public`. Clusters whose `search_path` already has a usable schema
  see no change.

  References: TPA-1701, CP67145.

- Fix EFM deployment failing when only the properties file exists on a node

  `tpaexec deploy` could fail on an EFM node that had an EFM
  `<cluster>.properties` file but no `<cluster>.nodes` file and no `raw`
  directory, for example after configuration files were removed by hand or
  restored from a partial image. TPA created the `raw` directory only when
  the `.properties` file was missing, but then tried to write the new
  configuration files into it, so the deployment stopped with a
  "destination directory does not exist" error. TPA now creates the `raw`
  directory whenever it writes the configuration files there, and the
  deployment completes and starts EFM.

  References: TPA-1623.

- Stop writing escape_string_warning for Postgres 19 and later

  PostgreSQL 19 removed the `escape_string_warning` setting, and a
  server whose configuration contains it does not start. TPA no longer
  writes `escape_string_warning` to the Postgres configuration (or to
  the Patroni parameters) when the Postgres version is 19 or later. A
  value set through the `escape_string_warning` variable is ignored on
  those versions. Earlier versions are unchanged.

  References: TPA-1716.

- Fix PEM server self-signed certificate to use configured filenames

  The PEM server's self-signed TLS certificate generation, and the Debian
  GnuTLS webserver configuration, ignored the pem_server_ssl_certificate
  and pem_server_ssl_key settings and always used the default
  server-pem.crt/server-pem.key filenames. Both now honor the configured
  filenames.

  References: TPA-1661.

- Fix reconfigure overwriting an instance's bdr_node_options

  When reconfiguring a BDR4 cluster to PGD-Always-ON, setting route_priority
  on a bdr_node_options entry replaced the instance's entire bdr_node_options
  dict, silently dropping any other key that had been set there by hand
  (e.g. a custom weight). The new route_priority value is now merged into
  any existing bdr_node_options dict instead.

  References: TPA-1664.

- Fix EFM standbys not following the primary after a second switchover

  On an M1 cluster that uses EFM and has more than one standby attached
  directly to the primary, `tpaexec switchover` and `tpaexec upgrade` could
  leave some standbys unable to follow a later switchover. After the first
  switchover, TPA wrote `auto.reconfigure=false` and `promotable=false` to
  the EFM properties of every standby whose configured upstream was the
  original primary, as if it were a cascading replica. At the next
  switchover those standbys kept following the node that had just become a
  standby again. That node was marked non-promotable, so EFM dropped its
  replication slots and did not recreate them, and the standbys stopped
  replicating. EFM also had no standby it could fail over to. TPA now treats
  only standbys that replicate from another standby, as declared by
  `upstream` in config.yml, as cascading replicas. The other standbys keep
  `auto.reconfigure=true` and `promotable=true` after any number of
  switchovers, and a `tpaexec deploy` after a switchover no longer changes
  these settings. Because the settings no longer depend on which node is
  the primary, `tpaexec switchover` no longer rewrites the EFM
  configuration after the switchover.

  References: TPA-1677.

- Retry node option changes that fail while Raft consensus is restoring

  During PGD upgrades, `bdr.alter_node_option()` calls, such as unfencing
  a node after the PGD 5-to-6 major upgrade, could fail with "could not
  establish consensus leader" when Raft consensus was briefly lost after a
  restart. TPA now retries these calls for up to a minute, and only for that
  error, instead of failing the upgrade. The `tpaexec test` DDL check now
  also retries when consensus is not yet restored.

  References: TPA-1676.

- Fix PEM agent_user loss and user-provided PEM web certificate handling

  When a PEM agent is registered with `--pem-agent-user` in
  `pemagent_registration_opts`, the `agent_user` setting written by
  pemworker was dropped when TPA rewrote agent.cfg, so the agent fell
  back to its per-agent database user. The setting is now preserved and
  can be set through the registration options.

  A user-provided PEM web server certificate and key
  (`pem_server_ssl_certificate`, `pem_server_ssl_key`) were copied only
  once, so a renewed certificate was never deployed, and the private key
  was installed world-readable. Both files are now copied on every deploy,
  the key is installed with mode 0600, and the web server is restarted
  when they change.

  References: TPA-1681.

### Breaking changes

- Move Debian 11 (bullseye) from fully supported to legacy

  Debian 11/bullseye is now listed as a legacy distribution, like Debian 10.
  EDB no longer publishes new packages for it (for example, the newest EFM
  available for bullseye is 5.2). TPA can still recognise and deploy to
  Debian 11, but this is no longer a supported use and is not suitable for
  production. The BDR-Always-ON (BDR4) architecture keeps being tested on
  Debian 11, because no newer Debian supports BDR4.

  On AWS, an unqualified `Debian` on x86 now selects Debian 12 instead of
  Debian 11. Use `--os-version 11` to select Debian 11 explicitly.

  References: TPA-1721.

## 23.45.0 (2026-09-21)

### Notable changes

- Split TPA's sysctl management into separate vm and network groups

  TPA used to write a single mixed set of sysctls into /etc/sysctl.conf,
  combining Postgres-specific kernel tuning (the vm.dirty_* family,
  vm.zone_reclaim_mode) with general-purpose network and connection tuning
  (net.core.somaxconn, net.ipv4.tcp_max_syn_backlog, and others). A
  routine `tpaexec deploy` could silently reset network values that an
  operator had raised on purpose to handle their workload, which has caused
  production incidents.

  TPA now splits these settings into two task selectors. `sysctl_vm`
  covers the Postgres-specific group and is applied by default; exclude
  it with `excluded_tasks: [sysctl_vm]` if you want to manage those
  settings yourself. `sysctl_net` covers the network group and is opt-in
  only via a new `opt_in_tasks` mechanism: `tpaexec configure
  --platform aws` opts the cluster in by default, while bare-metal
  and other platforms stay opted out unless you add `sysctl_net` to
  `opt_in_tasks`. The settings are written to
  `/etc/sysctl.d/30-tpa.conf` rather than `/etc/sysctl.conf`, so an
  operator's own file under `/etc/sysctl.d/` with a higher numeric
  prefix (e.g. `/etc/sysctl.d/90-local.conf`) takes precedence through
  the standard Linux mechanism, without going through `config.yml`.

  `opt_in_tasks` is a new third task-selector list (alongside
  `included_tasks` and `excluded_tasks`) for tasks that should run
  only when explicitly opted in. Unlike `included_tasks`, it does not
  engage whitelist semantics — naming a task in `opt_in_tasks` opts
  that task in without implicitly excluding any other tasks.

  As part of the same change, the historical network defaults have been
  audited against current Linux kernel defaults. `net.core.somaxconn`,
  `net.ipv4.tcp_syncookies`, and `net.ipv4.tcp_tw_reuse` are no longer
  set by TPA (the first because TPA's old value was lower than the modern
  kernel default and the operator who tripped this case had raised it
  above both; the other two because the kernel default is already what
  we wanted). `net.ipv4.ip_local_port_range` has been narrowed at the
  bottom end so it no longer overlaps the privileged-port range.

  On first redeploy under the new layout, TPA also removes any of its
  historical sysctl lines from /etc/sysctl.conf, so the two files don't
  end up shadowing each other.

  References: TPA-1514.

- Support running TPA on Debian 13

  The TPA controller can now be a system running Debian 13 ("trixie"),
  either from a source checkout (using the system python 3.13 packages)
  or via `apt-get install tpaexec`, now that tpaexec packages are
  published for Debian 13.

  References: TPA-1625, TPA-1630.

- Experimental deployment to Debian 13/trixie nodes

  TPA can now deploy to nodes running Debian 13 ("trixie"). Suitable docker
  images or ec2 AMIs are selected if the docker or aws platforms are being
  used, and `bare` instances running Debian 13 are detected correctly.

  This feature is considered experimental because deployment depends on the
  availability of the various packages for Debian 13, so not all
  architectures or software options will work until packages are uploaded to
  upstream repositories.

  Debian 12 remains the default Debian version, so existing clusters and any
  new cluster configured without an explicit `--os-version` are unaffected.

  References: TPA-1624, TPA-1629.

### Minor changes

- Add an option to preserve ansible.log across deprovision instead of deleting it

  tpaexec deprovision always deleted the cluster directory's ansible.log
  along with other generated files. Setting preserve_ansible_log: true at
  the top level of config.yml now preserves it instead (the current log is
  renamed to ansible.log.N, one more than the highest existing suffix,
  leaving earlier logs under their original names), which is useful
  when repeatedly provisioning and deprovisioning the same cluster
  directory during development. Default behavior is unchanged.

  References: TPA-1646.

- Controlled startup of Postgres service when EFM is used as failover manager

  A new variable `efm_autostart_db` has been added to control the startup of the 
  Postgres service when EFM is used as the failover manager (by default, `false`). 
  When set to `true`, the Postgres service will start automatically after EFM starts.

  References: TPA-1588.

- Add an Echo (Debian-based) execution environment variant for AAP 2.4

  A new `echo` execution-environment base is available under
  `tpa-ee/aap24/echo/`, built on `reg.echohq.com/python:3.12-slim`
  ("Echo Linux", a Debian-derivative). It's an alternative to the existing
  `alpine` variant for users who need an apt-based, glibc image. Build it
  the same way as the other variants: `build.sh -b echo`.

  References: TPA-1586.

- Set libpq environment variables for the pgd-proxy service

  The `pgd-proxy` service is started by systemd, which does not pass a
  user's ambient environment through to spawned services. As a result,
  `pgd-proxy` could fail to connect to Postgres when it relied on libpq
  environment variables (such as `PGPASSFILE` to locate its password
  file) that were not present in the service's environment.

  TPA now sets these variables directly in the `pgd-proxy` systemd unit
  file via a new `pgd_proxy_service_environment` variable, which
  defaults to:

      pgd_proxy_service_environment:
        PGPASSFILE: '{{ pgd_proxy_home }}/.pgpass'
        PGSSLMODE: 'require'

  Each entry is rendered as an `Environment=` line in the unit file.
  You can override the variable under `cluster_vars` or a pgd-proxy
  instance's `vars` to change or add environment variables; the value
  you supply replaces the default mapping in full rather than being
  merged entry by entry.

  References: TPA-1535, 61496, 63632.

- Stop deploy warning that raw does not support the environment keyword

  Every deploy logged an Ansible warning, "raw module does not support the
  environment keyword", from the task that records the deploy in the log
  file. The task inherited a play-level environment it never used. It is now
  given an empty environment, so the spurious warning no longer appears. This
  is purely cosmetic; deployment behaviour is unchanged.

  References: TPA-1541.

- Add `pgaa` extension support

  The `pgaa` extension is now available to be installed via TPA 
  when listed in the extensions list. 
  `pgaa` has `pgfs` as a prerequisite, TPA will check the presence
  of `pgfs when `pgaa` is listed in the extensions to install to avoid
  failing at a later stage of the deployment.

  To check the list of supported platforms and postgres versions, see 
  https://www.enterprisedb.com/docs/pgaa/latest/overview/compatibility/.

  References: TPA-1566.

- Repeat TPA's deliberate warnings in a recap at the end of a run

  Warnings that TPA raises on purpose to draw the operator's attention are
  printed inline as a run proceeds, where they can scroll out of sight during
  a long deploy. TPA's output now collects those deliberate warnings and
  repeats them in a consolidated block after the PLAY RECAP, so they are not
  missed. Warnings emitted by Ansible itself are left out of this recap, so it
  stays focused on the messages TPA chose to raise.

  References: TPA-1540.

- Add `pgfs` extension support

  The `pgfs` extension is now available to be installed via TPA 
  when listed in the `extra_postgres_extensions` list.

  To check the list of supported platforms and postgres versions, see 
  https://www.enterprisedb.com/docs/pg_extensions/pgfs/compatibility/.

  References: TPA-1565.

- PEM server nodes receive a generated node name when created

  PEM server nodes created by `--enable-pem` were given the fixed name `pemserver`.
  This fix ensures they now receive a generated node name when created, having a consistent naming scheme along
  other nodes within the generated cluster, this also affects receiving a generated hostname using the flag
  `--hostnames-from`, previously not being possible.

  References: TPA-761.

- Ensure that `--pgd-proxy-routing` is specified in BDR4 to PGD5 reconfiguration

  When reconfiguring a BDR4 cluster to PGD5, `--pgd-proxy-routing` must now be
  set to `global` or `local`. This is enforced consistently for `--describe`,
  `--check`, and a real run, so an omitted or invalid value is now reported
  immediately instead of only being caught partway through the process.

  References: TPA-1483.

- Support EFM 5.4's primary.health.check.port property

  Starting with EFM 5.4, there will be a new property 'primary.health.check.port'
  that can be used with load balancers to locate the primary node in a cluster.
  When set, an EFM agent will listen on that port for any incoming http
  requests. Primary agents will respond with a 200 code and other agents
  will respond with a 404.

  TPA now supports setting this property in efm_conf_settings; it will be ignored if
  set and a version of  EFM before 5.4 is being deployed.

  References: TPA-1560.

### Bugfixes

- Apply pgd-proxy systemd unit changes on redeploy

  Changes to the `pgd-proxy` systemd unit file (for example, editing
  `pgd_proxy_service_environment`) were written to disk but did not take
  effect on the running service when re-running `tpaexec deploy` on an
  existing cluster: the role restarted the service without first running
  `systemctl daemon-reload`, so systemd kept using its cached unit, and
  a change confined to the unit file did not trigger a restart at all.

  TPA now reloads systemd and restarts `pgd-proxy` whenever the unit file
  changes, so unit-file settings are applied on redeploy as expected.

  References: TPA-1614.

- Fix efm_bind_by_hostname being silently reset during EFM switchover and upgrade health checks

  When a cluster was configured with `--efm-bind-by-hostname`, EFM
  switchover (`tpaexec switchover`, and the EFM switchover step used
  mid-upgrade by `tpaexec upgrade`) and the EFM health checks run
  around `tpaexec upgrade`/`tpaexec upgrade-efm` incorrectly used the
  node's IP address instead of its hostname to identify itself when
  querying `efm cluster-status-json`. Both task files unconditionally
  reloaded EFM's role defaults (including `efm_bind_by_hostname:
  false`) over the user-configured value, silently reverting the
  cluster to IP-based identification. As a result, tasks that look up
  a node by its EFM identity (`efm set-priority`, cluster-status
  polling, and the "node is part of allowed nodes" check) could fail
  on clusters configured with `--efm-bind-by-hostname`.

  The role defaults are now only used as a fallback for variables that
  are not already defined, so a user-configured `efm_bind_by_hostname`
  (and `efm_cluster_status_retries`/`efm_cluster_status_retry_delay`,
  if overridden) is preserved.

  References: TPA-1648.

- Grant the Patroni rewind user the privileges pg_rewind needs

  The Patroni rewind user (`patroni_rewind_user`, default `rewind`) was created
  as a plain non-superuser role with no privileges, so the first pg_rewind
  Patroni attempted after a failover failed with "permission denied for
  function pg_read_binary_file", leaving the demoted primary unable to rejoin
  the cluster as a replica.
  This fix grants the rewind user EXECUTE on the four pg_catalog functions
  pg_rewind requires (`pg_ls_dir`, `pg_stat_file`, `pg_read_binary_file`),
  matching what Patroni itself would grant during bootstrap. Re-running
  `tpaexec deploy` on an existing cluster applies the fix.

  References: TPA-1656.

- Fix Patroni REST API test/management calls failing under mTLS with a non-root SSH user

  Calls to Patroni's REST API (used by `tpaexec test` and by switchover/restart
  management operations) could fail with a permission-denied connection error
  when the cluster used mTLS authentication for the API and the connecting SSH
  user was not root - the recommended configuration on AWS and bare metal. This
  no longer happens.

  References: TPA-1640.

- Improve pgbouncer/pgd-proxy port clash in early deployment phase

  TPA already stopped a deploy if pgbouncer and pgd-proxy were both
  configured to listen on the same port on the same host, but it only
  checked the main (read-write) port. If the clash was instead on
  pgd-proxy's read-only port, TPA didn't notice, and one of the two
  services could quietly fail to start.

  Deploy now checks both ports for a clash. It also fails with a clear
  message, instead of stopping abruptly with a confusing error, if
  pgd-proxy's listen port isn't set in config.yml at all.

  Deploy now also stops with a clear message if a host runs pgd-proxy
  but its read-only port (read_listen_port) isn't set. When
  bdr_package_version isn't set in config.yml, TPA assumes BDR 5.5 or
  later, which needs this port, so it requires read_listen_port rather
  than letting pgd-proxy start without read-only routing.

  References: TPA-810.

- Configure pgd-cli on proxy nodes during BDR 4 to PGD 5 upgrades

  A BDR-Always-ON to PGD-Always-ON major upgrade (BDR 4 to PGD 5)
  converts dedicated harp-proxy nodes into pgd-proxy nodes, which
  require pgd-cli. The upgrade installed the pgd-cli package on those
  nodes but never wrote its configuration file, leaving pgd-cli present
  but unusable there (`/etc/edb/pgd-cli/pgd-cli-config.yml` was absent).
  The upgrade reported success regardless, so the problem was silent.

  TPA now writes the pgd-cli configuration on those nodes during the
  upgrade, so pgd-cli is fully installed and configured on the new
  pgd-proxy nodes.

  References: TPA-1618.

- Fix pgd-cli authentication on dedicated pgd-proxy nodes

  On a dedicated pgd-proxy node (one with no postgres/bdr role), pgd-cli
  was configured with endpoints that connect as the Postgres superuser,
  but the node's `.pgpass` holds only the pgd-proxy user's password. As a
  result pgd-cli could not authenticate against any endpoint and failed
  with `fe_sendauth: no password supplied`.

  TPA now sets each pgd-cli endpoint to connect as the user appropriate to
  the node running pgd-cli — the pgd-proxy user on dedicated pgd-proxy
  nodes — so pgd-cli works out of the box there. Postgres and BDR nodes are
  unaffected.

  References: TPA-1617.

- Fix psycopg2 canary test failing on clusters with a non-root login user

  `tpaexec test` aborted at "Install psycopg2 import canary script"
  with "Destination /etc/tpa not writable" on any cluster whose
  `ansible_user` is not root (such as the typical AWS or bare-metal
  cluster). The test now installs and removes its canary script with
  the privileges it requires, so the psycopg2 import check runs as
  intended regardless of the login user.

  References: TPA-1584.

- Fix unnecessary Postgres restart from max_wal_senders/max_replication_slots recalculation

  TPA calculates its own defaults for `max_replication_slots` and
  `max_wal_senders` on every deploy and writes them to
  `conf.d/0001-tpa_restart.conf`, even on clusters where these
  settings are actually governed by `postgres_conf_settings` (which
  takes priority over any other value). Because the calculation
  formula for `max_replication_slots` has changed across recent TPA
  versions (to account for PGD 5 Parallel Apply), upgrading TPA
  could change the value written to `conf.d/0001-tpa_restart.conf`
  and trigger a Postgres restart, even when the values actually in
  effect (from `postgres_conf_settings`) never changed.

  TPA now validates that `max_wal_senders` is at least as large as
  `max_replication_slots`, failing deployment with an explanatory
  error instead of silently adjusting either value as before. A new
  `skip_wal_senders_validation` variable is available as a
  temporary escape hatch for clusters transitioning an existing,
  inconsistent configuration.

  To avoid the restart described above, set `max_replication_slots`
  and `max_wal_senders` directly as cluster_vars with the value you
  want in effect, rather than only under `postgres_conf_settings`
  (see the updated `postgresql.conf` documentation).

  WARNING: if `max_wal_senders`/`max_replication_slots` are not set
  directly and only appear under `postgres_conf_settings`, upgrading
  to this version may still restart Postgres once, if TPA's
  recalculated (and otherwise unused) value differs from what was
  previously written to `conf.d/0001-tpa_restart.conf`. Setting the
  variables directly with your intended value, in the same deploy
  as the upgrade, avoids this.

  References: TPA-1655, CP65323.

- Fix Barman package installation on Debian/Ubuntu for Barman 3.20+

  Since Barman 3.20.0, installing from EDB's own repository on Debian or
  Ubuntu ships Barman's Python client library under a new package name,
  `edb-python312-barman`, instead of `python3-barman`. TPA now selects the
  correct package name automatically, so deployments and upgrades to
  Barman 3.20 or later succeed on Debian and Ubuntu when using EDB's
  repositories. Installs from the PGDG repository, and all RedHat/SUSE
  installs, are unaffected.

  References: TPA-1654.

- Generate a Tower-compatible ssh_config for Ansible Tower clusters

  When a cluster is managed by Ansible Tower, TPA no longer writes an
  `IdentityFile` or `IdentitiesOnly` setting into the cluster's
  `ssh_config`. Tower supplies the SSH key through its own machine
  credential, and pinning TPA's own key here prevented that credential
  from being used, which forced operators to override
  `ansible_ssh_common_args` by hand after every provision.

  The generated `ssh_config` still sets the connection port, the
  cluster's `known_hosts` files and `ServerAliveInterval`, so Tower
  clusters now get the correct SSH behaviour out of the box with no
  manual editing. Clusters that are not managed by Tower are unaffected.

  References: TPA-1536, 61496.

- Fix HARP cluster becoming unroutable after re-deploy

  TPA now re-applies the HARP cluster bootstrap configuration when the
  consensus store (DCS) has lost it, not only when the on-disk bootstrap
  file has changed. Previously, if the DCS was emptied or re-provisioned,
  or an initial bootstrap was interrupted, while the bootstrap file was
  left unchanged, a re-deploy would silently skip re-applying it and
  leave HARP-proxy unable to route connections.

  References: TPA-1525.

- Fix tpaexec upgrade --components=pg-backup-api being a silent no-op

  Upgrading pg-backup-api via tpaexec upgrade --components=pg-backup-api
  did nothing unless a specific package version was pinned in config.yml,
  even when a newer version was available. It now upgrades to the latest
  available version by default, matching barman, pgbouncer, and PEM.

  References: TPA-1594.

- Fix TLS certificate ownership of colocated services being reset on redeploy

  Redeploying a cluster where a TLS-using service (for example etcd) shares
  a node with Postgres could leave that service's certificate and CA files
  owned by the Postgres system user instead of the service's own user,
  breaking TLS for that service until the files were manually fixed. This
  no longer happens.

  References: TPA-1637.

- Fix install from source dependency for Debian

  The 'pkg-config' package was missing from the list of required packages for Debian-based systems, which caused
  build failures when compiling software that relies on pkg-config. 
  This fix adds 'pkg-config' to the list of required packages, ensuring that builds from source can proceed 
  without errors related to missing dependencies.

  References: TPA-1561.

- Fix tpaexec switchover failing on EFM clusters

  `tpaexec switchover` on a cluster with `failover_manager: efm` no
  longer fails after promotion with a "requested handler ... was not
  found" error while regenerating EFM configuration for the new
  topology.

  References: TPA-1650.

- Fix permanent Raft consensus failure on Postgres 16+ BDR/PGD clusters

  Postgres 16 added `output_plugin_libraries`, an allow-list GUC that
  rejects any output plugin not named in it (default: `pgoutput,
  test_decoding`). BDR/PGD's consensus worker uses the `bdr` library
  itself as an output plugin, so on any build where this GUC exists and
  doesn't already allow `bdr`, the consensus worker crashed at first
  startup. That happened during the cluster's very first boot, while
  Raft was still bootstrapping, permanently stranding that node with no
  Raft leader: every later `bdr.create_node_group()` call then failed
  with "could not establish consensus leader", and the deploy failed.

  TPA now adds `bdr` to `output_plugin_libraries` before Postgres ever
  starts, on any build that supports the GUC, so the consensus worker
  never crashes in the first place.

  TPA also now retries BDR node group creation on transient consensus
  errors, as a defensive measure independent of the above.

  References: TPA-1642.

- Fix M1 deploy failure when efm tasks are excluded

  Deploying an M1 cluster configured with `--enable-efm` using
  `tpaexec deploy --excluded-tasks=efm` failed on the primary with
  "Role 'efm_role' does not exist": the task granting privileges to
  `efm_role` did not honour the task selector, while the tasks that
  create the role did. The grant tasks are now skipped along with the
  rest of the efm tasks. In addition, the replication user's `.pgpass`
  entry was only written by the (excluded) efm role, leaving
  pg_basebackup waiting forever for a password when cloning the
  replica; the entry is now written regardless of the task selector.

  References: TPA-1613.

- Fix PEM agent restart failure when using update_hosts with multiple PEM agents

  Upgrading the pem-agent component with update_hosts restricted to a
  subset of hosts could fail with an undefined-variable error on any
  PEM agent host excluded from that subset. The restart step now only
  runs against the hosts actually being upgraded.

  References: TPA-1593.

- Enable standard repo when enabling pg-backup-api

  pg-backup-api is only published to EDB's Cloudsmith repositories, never
  to PGDG. Configuring a community-Postgres cluster with
  --enable-pg-backup-api (without --enable-pem or --enable-beacon-agent)
  previously produced a config.yml with an empty edb_repositories list,
  so the generated configuration could not install pg-backup-api. TPA
  now enables the standard EDB repository whenever --enable-pg-backup-api
  is used, matching the existing behaviour for --enable-pem and
  --enable-beacon-agent.

  References: TPA-1633.

- Fix spurious upgrade failures on clusters with non-default Connection Manager ports

  The listening-ports check run during PGD-X/PGD-S minor version upgrades
  always checked the generic default Connection Manager ports instead of
  the ports actually configured for the cluster's node group, causing the
  check to fail with a connection error on any cluster that configures
  non-default read_write_port/read_only_port values.

  References: TPA-1592.

- Fix DDL failures during BDR3/BDR4 to PGD5 and PGD5 to PGD6 major version upgrades

  During a BDR3→PGD5, BDR4→PGD5, or PGD5→PGD6 (PGD-X) major version
  upgrade, TPA could run Postgres user and role DDL (creating users,
  granting roles) on a node immediately after restarting it, before
  BDR Raft consensus had stabilized and before the node was unfenced.
  This could cause replicated DDL to fail with errors such as
  "failed to get a DDL epoch" or "consensus request timed out".

  TPA now waits for Raft consensus to stabilize before running this
  DDL, and only unfences the node afterwards, matching the correct
  sequence: fence, stop/update/restart Postgres, wait for consensus,
  run DDL, unfence.

  References: TPA-1563, 61496.

- Fix PostgreSQL being installed from the OS repository instead of PGDG/EDB on RHEL, Rocky Linux, AlmaLinux, CentOS Stream and Oracle Linux 10

  On RHEL, Rocky Linux, AlmaLinux, CentOS Stream and Oracle Linux 10, the
  OS BaseOS/AppStream repositories ship their own PostgreSQL packages.
  Because DNF modularity — which TPA previously relied on to keep the OS
  repositories from providing PostgreSQL — was removed in these EL10
  distributions, TPA could end up installing PostgreSQL from the OS
  repository instead of PGDG or EDB. The OS package's systemd unit is
  named differently from the one TPA expects, so deployment then failed
  while trying to manage the PostgreSQL service.

  TPA now excludes PostgreSQL, Barman and repmgr packages from the OS
  BaseOS and AppStream repositories on all of these EL10 distributions,
  so PostgreSQL is always installed from PGDG or EDB as intended. This
  matches the exclusion behaviour already in place for earlier RHEL
  family versions (7, 8, and 9, which rely on DNF module exclusion).

  References: TPA-1575.

- Fix Patroni readiness check giving up early despite its retry budget

  The wait for a Patroni node to report itself ready during deploy,
  switchover, and `tpaexec test` could abandon its 3-minute retry budget
  after only a few seconds, causing spurious failures on nodes whose
  Patroni API was simply slow to start listening. When the wait does
  fail, TPA now includes a recent excerpt of Patroni's own log in the
  error, making the underlying cause visible without having to log in
  to the node.

  References: TPA-1632.

- Add a keyUsage extension to newly generated cluster CAs

  TPA's generated cluster CA carried no X509v3 Key Usage extension. Python
  3.13 enables strict X.509 verification by default, and strict
  verification rejects a CA certificate that has no keyUsage extension at
  all, so any Python TLS client running on a node with Python 3.13 or
  newer (for example Debian 13) and verifying against TPA's CA would fail,
  even though the CA itself was otherwise valid.
  This fix adds the required keyUsage extension to newly generated CAs.
  Existing clusters are not affected: a CA already on disk keeps working
  exactly as before and is never regenerated by this change. If you later
  need a fixed CA for an existing cluster (for example, before adding a
  node running Python 3.13 or newer), delete `<cluster_dir>/ssl/CA.crt`
  (keep `CA.key`) and redeploy to have it re-signed with the new
  extension.

  References: TPA-1631.

- Apply Connection Manager ports correctly when local routing is enabled

  PGD reads the Connection Manager options (read_write_port,
  read_only_port, http_port and use_https) only from the node group that
  has routing enabled. With `--pgd-routing local` that is each location
  subgroup, but `tpaexec configure` wrote the ports to the top-level
  group, where they had no effect: Connection Manager silently fell back
  to listening on postgres_port + 1000 and postgres_port + 1001 instead
  of the requested ports.

  `tpaexec configure` now places these options on the location subgroups
  when local routing is selected, and on the top-level group when global
  routing is selected. Existing clusters do not need their config.yml
  edited: a routing-enabled subgroup that does not set these options
  itself now inherits them from its parent group, so redeploying moves
  Connection Manager onto the configured ports.

  References: TPA-1622.

- Fix update_hosts robustness for PGD5-to-PGD6 and PGD6 minor upgrades

  Several plays in the PGD5-to-PGD6 major upgrade and PGD6 minor upgrade
  playbooks were incorrectly scoped to the update_hosts subset when they
  actually depend on cluster-wide state (the connection manager endpoint
  for every node, and write-leader detection). This caused upgrades to
  fail or silently skip proxy downtime monitoring whenever update_hosts
  was used to upgrade a subset of hosts that excluded the cluster's
  current primary or write leader. These plays now always run across
  the whole cluster, regardless of update_hosts.

  References: TPA-1500.

### Breaking changes

- Reject the deprecated PGD-S architecture at configure time

  PGD-S (PGD Essential) is no longer offered as a product. `tpaexec
  configure --architecture PGD-S` now fails immediately with a clear
  error instead of creating a cluster. The same check applies to
  `tpaexec reconfigure` and `tpaexec provision`/`deploy` against an
  existing cluster whose config.yml still specifies `architecture:
  PGD-S`. Use PGD-X for new PGD 6 deployments instead.

  References: TPA-1519.

## v23.44.1 (2026-07-07)

### Bugfixes

- Write boolean postgres_conf_settings values as on/off

  YAML parses unquoted `off`, `on`, `yes` and `no` as booleans, so a
  setting such as `bdr.default_streaming_mode: off` in
  `postgres_conf_settings` reached TPA as a boolean and was written to
  `postgresql.conf` as `False`. Postgres accepts that for genuine
  boolean parameters, but rejects it for enum parameters whose valid
  values include `off` or `on` (for example `bdr.default_streaming_mode`,
  where the value was silently ignored and the parameter left at its
  default).

  TPA now writes boolean values in `postgres_conf_settings` as `on` or
  `off`, which Postgres accepts both as boolean values and as enum
  labels. Quoting values exactly as they should appear in
  `postgresql.conf` remains the recommended practice.

  WARNING: on clusters which used unquoted boolean values in
  `postgres_conf_settings`, postgres will be restarted on the next run
  of `tpaexec deploy`.

  References: TPA-1352

- Resume an interrupted BDR 4 to PGD 5 upgrade instead of aborting

  A BDR 4 to PGD 5 upgrade that was interrupted after the data nodes
  reached PGD 5 but before harp-proxy was replaced with pgd-proxy used
  to be misdetected as a minor PGD 5 upgrade on the next run, and would
  abort trying to stop a pgd-proxy service that had never been installed.
  `tpaexec upgrade` now recognises this half-migrated state and resumes
  the harp to pgd-proxy migration, so a failed upgrade can be recovered
  simply by re-running the command.

  To make this reliable, reconfiguring a BDR 3/4 cluster to PGD 5 now
  defaults `upgrade_components` to `postgres, pgd-proxy, pgdcli` (unless
  you have already set it), so the upgrade migrates the data nodes,
  replaces harp-proxy with pgd-proxy, and moves pgd-cli onto the PGD 5
  line in the same run. These three components must be upgraded together,
  and a major BDR 3/4 to PGD 5 upgrade that would upgrade some but not all
  of them now stops before making any changes.

  Upgrading pgd-proxy now also re-renders its configuration file and
  systemd unit between installing the new package and restarting the
  service, so a newer pgd-proxy that changes its configuration layout or
  service unit starts cleanly against freshly rendered files.

  References: TPA-1527

- Fix EPAS package resolution failure on RHEL 9.7+ by dropping server-devel

  On RHEL 9 minor versions 9.7 and later, ABI-breaking changes mean the EPAS
  '-server-devel' package now requires clang-devel/llvm-devel versions that
  are not available in the repositories. As a result, 'tpaexec
  download-packages' and package installation during deploy failed for EPAS
  clusters on RedHat and SLES, with errors such as "nothing provides
  (llvm-devel >= 20 with llvm-devel < 21) needed by edb-asNN-server-devel".

  The '-server-devel' package has been removed from the default EPAS package
  list for RedHat and SLES. These packages are only needed to build Postgres
  extensions from source and are not required by EDB products, so normal
  deployments are unaffected. If you still need them, you can add them
  explicitly via 'postgres_packages' in the cluster configuration.

  References: TPA-1531, CP61967.

- Fix an issue where PEM server installation or upgrade would fail or leave the PEM application in a failed state.

  Changes made in TPA 23.44.0 to bump the versions of `edb-python` and
  `edb-python-mod_wsgi` to meet the requirements of PEM 10.4 did not
  ensure that the new WSGI module was enabled resulting in the Apache
  web server being unable to start on Debian-like platforms, where
  explicit activation is required. This fix resolves that issue by
  using the same fact for both package installation and module
  activation. This fix also resolves a related issue where PEM server
  upgrade could fail because the Apache configuration was transiently
  invalid between the removal of an old WSGI module and the activation
  of a new one.

  References: TPA-1533.

- Fix pgbouncer TLS-protection test failure during upgrade and test runs

  The `Ensure that connections through pgbouncer are TLS-protected`
  task (in `roles/test/tasks/pgbouncer/basic.yml`) connected to
  pgbouncer without an `sslmode` attribute. TPA configures pgbouncer
  with `client_tls_sslmode = require`, which rejects any client that
  does not initiate the SSL handshake. The task therefore failed
  with `FATAL: SSL required` on every pgbouncer-bearing cluster
  whenever an upgrade or `tpaexec test` run reached it, preventing
  upgrades from completing.

  The TLS check now connects to the pgbouncer administrative database
  with `sslmode=require`. A successful connection is itself the proof
  that pgbouncer accepted a TLS-required client, and the test no
  longer depends on the operator's `pgbouncer_databases` containing a
  particular routable backend dbname.

  The same test also verifies pgbouncer's backend host and port by
  looking up the `pgbouncer_auth_database` route in `SHOW DATABASES`.
  On clusters where the operator's `pgbouncer_databases` doesn't
  include that route — neither via the wildcard `*` nor an explicit
  entry — the lookup returned nothing and the test crashed. It now
  skips that check gracefully when the route isn't present, so
  upgrades can complete. To keep the check active on a customised
  configuration, add an explicit `pgbouncer_auth_database` entry to
  `pgbouncer_databases`.

  References: TPA-1524.

- Fix BDR/PGD deploys failing on SLES with a "'dict object' has no attribute 'SUSE'" error

  Deploying a BDR or PGD cluster on SLES 15 aborted with "The task includes
  an option with an undefined variable. The error was: 'dict object' has no
  attribute 'SUSE'" while recording the primary BDR/PGD package name. The
  tasks that record this package name looked it up by OS family ("SUSE")
  instead of by distribution ("SLES"), the key actually used in TPA's package
  lists, so the lookup failed and the play stopped before any BDR package was
  installed. These tasks now resolve the package name the same way as the rest
  of the package selection, and SLES deploys proceed as they do on RHEL and
  Debian.

  References: TPA-1558, 62347.

- Fix Postgres SSL certificate selection when services share a node

  When an `etcd`, `haproxy`, `pgd-proxy` or other TLS-enabled service
  shared a host with Patroni and Postgres, TPA could configure Postgres
  and Patroni to use another service's certificate and key instead of
  their own. This was most visible on an M1 cluster with Patroni where
  etcd ran on the database nodes: the replicas were given the etcd
  certificate (`/etc/tpa/etcd/etcd.crt`), which the postgres user cannot
  read, so Postgres failed to start. Setting the certificate paths
  explicitly in `config.yml` worked around the Postgres failure but then
  left the Patroni REST API using the same unreadable etcd certificate.

  The certificate role no longer routes per-service certificate paths
  through the shared `ssl_cert_file`/`ssl_key_file` variables, so each
  service now uses its own certificate regardless of how roles are
  distributed across nodes. The documented `ssl_cert_file` and
  `ssl_key_file` overrides for the Postgres server certificate continue
  to work as before; clusters that do not set them use the default
  Postgres certificate at `/etc/tpa/<cluster_name>.crt`.

  References: TPA-1373, CP57402.

- Fix pem_web_server_name to point to the correct path in the pem.conf file

  A bug was found in the pem.conf file where the pem_web_server_name was pointing to an incorrect path.
  This has been corrected to ensure the right path is referenced where it is needed.
  This fix has been committed by skrzyzok (https://github.com/skrzyzok).

  References: TPA-1559.

- Ignore empty entries in an instance's role list

  A dangling list item (a "- " with nothing after it) in an instance's
  role: list parsed to an empty value and was carried through to the
  generated inventory, where it produced a spurious role_None Ansible
  group. Such empty entries are now dropped, and provision emits a warning
  so a stray "-" left over from hand-editing config.yml is easy to spot.

  References: TPA-1526.

- Fix PEM server privileges on EFM deployment

  This fix ensures that PEM servers are excluded from cluster-replication tasks
  when choosing EFM as the failover manager, which previously caused issues
  with the replication topology and EFM role delegation on deployment process.

  References: TPA-1537.

- Fix PEM agent configuration failure against PEM 10.5

  Configuring a PEM agent against a PEM 10.5 server used to fail because
  TPA passed pemworker options that PEM 10.5 no longer accepts. Two
  invocations were affected:

  `pemworker --register-server` was called with `--cert-path`, which has
  never been a valid option for that subcommand and is now removed
  unconditionally.

  `pemworker --enable-probe` was called with `--pem-user` and
  `--pem-port`, which were silently required by PEM versions before
  10.5 but are rejected by PEM 10.5 and later. TPA now omits these
  arguments when `pem_agent_version` is 10.5.0 or newer, and continues
  to pass them on older PEM versions where they remain necessary.

  References: TPA-1534.

- Synchronize database users to witness nodes during BDR 4 to PGD 5 upgrade

  During a BDR 4 to PGD 5 upgrade, the pgdproxy user and other database
  roles created on data nodes are not propagated to witness nodes. This
  happens because DDL replication does not reach witness nodes once
  node_kind='witness' is set, and the upgrade path does not create the
  roles locally on the witness as a fresh PGD 5 deployment would.

  The upgrade process now parts the witness after the data node upgrade loop
  and rejoins it afterwards to sync the full catalog from the data nodes,
  ensuring the witness has the same database user list as a fresh PGD 5 deployment.

  References: TPA-1142.

- Reject volume definitions placed in cluster_vars

  Volumes are per-instance settings and must be defined under
  `instance_defaults` (as `default_volumes`) or on individual
  instances. When `volumes` or `default_volumes` were set in
  `cluster_vars` they were silently ignored, which on AWS resulted
  in instances being created with the default AMI root volume
  instead of the intended one. TPA now detects this misconfiguration
  and fails early with a message explaining where volumes should be
  defined.

  References: TPA-1492.

- Assert pem_shared is only set on pem-server instances

  Add a deploy-time assertion that fails early if the pem_shared variable
  is defined on an instance that does not have the 'pem-server' role.
  Previously the misconfiguration could pass silently and lead to
  confusing downstream errors.

  References: TPA-1222.

- Fix the default value of `efm_user_is_superuser`

  This fix ensures the default value of `efm_user_is_superuser` is `true` when
  `efm_user_is_superuser` is not present on the configuration file of the cluster.
  This prevents pre-existing clusters from being re-deployed and not being to resolve
  this variable.

  References: TPA-1529.

- Warn when PEM agents are configured without a PEM server

  TPA now checks if the configuration file used to create the cluster
  has a complete PEM role configuration when detected with at least
  one pem-server role applied and at least one pem-agent role applied
  within the config.yml.
  In case the user wants to allow partial PEM configuration, they can set
  the `pem-role-check` task selector on the list of excluded tasks in the
  cluster configuration file, which will bypass the check and let the
  deployment continue even for a broken PEM configuration, this expose to
  potential failure later in the deployment.

  References: TPA-989.

## v23.44.0 (2026-06-10)

### Notable changes

- Ensure EFM database user has minimum required permissions

  On a regular EFM deployment, TPA granted the EFM user with SUPERUSER
  privileges.
  A new variable called 'efm_user_is_superuser' has been introduced, where
  TPA deploys the EFM user as a Postgres SUPERUSER, or as a regular login user
  that is a member of 'efm_role', a role created by TPA with only the specific
  catalog functions and predefined roles (pg_monitor,  pg_read_all_settings,
  pg_read_all_stats) that EFM requires (the variable is set to 'false' by default
  when creating new clusters via `tpaexec configure`, removing this variable from
  the configuration file would consider 'efm_user_is_superuser' as true).

  The variable acts as a switch and can be toggled with a regular deployment, and
  can be used on already deployed clusters to switch the privileges of the EFM user.

  References: TPA-1485.

- Support non-default hugepage sizes

  TPA's hugepages settings previously assumed the architecture's default
  page size (2MB on x86_64), so a configuration that wanted Postgres to
  use 1GB hugepages required the user to set the kernel command line,
  the `vm.nr_hugepages` sysctl, and the `huge_page_size` GUC by hand,
  and the values TPA generated worked against them. TPA now supports a
  `huge_page_size` variable (a Postgres-style memory string such as
  `1GB`). When set, TPA reserves pages of that size on the kernel
  command line with `hugepagesz=`, omits `vm.nr_hugepages` from
  `/etc/sysctl.conf` (which only ever applies to the architecture's
  default-size pool), and sets `huge_page_size` in `postgresql.conf`
  so Postgres draws from the chosen pool. The page count can be
  overridden with a new `nr_hugepages` variable; for backwards
  compatibility, an existing `sysctl_values['vm.nr_hugepages']` is
  still honoured when `nr_hugepages` is not set explicitly. Because
  every reservation is taken out of normal memory at boot,
  `huge_page_size` is usually best set on individual Postgres instances
  rather than cluster-wide.

  References: TPA-1515.

- Replace upgrade_legacy.yml with dedicated upgrade_major_4to5.yml playbook

  The BDR 4→5 major upgrade logic has been extracted from the monolithic
  upgrade_legacy.yml into a dedicated playbook. This simplifies the upgrade
  path by removing all conditional branching, hardcoding harp as the
  failover manager and upgrade_from as version 4. The now-orphaned
  upgrade_legacy.yml files have been removed from PGD-Always-ON and
  Lightweight architectures.

  References: TPA-566.

- Add dedicated upgrade_minor_5.yml playbook for BDR 5.x minor upgrades

  This new playbook handles all BDR 5.x minor upgrades. This uses the relevant
  logic previously embedded in the monolithic upgrade_legacy.yml, making the upgrade
  process easier to maintain. upgrade_legacy.yml should be deprecated and removed
  in the near future after a few others changes.

  References: TPA-567.

- Support Ansible Automation Platform 2.6

  TPA is now tested with AAP 2.6. Existing execution environments are
  compatible with both AAP 2.4 and AAP 2.6 .

  References: TPA-1440, TPA-1439, TPA-1438, TPA-1357.

### Minor changes

- Add environment variable option to the repmgr service unit file

  A new variable called 'repmgr_service_environment' has been added to the repmgr service unit template file for repmgr.
  This variable allows users to specify custom environment variables that will be set for the repmgr service.

  The 'repmgr_service_environment' variable can be defined on the cluster configuration file, as a dictionary where the
  keys are the names of the environment variables and the values are the corresponding values for those variables.

  This feature allows to easily set environment variables that may be required for a specific use case.

  References: TPA-1507, CP56200.

- Add supported cluster_vars overrides for TPA's choice of Python interpreter and packages

  Two new (or newly-effective) cluster_vars now control how TPA uses
  Python on cluster nodes:

  1. `script_python_interpreter` — templates the shebang line of TPA-
     installed Python scripts (for example `/etc/tpa/postgres-monitor`).
     Defaults to `/usr/bin/env {{ python }}`, preserving the previous
     PATH-based behaviour. Users can set it in `cluster_vars` to an
     absolute interpreter path to pin scripts deterministically — useful
     on hosts that have more than one Python installed and where the
     default `env` lookup would find the wrong one.

  2. `python_pkg_prefix` — controls the name prefix TPA uses when
     constructing OS package names (for example `python3-psycopg2`
     versus `python311-psycopg2`). It was already an internal fact, but
     setting it in `cluster_vars` previously had no effect because
     `minimal_setup`'s output overwrote it. It is now passed through to
     `minimal_setup` as a module parameter, so a user-supplied value
     is honoured.

  See `docs/src/python.md` for details, including the recommendation
  to couple the two variables on any host that has more than one
  Python interpreter installed.

  References: TPA-1497.

- Avoid passing empty --team and --owner to pemworker

  When registering a Postgres server with PEM, TPA previously passed
  `--team ""` and `--owner ""` to `pemworker --register-server` if the
  `monitoring_team` or `monitoring_server_owner` variables were not
  set. Earlier PEM versions treated these empty strings as equivalent
  to omitting the option, but PEM 10.5 tightens CLI validation and
  rejects empty strings, causing the registration task to fail. TPA
  now omits these flags entirely when the corresponding variables are
  unset, so server registration succeeds against PEM 10.5 without
  requiring any configuration change.

  References: TPA-1459.

- Document running custom playbooks on AAP

  The AAP user documentation now explains how to add custom playbooks
  to a cluster and run them through AAP, using the `commands/`
  subdirectory convention and AAP's Duplicate template action.

  References: TPA-1357.

- Add support for proxy monitoring during PGD 5 to PGD 6 upgrades

  The `enable_proxy_monitoring=yes` option to `tpaexec upgrade` can
  now be used during upgrades from PGD-Always-ON (PGD 5) to PGD-X
  (PGD 6). Previously it would cause the upgrade to fail immediately
  because the monitor attempted to connect to the Connection Manager
  port on witness nodes, which do not run Connection Manager. Witness
  nodes are now excluded from the list of endpoints the monitor
  targets.

  References: TPA-1488.

- Include missing flags in tpaexec help

  'tpaexec help' was missing some flags that are actually supported.
  This change adds those flags to the help output.

  References: TPA-1472.

- Reject pgaudit on EPAS clusters at the start of deploy

  Including `pgaudit` in `extra_postgres_extensions` on an EPAS
  cluster used to result in a deployment that failed late at
  Postgres startup, because pgaudit is not loadable on EPAS.
  TPA now detects this combination at the start of deploy and
  fails with a message recommending EPAS's built-in audit
  features.

  References: TPA-1513.

- tpaexec reconfigure doesn't add postgres_distributed in BDR 4 to BDR 5 upgrades.

  The 'tpaexec reconfigure' command, when upgrading from BDR 4 to BDR 5, didn't add the
  'postgres_distributed' repository, this would result on a failure when trying to download
  the new BDR 5 packages.
  A fix has been introduced to ensure that the mentioned repository would be included in the
  configuration file.

  References: TPA-1381.

- Support enable_proxy_monitoring during PGD 6 minor upgrades

  The `enable_proxy_monitoring=yes` option to `tpaexec upgrade` now
  works for PGD 6 to PGD 6 minor upgrades, in addition to the major
  upgrade paths where it was already supported. When enabled, TPA
  records Connection Manager downtime on each data node during the
  rolling fence/restart cycle.

  References: TPA-1489.

- Add {stop,start,list}-containers to tpaexec --help

  The already implemented options for managing docker containers in tpaexec
  were featured on the documentation but not on the output of the `tpaexec --help`
  output.
  This change ensures that the `tpaexec --help` command contains a brief summary
  of what these commands do.

  References: TPA-1363.

- Improve restart and service excluded_tasks coverage

  TPA now respects the `restart` and `service` values of `excluded_tasks`
  across all roles that perform service restarts or systemd service
  management, including Barman, beacon-agent, EFM, etcd, harp, Patroni,
  PEM (agent and server), pgbackupapi, PgBouncer, PGD Proxy, Postgres,
  repmgr (restart, switchover, replica final), rsyslog, and OpenVPN.

  Previously, users excluding `restart` or `service` tasks could still
  see unintended restarts in these areas during a deploy. With this
  change, all restart and direct service operations are guarded
  consistently, so excluded_tasks reliably suppresses them.

  References: TPA-1458.

### Bugfixes

- Exclude standby nodes from being promoted to BDR primary candidates

  An issue was found where standby nodes could be selected as BDR primary candidates during deployment,
  which could lead to unintended consequences in some cluster scenarios (e.g. when
  joining BDR node groups via standby nodes).
  This fix ensures that standby nodes are excluded from the list of potential BDR
  primary candidates.

  References: TPA-1281.

- Fix SLES 15 deployments when featuring patroni with EDBPGE and EPAS

  When selecting patroni as the failover manager with the EDBPGE/EPAS postgresql flavour, additional
  modules were lacking to install etcd-related packages, as well as some additional tweaks to make the deployment work correctly.
  This fix ensures that the required packages are installed when deploying on SLES 15 with patroni
  as the failover manager, alongside some minor adjustments.

  References: TPA-1428.

- Fix issue where requesting PEM agent <9.6 would cause deployment to fail

  TPA uses the `pemworker --enable-probe` option to enable EFM probes
  where required. However this option does not exist before PEM 9.6,
  so trying to call it causes an error. This fix adds a version check
  to this task meaning it will be skipped when the agent version is
  <9.6.

  References: TPA-1444.

- Fix pgd-cli tasks being run when pgd-cli was not upgraded

  During a postgres-only upgrade (the default), the tasks that log pgd-cli
  diagnostic output and wait for write leader elections were always executed
  on the first BDR primary, even when pgd-cli had not been upgraded as part
  of that run. This caused the upgrade to fail with "unknown command
  show-groups" because the old pgd-cli binary does not support that
  subcommand. Both tasks are now skipped unless pgdcli or all components are
  included in the upgrade.

  References: TPA-1388.

- Update default AWS AMIs to currently-available images

  The default AWS AMIs that `tpaexec configure` selects for officially
  supported platforms have been updated to currently-available images.
  Previously several AMIs (notably Ubuntu 22.04, Ubuntu 24.04, RHEL 8.10
  and SLES 15 SP7) had been deregistered by their vendors, causing
  `tpaexec provision` to fail for new clusters on those platforms. RHEL 9
  and Rocky 9 also move from minor version 9.5 to 9.7, since 9.5 is no
  longer the current minor and updated 9.5 AMIs are not being published.

  References: TPA-1421.

- Derive bdr_version_num automatically from installed BDR/PGD packages

  TPA uses bdr_version_num to make precise decisions about CAMO
  configuration. Previously this value was obtained only by querying
  the running database, so on an initial deploy (when Postgres is not
  yet running) parts of the CAMO configuration could not be rendered
  correctly, and users had to set bdr_version_num manually in
  config.yml as a workaround. TPA now derives bdr_version_num from
  the version of the installed BDR or PGD package on each node, so no
  manual setting is required. A value set in config.yml continues to
  take precedence, and once the database is running the precise value
  reported by bdr.bdr_version_num() remains authoritative.

  References: TPA-896.

- Stabilise post-upgrade health check for PGD 6 minor upgrades

  After the last rolling restart of a PGD 6 minor upgrade, BDR
  replication slots can briefly remain inactive while they
  re-handshake with the just-updated node. The post-upgrade
  `pgd cluster show --health` check could fire during that window
  and report a spurious "Replication Slots Critical" failure.
  TPA now polls `bdr.group_replslots_details` for up to two minutes
  waiting for all slots to become active before running the strict
  health check. If the window is exhausted, the health check runs
  anyway so genuine problems are still reported.

  References: TPA-1490.

- Fix custom rc-local service creation

  TPA creates a custom systemd service file to ensure rc-local script is running on startup
  on distributions that don't support it out of the box.
  This fix changes the location of said service file to comply with conventions and avoid failures
  with missing parent folder that could happen with previous chosen path.
  This fix also ensure that this service file creation task is only applied when it is actually needed.

  References: TPA-1446.

- Normalise Postgres Extended to 'pgextended' & 'edbpge' based on architecture

  A fix has been introduced to normalise Postgres Extended flavours based on architecture.
  When choosing any Postgres Extended variant via 'tpaexec configure' (--pgextended, --edbpge, --edb-postgres-extended, or --postgres-flavour pgextended/edbpge),
  BDR-Always-ON or older architectures now normalises to 'pgextended', whereas newer architectures normalise to 'edbpge'.
  Trying to deploy a 'pgextended' flavour cluster on an incompatible architecture will result in an error, preventing misconfiguration.

  References: TPA-1484.

- Fix read_listen_port being added to config for BDR versions below 5.5

  tpaexec configure added read_listen_port to default_pgd_proxy_options
  even for older BDR versions. That's mostly because the version parser couldn't
  handle embedded wildcards very well. Also add a deploy-time assertion to
  catch missing read_listen_port when upgrading to PGD 5.5 or later.

  References: TPA-1454.

- Reject invalid cluster names at configure time

  Previously, `tpaexec configure` accepted cluster names that contained
  characters such as periods (for example, when the cluster directory
  name embedded a version string like `v1.1.0-rc.1`). The configuration
  was written successfully, but a later `tpaexec provision` then failed
  with a fatal assertion because the cluster name did not match the
  required pattern `^[_a-zA-Z0-9-]+$`. `tpaexec configure` now applies
  the same check up front and rejects invalid names before any cluster
  directory is created, so the problem is reported immediately rather
  than several steps later.

  References: TPA-1495.

- Use systemctl in upgrade playbooks instead of pgrep

  Major and minor PGD upgrade playbooks used `pgrep` to decide whether
  harp-proxy or harp-manager was still running on a node. On hosts where
  procps was not installed, two of those checks silently misread "binary
  missing" as "process not running": the BDR 4→5 upgrade then skipped
  `harpctl unmanage cluster` before stopping harp-manager, and the PGD 5
  minor upgrade ran the wrong proxy health check.

  The checks now use `systemctl is-active --quiet`, which works on every
  distro TPA supports and reflects the authoritative service state. The
  `Check pgrep is installed where needed` play in the 3→5 upgrade
  playbooks has been removed, as it is no longer required.

  References: TPA-1455.

- Omit pgaudit from CIS compliance on EPAS clusters

  Previously, `tpaexec configure --compliance cis` unconditionally
  added `pgaudit` to `extra_postgres_extensions`. This caused
  startup failures on EPAS, which has built-in audit logging, so
  `pgaudit` is now omitted on EPAS clusters.

  References: TPA-1505.

- Fail deploy when pgbouncer and pgd-proxy share a listen port

  When an instance had both `pgbouncer` and `pgd-proxy` in its role list
  and both services were configured to listen on the same port (the
  default, 6432, on each), only one could bind. pgBouncer typically won
  the race and pgd-proxy was left in a failed state, but TPA's deploy
  returned success. The misconfiguration only became visible during the
  first upgrade, as a `FATAL: SSL required` error from the
  TLS-protection test connecting to pgBouncer instead of pgd-proxy.

  TPA now rejects this configuration at deploy time with a clear
  message naming the affected host and the two variables involved
  (`pgbouncer_port` and `pgd_proxy_options.listen_port`). Users who
  co-host pgbouncer and pgd-proxy must set one of them to a non-default
  value in `config.yml` so the two listeners don't collide.

  References: TPA-787.

- Install pgd-cli on pgd-proxy nodes during 4to5 upgrade

  The BDR-Always-ON to PGD-Always-ON upgrade adds the pgd-proxy role
  to former harp-proxy nodes, but pgd-cli was never installed on
  those nodes during the upgrade. The post-upgrade diagnostic then
  failed with "No such file or directory".

  The pgdcli-upgrade plays now also target pgd-proxy hosts, so
  pgd-cli is in place when the diagnostic runs.

  References: TPA-1353.

- Fix automatic witness node addition for PGD-X clusters with even data nodes

  When configuring a PGD-X cluster with an even number of
  `--data-nodes-per-location`, `tpaexec configure` now correctly adds a
  witness node to each location. This ensures Raft consensus can be
  established without requiring the user to explicitly pass
  `--add-witness-node-per-location`. The behaviour is now consistent with
  the PGD-Always-ON architecture and the documented behaviour for PGD-X.
  `tpaexec configure` now also rejects `--data-nodes-per-location` values
  below 2, which previously produced an invalid cluster with no data nodes.

  References: TPA-1464, CP59694.

- Support upgrade of components in PGD-X architecture

  In the upgrade playbook for PGD-X, additional steps that ensure the upgrade of selected components
  (PgBouncer, pg-backup-api, Barman, PEM server) via tpaexec (`tpaexec upgrade (...) --components=<component>`)
  have been included, so individual components can be upgraded without the need to upgrade the entire cluster.
  This upgrade process is included as a standalone feature for components upgrade, as well as minor PGD-X upgrades
  and major upgrades to PGD-X architecture.

  References: TPA-1504.

- Include correct mod_wsgi module for PEM server version +10.4.0

  This change ensures that the correct mod_wsgi module is included for PEM server
  versions 10.4.0 and higher, guaranteeing compatibility and proper functionality
  for older PEM server versions as well.

  References: TPA-1451.

- Include additional modules to deploy EPAS in SLES 15

  When deploying a SLES 15 cluster, PackageHub registration is now performed
  as part of the initial system registration for both EPAS and PEM installations.
  Additionally, two new modules (sle-module-desktop-applications and
  sle-module-development-tools) are now enabled for EPAS deployments in order
  to install dependencies such as libclang13.

  References: TPA-1429.

- Auto-create the switch2cm.yml link on older cluster directories

  `tpaexec switch2cm` failed with "the playbook: commands/switch2cm.yml
  could not be found" on clusters that were originally configured with
  a TPA release predating the `switch2cm` command, because the cluster
  directory had no link to `architectures/PGD-Always-ON/commands/switch2cm.yml`.

  `tpaexec switch2cm` now calls `tpaexec relink` automatically when the
  link is missing, matching the behaviour `tpaexec upgrade` already had
  for its own command link.

  References: TPA-1371.

- Fix HARP manager symlink creation failing on nodes 2+ during upgrade

  During a rolling upgrade to edbpge, the task that creates a symlink at
  /var/run/postgresql/.s.PGSQL.<port> for HARP manager to connect to the
  database would fail on all nodes after the first with "refusing to convert
  from file to symlink". The destination path could hold a real socket file
  left behind by the pre-upgrade postgres (either from a flavour migration
  or from an unclean stop). Adding force: true to the symlink task in all
  affected upgrade playbooks ensures the symlink is created correctly
  regardless of the prior state of that path.

  References: TPA-829.

- Support --bdr-package-version on reconfigure

  tpaexec reconfigure now accepts --bdr-package-version on BDR-Always-ON,
  PGD-Always-ON, PGD-X, and PGD-S clusters, recording the value in
  config.yml and applying any version-gated configuration options the
  chosen version requires. Currently the only such option is
  read_listen_port in default_pgd_proxy_options for PGD 5.5+, matching
  what tpaexec configure has been doing since TPA-1454. The new logic
  also runs as a require() of the BDR-Always-ON → PGD-Always-ON and
  PGD-Always-ON → PGD-X architecture changes, so those upgrade paths
  pick up the version-gated options when no --bdr-package-version is
  supplied.

  References: TPA-1476.

- Introduce retry logic between BDR replication slots when upgrading

  When upgrading the postgresql package version in a BDR cluster, replication slots may take a few seconds to reconnect,
  and the upgrade process can have an exit error due to not allocating enough time to the recovery process.
  The fix adds retry logic to the health check on the upgrade process to allow time for the slots to recover and avoid
  timing-related failures.

  References: TPA-1460, TPA-1471.

- Support enable_proxy_monitoring for PGD 5 minor upgrades

  The enable_proxy_monitoring option now works during PGD 5 minor version
  upgrades in PGD-Always-ON clusters. Previously, proxy monitoring was only
  supported during BDR 4 to PGD 5 major upgrades. When enabled, the proxy
  monitor tracks connection availability through pgd-proxy endpoints
  throughout the upgrade process and reports any interruptions.

  References: TPA-669.

- Report a clear error when --location-names doesn't match the architecture's requirement

  Previously, supplying `--location-names` with the wrong number of names
  (for example, a single location for a `BDR-Always-ON` cluster using the
  `bronze` layout, which requires two) caused `tpaexec configure` to abort
  with an unhandled Python traceback. `tpaexec configure` now compares the
  supplied location names against the number of locations the chosen
  architecture and layout actually need, and reports a clear error if they
  differ. The change applies to the `M1`, `BDR-Always-ON` and
  `PGD-Always-ON` architectures.

  References: TPA-1465.

- Fix PGD-X demanding too many hostnames in --hostnames-from

  Configuring a PGD-X cluster with --hostnames-from used to fail with
  "found only N/16 names matching …" whenever the supplied file held
  fewer than 16 names, even when the cluster only needed a handful.
  The underlying PGD-X architecture now computes the real number of
  instances it will build (data + witness + barman nodes per location,
  plus an optional witness-only location and a pemserver if requested),
  so --hostnames-from accepts a correctly-sized file and no longer
  requires padding it out to 16 entries.

  References: TPA-1426, TPA-1115.

- Remove deprecated `--cohost-proxies` & `--add-proxy-nodes-per-location` configure flags for PGD-X

  The flags --cohost-proxies & --add-proxy-nodes-per-location flags in PGD-X have now
  been removed and will no longer be a valid option in `tpaexec configure` for PGD-X architecture.
  In PGD6 all proxies are cohosted, making both options obsolete.

  References: TPA-1372.

- Fix CAMO configuration incorrectly added to config.yml

  When configuring a PGD-X cluster with --data-nodes-per-location 2 without
  explicitly enabling CAMO via --enable-camo, the generated config.yml would
  incorrectly include CAMO commit scopes and partner assignments.
  This resulted in unexpected CAMO configuration being applied to clusters
  that did not request it.
  CAMO configuration is now only generated when --enable-camo is explicitly
  passed to tpaexec configure.

  References: TPA-1461, CP59694.

- Fix PGD 5/6 minor and 5-to-6 major upgrades occasionally leaving nodes fenced

  During a node-by-node upgrade, the "Wait for write leader elections to
  complete" task could time out because nodes that had been fenced earlier in
  the loop were never unfenced. The unfence step calls bdr.alter_node_option()
  via a helper that skips the SQL call when its cached view of bdr.node_config
  already shows the desired value. After fence.yml ran the matching SQL the
  cache was not consistently refreshed before unfence checked it, so the
  unfence was wrongly skipped and the node was left with route_fence = true.
  Two changes address this: the existing "Wait for bdr nodes to reach
  consensus" task now runs immediately before unfence (rather than after) so
  that the node has rejoined Raft, and a new postgres/facts refresh runs
  between that wait and the unfence so the helper sees the post-fence value.

  References: TPA-1321.

- Improve error output for `--primary-location` in `tpaexec configure`

  An error in the argument parsing logic between the `--primary-location` and the
  `--location-names` arguments when the primary location is not found in the list
  of locations caused a built-in Python error to be thrown, which could be
  misleading to users, as it is not a TPA-related error.
  This fix properly handles the mismatch between the provided
  primary location and the list of known locations, avoiding confusing error messages.

  References: TPA-1231.

- Fix tpaexec configure crash when --overrides-from is supplied

  Running `tpaexec configure` with `--overrides-from <file>` aborted
  with "An error was encountered during execution of tpaexec configure:
  name 'reduce' is not defined" and no cluster directory was produced.
  `tpaexec configure --overrides-from` now completes successfully and
  the values from the supplied YAML file are merged into the generated
  cluster configuration as documented.

  References: TPA-1462.

- Make switch2cm work when ansible_user is not root

  Three plays in the PGD-Always-ON switch2cm command did not declare
  become at the play level, so the command only worked when
  ansible_user was root. With a non-root ansible_user it failed with
  "Permission denied" on /pgdata/data/conf.d.

  Those plays now explicitly become root, matching the pattern used
  elsewhere in PGD-Always-ON. Per-task become overrides for SQL
  queries that run as the postgres user are unaffected.

  References: TPA-1473.

- Configure max_active_replication_origins for PostgreSQL 18+ PGD clusters

  TPA now sets the max_active_replication_origins parameter for PGD clusters
  on PostgreSQL 18 and above, using "3 * number_of_nodes + 3" — a
  safety-margin formula above the "3 origins per peer node" minimum
  recommended by the EDB PGD documentation. This prevents PGD node join
  failures caused by the default value being too low for multi-node clusters.

  References: TPA-1467.

- Set path_prefix per backup server in barman configuration

  Barman's path_prefix was previously set only as a global value in
  barman.conf, using the postgres binary directory of the barman host
  itself. This caused incorrect behaviour in mixed-version scenarios
  (during rolling upgrades, or when the barman host runs a different
  PostgreSQL major version than the nodes it backs up).

  path_prefix is now also written per backup server in
  /etc/barman.d/<backup>.conf, resolving from the backed-up node's
  own postgres_bin_dir. This ensures barman uses the correct client
  binaries for each node it backs up. The global path_prefix in
  barman.conf is unchanged and continues to serve as the default for
  same-version scenarios.

  When the backed-up node's PostgreSQL version differs from the
  barman host's, the matching client packages are now installed on
  the barman host automatically so the per-server path_prefix
  resolves to real binaries. The barman host must have repository
  access for the additional PostgreSQL version (typically the case
  with EDB enterprise repositories).

  An explicit per-instance override is also available by setting
  barman_path_prefix in a node's vars in config.yml.

  References: TPA-1008.

## v23.43.0 (2025-03-18)

### Minor changes

- Improve ssh configuration, supporting jump host

  TPA now fully populates its generated ssh_config with all the options
  needed by ansible, and ansible uses the config instead of adding options to
  the command line.

  The configuration can now include a jump host, which will therefore be
  automatically used when deploying.

  References: TPA-934.

- Add support for SLES 15 SP7 across all platforms

  TPA now supports SLES 15 SP7, upgrading from SP6. This support extends
  to all platforms, including bare-metal, AWS, and Docker. TPA can now
  be used as a deployment node on SLES 15 SP7 and can also provision and
  manage target nodes running this Service Pack. The update includes new
  AMI images, Docker base images, and validated package builds.

  References: TPA-1418.

- Forbid pgextended flavour with PGD 4 or later

  Deploy now fails with a clear error if postgres_flavour is set to
  pgextended with bdr_version 4 or later. The pgextended flavour is
  only supported with BDR 3. Use edbpge instead for PGD 4 and newer.

  References: TPA-1113.

- Add task selector to skip cluster SSH key installation in authorized_keys

  Added a new task selector 'ssh-cluster-key-config' that allows skipping
  the 'Ensure authorized_keys allows admin access' task during deployment.
  This is useful in environments where the authorized_keys file is managed
  externally or is read-only (e.g. Oracle Cloud Infrastructure).

  References: TPA-1194.

- Update EFM-dependency OpenJDK in RHEL, Debian and Ubuntu

  This change ensures that EFM uses the latest available version of OpenJDK
  in the supported distributions:
  * RHEL 8 and 9, from version 11 to 21.
  * Debian 11, from version 11 to 17.
  * Ubuntu 22.04 and 24.04, from version 11 to 21.
  as part of being able to receive all up-to-date software dependencies from public
  repositories.

  References: TPA-1370.

- Standardize `pemworker` argument ordering for PEM 10.4

  Refactored `pemworker` command-line usage to place subcommands
  (e.g., `--enable-probe`) as the first argument. This update addresses
  changes in the PEM 10.4 CLI, which no longer supports
  arbitrary argument positioning, ensuring that TPA continues to
  successfully configure and manage PEM agents.

  References: TPA-1425.

- Docker platform compatibility with recent Docker versions

  Recent versions of Docker no longer populate the top-level
  NetworkSettings.IPAddress field when inspecting containers - the IP is now
  only available within NetworkSettings.Networks[<name>].IPAddress. This
  caused container provisioning to fail when TPA attempted to determine the
  IP of containers. TPA now checks the top-level field for compatibility with
  older Docker versions, falls back to the configured docker_networks entry
  if defined, and otherwise uses the first available network IP.

  References: TPA-1395.

- Support `--keep-compression` in `barman-wal-restore`

  Replaced the deprecated `-z` flag with `--keep-compression` in the Barman
  `restore_command` for installations using Barman 3.12+. TPA implements a
  conditional fallback to the deprecated flag for legacy versions,
  maintaining backward compatibility while adopting modern CLI standards
  based on the detected or specified Barman version.

  References: TPA-1185.

- Update OpenJDK version used in EFM SLES 15 deployments

  The OpenJDK version used in EFM for SLES 15 deployments has been updated
  to a newer version (from version 11 to 21).
  The reason behind is to ensure the availability of an OpenJDK version in
  the SLES 15 repositories used on the docker images.

  References: TPA-1356.

- Create TPA rc-local service on systems without rc-local

  A change has been introduced to support distributions that do not have
  rc-local by default. The change includes creating a custom TPA rc-local
  service and ensuring that it is enabled on the system's boot.
  This allows TPA to run /etc/tpa/rc.local at startup, providing a
  consistent way to execute TPA startup tasks across different
  distributions.

  References: TPA-1361, TPA-1405.

### Bugfixes

- Retry efm's health check after an upgrade

  In a busy system, the cluster can take a bit longer to recover making just
  a single health check insufficient. This change introduces a retry mechanism
  for efm's health check after an upgrade to give the cluster more time before
  deciding that the upgrade has failed.

  References: TPA-1268.

- Fix PEM version pinning issues on Debian/Ubuntu

  Resolved a dependency conflict on Debian/Ubuntu systems that occurred
  when pinning the PEM version. TPA now correctly pins both `edb-pem-cli`
  and `edb-pem-agent` dependencies to the same version, preventing the
  package manager from rejecting the installation due to mismatched
  version requirements.

  References: TPA-1178.

- Fix EFM switchover failures on busy systems with standby lag

  Fixed an issue where EFM switchover operations could fail during upgrades
  or maintenance operations on busy systems when the standby server was
  lagging behind the primary.

  Previously, TPA's pre-switchover health checks would immediately fail if
  standby nodes were not fully synchronised with the primary, causing upgrade
  procedures to abort even when the nodes would catch up within seconds.

  TPA now implements a wait-and-retry mechanism in the EFM health check that
  monitors cluster status and waits for all nodes to synchronise before
  allowing the switchover to proceed. This ensures switchover operations only
  begin when the cluster is in a safe state for promotion.

  This resolves spurious failures on distributed systems where temporary
  replication lag exists during upgrade workflows on production systems with
  active workloads.

  References: TPA-1315.

- AWS provisioning now validates that specified security groups exist

  When provisioning AWS clusters with ec2_groups configured in config.yml,
  TPA now explicitly validates that the specified security groups actually
  exist. Previously, if a non-existent security group was specified (for
  example, due to a typo in the group name), provisioning would continue
  silently and EC2 instances would be created using the VPC's default
  security group instead. This could result in instances having incorrect
  or unexpected network access rules without the user realizing it.

  Provisioning now fails immediately with a clear error message indicating
  which region has the problem, what filters were used, and guidance on
  how to fix the issue. This prevents security misconfigurations and makes
  troubleshooting easier.

  Additionally, TPA now provides explicit validation with actionable error
  messages when creating optional AWS resources such as Internet Gateways,
  Route Tables, and Elastic IP associations, improving error visibility
  during provisioning.

  References: TPA-183.

## 23.42.0 (2026-02-24)

### Notable changes

- Support running TPA on RHEL 10

  The TPA controller can now be a system running RHEL 10 or an equivalent
  OS (Rocky Linux, AlmaLinux, or Oracle Linux 10). On these systems, the
  system python packages (python 3.12) can be used.

  References: TPA-1324.

- Experimental deployment to RHEL10 nodes

  TPA can now deploy to nodes running RHEL10 or distributions based on RHEL10
  (Rocky Linux, AlmaLinux, or Oracle Linux). Suitable docker images or ec2 AMIs
  are selected if the docker or aws platforms are being used.

  This feature is considered experimental because deployment depends on the
  availability of the various packages for RHEL10, so not all architectures or
  software options will work until packages are uploaded to upstream
  repositories.

  References: TPA-1323.

- Add privilege_escalation_command configuration variable for alternative privilege escalation commands

  Introduced a new cluster_vars variable `privilege_escalation_command` that allows
  users to configure which privilege escalation command managed applications use for
  cluster operations at runtime.

  The default value is `"sudo"`, which maintains the current behaviour where TPA
  automatically installs the sudo package if not present and configures sudoers
  files for various components (Postgres user, EFM user, failover managers).

  Users can now specify an alternative privilege escalation command by setting
  `privilege_escalation_command`.

  When using an alternative privilege escalation command (anything other than "sudo"),
  TPA will:
  - Skip sudo package installation
  - Skip sudoers configuration for the Postgres user
  - Skip sudoers configuration for the EFM user
  - Use the configured command for all failover manager operations (repmgr, HARP, EFM)

  This feature is useful for environments that:
  - Use alternative privilege escalation commands
  - Require manual management of sudo configuration
  - Have strict policies around privilege escalation commands

  **Important:** When using alternative privilege escalation commands, users must ensure:
  1. The chosen command is pre-installed and configured on all target systems
  2. The command allows the postgres user to run systemctl commands for service management
  3. The command allows the EFM user to run efm_db_functions (if using EFM)
  4. Ansible's become mechanism is properly configured (via ansible_become_method)

  **Component-specific changes:**

  - **Postgres user sudoers**: When using alternative commands, TPA skips configuring
    sudoers for the postgres system user. Users must configure privilege escalation for
    service management commands.

  - **EFM sudoers**: When using alternative commands, TPA skips configuring sudoers
    for the EFM user. Users must configure privilege escalation to allow the EFM user to
    run efm_db_functions as the postgres user.

  - **Failover managers**: repmgr and EFM now use the configured privilege escalation
    command for service management commands instead of hardcoding sudo.

  - **Barman SELinux**: Barman SELinux configuration tasks now use Ansible's become
    mechanism instead of explicit sudo commands, respecting the configured privilege
    escalation command.

  Refer to the documentation in ansible-and-sudo.md and configure-cluster.md for
  detailed usage examples and configuration guidelines.

  References: TPA-1334, TPA-1336, TPA-1337, TPA-1338, TPA-1084.

- Prevent concurrent installation of multiple EFM versions

  Updated `tpaexec` to prevent the installation of multiple EFM versions,
  resolving service startup conflicts. The version check now correctly
  detects the `upgrade_in_progress` state, allowing `tpaexec upgrade
  --components=efm` to replace the existing version while continuing to
  block accidental multi-version installations during normal deployment
  operations.

  References: TPA-1044, CP48997.

### Minor changes

- Reject unsupported Postgres 13 for PGD 6 clusters

  Updated `tpaexec configure` to explicitly reject configurations combining
  Postgres 13 with PGD 6. As Postgres 13 is not supported by PGD 6, this
  check prevents users from proceeding with incompatible setups that would
  otherwise fail later during the deployment phase.

  References: TPA-1332.

- Remove unused monitoring-server role

  The monitoring-server role was previously used to set up a centralised
  monitoring server for clusters, but this functionality is no longer used
  or supported. This change removes all references to the monitoring-server
  role from the codebase, including:

  - Removal of monitoring-server role from group creation in roles/init
  - Removal of the task that sets the monitoring_server variable
  - Removal of monitoring-server from test fixtures

  This cleanup removes dead code and prevents confusion about supported
  roles in TPA deployments.

  References: TPA-714.

- Remove documented dependency on patch

  As TPA no longer requires the patch utility, remove mention of it from the
  installation instructions, and remove unreachable code which called it.

  References: TPA-1358.

- Separate requirements files for RH8

  TPA now uses separate requirements files when installing python
  packages, depending on whether it is running on RH8. In addition,
  it checks at deploy-time that the ansible version in use is <=2.16
  if any of the instances in the cluster is running RH8.

  This will enable TPA to continue to support deployments to RH8
  while using the latest version of ansible-core for other
  distributions.

  References: TPA-931.

- Default to "enterprise" repository for PGD-S architecture

  A cluster configured to use the PGD-S architecture now defaults to
  the "enterprise" repository not the "postgres_distributed" repository.
  Thus the default repositories now match the required subscription levels.

  References: TPA-1333.

- Remove mandatory EDB token check for local-only deployments

  Resolved an issue where `tpaexec deploy` incorrectly required an
  EDB_SUBSCRIPTION_TOKEN even when the `--use-local-repo-only` option was
  enabled. TPA now bypasses this validation when deploying from local
  repositories, provided that all necessary packages are available locally.
  Note that a token is still required to initially download packages and
  populate the local repository.

  References: TPA-488.

- Improve and document handling of log destination and log directory

  By default, TPA configures Postgres to log to `syslog`. The log
  location for `rsyslog` can be set with `postgres_log_file`. If the
  user selects a destination other than `syslog`, TPA will enable the
  Postgres logging collector configure it to log to
  `postgres_log_file` Previously this behavior was only implemented if
  the user selected `stderr`. Now it will work for any setting other
  than syslog, including `jsonlog` and `csvlog`.

  This change adds a new cluster variable
  `postgres_log_directory_mode` which can be used to set the directory
  permissions. It also adds new documentation for all logging-related
  cluster variables. Logrotate will also be configured to target the
  log file regardless of how logging is collected.

  References: TPA-1258, TPA-1110.

### Bugfixes

- Ensure tpaexec deploy propagates extra variables to provisioning

  Fixed a crash that occurred when running tpaexec deploy with external
  variable files (e.g., tpaexec deploy --extra-vars "@./vars.yml").
  Previously, the internal provisioning step triggered by the deploy
  command did not inherit these extra variables, causing the execution
  to fail.
  This fix ensures that all specified variables are correctly passed to
  tpaexec provision before the deployment begins.

  References: TPA-1362, CP56864.

- Corrected Patroni ignore_slots data structure to prevent DCS parsing errors

  Previously, the ignore_slots parameter was generated as a dictionary
  instead of the required list format. This caused an AttributeError during
  DCS parsing, which not only prevented the ignore_slots configuration
  from taking effect but also blocked the application of subsequent
  dynamic and static configuration updates.
  This change ensures that ignore_slots is correctly formatted as a list
  of dictionaries, resolving the parsing error and ensuring all configuration
  changes are applied successfully.

  References: TPA-1241.

- Added validation to catch missing etcd roles

  When deploying a BDR 4 cluster with HARP using `harp_consensus_protocol: etcd`,
  if no instances have the etcd role defined, deployment would fail late with
  cryptic and obscure errors about missing etcd endpoints. Debugging such issues
  is expensive but this validation now catches the issue early and provides some
  clues to the user about what went wrong.

  References: TPA-933, CP46041.

- Fix PGD-X deployment failing when selecting a commit scope

  PGD-X by default creates a series of immutable commit scopes,
  which interferes with the current workflow in place.
  This commit avoids the attempt of deleting these commit scopes
  for PGD-X when adding commit scopes not defined previously in
  the configuration file (e.g. CAMO).

  References: TPA-1259.

- Bypass "Record PEM server credentials" task during shared PEM deployment

  Previously, when deploying a shared PEM server, the task "Record PEM server credentials"
  would fail because it required the 'postgres_password' attribute. This attribute is
  only defined when a node with the 'postgres' role is deployed alongside the shared
  PEM node.

  This caused failures in specific scenarios, such as deploying an independent Barman
  node with shared PEM where no 'postgres' role exists, leading to a missing attribute
  error. The fix skips this task when shared PEM is in use, as the 'postgres_password'
  is instead derived from the 'EDB_PEM_CREDENTIALS_FILE' in a subsequent step.

  References: TPA-1392.

- Prevent duplicate `bdr_node_groups` in PGD-X configuration

  Resolved an issue where specifying Connection Manager port options during
  `tpaexec configure` for PGD-X clusters resulted in duplicate
  `bdr_node_groups` entries in `config.yml`. The configuration logic now
  correctly handles these options to ensure a clean and valid cluster
  definition.

  References: TPA-1331.

- tpaexec download-packages has refresh repository metadata option

  In order to ensure a way of covering upgrades in an air-gapped environment, a
  new option has been included on the `tpaexec download-packages` command
  (`--refresh-repository`, requires Docker & its corresponding Docker image to work).
  Prior to this commit, we relied on the user to have the commands required to manually
  recreate the local repository, depending on its cluster and OS.
  This fix ensures a way of having an automated way of upgrading the repository with
  `tpaexec upgrade` once the packages are being placed and the new version of said
  packages is selected on the configuration file.
  It also includes documentation covering the steps that need to be taken, given the
  different air-gapped conditions that can be found, and minor fixes that were
  discovered related to the DNF repository in an air-gapped scenario.

  References: TPA-1176, TPA-1186, TPA-1187, TPA-1220, TPA-1272.

- Fix barman_role privilege grants for BDR clusters

  In BDR clusters, privileges required by barman were incorrectly granted
  to the BDR database instead of the `postgres` database, which is where
  barman actually connects. This caused the "no access to backup functions:
  FAILED" error after upgrading to TPA 23.40.

  After deploying this fix, the grants are correctly applied to the
  `postgres` database. Existing affected clusters can be fixed by
  re-running `tpaexec deploy`.

  References: TPA-1218, CP54698.

- Fix KeyError on etcd_protocol whilst upgrading Patroni

  This is a race condition when the first etcd node tried to build endpoints
  for all etcd nodes using pyformat_hostvars, it looked for etcd_protocol in
  each host's hostvars, however, only the current host had set this fact
  during an upgrade. This caused a KeyError when accessing other hosts.

  References: TPA-1312.

- Standardize PGD-X port flags in `tpaexec configure`

  Updated `tpaexec configure` to remove `--proxy-listen-port` and
  `--proxy-read-only-port` as valid options for PGD-X. Documentation was
  adjusted to reflect these removals and to add coverage for the supported
  `--read-write-port` and `--read-only-port` flags, ensuring alignment
  between the CLI and the manual.

  References: TPA-1364, CP57408.

- Validate that instance roles list doesn't contain empty entries

  Fix a bug whereby either adding an empty entry or forgetting to remove
  the dash when manually editing the instance's roles list in `config.yml`
  would result in a failed deployment. An empty entry in the instance roles
  list is invalid and should be caught early in the deployment process.
  This adds a task that validate the content of the role list for each nodes
  as soon as possible during deployment.

  References: TPA-932, CP46041.

- Fix undefined Patroni SSL facts during upgrade and test phases

  SSL-related facts set during deployment were not persisted across playbook
  runs, causing errors such as `'patroni_ssl_ca_file' is undefined` when
  running `upgrade` or `test` against a Patroni cluster with SSL enabled.

  These facts are now set by a dedicated `patroni/facts` role included at
  the relevant points in the upgrade playbook and test tasks, ensuring they
  are always available regardless of which phase is being executed.

  References: TPA-1269.

- Allow Docker instance IP addresses to be set using `--hostnames-from`

  Previous versions of TPA automatically generate `ip_address` even if it is supplied in a hostnames file.
  This fix means TPA will only generate an IP address at configure time if one has not been specified already.
  Note that TPA will not automatically select a cluster network that contains the provided IP addresses,
  so the `--network` option should be used to specify a matching CIDR.

  References: TPA-407.

- Fix downloader to ensure pgd-proxy and pgdcli package version matches  bdr_package_version when only bdr_package_version is set

  Selecting a 'bdr_package_version' on an air-gapped environment, downloads
  the selected version for BDR, but not for PGD CLI and PGD Proxy, which
  later results on an error in 'tpaexec deploy', since there's a package
  mismatch.
  This is not the case for non air-gapped environments, where choosing a
  specific version of 'bdr_package_version' will also select the according
  versions for PGD CLI and PGD Proxy.
  This fix ensures that when executing 'tpaexec download-packages', we first
  check if 'pgd_proxy_package_version' or 'pgdcli_package_version' are
  defined, and if not, we will reuse the 'bdr_package_version' variable
  to download the same version specified, since BDR package mismatching can
  lead to critical issues in a production environment.

  References: TPA-1223.

- Fix `--edb-repositories` in `tpaexec configure` command to correctly handle PGDG repositories

  Using the `--edb-repositories` option in `tpaexec configure`,
  makes the code responsible for defining the `{apt,yum,suse}_repository_list`
  variables to be wrongfully skipped. This generates incorrect configurations with
  both EDB and PGDG repositories defined, generating conflicts in packages
  resolution.
  A fix has been introduced to ensure the correct configuration is generated in
  every situations.

  References: TPA-1246.

- Add `--enable-camo` support for PGD-X in `tpaexec configure`

  Introduced the `--enable-camo` flag for PGD-X architectures within
  `tpaexec configure`. This update enables Commit At Most Once (CAMO)
  support for the cluster, including automated compatibility checks and the
  necessary configuration adjustments required for a successful deployment.

  References: TPA-1232.

- Fix package conflicts during PGD upgrade on RHEL-based systems

  Resolved a dependency resolution (depsolve) issue encountered when
  upgrading from PGD 5 to PGD 6 on RHEL-based operating systems. The
  upgrade process now conditionally utilizes the `allowerasing` option,
  permitting the necessary replacement of conflicting PGD 5 packages
  during dry run check before upgrade to ensure a successful transition
  to PGD 6.

  References: TPA-1317.

- Fix for 'basic' authentication in 'etcd_authentication_mode'

  When selecting 'basic' authentication for 'etcd_authentication_mode', the execution of the deployment
  would fail on the task that grants permissions to the 'patroni' role in etcd, responsible for making
  calls to the etcd cluster.
  This was due to a fact variable not being properly defined in the scope of the task, causing the
  task's condition to fail and thus the permission not being granted.
  The fix involved ensuring that the fact variable is correctly set and accessible, allowing the
  permission granting task to execute as intended when 'basic' authentication is selected.

  References: TPA-1266.

- Remove 'file' as a dependency for Barman

  Barman is requiring 'file' as a dependency now, and hence, it's installed by
  the package manager. There's no need to track it as a separate dependency any more.

  References: TPA-1245.

- Support running tests when ansible_user is not root

  "tpaexec tests" runs database queries which must be run either as root or
  as the correct user in order to be able to read SSL certificates. These
  tests were previously run without specifying a user, and therefore failed
  if the user was not root. They now run with the "become_user" attribute and
  run as the postgres or pgd_proxy user according to the node type.

  References: TPA-589.

- Fix Barman deployment failures when using version pinning

  Resolved a dependency conflict on Debian/Ubuntu systems that occurred
  when pinning the Barman version via `barman_package_version`. TPA now
  correctly pins both `barman-cli` and its `python3-barman` dependency to
  the same version, preventing the package manager from rejecting the
  installation due to mismatched version requirements.

  References: TPA-1314.

- Ignore PEM server instances in slot default calculations

  Modified the logic for `num_postgres_instances` to ignore instances
  dedicated to the PEM server backend. Since this variable determines
  default values for `max_replication_slots`, excluding PEM nodes
  prevents over-allocation.

  IMPORTANT: Deployments on clusters with a PEM server will trigger a
  restart on the next deploy if `max_replication_slots` is not explicitly defined in
  `config.yml`, as TPA will apply the updated calculation results. To avoid
  downtime, verify and define the current value in your `cluster_vars`.

  References: TPA-1407.

- Fix upgrade failures for clusters using mTLS

  Resolved an issue where `tpaexec upgrade` failed on clusters with mTLS
  enabled. Previously, required TLS variables were missing during the
  upgrade phase, causing "certificate required" errors on etcd and
  undefined variable errors on Patroni. This fix ensures that all mTLS
  configuration is correctly propagated during upgrades to maintain secure
  connectivity.

  References: TPA-1279.

- Account for Parallel Apply in `max_replication_slots` calculation

  Updated the formula for `max_replication_slots` to support PGD 5 Parallel
  Apply. Since Parallel Apply requires an additional replication origin per
  writer, TPA now incorporates the `bdr.writers_per_subscription` setting
  into its automated calculations to prevent slot exhaustion in PGD 5
  clusters.

  IMPORTANT: This change will result in postgres cluster restart on the next deploy
  when using PGD version 5 and above, as TPA will apply the updated calculation results.
  To avoid downtime, verify and define the current value for `max_replication_slots` and
  `max_wal_senders` in your `cluster_vars`.

  References: TPA-1124, CP51548, CP57005.

- Fix RHEL 8 deployment failures in Patroni clusters

  Resolved a deployment failure on RHEL 8 by updating the
  `patroni_compare_config.py` script for Python 3.6+ compatibility. This
  fix ensures that Patroni configuration validation runs correctly in
  modern Python environments while maintaining the script's core logic.

  References: TPA-1307.

## v23.41.0 (2025-11-26)

### Notable changes

- Improve automation of PGD5.9+ to PGD6 upgrade

  For a PGD v5.9 to v6 migration, Connection Manager is a requirement
  instead of PGD proxy. The new command `switch2cm` has been introduced to
  facilitate this transition.
  The new command requires that the cluster's config.yml must be prepared by
  running `tpaexec reconfigure <cluster> --enable-connection-manager`.
  https://www.enterprisedb.com/docs/tpa/latest/tpaexec-upgrade/#upgrading-from-pgd-always-on-to-pgd-x

  References: TPA-1148.

- Support upgrade of components in repmgr-managed M1 clusters

  The software component versions can now be updated, either to a specific
  version by specifying the component package version in `config.yml`
  or to the latest available when it is not provided. A list of components
  for upgrade can be passed to the `--components` flag as a comma-separated
  list. If this flag is not passed, `postgres` will be updated. Specifying
  `--components=all` will update all applicable software components.

  References: TPA-924.

- Mutual TLS (mTLS) Authentication for `etcd`

  Support for mutual TLS has been added to secure all `etcd` communication. A new
  `mtls` option is now available for the `etcd_authentication_mode` variable.

  When `etcd_authentication_mode` is set to `mtls` (which requires
  `etcd_ssl_enabled: true`), the deployment automation will enforce certificate-based
  authentication for:

  - Peer-to-peer communication between all `etcd` nodes.
  - Client-server communication from clients like Patroni.

  The playbook automatically configures both the `etcd` servers and the Patroni
  clients with the necessary certificates and keys to ensure a fully secure and
  validated connection.

  References: TPA-1129, TPA-1130, TPA-1138.

- Enable etcd Basic Authentication and Role-Based Access Control

  This release introduces a new capability to secure the etcd distributed key-value
  store with client authentication. You can now enable basic authentication and
  configure a dedicated user for Patroni with granular, least-privilege permissions.

  A new configuration variable, `etcd_authentication_mode`, has been added to control
  the feature. When set to `basic`, the deployment automation will:

  - Set up an administrative `root` user.
  - Create a dedicated etcd user for Patroni, given by the new `patroni_etcd_user`
    configuration option, and grant it read-write permissions limited to its cluster's
    key prefix (e.g., `/tpa/cluster_name`).
  - Configure Patroni to automatically use these credentials to securely connect and
    authenticate with etcd.

  To maintain backward compatibility, this feature is disabled by default
  (`etcd_authentication_mode: none`).

  References: TPA-1128, TPA-1136.

- Support upgrade of components in Patroni clusters

  The software component versions can now be updated, either to a specific
  version by specifying the component package version in `config.yml`
  or to the latest available when it is not provided. A list of components
  for upgrade can be passed to the `--components` flag as a comma-separated
  list. If this flag is not passed, `postgres` will be updated. Speciyfing
  `--components=all` will update all applicable software components.

  References: TPA-925.

- Support upgrade of components in EFM-managed M1 clusters

  The software component versions can now be updated, either to a specific
  version by specifying the component package version in `config.yml`
  or to the latest available when it is not provided. A list of components
  for upgrade can be passed to the `--components` flag as a comma-separated
  list. If this flag is not passed, `postgres` will be updated. Specifying
  `--components=all` will update all applicable software components.

  References: TPA-926.

- Communication with the `etcd` cluster can now be secured using SSL/TLS

  A new configuration parameter, `etcd_ssl_enabled`, has been introduced to enable TLS
  encryption for all `etcd` communication. This significantly hardens the security of
  the cluster's distributed control plane.

  When `etcd_ssl_enabled` is set to `true`:

  * The deployment process automatically generates the required TLS certificates for
    each `etcd` node. These certificates now include both DNS and IP Subject
    Alternative Names (SANs) for robust validation.
  * Both peer-to-peer and client-server `etcd` connections are configured to use
    HTTPS.
  * Downstream components, including **Patroni** and internal health checks using
    `etcdctl`, are automatically configured to connect to `etcd` securely over HTTPS.

  To maintain backward compatibility with existing deployments, this feature is
  disabled by default (`etcd_ssl_enabled: false`).

  References: TPA-1131, TPA-1132, TPA-1137.

- Support upgrade of components in BDR/PGD clusters

  The software component versions can now be updated, either to a specific
  version by specifying the component package version in `config.yml`
  or to the latest available when it is not provided. A list of components
  for upgrade can be passed to the `--components` flag as a comma-separated
  list. If this flag is not passed, `postgres` will be updated. Speciyfing
  `--components=all` will update all applicable software components.

  References: TPA-927.

- Minor version upgrades for PGD-X

  The `tpaexec upgrade` command can now perform minor version upgrades of
  postgres and PGD on a cluster running the PGD-X architecture.

  The upgrade process checks cluster health and upgrades the nodes
  one at a time.
  This scenario supports the use of `update_hosts` variable to upgrade a subset of
  the cluster when used accordingly to the best practice recommendations found
  in the documentation.

  References: TPA-1040.

- Mutual TLS (mTLS) Authentication for Patroni REST API

  Support for mutual TLS has been added to provide a more secure, certificate-based
  authentication method for the Patroni REST API.

  A new configuration variable, `patroni_authentication_mode`, is now available. You
  can set this to `mtls` to enable this feature. When enabled (which requires
  `patroni_ssl_enabled: true`), the deployment automation will:

  * Configure the Patroni REST API server to require and validate client certificates.
  * Automatically configure clients, including `patronictl` and HAProxy health checks,
    with the necessary client certificates and keys to connect securely.

  The default authentication mode remains `basic` (username and password) to ensure
  backward compatibility with existing deployments.

  References: TPA-1135, TPA-1139.

- Minor version upgrades for PGD-S

  The `tpaexec upgrade` command can now perform minor version upgrades of
  postgres and PGD on a cluster running the PGD-S architecture.

  The upgrade process checks cluster health and upgrades the nodes one at a
  time.

  This scenario supports the use of `update_hosts` variable to upgrade a
  subset of the cluster when used accordingly to the best practice
  recommendations found in the documentation.

  References: TPA-1039, TPA-1208, TPA-1209.

- Default EFM password encryption changed to scram-sha-256

  TPA now defaults to `efm_user_password_encryption: scram-sha-256` for all new
  clusters configured with EFM as the failover manager. This change applies when
  running `tpaexec configure` with `--enable-efm` or `--failover-manager efm`.

  This addresses the deprecation of MD5 password encryption in PostgreSQL 18 and
  provides improved security for all PostgreSQL versions.

  Existing clusters are unaffected. Users can override this default by explicitly
  setting `efm_user_password_encryption: md5` in config.yml if needed, though MD5
  support will be removed from TPA in a future release.

  References: TPA-1155.

### Minor changes

- Introduce new instance-level variables to control how servers and agents are displayed in PEM

  Introduce four new instance variables for use with the `pem-agent` role:
  - `monitoring_group`
  - `monitoring_agent_group`
  - `monitoring_cluster`
  - `monitoring_agent_cluster`
  Also introduce the instance variable `pem_agent_group` for use with the `pem-server` role alongside the existing variable `pem-server-group`.
  Collectively, these variables determine which group and cluster the servers and agents are assigned to in PEM.
  See the documentation for a full explanation.

  References: TPA-1083, RT49911.

- Install libpq5 on PEM server v10+ for RHEL

  PEM 10.1 added `libpq5` as a dependency to fix `psycopg` errors related
  to `kerberos` authentication on RHEL 9 servers. A `postgres-server`
  package could be installed which already provides `libpq5` (as in
  providing capability, not always a package with the exact name).
  To ensure `libpq5` is installed, TPA now explicitly installs it on RHEL
  servers when the PEM server version is 10 or greater.

  References: TPA-1166, PEM-5609.

- Move pre-deploy hook outside repositories role

  This hook was part of the repositories role, however, because nowadays
  we introduced the possibility to exclude this role from deployments, the
  hook was not being executed in those cases. To avoid this situation, we
  moved the hook outside the role so it's always executed.

  References: TPA-1153.

- Add `efm-post-config` hook

  A new `efm-post-config` hook has been introduced to be able to execute
  new tasks after the efm configuration has taken place.
  New documentation explaining how to use it has also been developed under
  the 'TPA hooks' section.

  References: TPA-1196.

- Changes on pgaudit and postgis plugins package name for PG18

  Adding PG18 support for those plugins. The version of those depends on
  the postgres version being supported as well. As a side work, we have
  removed versions 11 and 12 from the plugin lists to clean up residue
  as they are no longer widely supported.

  References: TPA-1154.

- Install `libcurl-full` when required

  `libcurl-minimal` is installed certain RHEL-esque images, and while it
  satisfies the package dependencies for `edb-pem-agent`, it does NOT
  provide the complete set of APIs required (namely for SMTP) If it is
  installed, we remove it and install the `libcurl-full` meta-package to
  ensure full `libcurl` functionality exists for the PEM agent. Because
  the `edb-pem` package depends on the `edb-pem-agent` package, the
  `libcurl-minimal` package must also be removed on the PEM server in
  order to avoid dependency resolution conflicts. This is done by
  installing the package with the `allowerase` parameter.

  References: TPA-1211.

- Add auto.basebackup property for EFM 5.2 and above

  Starting with EFM 5.2, there will be a new property `auto.basebackup`
  that adds on to the new auto-rebuild capability. Users can use the
  existing pg_rewind feature, pg_basebackup, or tell EFM to use both
  (pg_basebackup will be run if pg_rewind fails).

  References: TPA-1205.

- Secure etcd and Patroni defaults for new `tpaexec configure` clusters

  When creating a new cluster configuration using `tpaexec configure`, the generated
  `config.yml` file will now automatically enable SSL/TLS encryption and mutual TLS
  (mTLS) authentication for both `etcd` and `Patroni` by default. This ensures that
  new deployments start with a secure communication baseline out-of-the-box. The
  following variables are now set by default for new configurations:

  - `etcd_ssl_enabled: true`
  - `etcd_authentication_mode: mtls`
  - `patroni_ssl_enabled: true`
  - `patroni_authentication_mode: mtls`

  Existing cluster configurations are unaffected by this change.

  References: TPA-1133.

- Update the internal dictionary of the AWS regions

  The change updates the internal dictionary of the AWS regions to expand the
  coverage of the supported regions and corresponding AZs.

  References: TPA-1090.

- Improve security of Patroni REST API with access `allowlist`

  The security of the Patroni REST API has been enhanced by configuring an `allowlist`
  for unsafe API endpoints (which accept `POST`, `PUT`, `PATCH`, `DELETE`). This
  measure prevents unauthorized nodes from performing administrative actions, such as
  restarting a database node or changing the cluster configuration.

  The `allowlist` is dynamically populated with the hostnames of the Patroni cluster
  members based on the Ansible inventory, ensuring that only authorized nodes can
  perform requests to these sensitive API endpoints.

  References: TPA-1134.

- Running pgd-proxy instead of journalctl for version detection

  There are some edge cases where journalctl does not return the expected version.
  Hence, we're running pgd-proxy directly to get the version information instead. A
  new `pgd-proxy --version` has been added in one of the last releases, however,
  as long as the previous versions are still in use, and pgd-proxy always includes
  the version information when started, we can rely on that.

  References: TPA-953.

- Added support for validity period in OpenSSL generated certificates

  SSL certificates (OpenVPN, PEM and TPA itself) used in TPA don't come with a way of handling the
  number of days before expiration.
  This change includes a variable called "openssl_certificate_validity" (default 3650 days), that can be
  used to determine the number of days a SSL certificate will have before expiring.
  In order to force TPA to reload a new certificate with a new expiration date, you need to pass some
  variables on the deploy phase depending on what you want to renew (to renew the PEM SSL certificate:
  "tpaexec deploy (...) -e pem_web_server_renew_tls_certificates=true" and to renew the self-signed SSL
  certificate: "tpaexec deploy (...) -e tpa_tls_renew_tls_certificates=true").

  References: TPA-1175.

- Start PGD proxy after the network is available

  This service needs the network service to be up and running before it can
  be started. `Wants` and `After` directives have been added to the PGD Proxy
  service unit to ensure that.

  References: TPA-1206, CP54251, CP52731.

- Document `postgres_port` in TPA documentation

  Add mention of the parameter `postgres_port`  in
  the TPA documentation.
  `postgres_port` is the variable allowing the customization of the listening port
  for postgres. This variable will ensure consistent use of the set value
  across all components of the cluster relying on the information.

  References: TPA-1145.

- Have `tpaexec configure` add `efm_version` to config.yml

  Support for explicitly adding the `efm_version` if introduced when
  executing `tpaexec configure` and choosing EFM as the failover manager.
  This can be seen when invoking `tpaexec` as follows: `tpaexec
  configure my-cluster-dir -a M1 --enable-efm --efm-version 5.2 (…)`.
  Additionally, documentation covering the `efm_version` selection has been
  added.

  References: TPA-1169, TPA-1170.

- Disabling TRACK/TRACE method on PEM's httpd

  The PEM team moved this definition to the <VirtualHost> section
  for the default virtual host on port defined by the
  "pem_server_ssl_port" variable. This is an effort to sync up
  the changes they implement.

  References: TPA-1191, CP54529.

### Bugfixes

- Fix task selection for pgdcli

  Fix a bug whereby the pgdcli role would be run on bdr nodes even when task
  selectors were used which should implicitly exclude it.

  References: TPA-1184.

- Missing PGD CLI on proxy nodes when performing upgrade (3.7 to 5)

  When performing a regular deploy, or an upgrade from a 'BDR-Always-ON' setup
  to 'PGD-Always-ON', the proxy nodes (previously deployed with the 'harp-proxy'
  role), will not come shipped with the PGD CLI when trying to install it with
  the 'pgd-proxy' role, necessary to perform the upgrade.
  This fix ensures that the PGD CLI will be installed on the proxy nodes and nodes
  with a 'bdr' role, also on the nodes featuring only the 'pgdcli' role.

  References: TPA-1174, TPA-1214.

- Patroni REST API SSL/TLS connections are now correctly configured and secure

  Previously, enabling SSL for the Patroni REST API (`patroni_ssl_enabled: true`) used
  a self-signed certificate. This resulted in `CERTIFICATE_VERIFY_FAILED` errors for
  clients like `patronictl`, making the feature unusable in a secure configuration.

  This has been fixed by implementing a proper certificate generation process. The
  Patroni REST API server is now configured with a server certificate signed by a
  Certificate Authority (CA) created by TPA for the TPA cluster. Additionally, the
  `ctl` section of the `patroni.yml` configuration has been corrected to ensure
  `patronictl` is properly configured to use the CA for server validation and to
  present its own client certificate and key for authentication (mTLS).

  As a result, enabling SSL for the Patroni REST API now provides a fully secure and
  verifiable communication channel for all clients.

  References: TPA-449.

- Fix unwanted_packages to support 'common' key that applies to all distribution

  When setting `unwanted_packages` using the `common` key was no supported, which differs
  from behavior from other package dictionary that can be set in config.yml unwanted_packages
  only supported choosing the specific distribution as key (i.e: RedHat, Debian, ...).
  This fix introduces the support for the `common` key, ensuring any package listed under this
  key will be removed if present on any distribution in use in the cluster.

  References: TPA-1210.

- Fix race conditions during concurrent updates to the Barman .pgpass file

  Previously, when multiple backed-up nodes attempted to update the Barman
  node's .pgpass file concurrently, a race condition could occur, resulting in
  partial or incomplete entries. TPA now serializes this process, ensuring that the
  Barman node's .pgpass file is updated sequentially to prevent loss.

  References: TPA-1207, CP52460.

- tpaexec test does not remove entry after testing

  After deploying a cluster and running `tpaexec test` on
  that cluster, creates an additional entry in
  bdr.replication_set_table which is not later removed.

  The fix makes the test run on a temporary schema called
  `tpatest`, which is later removed after the test is finished.

  References: TPA-1177.

- Fix `etcd` package installation on SLES

  Deployments on SLES-based distributions that require `etcd` (such as those using
  Patroni) would previously fail because the `etcd` package could not be found in the
  standard repositories. This has been resolved by enabling the PGDG `extras`
  repository, which provides the necessary package and allows the installation to
  succeed.

  References: TPA-1026.

- Fixed a fatal error during Docker container provisioning

  When creating containers on modern versions of docker using user-defined
  networks, `provision` would sometime crash with a 'dict object' has no
  attribute 'IPAddress' error. This was caused by an outdated method of
  discovering the container's IP address. The logic has been updated to be
  compatible with modern Docker network structures, making container creation
  more robust.

  References: TPA-1230.

- Set Patroni SSL certificate facts

  The SSL certificate related facts set during deploy (like patroni_ssl_* vars)
  were not persisted across playbook runs, causing undefined variable errors
  during a test phase. We now set these facts whilst running those tests.

  References: TPA-1239.

## v23.40.1 (2025-10-27)

### Minor changes

- Enable standard repo when beacon agent is desirable

  TPA can deploy the beacon agent to monitor the health of a system, however,
  it needs access to a valid EDB repository. This change ensures that the standard
  repository is enabled when the beacon agent is to be deployed.

  References: TPA-1072, CP67890.

- Remove TPA post-deploy check for pgbouncer_auth_function in pg_catalog.

  TPA recently relocated the pgbouncer_auth_function used to authenticate users when pgbouncer is in
  use. This was done in an effort to better follow the best practices and avoid issues during upgrade
  where pg_catalog function would not be part of the dump of the database.
  TPA introduced a post deploy check to help user still relying on the auth function defined in
  pg_catalog to identify the problem and make sure that they are able to fix it before removing the
  function from their systems.
  This check was used as a transition mechanism and is now being removed.

  References: TPA-1107, TPA-382.

### Bugfixes

- Barman not correctly configuring log_file parameter

  When setting up a barman node, the variable 'barman_log_file'
  was not setting up an alternative directory to place the log
  file. Instead, it used the default location (/var/log/barman/barman.log).
  Bug and fix reported by voxnyx (https://github.com/voxnyx).

  References: TPA-1077.

- Exclude BDR5 alter_node_option task for replicas

  In a `BDR5` cluster with a BDR node that is also a physical replica,
  the upgrade process will fail during the `alter_node_option` task because
  a BDR node is expected to have `RAFT` enabled, but the physical replica
  BDR node does not. Skipping this task on any node with the replica role
  avoids this issue and allows upgrade to complete successfuly.

  References: TPA-1158, RT51997.

- Misconfiguration when 'backup_name' is used

  When using the 'backup_name' variable, barman has issues
  when creating a .pgpass file as it uses that same 'backup_name'
  variable for aiming to the backup host.
  This has been fixed by defining the backed up instance's name
  on the ansible workflow on the .pgpass file creation step and
  updating the documentation for proper usage.

  References: TPA-1052.

## v23.40.0 (2025-10-02)

### Notable changes

- Added support for upgrading EDB Postgres Distributed (PGD) v5 clusters to v6

  TPA now provides a workflow for upgrading an existing PGD-Always-ON cluster to a PGD-X cluster.
  Due to the significant differences between these architectures,
  this is a multi-step process whereby you must first upgrade to PGD 5.9, then enable connection manager,
  then finally upgrade to PGD 6.
  This process will be further automated in a future TPA release.
  Please refer to the TPA docs for full details.

  References: TPA-950.

- Extended support for configuring PGD-S clusters

  TPA now supports a full set of dedicated options for configuring a
  PGD-S cluster.

  The --layout option can be set to "standard" for a one-location or
  "near-far" for a two-location layout.

  The --add-subscriber-only-nodes option adds up to 10 subscriber-only
  nodes.

  The --read-write-port, --read-only-port, --http-port, and --use-https
  options control Connection Manager's ports and http API.

  References: TPA-1013.

### Minor changes

- Allow rsa key size to be set for certificates

  Added a variable called 'postgres_rsa_key_size', (default value is 2048) that can
  configure the size of the RSA key size for self-signed TLS key and certificate later
  used on the docker clusters.
  Added a variable called 'pem_rsa_key_size', (default value is 4096) that can
  configure the size of the RSA key size for self-signed TLS key and certificate later
  used on the PEM Server.
  Added a variable called 'pem_db_ca_certificate_key_size', (default value is 4096) that can
  configure the size of the database CA RSA key size used on the PEM Server.
  Added a variable called 'ha_proxy_dhparams_key_size', (default value is 2048) that can
  configure the size of the RSA key size used for ssl-dh-param-file within haproxy.
  Added a variable called 'openvpn_rsa_key_size', (default value is 4096) that can
  configure the size of the RSA key size for self-signed TLS key and certificate later
  used on OpenVPN.
  Added a variable called 'openvpn_dhparams_numbits_size', (default value is 2048) that can
  configure the number of the DH 'numbits' in 'dh2048.pem'.

  References: TPA-1143.

- Global proxy routing not being setup correctly in PGD 5.9

  When creating a new configuration file via 'tpaexec configure -a PGD-Always-ON --pgd-proxy-routing global (...)',
  the configuration by default will create a top group node with enable_proxy_routing & enable_raft equal to true,
  and subgroups enable_proxy_routing & enable_raft equal to false.
  When creating a new configuration file via 'tpaexec configure -a PGD-Always-ON --pgd-proxy-routing local (...)',
  the configuration by default will create a top group node with enable_proxy_routing equal to false & enable_raft
  equal to true, subgroups have enable_proxy_routing & enable_raft equal to true.
  and subgroups enable_proxy_routing & enable_raft equal to false.

  References: TPA-1168.

- Support EPAS with repmgr as failover manager

  Support for EPAS is now available when using RepMgr as failover manager.

  This combination wasn't supported until now by EDB.

  This support starts with EPAS 14 and is available as of now up to EPAS 17.

  References: TPA-1151, TPA-1062.

- Document

  Previously, the TPA docs mentioned that TPA generates default certs but not their names or paths.
  This change adds that information and also explains how to replace these files with your own.
  We now document the previously undocumented `ssl_*` cluster vars for this purpose.
  The new content is placed in `postgresql.conf.md` and linked from the original location `postgres_user.md`.

  References: TPA-1162, CP52049.

- Introduce pgd-proxy-config hook

  Introduce a hook to run tasks from pgd-proxy-config.yml at the end of PGD
  Proxy config, after core dirs/files are set but before the PGD Proxy
  service starts. Developers of the hook must ensure task idempotency. This
  hook will come in handy for various post-configuration tasks e.g. making
  adjustments to PGD Proxy configuration not supported by TPA interface and
  other relevant cluster-specific settings.

  References: TPA-1083, CP49911.

- Add three release.vip.* properties for EFM 5.1 and above

  Starting with EFM 5.1, there will be three new properties that control
  the timing of when the VIP is released by the primary agent (if
  a VIP is used). This allows the user to avoid having the VIP released
  at the same time new database connections are being made, which can
  lead to connection failures and a failure of switchover in some environments.
  The new properties are:
  release.vip.background
  release.vip.pre.wait
  release.vip.post.wait

  References: TPA-1163.

### Bugfixes

- Skip postgres/pgpass task on PEM-agent Barman nodes

  The `postgres/pgpass` task runs on pem-agent nodes in order to add the
  `postgres_user` to the `.pgpass` file in this user's home directory.
  However, this task fails on barman nodes that are also pem-agents, since
  the directory does not exist.
  This task is now excluded for barman nodes.

  References: TPA-1171, TPA-158.

- Add `pgaudit` package names for `edbpge`

  Previously, adding `pgaudit` to the list of Postgres extensions with
  the `edbpge` Postgres flavour would fail because the dictionary for
  handling recognized extensions was missing an entry for `edbpge` and
  it's corresponding package names. This entry is added, and additional
  logic is incorporated to handle naming change for `pgaudit` packages
  from version 16 onwards.

  References: TPA-997.

- HAProxy health checks now correctly use HTTPS for SSL-enabled Patroni clusters

  A bug has been fixed where HAProxy was incorrectly configured to use HTTP for health
  checks against Patroni nodes, even when the Patroni REST API was secured with SSL
  (`patroni_ssl_enabled: true`). This misconfiguration caused health checks to fail,
  leading HAProxy to mark healthy Patroni nodes as down.

  The HAProxy configuration logic has been updated to use `check-ssl verify none` when
  `patroni_ssl_enabled` is true, ensuring that health checks are correctly performed
  over HTTPS.

  References: TPA-1126.

- Fix support for update_host variable on PDG-Always-ON

  TPA is now able to honor update_hosts variable for minor postgres and minor PGD5 upgrade
  scenario when using PGD-Always-ON architecture.

  By specifying update_hosts variable in the tpaexec upgrade command, TPA will now upgrade
  this subset of nodes during postgres and PGD minor upgrade and let the remaining nodes
  on the currently installed versions.

  This should allow for more controlled upgrade that can be split into multiple runs
  in order to better control and test the cluster along the upgrade process.

  It is recommended to use this feature while still keeping best practices in mind
  such as always updating write leaders last and testing in a dev/staging environment first.

  References: TPA-917.

- Barman nodes always point to a BDR node

  When creating a new configuration for PGD 6, the barman nodes created wasn't used by any node.
  This change ensures that when running "tpaexec configure" for PGD6 based architectures, each barman node configured
  will be used by a BDR node in the same location it is being defined in.

  References: TPA-1150.

## v23.39 (2025-08-21)

### Notable changes

- Add support for PEM on Ubuntu 24.04

  There was no specific package defined for this distro which
  caused deployment errors. Additionally, this ensures that either
  mod_wsgi or edb's mod_wsgi module is enabled by default where
  it applies.

  References: TPA-1000.

- Add support for s390x (aka IBM Z and LinuxONE)

  TPA now supports the s390x CPU architecture. Supported s390x
  operating systems are RHEL 8 and 9 and SLES 15. TPA can run
  on these systems and use them as target hosts for cluster
  deployment.

  Because s390x binaries are not available for all PyPI packages, it
  is highly recommended that you install the `tpaexec-deps` package
  from EDB rather than rely on installation from PyPI during setup.

  Similarly, because there is not a PGDG RPM repo for s390x you must
  have access to EDB Repos for TPA to install Postgres and other
  cluster components from packages.

  References: TPA-1065, TPA-1066, TPA-1067, TPA-1068, TPA-1069, TPA-1070, TPA-1071.

- Remove support for old repositories

  Now that the old 2q repositories and original EDB repositories are no
  longer available, TPA will no longer try to use them or check for
  configuration related to them.

  All packages that were formerly available in those repositories are now
  available in the EDB 2.0 repositories.

  References: TPA-544, TPA-943.

- Update architecture info for PGD 6 architectures

  The PGD6 architectures now have correct metadata and therefore
  appear as expected in the output of `tpaexec info architectures`

  References: TPA-1049.

### Minor changes

- Add `edb_stat_monitor` to recognized extensions

  When a user specifies `edb_stat_monitor` as an entry in either
  `postgres_extensions` or the list of extensions named under
  `postgres_databases`, TPA will handle installing the correct
  package, creating the extension and including it in the
  `shared_preload_libraries`.

  References: TPA-1059.

- Add EFM jdbc.properties property support

  This adds support for the jdbc.properties property in EFM 5.0 and later.

  References: TPA-921.

- Add jdbc.loglevel property for EFM 5.1 and above

  Starting with EFM 5.1, there will be a new property `jdbc.loglevel` that is
  used to increase information logged from the JDBC driver. This property can
  be used to get more information when there are connection problems, e.g.
  when using ssl for database connections.

  References: TPA-1098.

- Reduce default for vacuum_cost_delay to 2ms

  In recent postgres versions, the suggested default for vacuum_cost_delay
  has been reduced to 2ms. TPA now matches this.

  References: TPA-1093.

- Add auto.rewind property for EFM 5.1 and above

  Starting with EFM 5.1, there will be a new property `auto.rewind` that is
  part of a new feature to attempt to rebuild failed primary db servers.

  References: TPA-1030.

- Add check.vip.timeout property for EFM 5.1 and above

  Starting with EFM 5.1, there will be a new property `check.vip.timeout`
  that is used to control how long EFM will keep checking is the VIP (if
  used) is reachable before promoting a standby.

  References: TPA-1102.

- Suppress PGDG repos when using EDB repos on SLES

  When running `tpaexec configure` for a SLES system, use either EDB
  repositories or PGDG repositories, not both, matching the behaviour
  of other operating systems. This ensures that packages such as barman,
  which are available in both places, are consistently sourced from the
  same repository as other packages.

  References: TPA-1056.

- Use docker images from Rocky Linux organization

  TPA now uses the Rocky Linux organization's docker images rather than
  docker hub's "official" ones. These are more frequently updated and
  hence less likely to cause dependency problems with newer packages.

  References: TPA-908.

- Document node promotability logic and the `efm-not-promotable` role for EFM

  Add a new section to the `efm.md` documentation that explains how TPA
  determines whether a node is eligible for promotion during failover. The
  update clarifies the rules for promotability, including the roles of
  witness nodes, cascading standbys, and nodes explicitly marked with the
  `efm-not-promotable` role. This enhancement should help users understand
  and control failover behavior, reducing the risk of unintended promotions
  in EFM-managed clusters.

  References: TPA-1055.

- Document `include_vars` behavior for templated variables

  Since the `include_vars` module immediately parses and evaluates
  expressions, nested variables do not exist at the point they are
  loaded from `config.yml` and thus are undefined when evaluated in
  templated expressions. This is now documented with an example so it
  is clearer for users.

  References: TPA-895, TPA-1033.

- Ubuntu 20.04 (Focal) is now a legacy distribution

  Ubuntu 20.04 is now out of support upstream and is no longer fully
  supported by TPA.

  References: TPA-1078.

### Bugfixes

- Use bdr_package_version as default pgd proxy version

  pgd_proxy_package_version and pgdcli_package_version may be explicitly
  defined in config.yml; if they are not explicitly defined, they now
  default to the value of bdr_package_version, if it is set. If none of
  them is set, the latest available versions of packages are installed.

  Setting these package versions to different values is not supported and
  is only useful for testing.

  References: TPA-938, RT49150.

- Do not attempt to enable routing for subscriber-only groups

  Previously, TPA would mistakenly try to enable routing for subscriber-only groups
  during PGD6 deployments. This property is not editable anymore as it forms core part of the
  definition of subscriber-only groups in PGD6.

  References: TPA-1085, RT49673.

- Correctly configure ignore_slots for patroni clusters with multiple Barman servers

  For Patroni clusters TPA will now dynamically generate the ignore_slots
  setting corresponding to Barman nodes in the cluster. This change ensures
  that Patroni will not remove the phyical slots created for each of the
  Barman nodes. This is especially important for the Patroni clusters with
  more than one backup servers; including shared Barman nodes for example.

  References: TPA-1087.

- Create `harp_dcs_user` when using multiple failover managers

  There's a support case regarding a custom BDR cluster. This one includes a
  subscriber-only node that is also a primary node for a second failover
  manager: repmgr. The `harp_dcs_user` is required to be present as well
  before `bdr join` can be run, so the user needs to be created at the
  end of repmgr tasks.

  References: TPA-1001, RT49150.

- Add `replication` user to .pgpass on primary node

  The `replication_user` entry is required the `.pgpass` file for both
  `replica` and `primary` nodes managed by either `efm` or `patroni` as
  the `failover_manager`. Previously, it was only added to the .pgass file
  for `replica` nodes, resulting in connection issues to the primary
  node after a switchover.

  References: TPA-1100, TPA-1075, TPA-158.

- Fixed an issue whereby PEM deployment would fail with PEM 10.1.1

  The TPA task `Register PEM backend database server for monitoring
  and configuration` explicitly calls the `pem.setup` SQL function.
  This is not considered part of the public API of PEM and the
  signature changed between 10.1.0 and 10.1.1 causing TPA\s call to
  this function to fail.

  This fix addresses the issue by adjusting the function call
  according to the installed PEM server version. To accommodate this
  change we have introduced a new `pem/server/facts` Ansible role that
  is responsible for collecting facts about the installed PEM version.
  This also means that TPA will no longer attempt to run
  `postgresexpert.sql` on PEM 10, where Postgres Expert is no longer
  present.

  References: TPA-1095.

- Do not use `pgdproxy` user in DSN on BDR6 nodes

  Since PGD version 6 has a built-in Connection Manager which replaces
  PGD Proxy, the `pgdproxy` Postgres user should not be used in any DSNs.
  A new variable `bdr_connection_manager_route_dsn` is introduced for
  defining connection strings to Connection Manager. User's can
  additionally define `bdr_connection_manager_dsn_attributes` in their
  `config.yml` to specify additional connection paramters in the DSN.

  References: TPA-1103.

- Allow barman to run switch-wal

  For Postgres 15+, the Barman user is now created with the
  `pg_checkpoint` role. This allows Barman to run CHECKPOINT without
  the need of being superuser, ie `barman switch-wal --force` will
  not fail any more.

  References: TPA-1094.

- Fix usability and improve reliability of the TPA Docker image

  - Upgraded Base Image to Debian Trixie to meet TPA’s Python 3.12 minimum
    requirement, ensuring compatibility with modern dependencies.
  - Removed `--use-community-ansible` flag as it is no longer supported.
  - Included the `openssh-client` package to prevent `tpaexec` failures due
    to missing `ssh-keygen`, enhancing out-of-the-box functionality.
  - Introduced Build-Time Versioning: Added an `ARG` variable to pass the
    output of `git describe` from the host during build, storing it as
    `/opt/EDB/TPA/VERSION` for improved version tracking.
  - Revised `docker/README.md` and `docs/src/INSTALL-docker.md` to reflect
    the latest setup instructions and best practices.

  These changes enhance the TPA Docker image’s compatibility, stability, and
  ease of use.

  References: TPA-1097.

- Allow bdr_node_groups to be overridden

  If a file supplied in the --overrides-from argument to `tpaexec
  configure` sets bdr_node_groups in cluster_vars, the contents of this
  will now be added to the node groups automatically created.

  References: TPA-1089.

## v23.38.1 (2025-06-25)

### Bugfixes

- Ensure pgpass_users correctly added to .pgpass file

  Previously, any user in the `postgres_users` list specified with
  `generate_password: true` AND included in the `pgpass_users` list
  would NOT be added to the `~postgres/.pgpass` file on the initial
  deploy because the user's password did not yet exist when the
  pgpass task was executed, thus the user was skipped.

  This is fixed by invoking the pgpass task once more after all the
  Postgres users have been created.

  The `repmgr` and `replication` users were previously included in the
  `default_pgpass_users` list. They are now added to `pgpass_users` and
  hence to the .pgpass file as required by the replication manager in use.

  The `postgres_user` (`postgres` or `enterprisedb` by default) is still part
  of the `default_pgpass_users` list. If this is overridden by a `pgpass_users` list
  in `config.yml` that does NOT include `postgres_user`, a PEM-enabled cluster will
  fail to register agents as it needs the encrypted `postgres_user` password.
  This is fixed by adding the `postgres_user` to the `~postgres/.pgpass` file
  as part of the PEM agent tasks.

  References: TPA-158, TPA-1075.

- Check cluster_vars dictionary during validate

  Previously, if an invalid dictionary is set as the `cluster_vars`
  dictionary in `config.yml` (such as `cluster_vars` variables referencing
  other `cluster_vars` variables), TPA would swallow any Ansible errors
  by falling back to the default value of an empty dictionary. This
  resulted in every `cluster_vars` variable being undefined, so each was
  set to it's TPA-default value. The resulting cluster would be
  entirely different than what the user specified in their `config.yml`
  file.

  This is fixed by asserting that the `cluster_vars` dictionary is defined
  and non-empty when the configuration file is loaded. Also as a final
  bailout, the `cluster_vars` variable now no longer defaults to an empty
  dictionary. This allows Ansible to throw an error when creating
  `group_vars` and terminate.

  References: TPA-895, TPA-1033.

- Fix configure command for PGD6 using bare platform

  Fix a bug with tpaexec configure command on the newly released architecture for PGD6
  (PGD-S and PGD-X) whereby trying to generate a cluster using `--platform bare` would result
  in an Unknown Platform error.

  This will ensure that configure command successfully generate a PGD6 configuration file for the bare platform.

  References: TPA-1073, RT49673.

## v23.38.0 (2025-06-02)

### Notable changes

- Make key_id/gpgkey optional in custom repository definitions

  The key_id and gpgkey parameters (for apt and yum custom repositories
  definition) are not required by the underlying modules, there are use
  cases where this is not easy to provide ahead of installation. With
  this change, TPA does not make it mandatory to provide those in custom
  repository definitions.

  References: TPA-882.

- Support for PGD6 architectures

  TPA can now configure and deploy clusters using the PGD-X and PGD-S
  architectures based on PGD6

  The PGD-S architecture implements PGD Essential and the PGD-X
  architecture implements PGD Expanded. These architectures have
  sensible default configurations and also accept various configure
  options to customise their behaviour.

  PGD 6 deployments no longer include pgd-proxy; instead, PGD's
  built-in Connection Manager is configured.

  Testing support for the new architectures is added.

  References: TPA-951, TPA-969, TPA-970, TPA-971, TPA-972, TPA-973, TPA-1010.

### Minor changes

- Add support for Rocky Linux 9 on AWS

  TPA now supports configuring a cluster using Rocky Linux 9.5
  on the aws platform. This is now the default version for
  Rocky Linux on aws if a version is not specified.

  References: TPA-968.

- Raise ArchitectureError for --network flag during configure

  By default, the Python standard library `ipaddress` package enforces
  'strict' interpretation of the CIDR, whereby the IP used should be
  the network address of the range.

  Previously, any IP passed to the `--network` flag that contained host
  bits would dump a stacktrace due to the raised ValueError.

  That exception is now caught and an ArchitectureError is raised to
  display a clear message to the user about the `--network` parameter.

  References: TPA-910.

- Redirect pgbouncer to the new primary in M1 repmgr clusters during switchover

  Ensure that pgbouncer instances are redirected to the new primary node after using switchover command
  in a repmgr + pgbouncer cluster that has `repmgr_redirect_pgbouncer` set to true.

  tpaexec switchover command will now ensure that pgbouncer instance connect to the new primary node.

  a new `revert_redirect` variable can also be set as extra-variable after a first switchover is done
  to revert back to the initial primary node.

  References: TPA-941.

- Improve grant on barman_role

  Ensure the permissions for barman_role is idempotent and correctly uses
  bdr_database when in a bdr scenario with bdr initialized.

  Use postgresql_privs module to apply the grant on barman_role, so that
  changes are only applied when needed.

  Use the bdr_database on second deploys for BDR scenario. we want the DDL
  to be replicated accross the cluster, the recommended way is to let bdr
  do the replication and signal any change to the cluster as needed.

  References: TPA-1020.

- Document `cluster_vars` variable templating in config.yml

  Provide an explanation of correct templating procedure for variables
  defined under `cluster_vars` with a worked example in order to avoid
  confusion from unexpected behaviour associated with inventory variables
  not being defined when improperly templated in `config.yml`.

  References: TPA-1034, RT48797.

- Configure PEM to monitor Barman when both are present in a cluster

  When a cluster is configured with PEM enabled (using the --enable-pem
  option) and includes a Barman node, the following actions are now performed
  automatically:

  - `enable_pg_backup_api` is set to `true` in `config.yml`
  - The `pem-agent` role is assigned to the Barman node
  - The Barman endpoint is registered with the local PEM agent

  These changes simplify setup and ensure seamless integration between PEM and Barman.

  References: TPA-588.

- Add default value for EFM application.name property

  If the EFM application.name property is not set for a node, TPA
  will use a default of the postgresql cluster_name property. EFM
  uses this value when performing a switchover or when building
  a new standby database.

  References: TPA-1002.

- Skip repo checks when repo excluded from tasks

  The `repo` tag is available for exclusion, but previously would only
  skip tasks under the `sys/repositories` role. Now it also skips over
  the initialization tasks which check which repositories to use and
  the verifies the credentials to access them are provided.

  References: TPA-959.

- Treat PEM_DB_PORT as a string for PEM 10.1 and above

  PEM 10.1 adds support for multi-host connection strings from the web
  application to the backend servers. To support this change, the PEM_DB_PORT
  parameter in PEM's `config_setup.py` file is now a string rather than an
  integer. While TPA does not yet support deploying HA PEM configurations,
  TPA will now correctly set this parameter as a string when the PEM version
  is 10.1 or greater.

  References: TPA-1009.

- Add a new tasks selectors `create_postgres_system_user` and `create_pgd_proxy_system_user`

  Add new task selectors that allow to skip the postgres_user and pgd_proxy_user operating system user.
  This allows clusters to use remote users created by a centralized user management such as
  NIS.

  This can be set in config.yml:

  ```
  cluster_vars:
    excluded_tasks:
      - create_postgres_system_user
      - create_pgd_proxy_system_user
  ```

  References: TPA-940, RT48601, RT44388.

- Fix verify-settings check in tpaexec test for pgd cli 5.7.0+

  The output for pgd cli command `pgd verify-settings` changed in 5.7.0
  TPA now correctly parses the output when using version above 5.7.0 of
  pgd cli.

  This is due to pgd commands overhaul, verify-settings will be deprecated
  along with other commands in future releases. those commands are now
  wrapper calling the new commands until the deprecation occurs.

  References: TPA-935.

- Added support for pg_backup_api on SLES 15

  Ensures pg_backup_api is correctly configured on SUSE Linux Enterprise Server 15 (SLES 15),
  when PEM monitoring is enabled and a Barman node is present in the cluster.

  References: TPA-1005.

- Improve behaviour of postgres_package_version

  Setting postgres_package_version will now cause TPA to install the
  selected version of various postgres-related components on Debian or
  Ubuntu systems installing EDB Postgres Advanced Server or EDB Postgres
  Extended Server. This avoids dependency resolution problems when newer
  package versions are visible in repositories.

  References: TPA-966.

- Use EDB repository setup script on SUSE

  Previously, we did not use the EDB repository setup script
  on SUSE because it did not work on repeat deploys. Zypper would
  raise because the repositories that the script attempts to install
  already exist, and require unique names.

  Now that the repository setup script task is skipped if the
  repositories are already installed, this issue is not encountered.

  References: TPA-974, TPA-633.

### Bugfixes

- Correctly merge ignore_slots in patroni config

  Fixed a bug whereby settings added to ignore_slots via
  cluster_vars['patroni_conf_settings']['bootstrap']['dcs'] were
  not merged into the eventual config.

  References: TPA-1016.

- Create `pgbouncer_get_auth()` function in dedicated database

  The `pgbouncer_get_auth()` function was created in the `pg_catalog`
  schema and execute granted to the `pgbouncer_auth_user`. This function
  was created in every database, but this was not necessary for
  PgBouncer.

  A failure may be encountered during the `pgd node upgrade` process when
  this function was created in the `pg_catalog` schema as it is not
  included in the dump created by `pg_dump`. A later task attempts to
  run a `GRANT` on this function and fails, as the function is not
  restored since it was not originally dumped.

  Now this function is only created in a single database, named under
  the `pgbouncer_auth_database` variable in `config.yml`, which defaults to
  `pgbouncer_auth_database` if not included. It is only created if at
  least one instance with `pgbouncer` role is included in the cluster.

  A warning is also issued during deploy and upgrade if any databases
  define this function under the `pg_catalog` schema, as a future TPA
  release may remove the function from that schema.

  The `pgbouncer_get_auth()` function itself used by PgBouncer `auth_query`
  has been updated to address `CVE-2025-2291`. This vulnerability allowed
  for authentication using expired passwords, potentially granting
  unauthorized access because the auth_query mechanism did not consider
  the `VALID UNTIL` attribute set in PostgreSQL for user passwords.

  References: TPA-382, RT42911, RT45068.

- Fix check mode when not using harp

  Fix the check mode for both deploy and upgrade when running a cluster
  without harp.
  the `Read current configuration file if exists` task needs to run in check mode
  to ensure we have the information available to correctly skip the following harp
  check task.
  shell module is by default skipped during check mode, we now let ansible know
  that this task has to be run.

  References: TPA-980.

- Skip raft checks for BDR nodes with replica role

  Physical replication of a `subscriber-only` node can be achieved in a `PGD`
  cluster by installing `repmgr` as a failover-manager and designating the
  `subscriber-only` node as the `primary` and listing another BDR data node
  as the `backup`; this backup node is given the `replica` role.

  This configuration would result in the PGD upgrade process failing, since
  TPA expects BDR data nodes to have RAFT enabled, but the physical replica
  BDR data node (with both `replica` and `bdr` roles) by design does not.

  As a fix, certain BDR-specific tasks in the upgrade process now skip any node that
  has a `replica` role, allowing for a successful upgrade.

  References: TPA-961, RT46186.

## v23.37.0 (2025-03-21)

### Notable changes

- Minor postgres upgrades for M1 + EFM clusters

  TPA can now upgrade postgres to the latest minor version on an M1 cluster
  which uses EFM as the failover manager.

  The upgrade process stops barman on any barman server in the cluster,
  then upgrades the replicas in the clusters.  Then it switches to one
  replica as a temporary primary, upgrades postgres on the original
  primary, and switches back to the original primary. The EFM agent
  is started and stopped on the different servers at the correct
  times. Then barman is restarted and cluster health checks are run.

  References: TPA-590.

- Improve minor postgres upgrade for M1 + repmgr clusters

  Improve minor upgrade of postgres in the context of M1 architecture
  along with repmgr as failover manager.

  Fixed missing upgrade of witness nodes. witness nodes were kept out of
  the process of upgrading, they are now upgraded along with replicas.

  Fixed postgres service restart to be more reliable and always run right
  after the package upgrade on the node is finished.

  References: TPA-898.

- Minor postgres upgrades for M1 + patroni clusters

  TPA can now upgrade postgres to the latest minor version on an M1
  cluster which uses patroni as the failover manager.

  The upgrade process stops barman on any barman server in the cluster,
  then upgrades the replicas in the cluster. Then it switches to one
  replica as a temporary primary, upgrades postgres on the original
  primary, and switches back to the original primary. Patroni's
  handling of the cluster is paused during the process and resumed
  afterwards. Then barman is restarted and cluster health checks
  are run.

  References: TPA-688.

### Minor changes

- Faster docker instance deprovision

  When deprovisioning docker instances, TPA now kills the container
  instead of stopping it, and does so to all the instances in parallel.

  References: TPA-903.

- Add check.num.sync.period property for EFM 5.x

  Starting with EFM 5.0, there is a new property 'check.num.sync.period'
  which defines how often a primary agent will check to see if num_sync
  needs to change on the primary database.

  References: TPA-960.

- Raise an ArchitectureError when BDR-Always-ON is configured with BDR version 5

  An architecture error is raised during `tpaexec configure` if
  `--bdr-version 5` is passed with `-a BDR-Always-ON` alerting
  the user that BDR version 5 should be used with `PGD-Always-ON`.

  References: TPA-742.

- Ensure URI for EDB repository setup is accessible

  The EDB repos are set up using the Cloudsmith setup script following
  the Cloudsmith documentation: piping the cURL output to bash for execution.

  However, if a user passes a nonexistent `EDB_SUBSCRIPTION_TOKEN` or repository
  to cURL, the exit code gets silently swallowed and replaced with a 0 because
  bash executes an empty input.

  A request is dispatched to a repository's GPG key endpoint to ensure a `404`
  response is not returned before continuing to download the setup script.

  Tasks related to EDB repository set up are now skipped if the repository has
  already been set up.

  References: TPA-939, TPA-689, TPA-633.

- Copy EFM config files if they are removed, even if no configuration changes

  If either the `efm.nodes` or `efm.properties` configuration files
  do not exist in the top-level EFM directory, the `efm upgrade-conf`
  command copies them from the `/raw` directory, even if there have
  been no configuration changes.

  This amends previous behavior that required a configuration change
  before the `upgrade-conf` command would run and copy files.

  References: TPA-899.

- Create only required slots when configuring patroni

  When setting up a patroni cluster, a replication slot is created for
  each etcd-only node. This causes problems because the unused slots cause
  the WAL to accumulate. Slots are now only created for the DB servers.

  References: TPA-823.

- Separated changed from unchanged tasks in output

  In TPA's default output plugin, tasks which return "ok" but with
  no changes are now separated from ones that have reported changes,
  which are now highlighted in yellow.

  References: TPA-952.

### Bugfixes

- Pick the right upstream on EFM servers

  If a cluster is created with a pem-server, that backend is not
  monitored by EFM, hence, that node shouldn't be included when
  discovering a postgres primary for the entire cluster.

  References: TPA-929, RT45279.

- Fix shared_preload_libraries computing during deploy

  Fix a limitation from ansible's handling of list ordering that would
  trigger unneeded and uncontrolled rewritting of the
  shared_preload_libraries and subsequently require a postgres service
  restart, even on second deployment scenarios with no changes to the
  configuration.

  References: TPA-946.

- Fix duplicated lines in .pgpass files

  Fixed a bug whereby extra lines could be added to .pgpass for the same
  user when re-running 'tpaexec deploy'.

  References: TPA-928.

- Fix `patronictl switchover` command usage

  Patroni moved out from `master` naming some months ago
  TPA will now correctly use `--leader` instead of deprecated `--master`
  parameter when using `patronictl switchover` command.

  References: TPA-944.

- Count instances correctly in PEM clusters

  Fixed a bug whereby in certain circumstances, TPA would incorrectly
  calculate the number of instances in a BDR-Always-ON cluster with a
  PEM server, causing "tpaexec configure" to fail with "StopIteration".

  References: TPA-937.

## v23.36.0 (2025-02-19)

### Notable changes

- Use SLES15SP6 as the standard SLES for nodes

  When SLES is requested at configure-time, TPA will now install SLES15SP6.

  The docker and EC2 images are now SP6, and the systemd-sysvcompat package
  is installed on SLES, so that local boot-time scripts continue to work.

  References: TPA-901.

- Add support for Ubuntu Noble 24.04

  With this change, TPA is now able to create clusters locally and in AWS
  having ubuntu 24.04 as image.

  NOTE: Support will become effective when each software gets released for ubuntu 24.04.
  Until then, Ubuntu 24.04 support is to be considered experimental.

  References: TPA-788.

- Bump Python dependency to version 3.12

  We were depending on Python 3.9, however, this release doesn't receive
  more updates and it's currently and finally discountinued.

  References: TPA-734.

### Minor changes

- Support EFM 5 "auto resume" properties

  Starting with efm 5.0, the auto.resume.period property has been
  broken into two properties, one for the startup case and one for
  the db failure case. This change adds the correct properties
  based on the efm_version being used.

  References: TPA-892.

- Fix Postgres database creation

  Starting with efm 5.0, a new property 'backup.wal' has been
  added. This change adds the new property if the version of
  efm is 5 or higher.

  References: TPA-893.

- Add `PGPORT` to the postgres user's `.bashrc` file installed by TPA

  The `PGPORT` environment variable has been exported as part of the
  postgres user's `.bashrc` file. It defaults to the port value used by the
  selected `postgres_flavour`, or `postgres_port` if specified in the config file.

  References: TPA-811.

- Wait for protocol version update during PGD upgrade

  During upgrade from PGD3 to PGD5, the protocol version uodate may take some
  time. The pgd5 specific config changes fail if they are attempted before
  protocl version change. Hence adding this wait to avoid such failures.

  References: TPA-904.

- Support package version specifiers for all cluster comppnents

  All components must be able to specify the package version in `config.yml` in
  order for `tpaexec upgrade` to support minor version upgrades so that the
  desired version is known.

  The following software packages accept an `--xxx-package-version` option to the
  `tpaexec configure` command, which populates `xxx_package_version` in the generated
  `config.yml`

  - barman
  - pgbouncer
  - beacon-agent
  - etcd
  - patroni
  - pem-server
  - pem-agent
  - pg_backup_api
  - pgd_proxy
  - pgdcli
  - repmgr

  References: TPA-852, TPA-858, TPA-859, TPA-860, TPA-861, TPA-862, TPA-863, TPA-864, TPA-865, TPA-866, TPA-867, TPA-868.

- Use latest barman from PGDG on RedHat

  TPA previously defaulted to barman 3.9 when installing from PGDG on a
  RedHat-like system, as a workaround for broken packages. More recent
  barman packages are OK, so we now let yum install the latest packages.

  References: TPA-847.

- Set up EDB repositories via setup script for RedHat and Debian

  The repository manager provides a shell script that sets up the
  desired EDB repositories.

  This simplifies EDB repository setup on TPA nodes into a single task.

  Currently it is only done for `dnf`/'yum' and `apt` package managers; the
  setup script was encountering an issue with `zypper` when the setup script
  is run on subsequent deploys.

  Due to this, SLES sets up EDB repositories without using the script.

  References: TPA-689.

- Fix documentation for `efm_conf_settings`

  Previously, documentation stated
  ```
  You can use efm_conf_settings to set any parameters, whether recognised by TPA or not.

  Where needed, you need to quote the value exactly as it would appear in efm.properties
  ```

  However, the `efm.properties.j2` template uses the values from `efm_conf_settings` as an Ansible dictionary,
  so the entries must be written in `key: value` form.

  ```yaml
  cluster_vars:
    efm_conf_settings:
      notification.level: WARNING
      ping.server.ip: <well known address in the network>
  ```

  References: TPA-886.

- Update `<clustername>.nodes` when new nodes are added to an existing EFM cluster

  When a new EFM node is added to `config.yml`, it is not listed in the
  `Allowed node host list` on the existing EFM nodes in the cluster.

  The task which executes `efm upgrade-conf` and propagates the changes from
  `/raw/<clustername>.properties` and `/raw/<clustername>.nodes` is now run
  when EITHER of these files are changed.

  This results in the new EFM node being written to the `<clustername>.nodes`
  file and `efm cluster-status` including it in the `Allowed node host list`.

  References: TPA-848.

### Bugfixes

- Fix shared_preload_libraries on patroni clusters

  Entries in shared_preload libraries are now treated correctly by patroni.
  This fixes a bug whereby adding the pglogical extension to a patroni
  cluster via config.yml would fail.

  References: TPA-573.

- Deploys fail for distributions which have no additional repository setup commands for extensions

  When `postgis` is added to `extra_postgres_extensions` or the `extensions`
  list of a database in `postgres_databases`, deploys fail for Debian,
  SLES and Ubuntu because their list of `repository_setup_commands` is
  empty (only RHEL has an additional command to run`crb enable`).

  This empty list of commands looped over and passed to the `command` module,
  which fails with `no command given`, resulting in deployment failure.

  As a result, the `Automatically run additional repository setup commands
  for recognized extensions` task is now skipped if the distribution has
  no additional commands to run.

  References: TPA-771, TPA-885.

- Use standard form of home directory for etcd

  When creating the etcd user, TPA now refers to its home directory without
  a trailing slash, matching the usage of other tools like 'useradd'.

  References: TPA-907.

- Set `bdr_client_dsn_attributes` as the default for `pgd_proxy_dsn_attributes` and `pgd_cli_dsn_attributes`

  Because pgd-proxy and pgd-cli are written in Go and use a Go driver,
  they do not support the full set of parameter keywords supported by
  libpq.

  In the case a cluster has installed pgd-proxy and/or pgd-cli and has
  configured `bdr_client_dsn_attributes` with parameters that the Go
  driver does *not* support, two new configuration variables must be
  included: `pgd_proxy_dsn_attributes` and `pgd_cli_dsn_attributes`,
  containing only additional DSN parameters that the Go driver
  supports.

  Conversely, if pgd-proxy and pgd-cli are installed and
  `bdr_client_dsn_attributes` does not include any Go-incompatible
  parameters, the connection strings for these tools will be configured
  with the attributes in `bdr_client_dsn_attributes`.

  This amends unexpected behavior where the `pgd_proxy_dsn_attributes`
  and `pgd_cli_dsn_attributes` were defaulting to empty strings when
  not defined, even though the user was expecting the parameters in
  `bdr_client_dsn_attributes` to be used.

  References: TPA-897, TPA-820, RT44819.

- Fix Postgres database creation

  In order to remove modules (`CREATE EXTENSION` is not run, e.g. `pg_failover_slots`)
  from the list of `extensions` specified for named databases under `postgres_databases`,
  the entire hash was modified. This introduced a bug, since a new hash was created
  that ONLY contained the database `name` and list of `extensions`, ignoring all other
  configuration settings for the database (`owner`, `template`, `encoding` etc).

  This resulted in databases being created with the default parameters rather than
  as configured.

  To fix this, the modules are removed from the list of extensions and the resulting
  list is passed to the task which runs CREATE EXTENSION.

  References: TPA-406, TPA-887.

- respect repmgr_use_slots when creating slots

  Fixed an issue whereby TPA attempted to create replication slots
  even when repmgr_use_slots was set to 0

  References: TPA-891.

- Add ssh port flag to Barman configuration

  The Barman configuration is now able to use custom ssh port set
  via the `cluster_ssh_port` in `config.yml`, which defaults to
  22 if it is not set.

  The `-p`/`--port` flags are now included in the `ssh` command in
  `barman.d.conf` and `barman-wal-restore`/`barman-wal-archive'
  commands respectively.

  References: TPA-900.

## v23.35.0 (2024-11-25)

### Notable changes

- Support PostgreSQL, EDB Postgres Extended, and EDB Postgres Advanced Server 17

  Clusters can be configured to use PostgreSQL, EDB Postgres Extended and
  EDB Postgres Advanced Server version 17.

  Barman no longer needs to install the postgres server package to get
  the `pg_receivewal` binary when using EDB Postgres Advanced Server 17 or
  EDB Postgres Extended 17 since the binary has been added to the client
  package for these versions.

  Raise an architecture error when a cluster is configured with `repmgr`
  as the failover_manager as it is not available for Postgres 17.

  Updated documentation to reflect supported versions.

  References: TPA-803.

- Add new option when using etcd with HARP

  Add new optional var `harp_local_etcd_only` available when using etcd
  with HARP. This option tells HARP manager to connect to local etcd node.
  This recommendation follows the best practices learnt by doing the same
  when `bdr` as consensus procotol is being used.

  The default mode of adding multiple endpoints can lead to performance issues
  in some cases. This option is added to give more control to the user.

  References: TPA-821.

- Support STIG/CIS compliance

  TPA now supports command-line options to create a cluster configured
  to conform to many of the requirements of the STIG and CIS security
  standards.

  These options cause TPA to set many postgresql.conf settings as
  defined in the relevant standards, to install required extensions,
  to configure other aspects of system behaviour such as filesystem
  permissions and user connection limits, and to check for other
  requirements such as FIPS crypto standards which TPA can't directly
  impose.

  The clusters thus generated are not certified by TPA to conform to
  the standards, but much of the groundwork of creating a conforming
  cluster is now automated.

  References: TPA-366, TPA-836, TPA-837.

- Add support for PGD Lightweight architecture

  TPA is now able to generate a PGD Lightweight architecture comprised of
  three nodes in two locations (2 nodes in Primary and one in Disaster
  Recovery) designed to ease migrations from physical replication.

  Users can now run `tpaexec configure lw -a Lightweight --postgresql 15`.

  References: TPA-838.

- Have `configure` create a user-defined network on docker

  The configure command will now automatically add a named network and static IP addresses to config.yml
  when Docker is the selected platform.

  The network name is the same as the cluster name and the address range follows the existing semantics of the
  --network option with the exception that only one subnet is used for the whole cluster rather than one per
  location. If a subnet prefix is not specified by the user, TPA will attempt to select a prefix which results
  in a subnet large enough to fit the whole cluster.

  The key `ip_address` may now be used to specify a static IP for a Docker instance as long as a named network
  is specified in the config.yml.

  References: TPA-261, TPA-407, TPA-434.

### Minor changes

- Support RedHat Enterprise Linux 9 for ARM architectures

  Packages are now published targeting RHEL 9 ARM64, and TPA should support
  deployments using this architecture and OS.
  Also updated the list of supported AWS images to include the RedHat 9
  ARM64 AMI provided by Amazon.
  The default `instance_type` for ARM64 EC2 instances has been updated
  from `a1` to `t4g`, which is the current generation processor available
  for burstable general purpose workloads.

  References: TPA-780.

- Added experimental support for using an existing Barman node as backup node in new cluster

  When using an existing Barman node as a backup node in a new cluster, users
  can set `barman_shared: true` in the Barman instance's vars with the platform
  set to `bare` and other information supplied as usual for bare instances.

  This change allows TPA to skip some configuration steps that would
  otherwise fail due to usermod issues, as the Barman user already has
  running processes from previous deployments.

  The shared Barman instance is treated as a bare instance, so the required
  access, including the Barman user's access to the target PostgreSQL
  instances, must be already in place. Copying the Barman user's keys from
  the original cluster to the new cluster can be used to achieve this,
  see the Barman section of the TPA documentation for detailed information.

  References: TPA-777, RT37792.

- Only add nodes with `efm` role to cluster `efm.nodes` file

  A support ticket questioned why the `pemserver` and `barman` nodes are
  added to the `Allowed node host list` in EFM when they are not
  relevant to EFM functions. Refactored the task that writes the `efm.node`
  configuration to only include those nodes that have `efm` in their list
  of roles.

  References: TPA-817, RT40645.

- Remove deprecated `PermissionStartOnly` in postgres.service.j2 template

  `PermissionsStartOnly` has been deprecated and is now achieved via
  `ExecStartPost=+/bin/bash...` syntax

  References: TPA-762.

- Improve postgres-monitor script

  Improve postgres-monitor script to better manage recoverable errors and
  add retries on network errors to ensure that it won't return failure when
  it just didn't allow enough time for postgres service to  be fully started.

  References: TPA-796, RT39191.

- Enable EFM probes when a PEM agent is registered on an EFM node

  The `--efm-install-path` and `--efm-cluster-name` flags are set when a
  PEM server is registered on an EFM node.

  The `Streaming Replication`, `Failover Manager Node Status` and
  `Failover Manager Cluster Info` probes are enabled when a PEM agent is
  registered on an EFM node.

  References: TPA-586.

- The `barman` Postgres user should not be a superuser

  Certain required privileges are granted to Postgres role, `barman_role`, which is
  then granted to the `barman` Postgres user. This avoids creating the `barman`
  user as a superuser. This role can also be granted to other Postgres users
  by adding it to their `granted_roles` list using `postgres/createuser`.

  The `barman_role` is created as part of the Barman tasks; if Barman is not
  used, this role will not be created. Therefore, the task that grants privileges
  to this role is only executed if the `barman_role` username is in the list
  of Postgres users that are created.

  The 'barman' user now has `NOSUPERUSER` explicitly specified as a role attribute.
  If a cluster was deployed with a previous TPA version (which created the 'barman'
  user as a superuser), deploying with this version will remove the `superuser`
  role attribute from the `barman` user.

  References: TPA-148, TPA-818.

- Add `postgis` to list of recognized extensions

  The PostGIS package will automatically be added when a user specifies
  `postgis` as an entry in either `postgres_extensions` or the list of
  extensions named under `postgres_databases`.

  Also enables the CRB (Code Ready Builder) repository for RHEL-compatible
  distributions so PostGIS dependencies can be installed.

  References: TPA-771.

- Allow multiple addresses to be supplied with hostnames

  When using the `--hostnames-from` option to `tpaexec configure`, you
  can now include two ip addresses on each line, which will be included
  in the generated config.yml as public_ip and private_ip.

  References: TPA-841.

- Make `password_encryption` algorithm for `efm` Postgres user configurable.

  Expose a configurable `efm_user_password_encryption` variable which should
  be set to either `'md5'` or `'scram-sha-256'` depending on user requirements.
  This controls the `auth-method` for the `efm` Postgres user in `pg_hba.conf`
  and the algorithm used for generating it's encrypted password.

  In clusters deployed with `compliance` configured to `stig`, the 'efm' Postgres
  user's `auth-method` in `pg_hba.conf` will be set to `scram-sha-256` since
  FIPS-enabled operating systems do not allow `md5` to be used.

  References: TPA-832, TPA-836.

### Bugfixes

- set pem_python_executable outside pkg role

  Fixed a bug whereby if the user excluded the `pkg` selector, later
  pem-related tasks would fail because the pem_python_executable fact
  had not been set.

  References: TPA-814.

- `primary_slot_name` added for EFM compatibility interferes with `bdr_init_physical`

  Previously, the `primary_slot_name` configuration task runs when the
  `failover_manager` is NOT `repmgr`; both `efm` and `patroni`
  use `pg_basebackup` which, unlike `repmgr`, does not configure a
  `primary_slot_name` on the primary node when creating a replica.
  This is to ensure the old primary uses a physical slot for replication
  during a switchover.

  However, this also caused the task to run when the `failover_manager` is `bdr`.
  When `bdr_init_physical` was used on PGD cluster nodes, initialisation failed
  because it used a non-existent slot.

  This is fixed by conditionally running the task which configures the `primary_slot_name`
  when the `failover_manager` is explicitly `efm` or `patroni` to avoid setting it unnecessarily.

  References: TPA-712, TPA-825, RT36064.

- Clear error message stack after each task

  Fixed an issue whereby in some cases error messages would be repeated
  even after successful tasks.

  References: TPA-812.

- Fix tpaexec test for pgd-proxy config verification

  Fixed a bug whereby the test that ensures the current pgd-proxy configuration
  matches the expected configuration would fail for version < 5.5.0. This fix
  ensures that TPA won't try to query configuration keys added in version 5.5.0.

  References: TPA-819.

- Enable new replicas in patroni clusters

  Fixed an issue whereby new replicas in patroni clusters would fail
  with errors related to replication slots.

  References: TPA-792, TPA-781.

- Add `pem-agent` role on barman nodes at most once for M1 architecture

  If `--enable-pem` and `--enable-pg-backup-api` are passed to `tpaexec configure`,
  `pem-agent` is added twice to the `barman` node if it is also a `witness`.
  Fixed by by consolidating both `if` statements together to only evaluate
  the conditions once.

  References: TPA-793.

- Download correct `bash-completion` package version

  If the `pgdcli_package_version` is specified in `config.yml`, the
  `bash-completion` package is incorrectly named because the
  `packages_for` filter erroneously appends the `pgdcli_package_version`
  to the  package name. This results in an attempt to download a nonexistant
  package.

  The `bash-completion` package is now appended to the list after the
  `packages_for` filter, since it's version is independent from the
  `pgdcli_package_version`.

  References: TPA-794, RT38773.

## v23.34.1 (2024-09-10)

### Bugfixes

- Running deploy after a switchover fails for nodes with `efm-witness` role

  The `upstream-primary` for EFM nodes is determined using the facts
  gathered from Postgres. This fails for nodes with `efm-witness` roles
  since they do not have Postgres. The task to determine upstream-primary
  is now run only on nodes with `primary` or `replica` roles

  References: TPA-580, TPA-789, TPA-798.

## v23.34 (2024-08-21)

### Notable changes

- Allow cert authentication on pgbouncer

  pgbouncer can now use cert authentication when connecting to its
  postgres backend. This is particularly useful with FIPS; it's
  required because the authentication algorithm is also changed, from
  md5 to scram-sha-256. The variable
  `pgbouncer_use_cert_authentication` must be defined to true in
  cluster_vars, should someone decide to enable this mode. When this
  mode is enabled, TPA will create a CA and two more certificates
  replacing the self-signed certificate created by default in all
  clusters.

  Change requires a postgres restart.

  References: TPA-650.

- Remove support for Raid volume creation on AWS

  TPA no longer supports RAID creation on AWS. All EBS volumes are automatically
  replicated across different servers which might be seen as redundant if during
  or before boot, a RAID device is provisioned. If anyone despite this level of
  default availability provided by AWS still requires a form of software RAID,
  the device must be created manually and configured to be used by TPA afterwards.

  References: TPA-13.

- Change default output to TPA's own format

  Ansible's default output plugin shows a lot of information, much of
  which is useful when debugging but obscures the flow of information if
  you just want to see what TPA is doing. TPA now has its own output
  plugin, which shows one line of information per task, omitting tasks
  for which even one line would be uninformative. The lines are indented
  to enable TPA's control flow to be visible, and include colour-coded
  counts of successful, skipped, and ignored hosts.

  The fuller output can be turned on by setting TPA_USE_DEFAULT_OUTPUT=true
  in your environment, or by adding the -v switch to the command line.

  References: TPA-673, TPA-778.

### Minor changes

- Run efm upgrade-conf on new clusters

  Run the efm upgrade-conf on new cluster deployments to benefit
  from the comments and inline documentation that are added to
  both <cluster_name>.properties and <cluster_name>.nodes files.

  References: TPA-707.

- Add efm-pre-config hook

  The efm-pre-config hook runs after efm has been installed and its
  configuration directory and user have been created, but before efm is
  configured. It can be used to install custom efm helper scripts.

  References: TPA-791.

- Add support for passing options to register PEM agent

  Additional options can be included when registering PEM agents by
  listing them under `pemagent_registration_opts` in `cluster_vars`.

  References: TPA-584.

- Update upstream_primary after switchover

  The `upstream_primary` is now correctly updated after switchover,
  resulting in the correct `auto.reconfigure` setting be set on replicas.
  Standbys now follow the new primary.

  References: TPA-580.

- Allow customer's to use their own SSL certificates on the PEM server

  Users can include the names of the certificate and key pair for use on the PEM server in `config.yml`
  under the cluster_vars or pem-server instance vars `pem_server_ssl_certificate` and `pem_server_ssl_key`.
  TPA will copy them from the `ssl/pemserver` directory of the cluster directory to the PEM server and
  configure Apache/httpd accordingly.

  References: TPA-718, TPA-752, RT35811.

- Add missing properties to efm template

  Add properties that are present in EFM 4.9 that were not in the
  template already:

  enable.stop.cluster: boolean, default true
  priority.standbys: default ''
  detach.on.agent.failure: boolean, default false
  pid.dir: default ''

  On existing clusters, since this means a change in the EFM
  configuration, TPA will restart EFM services to make sure changes
  are applied.

  EFM agents only process the properties that they know about, so if
  the new properties are written out for an older version of EFM that
  does not use them, they will be ignored.

  References: TPA-776.

- Enable efm to use hostname instead of IP address as `bind.address`

  Add a new configure option to let efm setup the cluster using hostname
  resolution instead of IP addresses for `bind.address` value.

  Introduce `--efm-bind-by-hostname` for architecture M1 configure command and
  `efm_bind_by_hostname: true|false` in cluster_vars  section of config.yml.
  Defaults to `false` when omitted.

  References: TPA-758.

- Remove EFM dependency for resolving upstream_primary

  Previously, EFM was queried for the current primary on a deploy after
  a switchover. If EFM is not running, this will fail.
  Now the cluster_facts collected through Postgres are used to determine
  the current primary after a switchover, removing the dependency on EFM.

  References: TPA-789, TPA-580.

### Bugfixes

- Fixed an issue when backing up from a replica

  When taking backups from a replica, barman could fail when taking its
  initial backup by timing out waiting for WAL files. This is fixed by
  waiting for barman to complete its base backup before forcing a WAL
  segment switch.

  References: TPA-719.

- Ensure we flush handlers soon after finishing postgres configuration

  This problem manifested itself when a new node was added to a repmgr
  or efm cluster, TPA would fail to reload/restart postgres on
  existing nodes to re-read configuration changes and the new node
  would therefore fail to connect to the cluster.

  References: TPA-781.

- Ignore proxy settings when accessing the Patroni API

  The Ansible default is to use a proxy, if defined. This does not
  work in the (rather common) case of an airgapped environment that
  needs a proxy to download packages from the internet, because the
  proxy also intercepts (and disrupts) calls to the Patroni API.

  References: TPA-790.

- Set appropriate PEM agent parameters monitored servers

  TPA broadly sets PEM agent parameters on all instances that are only
  appropriate for the pemserver instance. This is fixed by conditionally
  setting parameters in `agent.cfg.j2` based on whether or not the node
  is a pem-server.

  References: TPA-744.

- Fix incorrect detection of cgroup data

  Fix two cases of incorrect cgroup detection:
    - on MacOSX, we no longer try to read /proc/mounts
    - on systems where /sys/fs/cgroup is ro but mounts under it are rw, we
      now correctly detect this

  References: TPA-760.

- Fix missing pgd-proxy and pgdcli package name for SLES

  Add missing entries for pgd-proxy and pgdcli default package name when
  using SLES operating system as target for cluster nodes.

  References: TPA-768.

- Fix witness node registration to repmgr

  Ensure that `repmgr witness register` command is used with the correct postgres_port value
  even when using non-default postgres port for the upstream_primary postgres.

  References: TPA-772.

- Honour failover_manager when overriden at instance level for PGD instances

  Allow failover_manager override to `repmgr` to work correctly when
  set at instance level for subscriber-only nodes and their replicas
  in PGD clusters.

  References: TPA-767.

- Fix tpaexec test for pgd-proxy read_listen_port check

  Ensure we can verify the actual config set on pgd-proxy nodes for the newly added
  `read_listen_port` option in pgd-proxy.

  References: TPA-775.

- Explicitly install packages for PEM web server

  PEM 9.7.0 no longer depends on Apache at a package level therefore
  to use Apache as the web server we install the packages explicitly.
  This prevents deploy failing with PEM 9.7.0 or later.

  References: TPA-795.

## 23.33 (2024-06-24)

### Notable changes

- Add support for ARM64 in Debian 12 (Bookworm)

  This debian version is the first in its kind to receive full EDB support
  on arm64 devices.

  References: TPA-528.

### Minor changes

- Change haproxy_bind_address when Patroni is failover_manager

  The default value of `haproxy_bind_address` (`127.0.0.1`) does not allow for
  communication between Postgres nodes and haproxy nodes.
  The bind address is now set to `0.0.0.0` when Patroni is the failover manager.
  Users should change this value to something more restrictive and
  appropriate for their cluster networking.

  References: TPA-720.

- Basic integration between Patroni and PgBouncer

  The `--enable-pgbouncer` option of `tpaexec configure` is made available so
  users can easily create a cluster with PgBouncer. When given through the
  command-line, TPA will add the `pgbouncer` role to the Postgres hosts and
  configure PgBouncer to pool connections for the primary node.

  When adding PgBouncer nodes in a Patroni enabled cluster, TPA
  configures Patroni with a `on_role_change` callback. That callback takes
  care of updating the primary connection info in the PgBouncer nodes in
  response to failover and switchover events.

  References: TPA-754.

- Various task selection fixes

  Task selectors are now consistently applied in the final stage of
  deployment. Consistency of task selectors in the tests is improved
  and the examples of task selectors in the docs are now correct.

  All deploy-time hooks now have corresponding task selectors.

  References: TPA-713.

- Support configuring read-only endpoints on PGD proxy nodes

  PGD version 5.5 allows for proxy nodes to be configured as read endpoints,
  which direct read-only queries to a shadow node. TPA supports this configuration
  option by setting a `read_listen_port` parameter under `default_pgd_proxy_options`
  and `pgd_proxy_options` in `config.yml`. This parameter is included by default when
  the PGD version is >= 5.5.

  Users can also specify the port numbers by passing `--proxy-listen-port`
  and `proxy-read-listen-port` arguments to the `tpaexec configure` command.

  References: TPA-722.

- Make barman-cli package subject to barman_package_version

  If barman_package_version is set, TPA will now look at it when looking
  for the barman-cli package as well as for barman itself. This resolves
  an inconsistency which caused clusters using the downloader to fail when
  barman_package_version was used.

  References: TPA-749.

- Force barman 3.9 when installing rpms from PGDG

  To work around broken barman 3.10 packages in the PGDG repos, TPA
  now installs version 3.9 of barman if using PGDG repos on an
  RHEL-family system. This behaviour can be overridden by explicitly
  setting barman_package_version in config.yml .

  References: TPA-750.

- Add support for `postgres_wal_dir` in Patroni deployments

  When a custom `postgres_wal_dir` is specified in TPA configuration, TPA will
  make sure to relay that option to the corresponding settings in the Patroni
  configuration file.

  That way, if Patroni ever needs to rebuild a standby on its own, out of TPA,
  the standby will be properly set up with a custom WAL directory.

  References: TPA-741.

- Allow the user to choose between `edb-patroni` and `patroni` packages

  EDB now produces its own `edb-patroni` package instead of rebuilding the
  `patroni` packages from PGDG. As a consequence, TPA was changed to allow
  users to select between `patroni` and `edb-patroni` packages.

  The selection is made through the new TPA setting `patroni_package_flavour`,
  which can have one among the following values:

  * `edb`: Install `edb-patroni` (using EDB repositories). This requires the
    user to configure `edb_repositories` TPA setting;
  * `community`: Install `patroni` package (using PGDG repositories). This
     requires the user to configure `PGDG` repository in either
     `apt_repository_list`, `yum_repository_list` or `suse_repository_list`
     TPA settings, depending on the target operating system.

  Note that you can change the package flavour at any time. TPA is able to
  transparently migrate between flavours. You only need to make sure the
  appropriate repositories are configured.

  For TPA clusters which have no `patroni_package_flavour` set in the
  configuration file, TPA will attempt to infere the flavour based on the
  configured repositories. If EDB repos are configured, `edb` flavour is
  assumed, otherwise `community` flavour.

  References: TPA-725.

### Bugfixes

- Fixed an issue whereby docker provisioning failed with "read-only file system"

  On host systems running cgroup1 with docker containers running recent
  OS images, `tpaexec provision` could fail to provision containers
  with an error message like "mkdir /sys/fs/cgroup/tpa.scope: read-only
  file system". TPA will now detect this case and avoid it.

  References: TPA-740.

- Clear error message when running cmd or ping before provision

  References: TPA-733.

- Fixed permissions for harp dcs user

  Fixed an issue whereby required permissions on functions in the bdr database
  were not being granted to the harp dcs user on a witness node.

  References: TPA-746.

## v23.32 (2024-05-14)

### Notable changes

- Flexible M1 architecture

  The M1 architecture now supports the following additional arguments to
  `tpaexec configure`:

  --location-names
  --primary-location
  --data-nodes-per-location
  --witness-only-location
  --single-node-location

  By combining these arguments, various layouts can be specified.

  References: TPA-333.

- Add support for Debian 12 x86

  Now it's posible to enjoy tpaexec packages for bookworm but also create
  and manage clusters in either docker and AWS.

  References: TPA-717.

- Introduce support for ppc64le

  Customers running on ppc64 infrastructure can now install and use tpaexec
  directly from our packages. Thanks to this new advance, the gap between
  x86_64 and ppc64le regarding accessibility of software has been reduced.

  References: TPA-675.

- Support cgroups v2 systems for the docker platform

  TPA can now provision docker clusters on hosts running cgroups 2,
  for all systems except RHEL 7. On newer systems (RHEL 9 or Ubuntu 22.04),
  TPA will use cgroups 2 scopes for additional isolation between the host
  and the containers.

  References: TPA-441.

### Minor changes

- Document instructions for creating an Execution Environment (EE)

  TPA version 23.30 introduced the support for Ansible Automation
  Platform (AAP) version 2.4. This version of AAP makes use of EE to
  run ansible playbooks. This change includes updates to the tower/AAP
  documentation to include instructions on creating your own EE.

  References: TPA-708.

- Add useful extensions by default when role is pem-agent

  The `sql_profiler`, `edb_wait_states` and `query_advisor` extensions
  are automatically included for any `pem-agent` node.

  The list of default extensions for pem-agent nodes is overridable by
  including a list of `pemagent_extensions` in config.yml.

  If this list is empty, no extensions will be automatically included.

  References: TPA-336.

- Update AWS AMI versions

  AWS AMI versions for certain distributions will be out of date, so each
  supported AMI was updated to the latest version.

  References: TPA-710.

- Install chrony NTP service by default

  TPA will install chrony during deploy now keeping the default config upon
  all except on AWS where we point to Amazon Time Sync service.

  References: TPA-93.

- Add --force option to `tpaexec relink`

  By default, relink doesn't modify targeted files if they already
  exist. With --force, relink removes all existing targeted files then
  recreates them.

  --force is needed to update AAP-enabled cluster directories after
  TPA package upgrade and is also useful for rescuing a cluster that
  has been broken by manual intervention.

  References: TPA-706.

- Add `pg_failover_slots` to recognized extensions

  pg_failover_slots is a module, so CREATE EXTENSION cannot be run
  for its entry in either `postgres_extensions` or the list of
  extensions named under `postgres_databases`.

  A key-value pair of `module: true` is included with its entry in the
  `default_postgres_extensions_dictionary`.

  Logic is added to construct a list of extensions flagged `module`
  and remove the entries from the `postgres_extensions` and extensions
  under `postgres_databases` if necessary.

  The required package and shared_preload_library entry are included and
  CREATE EXTENSION is not run for `pg_failover_slots`.

  References: TPA-406.

- Add ip_address to the ip_addresses list

  If the key `ip_address` is defined for a node, add a corresponding entry
  to `ip_addresses`. This ensures that TPA can correctly work out whether
  streaming is working correctly when re-running deploy on an existing cluster.

  This fixes error messages like "Unrecognised host=10.136.4.247 in
  primary_conninfo" for nodes with `ip_address` defined.

  References: TPA-711, RT103488.

- Use archive.debian.org to get buster backports on aws

  The backports repository for debian 10 (buster) is no longer available
  on deb.debian.org but the standard AWS AMI still refers to it, so we
  modify /etc/apt/sources.list accordingly before attempting apt operations.

  References: TPA-715.

- Prevent deployment failing on AWS when `assign_public_ip:no` is set

  When AWS was selected as platform and `assign_public_ip` was set to no,
  there were some cases where tpa was still looking for a public IP. This
  change now prevents that.

  References: TPA-666.

- Change to sourcedir when compiling BDR from source

  Move to the location where the source code has been downloaded
  before compiling BDR instead of using a relative path.
  This decreases the chances of picking a wrong Makefile or worse,
  ending in a broken path.

  References: TPA-153.


### Bugfixes

- Suppressed 2q token error message

  Fixed an issue whereby an error would be raised if the user had an
  expired subscription token for 2q repositories, even if their
  configuration didn't use those repositories.

  References: TPA-705.

- Fix formatting of `line` option for `lineinfile` command

  The task was skipped because the command was incorrectly formatted,
  resulting in the restore_command override not being removed from
  `postgresql.auto.conf`

  References: TPA-691.

- Fix problems with custom barman and postgres users

  Fixed problems with various roles that caused mixed errors when
  trying to use custom users for barman and postgres, thereby
  resulting in a failed deployment.

  References: TPA-704, TPA-151.

- Fix relink error when upgrading

  Fixed an error whereby `tpaexec upgrade` could invoke the relink
  script in a way which caused an error and showed an unhelpful usage
  message for `tpaexec relink`.

  References: TPA-721.

## 23.31 (2024-03-19)

### Bugfixes

- Fix errors in conditionals

  Fixes to syntax errors in some conditionals which could stop a deploy
  from running.

  References: TPA-702.

## v23.30 (2024-03-19)

### Notable changes

- Remove support for ansible versions less than 8

  Ansible 2.9 is no longer supported, neither as the community
  distribution nor as the 2ndQuadrant fork.
  Please note that, per the previously issued deprecation notice,
  this release completely removes support for 2ndQuadrant Ansible,
  which is no longer maintained. In addition, after Ansible 8 became
  the default in version 23.29, this version requires Ansible 8 or
  newer. To ensure you have a compatible Ansible version, please run
  tpaexec setup after updating TPA as detailed in the documentation.

  Users who have been using the `--skip-tags` option to `tpaexec
  deploy` should move to the new `--excluded_tasks` option.

  References: TPA-501, TPA-686.

- Generate an Execution Environment image for Ansible Automation Platform support

  TPA now generates a custom Execution Environment docker image to be
  used in Ansible Automation Platform 2.4+ (Controller version 4+).
  This image contains everything needed to run deployments via AAP.
  This image is built using ansible-builder and either redhat
  ee-minimal-rhel9 image or a python-alpine lightweight base image.

  References: TPA-679, TPA-680, TPA-682.

- Task selectors replace ansible tags

  Selective execution of tasks is now supported using custom selectors
  rather than ansible tags.

  To run only tasks matching a certain selector:

    tpaexec deploy . --included_tasks=barman

  To skip tasks matching a certain selector:

    tpaexec deploy . --excluded_tasks=ssh

  Task selectors can also be used by specifying the `excluded_tasks` or
  `included_tasks` variables in config.yml .

  References: TPA-657.

### Minor changes

- Improve extension configuration

  Automatically handles adding package names and shared preload
  library entries for a subset of extensions.

  For these specific extensions, only the extension name is needed in
  the `extra_postgres_extensions` list or the the `extensions` list of
  a database entry in `postgres_databases`.

  References: TPA-388, TPA-293.

- Add `bluefin` to list of recognized extensions

  The EDB Advanced Storage Pack package and shared preload library
  entry will automatically be added for `bluefin` when a user
  specifies it as an extension and the `postgres_version` is 15 or
  greater.

  References: TPA-307.

- Avoid synchronizing database structure to PGD witness nodes

  Currently, when creating a witness node, PGD will by default synchronize
  the source node's database structure. This is however not necessary
  and the synchronized schema will never be used or updated. To prevent
  this happening, explicitly set bdr.join_node_group()'s option
  "synchronize_structure" to "none" for witness nodes.

  References: TPA-665.

- Add option to provision without deploying

  If an instance has `provision_only: true` in config.yml, it will
  be provisioned as normal but not added to the inventory which is seen
  by `tpaexec deploy`.

  An example use for this is with a custom docker image to set up a
  testing environment.

  References: TPA-627.

### Bugfixes

- Fix preloads that differ from their extension name

  Addressed by TPA-388, the `default_postgres_extensions_dictionary`
  contains the correct shared preload library entry name for each
  extension.

  References: TPA-645.

## v23.29 (2024-02-15)

### Notable changes

- Support choosing Ansible version

  The `--ansible-version` argument to `tpaexec setup` now accepts `8` or `9`
  as valid ansible versions, as well as the existing `2q` or `community`, both
  of which imply ansible 2.9. The default is now `8`.

  Support for ansible 9 is experimental and requires python 3.10 or above.

  References: TPA-646.

- Support Keyring for cluster vault password storage

  Add support for system keyring to store cluster vault password by
  default. This leverages python keyring module to store vault
  password in the supported system keyring when `keyring_backend` is
  set to `system` (default for new clusters). This change does not
  impact existing clusters or any clusters that set `keyring_backend`
  to `legacy` in config.yml. `vault_name` setting in config.yml is
  used in combination with `cluster_name` to ensure uniqueness to
  allow provisioning for multiple clusters that all use the same
  `cluster_name` setting. Refer to tpaexec-configure.md for details.

  References: TPA-85.

### Minor changes

- Fix edb_repositories generated by reconfigure

  Ensure that edb_repositories already defined in config.yml are kept during reconfigure
  especially now that all cluster will use edb_repositories by default. Fixes bdr4 to pgd5
  upgrade scenario in air gapped environment.

  References: TPA-660.

### Bugfixes

- Improve error recognition in postgres-monitor

  postgres-monitor will now recognise the message "the database system is
  not yet accepting connections" as a recoverable error.

  References: TPA-658.

- Skip postgres/config/final role on replicas when upgrading

  References: TPA-639.

- Respect package versions in the downloader

  When using the downloader on a Debian-family system, we now perform our
  own fnmatch-style globbing on any package versions specified in
  config.yml, enabling constructions like `bdr_package_version: 4:5.0.*`
  to behave in the same way as when the downloader is not in use.

  References: TPA-583.

- Ensure that the downloader gets latest packages for Debian

  The downloader now runs apt-get update before fetching packages on Debian and Ubuntu systems

  References: TPA-575.

- Disable transaction streaming when camo is enabled

  Set `bdr.default_streaming_mode` to `off` when `--enable_camo` is given

  References: TPA-550.

- Detect selinux and act accordingly on barman servers

  In minimal_setup, populate ansible_facts.ansible_selinux.status as the full setup module would do.

  On a barman server with the backup api enabled, set the httpd_can_network_connect boolean if required.

  Fix the existing code to set selinux context on a barman server.

  References: TPA-491.



## v23.28 (2024-01-23)

### Notable changes

- TPA-648 Refactor deployment of Patroni clusters

  TPA now sets up replicas before handing over control of the cluster to
  Patroni, rather than setting up the primary only and letting patroni
  set up the replicas.

- TPA-309 Introduce harp_manager_user

  If harp_manager_user is defined in config.yml, TPA will create the
  user, belonging to the `bdr_superuser` role, and set HARP manager to
  operate as this user instead of as the postgres superuser.

### Minor changes

- TPA-157 New option postgres_log_file

  This option sets the postgres log file, whether logging through stderr
  or syslog. The default is '/var/log/postgres/postgres.log', the
  previously hard-coded value.

- TPA-601 New hook barman-pre-config

  This hook is invoked after Barman is installed and its user is set up
  but before it is configured. It can be used for installing
  certificate files or other tasks which need the barman user to exist
  but which must be done before Barman is started.

- TPA-641 Support specifying elastic IP address on AWS clusters

  The key `elastic_ip` on an instance in config.yml can be set to an
  elastic IP address that has already been allocated in order to assign
  it to this instance.

### Bugfixes

- Don't try to install repmgr on an efm cluster running postgres > 11.

- Exit successfully from a deployment when the deployment succeeds but
  we issue a warning about using 2ndQuadrant repositories.

- TPA-463, TPA-583 Interpret wildcards correctly on Debian-family
  systems when downloading packages for offline use.

- TPA-576 Use correct package names for repmgr when installing from PGDG
  repositories.

- TPA-593 Fix barman connection failure when using selinux and a custom
  barman home directory.

- TPA-638 Use correct cluster name in show-password and store-password
  commands when it is different from the directory name.

- TPA-642 Error out cleanly if unavailable 2ndQuadrant repository keys
  are required.

- TPA-644 Sanitise hostnames correctly when the
  --cluster-prefixed-hostnames option is used.

- TPA-656 Ensure packages are correctly copied to the remote host when
  upgrading a cluster using a local repo.

- Misc. documentation changes

## v23.27 (2023-12-19)

### Notable changes

- TPA-553 TPA support for v16 supported software

  Because v23.23 introduced the initial support for installing Postgres v16,
  this change makes sure that TPA correctly handles v16 supported software.

- TPA-562 TPA requires Python v3.9 to work

- TPA-582 Remove dependency on 2q repositories

  Newly configured clusters will now never use 2q repositories.

  The new `--replace-2q-repositories` argument to `tpaexec reconfigure`
  will remove 2q repositories from an existing config.yml and add
  suitable EDB repositories for the cluster's postgres flavour and BDR
  version, if applicable. `tpaexec deploy` will then apply these changes
  to the servers in the cluster.

- TPA-637 Allow a different Barman user when connecting to servers

### Minor changes

- TPA-467 Change octal integers to strings to abide by Ansible risky-octal linting

- TPA-609 No longer rely on Makefile to install tpaexec from source

- TPA-616 Allow deployment regardless of where dependencies originated

- TPA-618 Generate a primary_slot_name on primary for efm

  Generate a primary_slot_name also on primary node to be used in case of
  switchover, to ensure the switched primary will have a physical slot on
  the new primary.

- TPA-626 Improve CAMO commit_scope generation during reconfigure

  Ensure that commit_scope for CAMO enabled partners is generated using
  existing config options from older BDR versions when running tpaexec
  reconfigure command to prepare for major PGD upgrade. Improve default
  value when no previous config exist.

- TPA-631 Warn if existing cluster are stil using 2q repos

- TPA-634 and TPA 483 Support Oracle Linux 7, 8 and 9 on Docker platform

  Support for AWS platform is underway.

## Bugfixes

- TPA-560 Fix some patroni warnings

- TPA-629 Avoid OOM condition by reducing maintenance_work_mem by default

## v23.26 (2023-11-30)

### Minor changes

- Add --cluster-prefixed-hostnames option to `tpaexec configure`

  This makes it easy to avoid hostname clashes on machines hosting more
  than one docker cluster.

- TPA-617 Add packages to enable Docker builds on Mac OS X

- TPA-483 Support Oracle Linux 9 on the Docker platform

- TPA-608 Fix pemserver agent registration

  When there are multiple PEM servers in a cluster, ensure that the
  agent running on a server registers to its local server.

- TPA-628 Improve default CAMO settings for PGD 5

  Set timeout to 60s and require_write_lead to true.


### Bugfixes

- TPA-592 Use bdr_node_name in harp fencing/unfencing

  If bdr_node_name is different from the hostname, use it explicitly
  when fencing or unfencing a HARP node.

- TPA-558 Suppress automatic provision for some deploy options

  When options that will suppress the actual deployment run are given to
 `tpaexec deploy`, don't automatically run provision beforehand.

- TPA-614 Fix BDR 3 to PGD 5 upgrades for CAMO clusters

  When upgrading a BDR 3 cluster which uses CAMO to PGD 5, ensure that
  CAMO config is set up correctly.

- Misc. documentation changes


## v23.25 (2023-11-14)

### Notable changes

- TPA-445 Support upgrades from BDR 3.7 to PGD5

  A BDR 3.7 cluster created with BDR-Always-ON architecture, can now be
  upgraded to the PGD-Always-ON architecture, running PGD5, by using
  `tpaexec reconfigure` to generate a revised config.yml for PGD5 and then
  `tpaexec upgrade` to perform the upgrade.

  Minimum version for PGD5 to upgrade to needs to be 5.3.

  Please refer to the section `Upgrading from BDR-Always-ON to
  PGD-Always-ON` in `tpaexec-upgrade.md` in the documentation for details
  on the upgrade procedure.

  Note: The upgrade procedure for camo enabled clusters is not yet
  supported. This support will come in a later release.

### Minor changes

- TPA-552 Backport upgrade improvements to BDR-Always-ON

  A number of improvements were introduced to the upgrade process for BDR4
  to PGD5 upgrade as part of TPA-387 including improved checks for
  compatibility, simplified handling of components being upgraded, and
  using HARP fencing functionality to guard against writes being directed
  to nodes while they're being upgraded. This change backports some of
  those improvements to BDR-Always-ON upgrades also.

- TPA-603 Support installing PEM on SLES

- TPA-615 Set explicit permissions when creating filesystem objects

  Also partially covers TPA-467. More improvements in this area targeted
  for later versions.

- TPA-462 Add pgd-cli config symlink for pgd-cli v1

  Adds a symlink to the pgd-cli config file for v1 so it could be run
  without having to specify the path via `-f` switch.

- TPA-587 Set node kinds as part of BDR4 deployment and upgrade

  BDR 4.3.0 had introduced support for `alter_node_kind` to set nodes
  kinds as appropriate. This change ensures node kinds are correctly set
  for BDR-Always-ON clusters using BDR version 4.3 and above.

- TPA-604 Switch to using SP5 for SLES 15

  Default cluster configuration from now on will use SP5 when SLES 15 is
  requested.

- Misc. documentation changes

### Bugfixes

- TPA-611 Fix `tpaexec setup` problems for tpaexec-deps users

  v23.24 switched the default ansible installed as part of `tpaexec setup`
  command from 2q-ansible to community ansible which resulted in a
  checksum failure during `tpaexec setup` command for tpaexec-deps users.

- TPA-613 Make sure `pem_server_group` (if specified) applies to pemworker

- TPA-595 Make sure `sar` runs on all nodes

  sys/sysstat role in previous versions installed and configured `sar` but
  it would only set up the cron job responsible for sar on the barman node
  which meant `sar` won't run on other instances. Also instead of cronjob,
  use `systemd` timers for configuring sysstat.

- TPA-605 Remove references to defunct "shared" platform

## v23.24 (2023-10-17)

### Notable changes

- TPA-499 Change default ansible version to community ansible

  `tpaexec setup` now defaults to using community ansible rather than
  2ndQuadrant ansible. The option `--use-2q-ansible` can be used to
  force the use of 2ndQuadrant ansible, which is now deprecated and will
  be removed in a future release. If you are using `--skip-tags`, see
  [the install documentation](docs/src/INSTALL.md).

### Minor changes

- TPA-529 Remove unwanted EDB repositories

  When a repository has been removed from `edb_repositories` in config.yml,
  `tpaexec deploy` now removes it from the nodes.

- TPA-554 Fix harp configuration when proxy and manager are cohosted

  Detect when harp-proxy and harp-manager are running on the same node
  and use a different config file for harp-proxy.

- TPA-472 Update repositories as part of upgrade process

### Bugfixes

- TPA-532 Respect postgres_wal_dir in pg_basebackup invocation

- TPA-578 Accept repmgr as failover manager for subscriber-only nodes in
  BDR clusters

- TPA-594 Fix typo preventing build of ubuntu 22.04 docker images

- TPA-602 Reject the unsupported combination of the BDR-Always-ON
  architecture, the EDB Postgres Extended flavour, and PEM at
  configure-time.

## v23.23 (2023-09-21)

### Notable changes

- TPA-551 Add support for Postgres 16

  Accept `--postgres-version 16` as a valid tpa configure option.
  PG 16 support available for M1 for now. Support for PGD clusters awaits the release of EPAS and PGE version 16 (scheduled for later).
  Also, stop configuring legacy `dl/default/release` 2Q repository by default for it is no longer available for PG versions 16 and above.
  Since PG has removed `postmaster` symlink, make the change where relevant to use `postgres` binary instead.

### Minor changes

- TPA-534, TPA-535 Add SUSE entries for etcd and patroni package lists

- TPA-548 Adjust EFM dependency lists to use JDK 11 by default, except on
  platforms where it is not available (Debian 9 and Ubuntu 18.04)

- TPA-545 Don't exclude PGDG packages if no EDB repositories are in use

  When using EDB repositories, we exclude barman-related packages and
  psycopg2 packages from the PGDG repositories; if no EBD repositories
  are in use, we now don't exclude these packages.

### Bugfixes

- TPA-440 Ensure apache service is enabled and started for PEM

- TPA-471 Run pg-backup-api tests with correct permissions

- TPA-569 Ensure apache service is enabled and started for pg-backup-api

- TPA-527 Fix bdr.standby_slot_names and bdr.standby_slots_min_confirmed checks
  to use correct schema on bdr3 clusters

- TPA-564 Flatten configuration keys for extensions in postgres config

  Instead of supplying configuration keys for extensions as a nested
  dictionary, which doesn't work, we format them as

    extension_name.config_key: "value"

  and put them in a single flat list.

- TPA-536 Construct docker image names correctly

  A locally built docker base image has no digest, so we refer to it by
  its tag when building the final image.

## v23.22 (2023-09-05)

### Notable changes

- TPA-478 Use edb_repositories for M1 by default

  TPA now generates a default configuration for new M1 clusters to use
  the EDB repos 2.0. Access requires a subscription. For details, see
  https://www.enterprisedb.com/repos-downloads

  To use these new repos, you must obtain a subscription token from the
  URL above and "export EDB_SUBSCRIPTION_TOKEN=<your token>" before you
  run "tpaexec deploy".

  Existing clusters are unaffected by this change, regardless of their
  repository configuration.

  You can always override the default repository configuration by using
  `--edb-repositories standard` (or enterprise, depending on which repo
  your subscription provides access to).

  To avoid confusion, TPA does not permit EDB repos 2.0 to be configured
  with the old 2ndQuadrant repos on the same instance. You can specify a
  list of `--2Q-repositories` to use instead, but only if you do not
  specify any `--edb-repositories`.

  (PGD-Always-ON and BDR-Always-ON clusters are unaffected; the former
  will always use EDB repos 2.0, while the latter uses the 2ndQuadrant
  repos, together with EDB repos 1.0 for EPAS.)

### Minor changes

- TPA-526 Make --failover-manager a mandatory configure option for M1

  You must now choose between efm, patroni, and repmgr when generating a
  new cluster configuration. Note that repmgr is not supported for use
  with EPAS clusters.

- TPA-490 Add bash-completion support for pgd-cli with PGD5

### Bugfixes

- TPA-523 Allow creating a replica of a [bdr,subscriber-only] node

  The earlier code incorrectly required 'subscriber-only' to be set on
  the replica, instead of the upstream instance.

- TPA-156 Skip some inapplicable tasks while running in containers

  TPA would skip certain tasks when it knew that the target instances
  were containers, but it would not do so if you deployed to containers
  with `platform: bare` set. Now it uses systemd-detect-virt to decide
  whether to skip those tasks (like setting the hostname or sysctls).

- TPA-444 Ensure consistent permissions for /etc/edb

  Earlier, if you added the pgd-proxy role to a data node in a deployed
  PGD5 cluster, pgd-proxy would fail to start because it did not have
  permissions to open pgd-proxy-config.yml.

- TPA-447 Ensure consistent permissions for /var/log/postgres

  Earlier, the directory could end up with the inappropriate mode 0600
  if a strict umask was set.

- TPA-549 Fix problem with Barman registration for pemagent

  Earlier, repeating `tpaexec deploy` on a Barman instance correctly
  registered with PEM would lose the Barman configuration.

## v23.20 (2023-08-01)

### Notable changes

- TPA-387 Allow upgrades from BDR4 to PGD5

  A cluster created with the BDR-Always-ON architecture, running BDR4,
  can now be upgraded to the PGD-Always-ON architecture, running PGD5,
  by running the new command `tpexec reconfigure` to generate a revised
  config.yml and then `tpaexec upgrade`, which replaces `tpaexec
  update-postgres`, to perform the upgrade.

  The minimum version requirement to start the upgrade is BDR4.3. A
  cluster running an older version of BDR must be upgraded to BDR4.3
  before doing the major-version upgrade.

  Please refer to the section `Upgrading from BDR-Always-ON to
  PGD-Always-ON` in `tpaexec-upgrade.md` in the documentation for
  details on the upgrade procedure.

### Minor changes

- TPA-322 Add source validation

  The new subcommand `tpaexec info validate` runs a checksum over the TPA
  installation and confirms that it matches the one distributed with the
  package. This is not a security mechanism, but rather a way of
  confirming that an installation has not been altered when debugging
  unexpected behaviour.

- TPA-513 Work around broken OpenJDK dependencies on RHEL

  On RHEL8 or RHEL9, when installing EFM, we install OpenJDK as a
  prerequisite, which has a broken dependency on the tzdata-java
  package. So we add tzdata-java explicitly to our package list.

- Bump PyYAML version from 6.0 to 6.0.1

- Update to the latest Debian AMIs for AWS clusters

- Run `tpaexec provision` automatically as part of `tpaexec deploy` or
  `tpaexec upgrade` if config.yml has changed

### Bugfixes

- TPA-521 Use correct user when running pgd-cli on pgd-proxy nodes

  When upgrading a PGD-Always-ON cluster with a pgd-proxy node which is
  not also a BDR node, we now run pgd-cli as a user which is guaranteed
  to exist.

- If the cluster directory has been set up as a git repository, commit
  changes made by `tpaexec relink` correctly

## v23.19 (2023-07-23)

### Notable changes

- TPA-455 Allow physical standby HA for 'subscriber-only' nodes

  'subscriber-only' nodes in a PGD cluster only receive data, which
  makes them a good choice as CDC sources in PGD clusters.  This change
  allows creating physical replicas of subscriber-only nodes, so that
  a replica with the same LSNs is available in case of a failure of a
  subscriber-only node used as a CDC source.

- TPA-453 Accept `--enable-harp-probes` and `--enable-pgd-probes`
  configure options to enable http(s) health probes for harp-proxy and
  pgd-proxy respectively

  These configure options introduce `harp_http_options` and
  `pgd_http_options` settings respectively in the config.yml with minimal
  default options for health probes. See harp.md and pgd-proxy.md
  for details on configuring these options in TPA. For further details on
  health probes usage, consult product documentation for HARP and PGD
  Proxy.

- TPA-392 Introduce initial support for Patroni for M1 clusters

  Accept `--enable-patroni` configure option to enable patroni as the
  failover manager for M1 clusters.  Alternatively, set `failover_manager:
  patroni` in config.yml to enable Patroni support. The initial support is
  for experimental purposes and not recommended for production deployment
  yet. For more details of Patroni support in TPA, refer to patroni.md.

### Minor changes

- TPA-410 Select correct debug package suffix on Debian-like systems

  On Debian-like systems, fix the package selection code so we use `-dbg`
  rather than `-dbgsym` for certain packages where applicable. Previously,
  we always looked for `-dbgsym` packages when installing EPAS, but now
  the same logic applies to EPAS as for other flavours.

- TPA-451 Restrict the character limit for the name of the downloader
  Docker container to a maximum of 64 characters

  When using `tpaexec download-packages` command, the host name for the
  downloader container is formed by adding `-downloader` to the cluster
  name; in the case of a systematically generated cluster name, this can
  result in a name longer than Docker's maximum 64-character limit and
  somewhat confusing error. TPA now simply truncates the name to 64
  characters if necessary when setting the details for the downloader.

- TPA-465 Don't allow hyphens in primary_slot_name

  Our default_primary_slot_name gets set to the inventory_hostname which
  could be using hyphens but Postgres does not accept that and it would
  result in a warning similar to:

      WARNING:  replication slot name \"tpa_amva-mnl-feather\" contains
      invalid character
      HINT:  Replication slot names may only contain lower case letters,
      numbers, and the underscore character.

- TPA-489 Allow version setting for edb-pgd-proxy and edb-bdr-utilities.

  This allows installing specific versions of the named packages instead
  of always installing the latest version.

- TPA-481 Bump default EFM version to 4.7

- TPA-479 Misc. code tidying related changes

- Misc. documentation improvements

### Bugfixes

- TPA-457 Fix regression in PGD 3.7 to 4 upgrades. This was a recent
  regression in 23.18

- TPA-452 Don't use underscore in CN for PEM agent's SSL certificate

  Per RFC 952, hostnames and subsequent CNs can only contain letters,
  digits and hyphens. Some platforms are more tolerant to the violation of
  this rule, on others it results in a error similar to:

      "msg": "Error while creating CSR: The label pemagent_ghzedlcmbnedb01 is not a valid A-label\nThis is probably caused because the Common Name is used as a SAN. Specifying use_common_name_for_san=false might fix this."}

- TPA-456 Fix wrong etcd service name for Debian platforms. This was a
  recent regression affecting Debian-like platforms and resulting in an
  error similar to:

    TASK [etcd/start : Ensure the service state could be found]
    fatal: [kinfolk]: FAILED! => {
        "assertion": false,
        "changed": false,
        "evaluated_to": false,
        "msg": "The systemd service for etcd could not be found"
     }

- TPA-464 Fix problems with installing PGDG etcd packages on RHEL 8

  TPA recently introduced support for installing etcd packages that are
  not specific to PGD installation; mainly for the patroni support in M1
  clusters, but that failed for RHEL 8 because it needs
  pgdg-rhel<ver>-extra repo for etcd package.

- TPA-358 Fix "Failed to commit files to git: b''" during configure

  TPA-238 introduced support for initialising cluster directory as a git
  repository and above error was reported in some scenarios when running
  `tpaexec configure` command. There was an an earlier attempt to fix
  the same problem in 23.17; but apparently it still appeared in some
  cases.

- TPA-403 Respect `generate_password: false` setting for postgres_users
  when generating passwords. Without the fix, TPA would generate and
  overwrite the user password

- Fix volume map creation on aws to take account of region. In v23.18,
  aws clusters in regions other than eu-west-1 would fail with error
  messages mentioning '/dev/sdf'.


## v23.18 (2023-05-23)

### Notable changes

- TPA-316 Support replica setup using pg_basebackup instead of repmgr

  TPA now uses pg_basebackup for initial replica creation instead of
  repmgr, except for postgresql versions before 12.

- TPA-101 Support deploying to SLES 15

  Pass `--os SLES` to `tpaexec configure` to deploy to SLES.

  The M1 and PGD-Always-ON architectures are supported on all platforms.

  Creation of local repositories (and therefore air-gapped installation)
  is not yet supported on SLES

### Minor changes

- TPA-412 Support deploying to RHEL 9

- TPA-418 Minor version upgrade support for PGD 5

- TPA-425 Improve tests run as part of `tpaexec test`

- TPA-101 Build packages to run TPA on SLES 15

- Various documentation updates

### Bugfixes

- TPA-439 Don't try to use 2q repositories on unsupported distributions

- TPA-443 Install server packages for pg_receivewal on older epas

  On barman servers, we need to install the postgresql server package
  for certain flavour/version/os combinations so that the pg_receivewal
  binary will be present. This fixes the logic to include the case of
  epas version < 13.

- TPA-448 Fix device lookup failures on AWS

  This fixes intermittent failures to create symlinks to block devices
  on AWS hosts, which manifested as successful provision followed by
  failing deployment.

## v23.17 (2023-05-10)

### Notable changes

- TPA-383 Require --pgd-proxy-routing global|local to be specified at
  configure time for PGD-Always-ON clusters

  This option determines how PGD-Proxy instances will route connections
  to a write leader. Local routing will make every PGD-Proxy route to
  a write leader within its own location (suitable for geo-sharding
  applications). Global routing will make every proxy route to a
  single write leader, elected amongst all available data nodes across
  all locations (i.e., all pgd-proxy instances will be attached to the
  top-level node group).

  (This option entirely replaces the earlier --active-locations option,
  and also resolves some problems with the earlier top-level routing
  configuration.)

- TPA-102 Support deploying to Ubuntu 22.04

  TPA can now provision and deploy nodes running Ubuntu 22.04 ("Jammy
  Jellyfish") on either docker containers or AWS.

### Minor changes

- Update AWS AMIs for RHEL7 and RHEL8

- Documentation improvements

### Bugfixes

- TPA-404 Don't remove groups from an existing postgres user

- Fix `Failed to commit files to git: b''` error from `tpaexec configure`;
  if the commit fails, the correct error message will now be shown

- TPA-416 Correctly sanitise subgroup names

  If subgroup names contain upper-case letters, lowercase them rather
  than replacing them with underscores.

- TPA-415 Ensure Postgres is correctly restarted, if required, after
  CAMO configuration

- TPA-400 Ensure etcd config changes are idempotent

  Enforce an ordering on the list of etc nodes and create data files
  with correct permissions, so that etcd doesn't get restarted
  unnecessarily on second and subsequent deployments.

## v23.16 (2023-03-21)

### Notable changes

- TPA-372 Use a single location by default for PGD-Always-ON clusters

  The default PGD-Always-ON cluster will now have one location with an
  associated subgroup containing 2 data nodes and 1 witness node.

- TPA-370 Run pgd-proxy on data nodes by default

  Adopt the old `--cohost-proxies` behaviour by running pgd-proxy
  on data nodes by default.

  Add a new option: `--add-proxy-nodes-per-location N` which will create
  separate proxy instances.

- TPA-371 Add a witness node automatically if `--data_nodes_per_location`
  is even and print a warning if you specify a cluster with only two
  locations

  Rename `--add-witness-only-location` back to `--witness-only-location`
  because we're NOT adding a location, but merely designating an already-named
  (in `--location-names`) location as a witness-only one.

### Minor changes

- TPA-368 Require both Postgres flavour and version to be specified explicitly
  at `tpaexec configure` time

  Here are some examples:

  * --postgresql 14
  * --edbpge 15
  * --epas 15 --redwood
  * --postgresql --postgres-version 14

- TPA-385 Improve both documentation and code around the use of the various
  different supported EDB software repositories

- TPA-374 Don't include PGDG repository by default for PGD-Always-ON clusters

### Bugfixes

- TPA-318 Use EFM by default to manage failover with EPAS

- TPA-378 Do not install pglogical for M1 architecture by default

## v23.15 (2023-03-15)

### Minor changes

- Update includes changes to dependency mappings

## v23.14 (2023-02-24)

### Bugfixes

- TPA-365 Don't set edb_repositories for non-PGD5 clusters

### Minor changes

- TPA-360 Use multi-line BDR DCS configuration in HARP's config.yml

## v23.13 (2023-02-23)

### Bugfixes

- TPA-362 Don't enable old EDB repo with PGD-Always-ON and `--epas`

- TPA-363 Fix error with PGD-Always-ON and `--postgres-version 15`

## v23.12 (2023-02-21)

### Notable changes

- TPA-180, TPA-342 Introduce full support for PGD5, including CAMO
  configuration support based on commit scopes

- Introduce support for EDB Postgres Extended repository and packages

### Minor changes

- TPA-270 Preliminary support for configuring multi-region AWS clusters

  Multi-region clusters require manual setup of VPCs and VPC peering, and
  editing config.yml to ensure subnets do not overlap.

- Enable proxy routing (and, therefore, subgroup RAFT) automatically for
  --active-locations, and remove the configure option to enable subgroup
  RAFT globally

### Bugfixes

- TPA-327 Ensure the EDB_SUBSCRIPTION_TOKEN is not logged

- TPA-303 Allow the user to suppress addition of the
  products/default/release repo to tpa_2q_repositories

- TPA-359 Ensure that nodes subscribe to bdr_child_group, if available

  In clusters with multiple subgroups, TPA did not expect instances to
  be subscribed to the replication sets for both the top group and the
  subgroup, so it would incorrectly remove the latter from the node's
  subscribed replication sets.

- TPA-354 Fail reliably with a useful error if Postgres doesn't start

  Due to an Ansible bug, the deployment would not fail if Postgres did
  not start on some instances, but did start on others (e.g., due to a
  difference in the configuration). Continuing on with the deployment
  resulted in errors when trying to access `cluster_facts` for the
  failed hosts later.

- Don't call bdr.alter_node_replication_sets() on witnesses for BDR 4.3+

  This adjusts to a new restriction in BDR versions where witness nodes
  are not handled with a custom replication set configuration.

- TPA-174, TPA-248 Replace harcoded "barman" references to enable use
  of the barman_{user,group} settings to customise the barman user and
  home directory

- TPA-347 Add shared_preload_libraries entries, where appropriate, for
  extensions mentioned under postgres_databases[*].extensions

- TPA-198 Ensure that pgaudit does not appear before bdr in
  shared_preload_libraries (to avoid a known crash)

- Fix syntax error (DSN quoting) in pgd-cli config file

- Sort endpoints in pgd-proxy config to avoid file rewrites

  This will likely require a pgd-proxy restart on the next deploy (but
  it will avoid unnecessary future rewrites/restarts on subsequent
  deploys).

- Fix an error while installing rsync from a local-repo on RH systems

- Fix an error with Apache WSGI module configuration for PEM 9 on Debian
  systems

- Don't remove the bdr extension if it has been created on purpose, even
  if it is unused.

## v23.11 (2023-01-31)

### Notable changes

- TPA-180 Introduce experimental support for PGD-Always-ON architecture (to be
  released later this year).

  PGD-Always-ON architecture will use the upcoming BDR version 5.
  Initial support has been added for internal purposes and will be improved in
  upcoming releases.

### Minor changes

- TPA-349 Bump dependency versions

  Bump cryptography version from 38.0.4 to 39.0.0

  Bump jq version from 1.3.0 to 1.4.0

- TPA-345 Change TPAexec references to TPA in documentation.

  Update the documentation to use 'TPA' instead of 'TPAexec' when referring
  to the product.

## v23.10 (2023-01-04)

### Minor changes

- TPA-161 Introduce `harp_manager_restart_on_failure` setting (defaults
  to false) to enable process restart on failure for the harp-manager
  systemd service

### Bugfixes

- TPA-281 Delete FMS security groups when deprovisioning an AWS cluster

  Fixes a failure to deprovision a cluster's VPC because of unremoved
  dependencies.

- TPA-305 Add enterprisedb_password to pre-generated secrets for Tower

- TPA-306 Prefer PEM_PYTHON_EXECUTABLE, if present, to /usr/bin/python3

  Fixes a Python module import error during deployment with PEM 9.0.

- TPA-219 Make pem-agent monitor the bdr_database by default on BDR
  instances

## v23.9 (2022-12-12)

### Bugfixes

- TPA-301 Fix auto-detection of cluster_dir for Tower clusters

  When setting cluster_dir based on the Tower project directory, we now
  correctly check for the existence of the directory on the controller, and
  not on the instances being deployed to.

- TPA-283 Add dependency on psutil, required for Ansible Tower.

- TPA-278 Remove "umask 0" directive from rsyslog configuration, which
  previously resulted in the creation of world-readable files such as
  rsyslogd.pid .

- TPA-291 Respect the postgres_package_version setting when installing
  the Postgres server package to obtain pg_receivewal on Barman instances.

## v23.8 (2022-11-30)

### Notable changes

- TPA-18 Support Ansible Tower 3.8

  This release supports execution of `deploy.yml` (only) on a `bare` cluster
  (i.e., with existing servers) through Ansible Tower 3.8.

  Install TPAexec on the Tower server and run `tpaexec setup` to create
  a virtual environment which can be used in Tower Templates to run
  TPAexec playbooks.

  Use the `--use-ansible-tower` and `--tower-git-repository` configure
  options to generate a Tower-compatible cluster configuration.

  For details, see [Ansible Tower](tower.md).

### Minor changes

- TPA-238 Initialise the cluster directory as a git repository

  If git is available on the system where you run TPAexec, `tpaexec configure`
  will now initialise a git repository within the cluster directory by default.
  If git is not available, it will continue as before.

  To avoid creating the repository (for example, if you want to store the
  cluster directory within an existing repository), use the `--no-git`
  option.

## v23.7 (2022-11-09)

### Notable changes

- TPA-234 Support the community release of Ansible 2.9

  TPAexec used to require the 2ndQuadrant/ansible fork of Ansible 2.9.
  In this release, you may instead choose to use the community release
  of Ansible with the `tpaexec setup --use-community-ansible`.

  For now, the default continues to be to use 2ndQuadrant/ansible. This
  will change in a future release; support for 2ndQuadrant/ansible will
  be dropped, and Ansible will become the new default.

### Minor changes

- TPA-209 Accept `--postgres-version 15` as a valid `tpaexec configure`
  option, subsequent to the release of Postgres 15

- TPA-226 Accept IP addresses in the `--hostnames-from` file

  Formerly, the file passed to `tpaexec configure` was expected to
  contain one hostname per line. Now it may also contain an optional IP
  address after each hostname. If present, this address will be set as
  the `ip_address` for the corresponding instance in config.yml.

  (If you specify your own `--hostnames-from` file, the hostnames will
  no longer be randomised by default.)

- TPA-231 Add a new bdr-pre-group-join hook

  This hook is executed before each node joins the BDR node group. It
  may be used to change the default replication set configuration that
  TPAexec provides.

- TPA-130 Use the postgresql_user module from community.postgresql

  The updated module from the community.postgresql collection is needed
  in order to correctly report the task status when using a SCRAM
  password (the default module always reports `changed`).

- TPA-250 Upgrade to the latest versions of various Python dependencies

### Bugfixes

- TPA-220 Ensure LD_LIBRARY_PATH in .bashrc does not start with ":"

- TPA-82 Avoid removing BDR-internal ${group_name}_ext replication sets

- TPA-247 Fix "'str object' has no attribute 'node_dsn'" errors on AWS

  The code no longer assigns `hostvars[hostname]` to an intermediate
  variable and expects it to behave like a normal dict later (which
  works only sometimes). This fixes a regression in 23.6 reported for
  AWS clusters with PEM enabled, but also fixes other similar errors
  throughout the codebase.

- TPA-232 Eliminate a race condition in creating a symlink to generated
  secrets in the inventory that resulted in "Error while linking:
  [Errno 17] File exists" errors

- TPA-252 Restore code to make all BDR nodes publish to the witness-only
  replication set

  This code block was inadvertently removed in the v23.6 release as part
  of the refactoring work done for TPA-193.

## v23.6 (2022-09-28)

### Notable changes

- TPA-21 Use boto3 (instead of the unmaintained boto2) AWS client library
  for AWS deployments. This enables SSO login and other useful features.

- TPA-202 Add harp-config hook. This deploy-time hook executes after HARP
  is installed and configured and before it is started on all nodes
  where HARP is installed.

### Bugfixes

- TPA-181 Set default python version to 2 on RHEL 7. Formerly, tpaexec
  could generate a config.yml with the unsupported combination of RHEL 7
  and python 3.

- TPA-210 Fix aws deployments using existing security groups. Such a
  deployment used to fail at provision-time but will now work as
  expected.

- TPA-189 Remove group_vars directory on deprovision. This fixes a
  problem that caused a subsequent provision to fail because of a
  dangling symlink.

- TPA-175 Correctly configure systemd to leave shared memory segments
  alone. This only affects source builds.

- TPA-160 Allow version setting for haproxy and PEM. This fixes a bug
  whereby latest versions of packages would be installed even if a
  specific version was specified.

- TPA-172 Install EFM on the correct set of hosts. EFM should be
  installed only on postgres servers that are members of the cluster,
  not servers which have postgres installed for other reasons, such as
  PEM servers.

- TPA-113 Serialize PEM agent registration. This avoids a race condition
  when several hosts try to run pemworker --register-agent at the same
  time.

## v23.5 (2022-08-22)

### Notable changes

- TPA-81 Publish tpaexec and tpaexec-deps packages for Ubuntu 22.04 Jammy
- TPA-26 Support harp-proxy and harp-manager installation on a single node.
  It is now possible to have both harp-proxy and harp-manager service running
  on the same target node in a cluster.

## v23.4 (2022-08-05)

### Bugfixes

- TPA-152 fix an issue with locale detection during first boot of Debian
  instances in AWS Hosts would fail to complete first boot which would
  manifest as SSH key negotiation issues and errors with disks not found
  during deployment. This issue was introduced in 23.3 and is related to
  TPA-38

## v23.3 (2022-08-03)

### Notable changes

- TPA-118 Exposed two new options in harp-manager configuration. The
  first sets HARP `harp_db_request_timeout` similar to dcs
  request_timeout but for database connections and the second
  `harp_ssl_password_command` specifies a command used to de-obfuscate
  sslpassword used to decrypt the sslkey in SSL enabled database
  connection

### Minor changes

- TPA-117 Add documentation update on the use of wildcards in
  `package_version` options in tpaexec config.yml. This introduces a
  warning that unexpected package upgrades can occur during a `deploy`
  operation. See documentation in `tpaexec-configure.md` for more info
- TPA-38 Add locale files for all versions of Debian, and RHEL 8 and
  above. Some EDB software, such as Barman, has a requirement to set the
  user locale to `en_US.UTF-8`. Some users may wish to also change the
  locale, character set or language to a local region. This change
  ensures that OS files provided by libc are installed on AWS instances
  during firstboot using user-data scripts. The default locale is
  `en_US.UTF-8`. See `platform_aws.md` documentation for more info
- TPA-23 Add log config for syslog for cluster services Barman, HARP,
  repmgr, PgBouncer and EFM. The designated log server will store log
  files received in `/var/log/hosts` directories for these services
- TPA-109 Minor refactoring of the code in pgbench role around choosing
  lock timeout syntax based on a given version of BDR

### Bugfixes

- TPA-147 For clusters that use the source install method some missing
  packages for Debian and Rocky Linux were observed. Debian receives
  library headers for krb5 and lz4. On RedHat derived OSs the mandatory
  packages from the "Development Tools" package group and the libcurl
  headers have been added
- TPA-146 Small fix to the method of package selection for clusters
  installing Postgres 9.6
- TPA-138 Addresses a warning message on clusters that use the "bare"
  platform that enable the local-repo configure options. As the OS is
  not managed by TPAexec in the bare platform we need to inform the user
  to create the local-repo structure. This previously caused an
  unhandled error halting the configure progress
- TPA-135 When using `--use-local-repo-only` with the "docker" platform
  and the Rocky Linux image initial removal of existing yum repository
  configuration on nodes would fail due to the missing commands `find`
  and `xargs`. This change ensures that if the `findutils` package
  exists in the source repo it will be installed first
- TPA-111 Remove a redundant additional argument on the command used to
  register agents with the PEM server when `--enable-pem` option is
  given. Previously, this would have caused no problems as the first
  argument, the one now removed, would be overridden by the second
- TPA-108 Restore SELinux file context for postmaster symlink when
  Postgres is installed from source. Previously, a cluster using a
  SELinux enabled OS that is installing postgres from source would fail
  to restart Postgres as the systemd daemon would be unable to read the
  symlink stored in the Postgres data bin directory. This was discovered
  in tests using a recently adopted Rocky Linux image in AWS that has
  SELinux enabled and in enforcing mode by default

## v23.2 (2022-07-12)

### Notable changes

- Add support for Postgres Backup API for use with Barman and PEM.
  Accessible through the `--enable-pg-backup-api` option.
- SSL certificates can now be created on a per-service basis, for
  example the server certificate for Postgres Backup API proxy service.
  Certificates will be placed in `/etc/tpa/<service>/<hostname>.cert`
  These certificates can also be signed by a CA certificate generated
  for the cluster.
- Placement of Etcd for the BDR-Always-ON architecture
  When using 'harp_consensus_protocol: etcd', explicitly add 'etcd' to
  the role for each of the following instances:
  - BDR Primary ('bdr' role)
  - BDR Logical Standby ('bdr' + 'readonly' roles)
  - only for the Bronze layout: BDR Witness ('bdr' + 'witness' roles)
  - only for the Gold layout: Barman ('barman' role)
  Credit: Gianni Ciolli <gianni.ciolli@enterprisedb.com>

### Minor changes

- Replace configure argument `--2q` with `--pgextended` to reflect
  product branding changes. Existing configuration will retain expected
  behaviour.
- Improve error reporting on Docker platform compatibility checks when
  using version 18 of docker, which comes with Debian old stable.
- Add some missing commands to CLI help documentation.
- Improved error reporting of configure command.
- Add initial support for building BDR 5 from source.
  Credit: Florin Irion <florin.irion@enterprisedb.com>
- Changes to ensure ongoing compatibility for migration from older
  versions of Postgres with EDB products.

### Bugfixes

- Fixed an issue which meant packages for etcd were missing when using
  the download-packages command to populate the local-repo.
- Fixed an issue affecting the use of efm failover manager and the
  selection of its package dependencies

## v23.1 (2022-06-20)

This release requires you to run `tpaexec setup` after upgrading (and
will fail with an error otherwise)

### Changes to package installation behaviour

In earlier versions, running `tpaexec deploy` could potentially upgrade
installed packages, unless an exact version was explicitly specified
(e.g., by setting postgres_package_version). However, this was never a
safe, supported, or recommended way to upgrade. In particular, services
may not have been safely and correctly restarted after a package upgrade
during deploy.

With this release onwards, `tpaexec deploy` will never upgrade installed
packages. The first deploy will install all required packages (either a
specific version, if set, or the latest available), and subsequent runs
will see that the package is installed, and do nothing further. This is
a predictable and safe new default behaviour.

If you need to update components, use `tpaexec update-postgres`. In this
release, the command can update Postgres and Postgres-related packages
such as BDR or pglogical, as well as certain other components, such as
HARP, pgbouncer, and etcd (if applicable to a particular cluster).
Future releases will safely support upgrades of more components.

### Notable changes

- Run "harpctl apply" only if the HARP bootstrap config is changed

  WARNING: This will trigger a single harp service restart on existing
  clusters when you run `tpaexec deploy`, because config.yml is changed
  to ensure that lists are consistently ordered, to avoid unintended
  changes in future deploys

- Add `tpaexec download-packages` command to download all packages
  required by a cluster into a local-repo directory, so that they can be
  copied to cluster instances in airgapped/disconnected environments.
  See air-gapped.md and local-repo.md for details

- Require `--harp-consensus-protocol <etcd|bdr>` configure option
  for new BDR-Always-ON clusters

  TPAexec no longer supplies a default value here because the choice
  of consensus protocol can negatively affect failover performance,
  depending on network latency between data centres/locations, so the
  user is in a better position to select the protocol most suitable for
  a given cluster.

  This affects the configuration of newly-generated clusters, but does
  not affect existing clusters that use the former default of `etcd`
  without setting harp_consensus_protocol explicitly

### Minor changes

- Install openjdk-11 instead of openjdk-8 for EFM on distributions where
  the older version is not available

- Accept `harp_log_level` setting (e.g., under cluster_vars) to override
  the default harp-manager and harp-proxy log level (info)

- Configure harp-proxy to use a single multi-host BDR DCS endpoint DSN
  instead of a list of individual endpoint DSNs, to improve resilience

- Omit extra connection attributes (e.g., ssl*) from the local (Unix
  socket) DSN for the BDR DCS for harp-manager

### Bugfixes

- Ensure that harp-manager and harp-proxy are restarted if their config
  changes

- Fix harp-proxy errors by granting additional (new) permissions
  required by the readonly harp_dcs_user

- Disable BDR4 transaction streaming when CAMO is enabled

  If bdr.enable_camo is set, we must disable bdr.default_streaming_mode,
  which is not compatible with CAMO-protected transactions in BDR4. This
  will cause a server restart on CAMO-enabled BDR4 clusters (which could
  not work with streaming enabled anyway).

## v22.14 (2022-05-16)

### Notable changes

- Add `--enable-local-repo` configure option to ship packages that you
  provide (in cluster_dir/local-repo) to a new local package repository
  on each instance in the cluster

- Add `--use-local-repo-only` option to create a local repo as described
  above and also disable all other repositories on the instance. In this
  case, the local repo must contain all packages required for
  deployment, starting with rsync and Python

- Change the default HARP v2 consensus protocol from etcd to bdr

  This does not affect existing clusters that are using etcd (even if
  they do not have harp_consensus_protocol set explicitly)

- Require Docker CE v20.10+

  There are a number of problems on older versions of Docker that we can
  neither fix, nor work around. We now require the latest major release
  of Docker CE.

- Support running pgbouncer in front of harp-proxy on the same instance
  (by setting `role: [harp-proxy, pgbouncer]` on the instance)

  This allows applications to connect to harp-proxy through pgbouncer,
  and is not the same thing as running harp-proxy in pgbouncer mode,
  which involves harp-proxy connecting to Postgres through pgbouncer.
  (These two modes are mutually exclusive.)

### Minor changes

- Restart harp-proxy one by one on proxy instances

  The earlier behaviour, which was to restart all harp-proxy services
  simultaneously if there was any configuration change, could lead to
  disruption in traffic routing

- Wait for BDR to achieve RAFT consensus before running "harpctl apply"

- Increase the default HARP DCS request timeout to 6s

  Note: this will cause a harp restart on deploy.

- Change the default M1 configuration to not use openvpn

  The functionality is still supported, if you need to use it, but now
  you have to set `vpn_network` and assign an `openvpn-server` instance
  explicitly. Does not affect existing clusters.

- Add `bdr_camo_use_raft_for_local_mode: [true|false]` setting to
  configure the RAFT fallback mode for CAMO pairs in BDR 4.1 (only)

- Install edb-pgd-cli and edb-bdr-utilities packages by default on all
  BDR (4.1 and above only) instances

### Bugfixes

- Check that TPA_2Q_SUBSCRIPTION_TOKEN is set when needed

  Fixes a 403 error during the repository in clusters configured to use
  Postgres Extended (--2q) without setting --2Q-repositories and without
  providing a token.

- Before restarting etcd, check endpoint health of etcd instances in the
  same harp_location only (since instances in other locations may not be
  reachable)

## v22.13 (2022-04-25)

### Notable changes

- Create a long-lived S3 bucket by default for new AWS clusters

  Earlier versions used a hardcoded default S3 bucket, which was not accessible
  outside an internal AWS account, requiring you to always set `cluster_bucket`
  explicitly

  The name of the automatically-created bucket is based on your AWS username,
  and you will be prompted to confirm that you want to create it. It will not
  be removed when you deprovision the cluster (this means the bucket will be
  reused for any clusters you create, which we recommend)

  To use an existing S3 bucket, use the `--cluster-bucket name-of-bucket`
  configure option to set `cluster_bucket: name-of-bucket` in config.yml
  (as before, existing S3 buckets will never be removed)

- Make `--layout` a required parameter for configuring a new BDR-Always-ON
  cluster. Previously it would use `platinum` as default

- Remove support for generating configurations for the BDR-Simple testing
  architecture

  (Existing clusters are unaffected by this change)

- Remove support for the LXD and Vagrant platforms

  (VMs provisioned with Vagrant can still be used as bare instances in TPAexec
  if required; existing Vagrantfiles will also continue to work)

- Introduce alpha support for Postgres Enterprise Manager (PEM)

  (Not recommended for production deployments yet)

### Minor changes

- Set default compaction configuration for etcd keyspace to keep 10 (ten)
  revisions

  Earlier versions did not set default compaction settings. Since etcd keeps
  an exact history of its keyspace, this history should be periodically compacted
  to avoid performance degradation and eventual storage space exhaustion

- Ensure that etcd restart happens on one instance at a time

  (When an etcd cluster is already serving as the consensus layer for HARP,
  we can't afford to restart etcd on all instances simultaneously, because
  that will cause HARP to become unhappy and break routing)

### Bugfixes

- Correctly deprovision any internet gateway created along with a VPC for an
  AWS cluster (earlier, deprovision would fail when trying to remove the VPC)

## v22.12 (2022-04-08)

### Bugfixes

- Correct file copy path during tpaexec setup for dynamic inventory scripts

## v22.11 (2022-04-08)

### Bugfixes

- Use correct Ansible release tarball download location (to fix 404 errors
  while downloading Ansible during `tpaexec setup`)

- Ensure that the bundled ansible from tpaexec-deps is used, if present
  (workaround for a pip limitation)

- Ensure that we install a Postgres-specific logrotate configuration only on
  Postgres instances

## v22.10 (2022-03-31)

### Notable changes

- Improve automated testing

- Introduce vulnerability scanning in CI

### HARP-related changes

- Add support for harp_dcs_client_dsn_attributes setting to pass extra connection
  parameters for harp-proxy's connection to BDR as DCS

- Use `harp_listen_address` as HARP2 listen address to override the default,
  which is to listen on all interfaces

- Fix proxy start error by granting required execute privileges to harp_dcs_user

### Minor changes

- Allow the use of FQDNs for Docker containers

- Ensure that ping is installed on EFM nodes for EFM internal use

- Add `Rocky` to `--os` available option list for AWS clusters

- Use latest AMIs for Ubuntu and Debian on aws platform

- Bump EFM's default version to 4.4

- Miscellaneous documentation improvements

### Bugfixes

- Fix repmgr source builds switching from `git://` to `https://` for repository
  links since github stopped supporting the former

- Fix "module 'jinja2.ext' has no attribute 'with_'" errors from inventory
  script with recent versions of Jinja2

- Update hostname validation to be RFC compliant

## v22.9 (2022-02-24)

### Notable changes

- Deploy harp-proxy with the "builtin" proxy instead of pgbouncer

  This change applies to existing clusters, which will be transparently
  reconfigured to use the new proxy mode when you run `tpaexec deploy`.

  Future versions of harp will no longer support embedded pgbouncer, but for now,
  you can set `harp_proxy_mode: pgbouncer` explicitly to keep using it.

- Create a new harp-postgres.target that stops/starts both Postgres and
  harp-manager together (i.e., `systemctl restart harp-postgres.target`
  will correctly stop harp-manager, restart postgres, and then start
  harp-manager)

### Minor changes

- Remove "pwgen" as a dependency for the tpaexec package

- Add archive-logs command to fetch logs from cluster instances

### Bugfixes

- Set `postgres_port` correctly when granting permissions to the
  harp_dcs_user

- Use the correct Unix socket path to connect to EPAS even when using
  a non-EPAS libpq or vice versa

- Fix a problem with adding new BDR instances in a different node group,
  which would cause the "Override first_bdr_primary if required" task to
  fail with an "undefined variable" error

- Fix conninfo generation to not duplicate dbname/user parameters (a
  cosmetic problem, but potentially confusing)

- Fix an error about `private_ip` not being defined when generating
  efm.properties

- Generate harp configuration only on instances where we install harp

- Ensure that backups taken during the initial deploy are fully
  consistent by using `barman backup --wait`

## v22.8 (2022-02-08)

### Major changes

- Upgrade ansible to v2.9

### New Features

- Added support for the Alma Linux distribution

### Minor Changes

- Modify systemd service files for postgres on Harp enabled hosts that
  require alternative user accounts.
  Always run Harp services as the same user as Postgres, regardless of
  the flavour in use.

### Bugfixes

- Fix a problem that caused the ec2 inventory to return "none" instead of a
  private IP address for EC2 instances with `assign_public_ip: no`;
  note that you must also have `ec2_instance_reachability: private`
  set for such clusters

- Fix OS detection for Rocky Linux when used on non-docker platforms. This
  previously affected the host name change during deployment.
  We now enforce the use of systemd to change host names.

## v22.7 (2022-02-07)

- Unpublished version

## v22.6 (2022-01-31)

### Major changes

- Change the default image on Docker and Vagrant to rockylinux:8 (since
  centos:8 is now EOL). Please remove your existing tpa/redhat images to
  rebuild using the new base image

### Minor changes

- Allow harp-proxy to use a separate `harp_dcs_user` to connect to BDR
  when using `harp_consensus_protocol: bdr`

### Bugfixes

- Fix an "nodename is tagged as witness for nodename, but is registered
  as a primary already" error from repmgr on BDR witness instances

- Install and start harp only on primary candidates and proxy instances,
  and exclude subscriber-only nodes from the DCS endpoint list

## v22.5 (2022-01-27)

### Minor changes

- Run HARP v2 as `enterprisedb` user when deployed with EPAS

- Per instance use of `listen_address` and `listen_port` in HARP v2
  to cater to multi-proxy setup

### Bugfixes

- Default values for `request_timeout` and `watch_poll_interval`
  in HARP v2 config should not use quotes

- Default to products/bdr_enterprise_3_7/release repository when
  `postgresql_flavour` is '2q' for BDR architectures.

## v22.4 (2022-01-21)

### Bugfixes

- Fixed a harp config defect where listen_address is not always set
  to the proxy hostname.

## v22.3 (2022-01-20)

### Minor changes

- Moved listen_addr and listen_port in harp2 configuration files

- Add hook to prevent removal of pgbouncer user from database

### Bugfixes

- Rsyslog log-server not sending/storing postgres logs as intended

## v22.2 (2022-01-19)

### Minor changes

- Ensure correct package name for repmgr on RedHat from BDR Enterprise
  2q repositories is used. This caters for a fairly small corner case
  therefore previously configured clusters where this is seen should
  be refreshed manually if a package conflict is seen. This can be done
  by removing any packages matching "*repmgr*" before rerunning deploy.

## v22.1 (2022-01-19)

### Minor changes

- Revise max_worker_processes and set a reasonable floor value
  of 16. Normally this value is calculated using the number of
  postgres instances as a base value, the new base default is now
  used if this results in a lower value than the floor.

- Update Training architecture to current conventions

- Make global lock timeouts configurable for pgbench init

- Expose additional config for harp template files, so they can
  be customised by the user

### Bugfixes

- Ensure permissions for rsyslog managed postgres log is correct. On
  existing clusters built with Ubuntu OS rsyslog is set to drop root
  privileges after start up. This makes it impossible for log files
  to be owned by another user. In TPAexec postgres log files are owned
  by the user `postgres`. This change will ensure existing log files are
  owned by this user as well as disabling the privilege drop configuration
  in rsyslog.

- Fix case where zero postgres instances exist. If no instances in a
  cluster have a role which would mean postgres wouldn't be installed
  a "deploy" action will complete successfully. This was not the case
  previously.

## v21.11 (2021-12-23)

### Minor changes

- Install HARP v2 packages from the products/harp/release repository (so
  that it no longer a separate EDB_REPO_CREDENTIALS_FILE to install)

- Install the latest available haproxy version by default (set
  haproxy_package_version explicitly to override)

- Use harp-proxy instances instead of haproxy instances in the default
  BDR-Always-ON configuration; existing configurations are unaffected

- Increase default EFM version to v4.2

### Bugfixes

- Set max_worker_processes to a minimum of 16 (fixes an error that
  caused EPAS to not start with the default dbms_aq.max_workers)

## v21.10 (2021-12-15)

### Minor changes

- Update the names of harp-related packages (now available in the EDB
  repository, i.e., {apt,yum}.enterprisedb.com)

- Use the new `pgdgNN-debuginfo` repositories (fixes errors with missing
  debuginfo packages for Postgres)

- Use HARP as default failover manager for BDR-Always-ON architecture

- Documentation improvements, notably for BDR Always-ON and Barman

## v21.9 (2021-12-01)

- Fix incorrect default value for `enable_camo`

## v21.8 (2021-11-30)

### New features

- Add new bronze/silver/gold/platinum layouts for BDR-Always-ON,
  selectable using the `--layout gold` configure option

- Add experimental HARP v2 support with any BDR-Always-ON layout

- Add declarative configuration for BDR witnesses (just set the
  instance's role to bdr+witness)

### Minor changes

- Avoid repeated expensive invocations of semanage/restorecon for custom
  Postgres directory locations (e.g., tablespaces)

- Support newly-published repmgr packages for EPAS; this means you no
  longer have to deploy with `repmgr_installation_method: src`

- Allow setting `barman_archiver: on` for an instance to enable WAL
  archiving to Barman with a suitable default `archive_command`

- Support deployment of BDR v4 (still experimental), including
  on-the-fly (symmetric) CAMO configuration changes

- Allow `enable_camo` to be set (earlier, it was always "on" by default
  if CAMO was enabled)

### Bugfixes

- Fix handling of the default value of shared_preload_libraries on EPAS
  installations

- Fix some minor breakage related to the change in the location of the
  documentation, notably `tpaexec info architectures` and `tpaexec info
  platforms`

- Fix a provision-time error from `find_replica_tablespace_mismatches`
  for Docker instances with user-defined `volumes` entries

- Fix the `--enable-camo` option to correctly generate CAMO partner
  annotations on BDR instances

- Fix rsyslog configuration to set logfile ownership to root/root (and
  not the postgres user, which may not exist on the log server)

- Don't set `operator_precedence_warning` for Postgres v14+

## v21.7 (2021-09-20)

### New features

- Accept optional `postgres_wal_dir` setting to determine location of
  pg_wal during initial deployment; if there is a volume marked with
  `volume_for: postgres_wal`, it will be used by default.

- Support declarative configuration of `postgres_tablespaces`; also, any
  volumes marked with `volume_for: postgres_tablespace` will be used to
  set up tablespaces by default.

- Support declarative configuration of BDR subscriber-only groups: any
  BDR instance with 'subscriber-only' in its role will join a default
  cluster-wide subscriber-only node group (but more complex topologies
  are possible by explicitly setting `bdr_child_group` to point to any
  subscriber-only node group declared in `bdr_node_groups`).

### Minor changes

- Install Postgres v13 and BDR v3.7 by default on new clusters

- Add preliminary support for Oracle Linux 7 and 8 by treating it
  exactly the same as RHEL 7 or 8

- Update EC2 AMIs to the latest available versions

### Bugfixes

- Fix errors like "Repository 'epel' is missing name in configuration"
  by ensuring we only edit existing files to add `exclude` entries, and
  not create empty .repo and other YUM-related configuration files

- Fix error about upstream_primary being undefined during template
  expansion of efm.properties on EFM witnesses

- Fix "Unrecognised host=x in primary_conninfo" error during deployment
  after running `efm promote` (by accepting and translating IP addresses
  in addition to hostnames)

- Fail early if you run `tpaexec deploy` without running `tpaexec
  provision` first

- Fail with a sensible error message if Python installation fails

## v21.6 (2021-08-09)

### Minor changes

- Minor documentation improvements

### Bugfixes

- Delay granting roles to users until after extensions are created so
  all the dependencies for role assignments are met. This was a recent
  regression.

## v21.5 (2021-07-26)

### Minor changes

- Allow Postgres 13 and BDR3 as a supported combination

### Bugfixes

- Correctly create the bdr extension in the default 'edb' database on EPAS

- Set up /etc/hosts to use openvpn IPs for cluster instances when openvpn
  is used in the cluster. This used to work correctly, but was a recent
  regression.

## v21.4 (2021-07-09)

### Minor changes

- Remove bdr extension from databases other than bdr_database where it
  is unused (it used to be created in template1 and inherited by other
  databases earlier, but the BDR developers advised against this)

- Allow `postgres_databases` to specify extensions and languages to
  create within a single database (and this mechanism is now used to
  create the bdr extension only in bdr_database)

- Improve installation instructions

### Bugfixes

- Install tmux instead of the deprecated screen on RHEL8 (though the
  screen package is available in EPEL, as before)

## v21.3 (2021-06-21)

### Minor changes

- Improve pgbouncer and HAProxy deployment to support EPAS flavor.

- Update documentation to use latest BDR Always-ON architecture diagram

## v21.2 (2021-06-02)

### Notable changes

- Install under /opt/EDB/TPA (with a symlink from /opt/2ndQuadrant/TPA
  for backwards compatibility)

- Delay the activation of the `synchronous_standby_names` setting until
  all expected replicas are running (but this applies only if you set it
  directly under `vars`, and not under `postgres_conf_settings`)

### Minor changes

- Improve handling of custom commands by `tpaexec help`

- Improve the build process for `tpa/xxx` docker images

- Improve installation instructions, especially for MacOS X users

- Enable etcd consensus layer support for HARP on RHEL/CentOS 7, with
  support for other platforms in development

- Avoid generating duplicate entries in /etc/hosts when changing the IP
  addresses for existing instances

- Set `server_login_retry` to 0 by default for pgbouncer to avoid a 15s
  delay during failover

### Bugfixes

- Fix "Cannot find a valid baseurl for repo: pgdg94" errors after the
  upstream removal of the pgdg94 repository

- Install edb-asNN-server package to obtain pg_receivewal when using
  Barman with EPAS (this is a workaround until pg_receivewal is made
  available with the client package, as with Postgres)

- Fix errors about haproxy_backend_servers not being defined on clusters
  without haproxy instances

- Fix some errors during deployment when TPAexec is installed in a path
  that contains spaces

- Fix "template error while templating string" error when installing
  EPAS on Debian

## v21.1 (2021-03-01)

This release has experimental support for deploying EPAS (EDB Postgres
Advanced Server) for internal use, and the next release will make this
feature generally available.

### Notable changes

- The new `tpaexec pool-disable-server` and `pool-enable-server`
  commands can be used to temporarily remove a BDR server from the
  HAProxy server pool for maintenance (e.g., rehydration) and add it
  back afterwards (see docs/tpaexec-server-pool.md for details). This
  process works like rolling updates by default, and will wait for any
  active sessions to end and new connections to be routed to another
  server by pgbouncer and haproxy.

### Minor changes

- Adapt to new repository filenames/section names CentOS 8 (fixes
  "Cannot find a valid baseurl for repo: AppStream" errors)

- Set `ssl_min_protocol_version = 'TLSv1.2'` wherever supported
  (Postgres 12 and above, or 2ndQPostgres 11 and above)

- Improve installation instructions, especially for MacOS X users

- Make `tpaexec relink` add links from an existing cluster to any new
  commands and tests that are applicable to its architecture

### Bugfixes

- Stop postgres messages from falling through to be logged to
  /var/log/syslog

- Fix incorrect detection of PGDATA and Postgres instance roles during
  rehydration, which led to failures while running `initdb` or `repmgr
  standby clone` or creating users (spurious failures, in that running
  deploy again would fix the problem)

- Fix errors about `my_hosts_lines` and other variables being undefined
  when running `tpaexec rehydrate`

- Reject empty lines in `--hostnames-from` input file (which would
  result in "list object has no element 2" exceptions from `tpaexec
  configure`)

- Fix default systemd target for docker containers, so that restarting
  the container correctly restarts all of its services

- Specify postgres_host and postgres_port when running pgbench

## v20.11 (2020-12-15)

### Minor changes

- Pin barman-cli/python3-barman to 2ndQuadrant repositories

- Accept `repmgr_conf_settings` to append extra lines to repmgr.conf

- Improve TPA_DIR detection when realpath(1) is not installed

### Bugfixes

- Use pkill instead of killall, which is deprecated

- Allow for `public_ip` to be set to `null` rather than undefined (to
  accommodate default ec2.py output for instances with no public IP)

- Always set TMPDIR when calling git clone (to avoid "permission denied"
  errors when cloning git submodules)

- Ensure barman_home exists if it is set to a non-standard location

## v20.10 (2020-11-13)

### Minor changes

- On AWS EC2 instances, create a symbolic link from /usr/local/bin/aws
  to the installed awscli executable (for use in scripts)

- Create the builtin tpa/xxx docker images in a single step, rather than
  building a -base image first (but custom two-stage builds are still
  supported)

- Accept `postgres_hba_local_auth_method: md5` setting to replace the
  default `local all all peer` line in pg_hba.conf

- Use latest PGDG YUM repo RPMs from /pub/repos/yum/reporpms

- Remove deprecated replication_type setting from repmgr.conf

- Exclude python3-barman package from PGDG repository (we should always
  use the version from the 2Q repositories)

- Improve config.yml validation

### Bugfixes

- Fix a problem with cloning an HTTPS repository with ssh submodules
  that caused `fatal: cannot exec '/tmp/tmpXXXXXXXX': Permission denied`
  errors on Docker containers (e.g., when updating pglogical_dump)

- Fix python2.7 interpreter discovery on Ubuntu 18.04/bionic: if
  preferred_python_interpreter was unset, the earlier code would
  install Python 3 but try to use Python 2

- Fix a problem with running pgbouncer and Postgres on the same host,
  where pgbouncer was not able to authenticate via md5

- Ensure `tpaexec configure xyz/` does not create config.yml with an
  empty cluster_name

- Set wal_keep_size instead of wal_keep_segments for Postgres 13+

- Disable unattended-upgrades on Debian and Ubuntu

## v20.9 (2020-09-22)

### Notable changes

- Improve documentation (under "Customisations", start with "Cluster
  configuration" and "Instance configuration")

- Support setting `password_encryption: scram-sha-256` (default for new
  clusters, but existing clusters will remain unchanged unless you set
  the variable explicitly)

- Add new `tpaexec show-password /path/to/cluster username` and
  `tpaexec store-password /path/to/cluster username [--random]`
  commands to manage passwords for postgres_users

- Add a `postgres_locale` setting, defaulting to the target instance's
  LC_ALL/LANG setting (or en_US.UTF-8 otherwise), which is used to set
  the initdb-time default for the cluster

- Require that the BDR database have the same collation (LC_COLLATE)
  across all instances in the same bdr_node_group

- Add a `manage_ssh_hostkeys` variable for bare instances (default: no)
  that controls the installation of generated host keys and known_hosts
  entries on the cluster (see docs/platform-bare.md for details)

- Default to using `private_ip` for communication between instances in
  the cluster (e.g., for Postgres replication and backups) while using
  the `public_ip` to access the instances during deployment, for bare
  instances with both `private_ip` and `public_ip` set

- Add support for building Docker clusters from source using
  bind-mounted --local-source-directories and a shared ccache

- Improve deployment speed in various ways

### Minor changes

- Support pglogical v2 publication/subscription configuration

- Use volatile subscriptions by default on docker containers

- Add eu-north-1 to aws_known_regions

- Add a `preload_extensions` list to declare extensions that need an
  entry in shared_preload_libraries if included in postgres_extensions

- Don't uninstall any packages by default (default_unwanted_packages)

- Account for grubby storing kernelopts in /boot/grub2/grubenv

- Ensure Postgres is restarted when new packages are installed

- Move BDR-specific initialisation code into pgbench/init; callers can
  now include pgbench/init directly from their own hooks/commands/tests
  for BDR clusters, without having to duplicate lock timeout management
  from pgbench-bdr.yml

- Only add required lines to /etc/hosts, rather than generating the file
  from scratch

- Accept optional per-volume `fstype`, `fsopts`, `mountopts`,
  `readahead`, `owner`, `group`, `mode` vars for volumes

- Adapt to grubby storing kernelopts in /boot/grub2/grubenv on RHEL8

- Improve handling of LUKS-encrypted volumes

### Bugfixes

- Generate a valid Vagrantfile even for hostnames with hyphens

- Patch `TypeError: a bytes-like object is required, not 'str'` errors
  when using Boto with an https_proxy set (run `tpaexec setup`)

- Disable pgbench test for BDR v1/v2 clusters

- Fix haproxy syslog logging configuration

## v20.8 (2020-08-20)

### Bugfixes

- Fix "ReadOnlySqlTransaction" error on replicas from postgres/cleanup

- Fix "max_worker_processes" error during rehydration of replicas

### Other changes

- Accept `TPA_GIT_CREDENTIALS=username:access_token` in the local
  environment to clone https:// repository URLs when building from
  source (+ `TPA_GIT_CREDENTIAL_STORE=/path/to/.gitcredentials`)

## v20.7 (2020-08-20)

### Notable changes

- Add support for multiple distributions on Docker via
  `tpaexec configure … --os Debian/Ubuntu/RedHat`

- Complete support for RHEL/CentOS 8 across architectures

- Allow setting `postgres_conf_dir` to separate configuration files
  from PGDATA

- Add support for HARP with BDR as the consensus mechanism

- Add new `postgres_users` and `postgres_databases` settings to
  create users and databases during deployment

- Add declarative configuration for pglogical replication through
  `publications` and `subscriptions` of `type: pglogical`

- Add a `tpaexec relink` command to repair dangling symlinks into
  TPA_DIR from within a cluster directory

- Add many new and exciting default hostnames beginning with 'u'

### Bugfixes

- Avoid running out of memory while setting SELinux context for PGDATA

- Always prefer to install 2ndQuadrant barman packages on Debian/Ubuntu

- Revert workarounds for problems with the PGDG yum repository that have
  been fixed upstream

- Avoid installing pgbouncer from the EPEL repo because of a broken
  dependency on python-psycopg2

- Fix some inconsistencies with --overrides-from that prevented certain
  generated settings from being overriden at configure time

## v20.6 (2020-07-10)

### Bugfixes

- Fix "No commands may be run on the BDR supervisor database" during
  fact discovery on BDR v1/v2 clusters

## v20.5 (2020-07-10)

### Notable changes

- Remove the CAMO2x2 architecture (use BDR-Always-ON instead)

- Numerous internal improvements

### Minor changes

- Update default haproxy_package_version to 1.9.15

- Disable invalid pgdg11-updates-debuginfo repository for RHEL8; deploy
  with `-e '{"postgres_debug_packages":{"postgresql":{"RedHat":[]}}}'`
  if required until the problem is fixed upstream

- Restore support for repmgr to create physical replicas in BDR clusters

- Exclude psycopg2 packages from PGDG yum repositories

### Bugfixes

- When adding a new instance to a BDR cluster, ensure that some other
  existing instance is marked as the first_bdr_primary; otherwise the
  new instance would not join the existing cluster (RT67887)

- Create the pgbouncer schema on only one BDR instance, to avoid a DDL
  lock acquisition timeout during deployment

- Generate a valid restore_command when multiple backup servers are
  specified for an instance

### Porting notes

- The 'common' role has been removed, and its functionality absorbed
  into the 'sys' role

## v20.4 (2020-04-30)

This release of TPAexec would have been v9.4, but has been renumbered in
order to avoid any confusion with Postgres version numbers.

### Notable changes

- Adapt to various PGDG YUM repository layout changes and enable
  pgdg-common repository by default

- Update expired 2ndQuadrant APT repository signing keys on existing
  Debian/Ubuntu clusters

- Create unprivileged docker containers by default (but you can still
  set `privileged: yes` on the instance in config.yml)

- Add basic support for creating user-defined Docker networks and
  attaching containers to them

- Calculate pgbouncer_max_client_conn based on max_connections

### Bugfixes

- Fix python-psycopg2 vs python2-psycopg2 package conflict when
  installing barman-cli

- Fix selinux dependency problems ("Failed to detect selinux python
  bindings")

- Correctly handle `ssh_key_file: /path/to/id_xxx` as well as
  `ssh_key_file: ~/.ssh/id_rsa` settings in config.yml

- Ensure that pgbouncer.ini changes cause a restart when using
  `--tags pgbouncer`

- Avoid trying to create haproxy users when there are no haproxy
  instances in a cluster

- Silence some inapplicable Ansible warnings

- Fix ec2 inventory caching problem

- Correctly bundle version-specific Python dependencies (e.g.,
  MarkupSafe) in tpaexec-deps

## v9.3 (2020-03-10)

### Minor changes

- Allow haproxy.cfg default-server/server options to be customised via
  new variables: haproxy_default_server_extra_options (for an haproxy
  instance) and haproxy_server_options (for a Postgres instance)

- Allow pgbouncer_databases setting to include pool_size and other
  options without specifying a complete DSN

- Rename haproxy_backends to haproxy_backend_servers (but the former
  name continues to be accepted for backwards compatibility)

- Allow haproxy_bind_address to be changed

- Add a new post-repo hook that is executed after package repositories
  are configured, but before packages are installed

### Bugfixes

- Fix problem in v9.2 with extra_postgres_extensions being undefined

## v9.2 (2020-03-05)

This release requires `tpaexec setup` to be rerun after installation.

### Major changes

- Require Python 3.6+ on the machine running tpaexec

- Optionally support Python 3 (`preferred_python_version: python3`) on
  target instances that run one of the following distributions:

  * Debian 9 (stretch)
  * Debian 10 (buster)
  * Ubuntu 16.04 (xenial)
  * Ubuntu 18.04 (bionic)

- Existing clusters continue to work unmodified with Python 2.7

- Newly-configured clusters use Python 3 by default wherever available;
  set `preferred_python_version: python2` to undo this

- Running `tpaexec setup` will now create $TPA_DIR/tpa-venv (it is
  safe to remove the old tpa-virtualenv directory)

- Require 2ndQuadrant ansible to be installed via `tpaexec setup`, and
  ignore any other Ansible installation in $PATH

- Enable HTTP-based queue checks for haproxy if the Platypus extension
  is available on the backend Postgres servers (this fixes the SELinux
  limitation mentioned in the v9.1 release notes)

### Upgrade note

If you are using tpaexec v9.2 to upgrade an existing cluster running
BDR-EE 3.6.14 or earlier with 2ndQPostgres, you must first remove the
`postgresql11-devel` package from target instances before you run
`tpaexec update-postgres`. This is because the 3.6.15/3.6.16 stack
releases add an LLVM-related dependency (llvm-toolset-7-clang) that
cannot be satisifed by the default package repositories.

Instead of removing the package, `yum install centos-release-scl` (on
CentOS) or `yum-config-manager --enable rhel-server-rhscl-7-rpms` (on
RHEL) may be enough to make the update succeed even with
postgresql11-devel installed.

We expect to fix this problem in a future release of the BDR stack.

## v9.1 (2020-01-20)

This release requires `tpaexec setup` to be rerun after installation.

### Notable changes

- Update 2ndQuadrant Ansible to v2.8 (`tpaexec setup` will upgrade)

- Introduce additional checks through haproxy to avoid stale reads after
  failover for CAMO instances (RM11664); this does not work with SELinux
  enabled on the haproxy server (will be fixed in the next release)

### Minor changes

- Wait for reachability checks to pass only during deploy, not custom
  commands (which become a little faster with this change)

- Various improvements to source builds, including the ability to build
  from source on Docker containers

- Don't set net.ipv4.ip_forward by default, only when required

- Require haproxy 1.9.13 instead of 1.9.7 (security fixes)

- Various Python 3 compatibility changes (the next release will be fully
  Python 3 compatible)

- Various testing improvements

### Bugfixes

- Ensure that a replica does not have max_worker_processes < the primary

- Ignore repmgr_redirect_pgbouncer if there are no pgbouncer instances

- Don't set bdr_node_camo_partner for logical standby instances

## v9.0 (2019-12-03)

### Notable changes

- Support rolling update procedure for BDR-Always-ON

- Add new postgres-pre-update and postgres-post-update hooks

### Minor changes

- Allow custom `haproxy_port` to be set

- Allow custom `archive_command` to be set

- Remove file descriptor limit for pgbouncer

- Disable repmgrd by default on BDR instances

### Bugfixes

- Remove an unnecessary postgres restart after first deploy

- Disable pgdgNN repository entries in yum.repos.d that do not
  correspond to the desired postgres_version

- Install postgresql client libraries before installing Barman and
  pgbouncer (to avoid version mismatches)

- Fix quoting in repmgr.conf for repmgr v5

## v8.4 (2019-09-23)

### Minor changes

- Add new pre-initdb hook

- Ignore extra_float_digits by default in pgbouncer

### Bugfixes

- Fix BDRv1 repository installation problem

## v8.3 (2019-08-29)

This release requires `tpaexec setup` to be rerun after installation.

### Notable changes

- Set max_prepared_transactions to 16 by default for BDR clusters
  (requires Postgres restart); 2PC is required by CAMO and eager
  all-node replication

- Set synchronous_commit after BDR initialisation for BDR clusters

- Enable EBS volume encryption at rest by default for new clusters

- Configure HAproxy peering within a location by default

### Minor changes

- Accept `etc_hosts_lines` list variable setting to completely control
  /etc/hosts contents

- Retrieve and set bdr_node_id during BDR initialisation

### Bugfixes

- Fix incorrect generation of /boot/grub2/grub.cfg on RedHat systems

- Correctly limit explicit subnet associations of AWS route tables to
  those subnets used by the cluster within a region

- Correctly remove AWS security groups for the cluster during
  deprovisioning

- Respect ProxyCommand (and any other ssh options) set in the inventory
  when waiting for hosts to be reachable via ssh

- Correctly quote string arguments in repmgr.conf

- Accept argument-less SQL queries with embedded literal % characters
  (internal)

## v8.2 (2019-08-08)

### Notable changes

- Accept bdr_node_group_options hash to set bdr.create_node_group()
  options

- Accept `log_destination: stderr` setting to log directly to
  /var/log/postgresql/postgres.log (without going through rsyslog)

- Accept `repmgr_redirect_pgbouncer` setting to reconfigure pgbouncer
  on repmgr failover events

- Testing improvements

### Minor changes

- Accept post_backup_script setting for barman

- Accept log_min_messages setting for Postgres conf.d

- Accept top-level use_ssh_agent setting (omit IdentitiesOnly)

- Accept repmgr_reconnect_{attempts,interval} settings for repmgr.conf

### Bugfixes

- Don't set ssl_ca_file to the default self-signed certificate if
  ssl_cert_file is explicitly set

- Don't generate /etc/cron.d/some.fq.dn because cron will ignore files
  under /etc/cron.d that have dots in the name

- Never try to reuse elastic IPs on AWS (for security reasons)

- Suppress unnecessary changed notifications for various tasks

## v8.1 (2019-07-20)

### Notable changes

- Support user-supplied TLS client certificates for authentication
  (RT65159)

- Allow setting `hba_force_certificate_auth: yes` on any Postgres
  server instance to force TLS certificate authentication for clients
  instead of password authentication

- Allow setting `postgres_service_environment` to set environment
  variables in the postgres service unit file

- Support new postgres-config and postgres-config-final hooks

- Improvements for source builds

- Testing improvements

### Bugfixes

- Invoke postgres/facts from init only if postgres is running

- Ensure correct ordering of shared_preload_libraries

## v8.0 (2019-06-20)

### Notable changes

- Improve the BDR replication set configuration process

- Enable debugging by default when building Postgres from source

- Numerous testing improvements

- Support for Barman 2.8

- New `--hostnames-unsorted` configure option to avoid sorting
  hostnames when assigning them to instances

### Bugfixes

- Remove unused 2ndQuadrant repository configuration files

- When redeploying on an existing cluster, use PG_VERSION to derive
  postgres_version if the latter is not explicitly set in config.yml

- Don't remove the default replication set from the BDR subscription
  (this breaks DDL replication)

- Fix incorrect generation of /etc/default/grub

## v7.9 (2019-05-09)

### Bugfixes

- Revert an unintended change to the default pgbouncer_backend
  configuration

## v7.8 (2019-05-08)

### Notable changes

- Allow setting `bdr_node_name` in an instance's vars to change the
  name of the BDR node (the default remains to use the instance's name)

- Require haproxy 1.9.7 (for which packages are available from the
  2ndQuadrant package repository)

- Create an haproxy role (with NOLOGIN) to eliminate haproxy check
  messages from the Postgres log

- Change default postgres_version to 11 for new clusters

- Numerous internal testing improvements

## v7.7 (2019-04-22)

### Notable changes

- Make the `tpaexec test` command take an optional test name, and
  provide infrastructure for custom tests

- Adapt to BDR-Always-ON v5 architecture changes

### Minor changes

- Allow optional branch names (git refs) to be specified with
  `--install-from-source 2ndqpostgres:2QREL_11_STABLE_dev …`

- Accept a list of options in `postgres_extra_configure_opts` to
  append to the Postgres configure invocation (backwards-compatible
  with existing usage of `postgres_configure_opts`)

### Bugfixes

- Try to apply desired transparent hugepage settings immediately, not
  only after a reboot

- Correctly show build failures when installing extensions from source

## v7.6 (2019-04-12)

### Notable changes

- Use new PGDG repository RPM location after breaking change upstream

- Accept `--install-from-source 2ndqpostgres pglogical3 bdr3` as a
  configure option to set up a cluster built from source

### Bugfixes

- Correctly remove provisioned AWS route tables during deprovision

- Correctly override postgres_bin_dir for clusters built from source

- Change pg_receivwal invocation to make
  `barman receive-wal --stop servername` work reliably

## v7.5 (2019-04-04)

You must run `tpaexec setup` after installing the release packages.

### Notable changes

- Support NVMe instance store volumes on AWS EC2 (in addition to EBS
  volumes, which were already supported)

- Allow 'bare' instances to have FQDNs

- CAMO configuration updates

### Bugfixes

- Correctly setup cascading replication with repmgr 4.2

- Correctly handle non-standard postgres_port settings

- Don't install the sudo package if a sudo binary is available

- Fall back to bzip2 or gzip for Barman compression if pigz is not
  available

- Allow pgbouncer_port to be set to override the default

- Create pgbouncer.get_auth() function in existing databases

- Improved handling of debuginfo packages on Debian

## v7.4 (2019-02-20)

### Notable changes

- Add `--overrides-from a.yml …` configure option to set variables
  like cluster_tags and cluster_vars in the generated config.yml

### Bugfixes

- Don't require --distribution with --platform bare

- Don't install awscli on clusters without AWS instances

- Allow synchronous_commit to be overriden for CAMO instances (instead
  of always forcing it to remote_apply)

## v7.3 (2019-02-07)

### Notable changes

- Improve the `tpaexec update-postgres` command to update all
  Postgres-related packages, and make it available on BDR-based
  architectures

- Enable TLS by default between pgbouncer ↔ haproxy ↔ postgres

- Add --enable-camo configure option for BDR-Simple and BDR-Always-ON

- Avoid installing dl/default/release if tpa_2q_repositories is set to
  [] explicitly (aside from being able to set {apt,yum}_repository_list
  to [] to suppress other external repositories)

- Revised pgbench schedule for `tpaexec test`, with separate
  pgbench-postgres and pgbench-bdr stages (== tags)

### Bugfixes

- Various haproxy/pgbouncer configuration tweaks

- Fix errors in initialisation of BDR logical standby instances

- Further changes to avoid version-specific flock(1) invocations

### Porting notes

- We write instance variables only to host_vars/*/01-instance_vars.yml,
  and remove 02-topology.yml and 03-volumes.yml during provisioning

- Individual platforms can use simpler code to set instance_vars now

## v7.2 (2019-01-08)

### Major changes

- Allow additional artifacts (files, archives, directories) to be
  installed on instances (via `artifacts`)

- Support building extensions from source (via `install_from_source`)

### Bugfixes

- Fix flock(1) compatibility problems that resulted in complaints about
  not being able to find files like xxx_password.yml or id_xxx.pub

### Other notable changes

- Add --extra{,-optional}-packages configure arguments

- The `tpaexec info {platforms,architectures}` command now lists the
  actual contents of the corresponding directories

- Support wildcard entries directly in s3_uploads

## v7.1 (2018-12-12)

### Major changes

- Support for CAMO2x2 architecture with BDR-EE 3.4.0 and 2ndQPostgres 11
  (with local replication of deletes as an option).

- Support for named locations in config.yml

### Bugfixes

- Fixes for some Barman and repmgr problems

## v7.0 (2018-11-14)

In this release, TPAexec goes from v3.1 to v7.0 as a precaution to avoid
creating any confusion with the similar version numbers for BDR and the
BDR-Always-ON architecture. This release would otherwise have been v3.2.

### Major changes

- Multi-platform support in `tpaexec configure`

- Experimental support for Vagrant, Docker, and lxd platforms

- Allow instances to be backed up to multiple Barman servers in parallel

- Add hooks/pre-deploy.yml and hooks/post-deploy.yml (included during
  deployment if they exist)

### Bugfixes

- Install correct rsyslog/logrotate rules for local logging
- Support EC2 instances with NVME devices

### Porting notes

- deploy.yml should now «include_role: name=sys» instead of including
  the various sys/* roles one by one

### Other notable changes

- Enable repmgr monitoring_history
- Allow uploading additional files to S3 during provisioning
- Add 'hba_force_hostssl' to force hostssl lines in pg_hba.conf
- Revoke superuser privileges from the pgbouncer user
- Set repmgr_location only if explicitly requested
- Allow - in cluster names
- Set default archive_timeout of 6h
- Allow event_notification{s,_command} to be set in repmgr.conf

## v3.1 (2018-09-17)

### Major changes

- Added support for deployment architectures.
  See `tpaexec info architectures` for details.

- Added `tpaexec configure` command that takes an architecture
  name and various options and generates config.yml and deploy.yml for
  a new cluster.

- New BDR3-Always-ON and BDR-Simple architectures

- New `tpaexec test` command

- New `tpaexec setup` command to setup a virtualenv and install Python
  dependencies automatically (the virtualenv will also be automatically
  activated when using tpaexec)

- New `tpaexec selftest` command to check the TPAexec installation.

- Automatic package builds

### Bugfixes

- Properly handle stopped instances in the inventory, so that re-running
  provision does not create duplicates for instances that happen to not
  be running at the time (f0cb0ea)
- Properly handle an AWS race condition that resulted in "Invalid IAM
  Instance Profile name" errors during provisioning (f37de54)
- Make deployment fail if ec2.py fails; depends on a patch available in
  2ndQuadrant ansible (55a4fd3)
- Properly reassemble EBS RAID arrays after rehydration.
- Correctly handle (ignore) empty lines in /proc/$pid/status
- Correctly restart repmgrd after changing repmgr.conf
- Make sure coredumps are generated properly.
- Fixed RHEL issue `"Aborting, target uses selinux but python bindings
  (libselinux-python) aren't installed!"` (f245e99)
- Fixed tpaexec rehydrate failing with `"hostvars[''node-b'']\" is undefined`
  (b74bfa2)
- Fixed repmgrd failing to start for repmgr 4.1.0 on CentOS/RedHat (aee5862)
- Fixed repmgr not quite attaching replica on RHEL systems.

### Porting notes

- Instead of applying role 'postgres/final' on postgres instances,
  deploy.yml files should now apply role 'final' to all instances.
- If a volume in config.yml has vars "volume_for" and "mountpoint" both
  set, the latter will now take precedence over the default translation
  based on volume_for. Setting a mountpoint without setting volume_for
  is strongly discouraged (for postgres_data and barman_data volumes).
  Setting volume_for alone is still fine.

### Other notable changes

- Extensive documentation updates
- Initial LXD platform support
- Support postgres/repmgr/barman package version selection (6e904c8)
  via `tpaexec configure … --postgres-package version`
- When generating restore_command, prefer the closest Barman server
  (i.e., one in the same region) if there's more than one available
- Deprecate ec2_ami_user and cluster_ssh_user in favour of setting
  "vars: ansible_user: xxx" in instance_defaults (a9c30e1)
- Make cluster_tags optional. Owner is now automatically set to the
  current user's login name, and can be overriden with --owner
- Deprecate cluster_network{,s} (which was used only to generate
  pg_hba.conf) while maintaining backwards compatibility
- Allow instance settings to be exported as instance vars (2a6e060)
- Allow instance_defaults to specify default_volumes for all instances
- Include traceback information on module failure in various cases
- Remove ansible-cluster and ansible-cluster-playbook in favour of
  `tpaexec cmd` and `tpaexec playbook`
- New `tpaexec start-postgres` and `tpaexec stop-postgres` commands
  for clusters that use LUKS-encrypted volumes
- New `tpaexec switchover clustername nodename` command for M1
  clusters
- The `provision`, `deploy`, `deprovision`, and `rehydrate`
  commands are replaced by `tpaexec provision` etc.
- Various changes related to packaging

## v3.0 (2018-06-05)

TPA has switched from vYYYY.MM.NN to vM.N version numbers.

The new version numbers are not semantic versions. They do not imply
anything about compatibility or incompatibility, nor an intention to
maintain multiple branches with varying features or maturity.
