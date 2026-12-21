# Nightly backup of WS8665 to vsi-db

A [restic](https://restic.net) backup of the control computer: the home directory of
`ws8665-epics` without `~/data`, `/etc`, `/root`, `/usr/local/bin` and
`/usr/local/sbin`, plus lists of the installed packages, the systemd units, the IOCs and the
Python environments, written just before each run. It runs every night at about 03:30, keeps 14
daily, 8 weekly and 12 monthly snapshots, prunes on Sundays and checks the repository on the first
of each month. The repository is encrypted, so keys and passwords in the home directory are safe on
the share; the repository's own password is the one thing that must also be kept elsewhere.

`~/data` is not in it: the data timers copy it to SciCat and vsi-db, the measurement data
together with the instrument configurations (`~/data/configurations`) and the Tiled buffer
(`~/data/tiled_backup_buffer`); see
[the control computer document](../../design_documentation/control_computer.md#data-flow).

| File | Installed as |
|---|---|
| `ws8665-backup` | `/usr/local/sbin/ws8665-backup` (root, mode 755) |
| `ws8665-backup.conf.example` | `/etc/ws8665-backup.conf` (root, mode 600), after checking the repository path |
| `ws8665-backup.exclude` | `/etc/ws8665-backup.exclude` |
| `ws8665-backup.service`, `ws8665-backup.timer` | `/etc/systemd/system/` |

The script refuses, and backs up nothing, when it is not root, when a setting is missing, when the
repository's folder is not on CIFS (an unmounted `/mnt/vsi-db` is an empty folder on the local
disk), or when the repository does not exist yet. `tests/unit/test_ws8665_backup.py` tests these
refusals.

## Installing

### restic itself

Install restic from its official release, not from Ubuntu: Ubuntu 22.04 has restic 0.12.1, whose
`backup` has no `--dry-run` (added in 0.13.0) and whose repositories have no compression (added in
0.14.0). 0.20.0 was the current release in December 2026; take the newest from
<https://github.com/restic/restic/releases>. On WS8665:

```bash
cd /tmp
curl -LO https://github.com/restic/restic/releases/download/v0.20.0/restic_0.20.0_linux_amd64.bz2
curl -LO https://github.com/restic/restic/releases/download/v0.20.0/SHA256SUMS
sha256sum --ignore-missing -c SHA256SUMS          # must say: restic_0.20.0_linux_amd64.bz2: OK
bunzip2 restic_0.20.0_linux_amd64.bz2
sudo install -o root -g root -m 755 restic_0.20.0_linux_amd64 /usr/local/bin/restic
sudo apt remove restic                             # if Ubuntu's package is installed: one restic on the path
hash -r; restic version
```

systemd and `sudo` search `/usr/local/bin` first, so the service uses this binary. Ubuntu's
updates do not touch it: run `sudo restic self-update` now and then, for example when reading the
backup log.

A repository made with 0.12.1 is in the old format; upgrade it once with the new binary:

```bash
sudo sh -c '. /etc/ws8665-backup.conf; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE; restic migrate upgrade_repo_v2'
```

### The backup

On WS8665, from a checkout of this repository (`~/code/mouse_bluesky`, after a `git pull`), as an
administrator:

```bash
sudo install -o root -g root -m 755 deploy/ws8665_backup/ws8665-backup /usr/local/sbin/
sudo install -o root -g root -m 600 deploy/ws8665_backup/ws8665-backup.conf.example /etc/ws8665-backup.conf
sudo install -o root -g root -m 644 deploy/ws8665_backup/ws8665-backup.exclude /etc/
sudo install -o root -g root -m 644 deploy/ws8665_backup/ws8665-backup.{service,timer} /etc/systemd/system/

# The password: made once, kept in root's home and in a password manager outside WS8665.
sudo sh -c 'umask 077; mkdir -p /root/.restic; openssl rand -base64 32 > /root/.restic/password'
sudo cat /root/.restic/password   # copy it into the password manager now

# The repository: made once, on the share. Check RESTIC_REPOSITORY in /etc/ws8665-backup.conf first.
sudo mount /mnt/vsi-db 2>/dev/null; findmnt /mnt/vsi-db
sudo sh -c '. /etc/ws8665-backup.conf; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE; restic init'
```

The first backup is the largest; run it by hand, at a time without measurements, and look at
what it would take first:

```bash
sudo sh -c '. /etc/ws8665-backup.conf; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE;
    restic backup --dry-run -v --one-file-system --exclude-file /etc/ws8665-backup.exclude $BACKUP_PATHS' | tail
sudo systemctl daemon-reload
sudo systemctl start ws8665-backup.service    # the real first backup; follow it with:
journalctl -u ws8665-backup.service -f
sudo systemctl enable --now ws8665-backup.timer
systemctl list-timers ws8665-backup.timer
```

The unit sets `RESTIC_CACHE_DIR=/var/cache/ws8665-backup`, and it must. A system service has no
`HOME`, and without a cache folder restic stops with "unable to locate cache directory". The same
check works by hand under `sudo` because `sudo` sets `HOME`, so it doesn't show the problem.
After changing the unit file, install it again and run `sudo systemctl daemon-reload`.
`systemctl show ws8665-backup.service -p Environment` shows the setting systemd uses.

## Checking and restoring

```bash
sudo sh -c '. /etc/ws8665-backup.conf; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE; restic snapshots'
# restore one folder into /tmp, to compare, or after a reinstall to put it back:
sudo sh -c '. /etc/ws8665-backup.conf; export RESTIC_REPOSITORY RESTIC_PASSWORD_FILE;
    restic restore latest --target /tmp/restore --include /home/ws8665-epics/IOCs'
```

Try a restore like this once after installing, and now and then afterwards: a backup that has
never been restored is not yet known to work.

After a crash, on the new system: install restic, mount the share, put the password into
`/root/.restic/password`, and restore what the
[restore procedure](../../design_documentation/control_computer.md#restore-procedure) needs, for
example `/home/ws8665-epics/IOCs`, `/home/ws8665-epics/synApps/spec2epics`, the files in `/etc`
it names, and `/var/backups/ws8665-backup` for the package lists.

## First runs on WS8665

Installed on 2026-12-21. The first run, started by hand, read 705,250 files (55.7 GiB) in
29 minutes and stored 14.6 GiB on the share. The two earlier attempts failed because Ubuntu's
restic was too old and because the service had no cache folder (both fixed above). The timer runs
it nightly from then on. Still to confirm: how much the nightly runs add, a test restore, and that
restic works on the CIFS share over time (it sets files read-only, which the share's fixed file
modes ignore). Watch the runs with `journalctl -u ws8665-backup.service`.
