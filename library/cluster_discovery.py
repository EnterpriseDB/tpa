# -*- coding: utf-8 -*-
# © Copyright EnterpriseDB UK Limited 2015-2026 - All rights reserved.
#
# This module gathers information about a Postgres instance.
#
# There are many questions we could ask about a Postgres server:
#
# * Is postgres installed? If so, where?
#   (⇒ postgres_bin_dir)
#
# * Do the postgres system user and group exist?
#   (⇒ postgres_user, postgres_group)
#
# * Is the postgres data directory initialised?
#   (⇒ postgres_data_dir)
#
# * Is postgres running? If so, where?
#   (⇒ postgres_host, postgres_port, postgres_version)
#
# * Is this a replica? If so, where is it replicating from? Is it using a
#   replication slot? Is it registered as a replica with repmgr? Is the
#   replication up to date?
#
# * How is the kernel configured? How is postgres configured?
#
# * What is the state of the running system? Is it performing well? Is it
#   performing as it usually does? If not, how has it changed?
#
# The answers to all these questions are useful in different situations, whether
# in TPA or otherwise. The data-collector is written to run on an unknown system
# and discover as much about it as possible, either to establish a baseline, or
# to take a snapshot of the system state during an incident.
#
# The circumstances this module expects to operate in, however, are different.
# It executes in a friendly environment (one that was set up by TPA), and the
# data it gathers about the topology of the cluster are used to decide if any
# remedial actions are required to bring the cluster to its desired state.
#
# As such, we focus on questions about the topology of the cluster and the role
# of this particular instance within the cluster. We assume Postgres is already
# installed and running (thereby assuming answers to the first four questions
# above). We connect to Postgres and execute queries that can be used to find
# out the state of replication and decide if anything needs to be done.
#
# We might need to find—rather than assume—answers to earlier questions if we
# needed to run on systems where Postgres was not set up by TPA. That is not the
# case at present, and we already handle the initial setup (even with custom
# packages, user/group, and data directory location). We are also not interested
# in collecting the answers to longer-term performance monitoring questions (in
# the context of this module). If these circumstances change, expanding the
# scope of the questions we ask may be reasonable.

from __future__ import absolute_import, division, print_function

import os
import io
import pwd
import grp
import traceback

from ansible.module_utils.basic import AnsibleModule

try:
    import psycopg2
    import psycopg2.extras
    import psycopg2.extensions
except ImportError:
    psycopg2_found = False
else:
    psycopg2_found = True

DOCUMENTATION = """
---
module: cluster_discovery
short_description: Discover a Postgres server's place in a cluster
description:
   - Performs a sequence of tests against a Postgres server and returns a dict
     of the results as a fact named cluster_facts.
version_added: "2.4"
options:
  conninfo:
    description:
      - A conninfo string for this instance
    required: false
    default: "''"
notes:
   - This module requires the I(psycopg2) Python library to be installed.
requirements: [ psycopg2 ]
author: "Abhijit Menon-Sen <ams@2ndQuadrant.com>"
"""

EXAMPLES = """
- name: Collect facts about the Postgres cluster
  cluster_discovery:
    conninfo: dbname=postgres
  become_user: "{{ postgres_user }}"
  become: yes
- debug: msg="the data directory is {{ cluster_facts.postgres_data_dir }}"
"""


def main():
    # We need to connect to Postgres as a superuser. The caller must provide a
    # suitable conninfo string and invoke this module as a user that can use it
    # to connect.

    module = AnsibleModule(
        supports_check_mode=True,
        argument_spec={
            "conninfo": {"default": ""},
        },
    )

    if not psycopg2_found:
        module.fail_json(msg="the python psycopg2 module is required")

    register_casts()

    m = {}
    m["changed"] = False

    conn = None
    try:
        conn = psycopg2.connect(dsn=module.params["conninfo"])
        m.update({"ansible_facts": {"cluster_facts": cluster_discovery(module, conn)}})
    except Exception as e:
        m["error"] = str(e)
        m["exception"] = traceback.format_exc()

    module.exit_json(failed=("error" in m), **m)


