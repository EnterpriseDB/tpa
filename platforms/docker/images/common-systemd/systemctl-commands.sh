#!/bin/bash
set -e -u -x
export SYSTEMD_COLORS=0
source /etc/os-release

if [[ $ID = "debian" || $ID = "ubuntu" ]]; then
    # bullseye's own 5-year LTS window (from its Aug 2021 release) has
    # now ended, and deb.debian.org no longer serves bullseye-security
    # live -- apt-get 404s fetching from it, even though the plain
    # bullseye/bullseye-updates pools on the same host still work fine.
    # Repointing that line at archive.debian.org instead (tried first)
    # doesn't work either -- archive.debian.org doesn't mirror a
    # bullseye-security path at all ("does not have a Release file"),
    # confirmed live. Once a release is this far past EOL, there won't
    # be any more security-specific updates anyway (nothing left to
    # publish there), so just drop the line and rely on the
    # bullseye/bullseye-updates pools, which already carry the final,
    # frozen package set. Scoped to bullseye specifically: other
    # Debian versions' security pockets are still live on
    # deb.debian.org, and we have no evidence buster (debian:10,
    # already 'legacy' and not used by this repo's own CI matrices any
    # more) needs the same fix.
    if [[ $ID = "debian" && ${VERSION_CODENAME:-} = "bullseye" ]]; then
        sed -i '/debian-security/d' /etc/apt/sources.list
    fi

    apt-get update -y

    # Dropping bullseye-security (above) revealed a further, wider
    # problem: the debian:11 base image has ~28 packages already
    # installed (libsystemd0, gpgv, libc6, libssl1.1, ...) at build
    # numbers NEWER than anything left in the live bullseye/
    # bullseye-updates pools, because those exact builds were only ever
    # published to -security (confirmed live). This isn't just a
    # systemd problem: ANY later apt-get install, here or in a role run
    # against the resulting container (e.g. the test suite's
    # 'downloader' role installing gnupg), can hit the same "held broken
    # packages" failure against whichever of these 28 it happens to
    # depend on (hit live for both systemd/libsystemd0 and
    # gnupg/gpgv). 'apt-get upgrade' doesn't help: it only touches
    # packages with a *newer* candidate, and these have none -- they're
    # already ahead of the pool. apt's solver also won't downgrade an
    # already-satisfied package on its own, even with
    # --allow-downgrades, just to unblock installing something else
    # (confirmed live). So find every package in this state and
    # explicitly downgrade it to the best version actually available in
    # the configured pools, once, before installing anything else --
    # read from apt-cache rather than a hardcoded list, since which
    # packages and builds this affects will keep shifting as Debian
    # ships further point updates.
    if [[ $ID = "debian" && ${VERSION_CODENAME:-} = "bullseye" ]]; then
        downgrades=()
        while read -r pkg ver; do
            best=$(apt-cache madison "$pkg" 2>/dev/null | awk -F'|' '{gsub(/ /,"",$2); print $2}' | sort -V | tail -1)
            if [[ -n "$best" ]] && dpkg --compare-versions "$ver" gt "$best"; then
                downgrades+=("${pkg}=${best}")
            fi
        done < <(dpkg-query -W -f='${Package} ${Version}\n')
        if [[ ${#downgrades[@]} -gt 0 ]]; then
            apt-get install -y --allow-downgrades "${downgrades[@]}"
        fi
    fi

    # systemd alone does not pull in systemd-sysv, which is what provides
    # /sbin/init; without it the container fails to start with
    # "exec: /sbin/init: stat: no such file or directory".
    apt-get install -y systemd systemd-sysv
fi

if [[ $ID = "rocky" ]]; then
    dnf update -y && dnf install -y systemd
fi

if [[ $ID = "sles" ]]; then
    zypper -n install systemd
    if [[ ! -e "/sbin/init" ]]; then
        ln -s /usr/lib/systemd/systemd /sbin/init
    fi
    zypper -n install awk
fi

# Don't try to run a full system in the container
systemctl enable basic.target
systemctl set-default multi-user
systemctl preset-all

UNITS_TO_DISABLE=(
    machines.target network-pre.target network.target
    remote-fs-pre.target remote-fs.target swap.target
    systemd-hwdb-update.service systemd-readahead-collect.service
    systemd-readahead-replay.service systemd-readahead-done.timer
    systemd-readahead-done.service
    proc-sys-fs-binfmt_misc.mount sys-kernel-config.mount
    sys-kernel-debug.mount
    systemd-ask-password-console.path systemd-ask-password-wall.path
    apt-daily-upgrade.timer motd-news.timer
)

UNITS_TO_MASK=(
    getty.target console-getty.service container-getty@.service
    getty-pre.target getty@.service serial-getty@.service
    time-sync.target
    system-logind.service
    sys-fs-fuse-connections.mount
)

# We can't just disable all the units we don't want; we have to check
# which ones exist and only disable those. (But we can mask all the
# units we like, whether they exist or not.)

mapfile -t installedunits < \
    <(systemctl list-unit-files "${UNITS_TO_DISABLE[@]}"| \
        sed -n '1d;/^$/d;$d;p'| \
        awk '{print $1}')

if [[ ${#installedunits[@]} != 0 ]]; then
    systemctl disable "${installedunits[@]}"
fi

systemctl mask "${UNITS_TO_MASK[@]}"

[[ -e /sbin/init ]] || ln -s /usr/lib/systemd/systemd /sbin/init