def cluster_discovery(module, conn):
    m = {}
    cur = conn.cursor()

    # First, we discover postgres_version and its variants.

    cur.execute("SELECT version()")
    m["postgres_version_string"] = cur.fetchone()[0]
    m["postgres_version_int"] = conn.server_version
    m["postgres_version"] = major_version(conn.server_version)

    # We collect and return everything in pg_settings, and use that to also
    # fill in postgres_data_dir and postgres_port. (There's no easy way to
    # discover postgres_host, but we wouldn't have been able to connect to
    # Postgres in the first place if we didn't have a pretty good idea of
    # what it was set to.)

    m["pg_settings"] = settings = {}
    cur.execute("SELECT name,setting FROM pg_catalog.pg_settings")
    for s in cur.fetchall():
        settings.update({s[0]: s[1]})

    # The upgrade playbooks need to know whether PGD's built-in connection
    # manager is enabled. The parameter exists only when the bdr extension
    # is loaded, so we ask for it with missing_ok=true: SHOW would raise
    # an error on every non-PGD instance, and although we could catch it
    # here, Postgres would still log an ERROR/STATEMENT pair each time.
    cur.execute("SELECT current_setting('bdr.enable_builtin_connection_manager', true)")
    ebcm = cur.fetchone()[0]
    if ebcm is not None:
        settings["bdr.enable_builtin_connection_manager"] = ebcm

    m["postgres_port"] = int(settings["port"])
    m["postgres_data_dir"] = settings["data_directory"]

    # A backend pid leads us to /proc/<pid>/{exe,status}, whence we can find
    # postgres_bin_dir, postgres_user, postgres_group, and postgres_home. We
    # assume that we are either running as root, or have permission to read
    # this because we're running as the same user as postgres.

    cur.execute("SELECT pg_backend_pid()")
    pid = cur.fetchone()[0]
    m["postgres_bin_dir"] = os.path.dirname(os.readlink(f"/proc/{pid}/exe"))

    with io.open(f"/proc/{pid}/status", "r", encoding="utf-8") as status_file:
        for line in status_file:
            s = line.split()

            if not s:
                continue

            if s[0] == "Uid:":
                ent = pwd.getpwuid(int(s[1]))
                m["postgres_user"] = ent.pw_name
                m["postgres_home"] = ent.pw_dir

            elif s[0] == "Gid:":
                ent = grp.getgrgid(int(s[1]))
                m["postgres_group"] = ent.gr_name

    # We're done with the basic system facts, so we move on to querying the
    # server to get an idea of its place in the world^Wcluster.

    m.update(catalog_discovery(module, conn, m))
    m.update(replica_discovery(module, conn, m))
    m.update(database_discovery(module, conn, m))
    m.update(repmgr_discovery(module, conn, m))
    m.update(role_discovery(module, conn, m))

    return m


def major_version(version_num):
    v = str(int(version_num / 10000))
    if 10 > int(version_num) / 10000:
        v = f"{v}.{int(version_num / 100) % 10!s}"

    return v


def catalog_discovery(module, conn, m0):
    m = {}

    required_catalogs = ["pg_stat_replication", "pg_replication_slots"]
    optional_catalogs = ["pg_stat_wal_receiver"]

    for cr in required_catalogs:
        m.update({cr: query_results(conn, f"SELECT * FROM pg_catalog.{cr}")})

    for cr in optional_catalogs:
        res = []
        if relation_exists(conn, f"pg_catalog.{cr}"):
            res = query_results(conn, f"SELECT * FROM pg_catalog.{cr}")
        m.update({cr: res})

    return m


def replica_discovery(module, conn, m0):
    m = {}
    cur = conn.cursor()

    cur.execute("SELECT pg_is_in_recovery()")
    if not cur.fetchone()[0]:
        return {"role": "primary"}

    m.update({"recovery_settings": read_recovery_conf(m0)})

    # On a replica, we need primary_conninfo and primary_slot_name. If we
    # are running on 9.6+, we can query pg_stat_wal_receiver, and fall back
    # to reading from recovery.conf on older versions.

    pg_stat_wal_receiver = m0["pg_stat_wal_receiver"]
    if len(pg_stat_wal_receiver) == 1:
        m.update(
            {
                "primary_conninfo": pg_stat_wal_receiver[0]["conninfo"],
                "primary_slot_name": pg_stat_wal_receiver[0]["slot_name"],
            }
        )

    for k in ["primary_conninfo", "primary_slot_name"]:
        if k not in m and (k in m["recovery_settings"] or k in m0["pg_settings"]):
            m.update({k: m["recovery_settings"].get(k, m0["pg_settings"].get(k))})

    if "primary_conninfo" in m:
        m.update({"primary_conninfo_parts": parse_conninfo(m["primary_conninfo"])})

    return {
        "role": "replica",
        "pg_is_in_recovery": True,
        "replica": m,
    }


def database_discovery(module, conn, m0):
    m = {}
    m["databases"] = {}
    m["bdr_databases"] = []

    dbs = query_results(
        conn,
        """SELECT *, pg_encoding_to_char(encoding) as encoding
        FROM pg_catalog.pg_database""",
    )
    for db in dbs:
        results = dict(db)
        datname = db["datname"]

        m["databases"].update({datname: results})

        if datname in ("template0", "bdr_supervisordb"):
            continue

        db_conn = psycopg2.connect(f"{module.params['conninfo']} dbname={datname}")

        results.update(schema_discovery(module, db_conn, m0))
        results.update(extension_discovery(module, db_conn, m0))
        results.update(pglogical_discovery(module, db_conn, m0))
        results.update(bdr_discovery(module, db_conn, m0))

        if results.get("bdr", {}).get("node_group"):
            m["bdr_databases"].append(datname)

    return m


def schema_discovery(module, conn, m0):
    m = {}
    m["schemas"] = {}

    schemas = query_results(
        conn, "SELECT nspname, nspowner, nspacl FROM pg_catalog.pg_namespace"
    )
    for s in schemas:
        results = dict(s)
        nspname = s["nspname"]

        m["schemas"].update({nspname: results})

    return m


def extension_discovery(module, conn, m0):
    m = {}
    m["extensions"] = {}

    extensions = query_results(conn, "SELECT * FROM pg_catalog.pg_extension")
    for e in extensions:
        results = dict(e)
        extname = e["extname"]

        m["extensions"].update({extname: results})

    return m


def pglogical_discovery(module, conn, m0):
    m = {}

    if relation_exists(conn, "pglogical.node"):
        try:
            v = query_results(
                conn,
                """SELECT pglogical.pglogical_version(),
                pglogical.pglogical_version_num()""",
            )
        except psycopg2.Error:
            # Since pglogical.node exists, the version query should fail only if
            # the pglogical extension does not exist. This could happen if we've
            # removed it from shared_preload_libraries during an upgrade to BDR4
            # (for example). We'll drop the zombie extension later.
            conn.rollback()
            return {"pglogical": {}}
        m.update(v[0])

    return {"pglogical": m} if m else {}


def get_shared_fields_config_bdr_5_6(conn):
    _results = {
        "local_node_summary": query_results(
            conn, "SELECT * FROM bdr.local_node_summary"
        ),
        "node_config": query_results(
            conn,
            """SELECT n.node_name, nc.* FROM bdr.node n
            LEFT JOIN bdr.node_config nc USING (node_id)""",
        ),
        "node_group_summary": query_results(
            conn, "SELECT * FROM bdr.node_group_summary"
        ),
    }
    return _results


def bdr_discovery(module, conn, m0):
    m = {}

    bdr_major_version = 0

    if function_exists(conn, "bdr.bdr_version_num"):
        v = query_results(
            conn,
            """SELECT bdr.bdr_version(), bdr.bdr_version_num(),
            (bdr.bdr_version_num()/10000)::int as bdr_major_version""",
        )
        m.update(v[0])
        bdr_major_version = m["bdr_major_version"]

    if bdr_major_version >= 3:
        local_node = query_results(conn, "SELECT * FROM bdr.local_node_info()")
        m.update({"local_node": local_node and local_node[0] or {}})
        m.update(
            {
                "node": query_results(conn, "SELECT * FROM bdr.node"),
                "node_group": query_results(conn, "SELECT * FROM bdr.node_group"),
            }
        )

    if bdr_major_version in (5, 6):
        shared_fields = get_shared_fields_config_bdr_5_6(conn)
        m.update(shared_fields)

        if bdr_major_version == 5:
            m.update(
                {
                    "proxy_config_summary": query_results(
                        conn, "SELECT * FROM bdr.proxy_config_summary"
                    ),
                }
            )

    return {"bdr": m} if m else {}


def repmgr_discovery(module, conn, m0):
    m = {}

    repmgr_conf = read_repmgr_conf(m0)
    if repmgr_conf is not None:
        m["repmgr_conf"] = repmgr_conf

    if "repmgr" in m0["databases"]:
        repmgr_conn = psycopg2.connect(f"{module.params['conninfo']} dbname=repmgr")

        repmgr_schema = repmgr_schema_name(repmgr_conn)
        if repmgr_schema is not None:
            m["repmgr_schema"] = repmgr_schema
            m["nodes"] = query_results(
                repmgr_conn, f'SELECT * FROM "{repmgr_schema}".nodes'
            )

    return {"repmgr": m} if m else {}


def role_discovery(module, conn, m0):
    m = {}
    m["roles"] = {}

    roles = query_results(
        conn,
        """
        SELECT *, s.setconfig as rolconfig, ARRAY(SELECT b.rolname
                FROM pg_catalog.pg_auth_members m
                JOIN pg_catalog.pg_roles b ON (m.roleid = b.oid)
                WHERE m.member = a.oid) as memberof
            FROM pg_catalog.pg_authid a
                LEFT JOIN pg_catalog.pg_db_role_setting s
                    ON (a.oid = s.setrole AND s.setdatabase = 0::oid)
            WHERE rolname !~ '^pg_'
        """,
    )
    for r in roles:
        m["roles"].update({r["rolname"]: r})

    return m


def parse_kv(text):
    parts = [x.strip() for x in text.split("=", 1)]

    v = None
    if len(parts) == 2:
        v = parts[1]
        if (
            v.startswith("'")
            and v.endswith("'")
            or v.startswith('"')
            and v.endswith('"')
        ):
            v = v[1:-1]

    return {parts[0]: v}


def parse_conninfo(conninfo):
    settings = {}
    for part in conninfo.split(" "):
        settings.update(parse_kv(part.strip()))

    return settings


def parse_kv_lines(filename):
    m = {}

    with io.open(filename, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not (line == "" or line.startswith("#")):
                m.update(parse_kv(line))

    return m


def read_recovery_conf(m0):
    recovery_conf = os.path.join(m0["postgres_data_dir"], "recovery.conf")
    if os.path.isfile(recovery_conf):
        return parse_kv_lines(recovery_conf)
    return {}


def read_repmgr_conf(m0):
    m = None

    repmgr_conf = os.path.join(f"/etc/repmgr/{m0['postgres_version']}/repmgr.conf")
    try:
        m = parse_kv_lines(repmgr_conf)
    except (IOError, OSError):
        pass

    return m


def relation_exists(conn, relname):
    nspname = "public"
    if "." in relname:
        nspname, relname = relname.split(".", 1)

    cur = conn.cursor()
    cur.execute(
        """SELECT relname
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON (c.relnamespace=n.oid)
        WHERE n.nspname=%s AND c.relname=%s""",
        (nspname, relname),
    )

    return cur.rowcount > 0


def function_exists(conn, proname):
    nspname = "public"
    if "." in proname:
        nspname, proname = proname.split(".", 1)

    cur = conn.cursor()
    cur.execute(
        """SELECT proname
        FROM pg_catalog.pg_proc p JOIN pg_catalog.pg_namespace n ON (p.pronamespace=n.oid)
        WHERE n.nspname=%s AND p.proname=%s""",
        (nspname, proname),
    )

    return cur.rowcount > 0


def repmgr_schema_name(conn):
    cur = conn.cursor()
    cur.execute(
        """SELECT nspname
        FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON (c.relnamespace=n.oid)
        WHERE n.nspname LIKE 'repmgr%' AND c.relname = 'nodes'"""
    )

    repmgr_schema = None
    if cur.rowcount:
        repmgr_schema = cur.fetchone()[0]

    return repmgr_schema


def query_results(conn, query):
    res = []
    cur = conn.cursor()
    cur.execute(query)
    column_names = [desc[0] for desc in cur.description]
    for row in cur:
        res.append(dict(list(zip(column_names, row))))
    return res


def cast_interval(value, cur):
    if value is None:
        return None
    return str(value)


def register_casts():
    intervaloid = 1186
    interval = psycopg2.extensions.new_type((intervaloid,), "interval", cast_interval)
    psycopg2.extensions.register_type(interval)


if __name__ == "__main__":
    main()
