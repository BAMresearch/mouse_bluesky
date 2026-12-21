# The MOUSE control computer (WS8665)

What is installed and running on WS8665, how it fits together, and how to rebuild it after a
crash. The second use is to set up the same arrangement on other, similar instruments; the
[transplant notes](#transplant-notes) separate the general pattern from what is MOUSE-specific.

State of **2026-12-21**, collected read-only over SSH while measurements were running (no
`sudo`, so root-only files such as `/etc/ufw/user.rules` and the MySQL data directory were not
read). Copies of the configuration that exists only on WS8665, and lists of packages and Python
environments, are in [control_computer/snapshot_2026-12-21/](control_computer/snapshot_2026-12-21/README.md).
Keys and passwords are listed by path only.

Update this document when something on WS8665 changes. A snapshot older than a few months is a
starting point, not a recipe.

## Contents

- [Overview](#overview)
- [Machine and operating system](#machine-and-operating-system)
- [Networks and devices](#networks-and-devices)
- [EPICS layer: the IOCs](#epics-layer-the-iocs)
- [Bluesky layer](#bluesky-layer)
- [Data flow](#data-flow)
- [Keys, passwords and certificates](#keys-passwords-and-certificates)
- [External dependencies](#external-dependencies)
- [Backups](#backups)
- [Restore procedure](#restore-procedure)
- [Findings from the stocktaking](#findings-from-the-stocktaking)
- [Methods not yet in Bluesky](#methods-not-yet-in-bluesky)
- [Transplant notes](#transplant-notes)

## Overview

```mermaid
flowchart LR
  subgraph inst["Instrument network 172.17.1.0/24"]
    EIG["Eiger detector<br/>172.17.1.2"]
    CU["Cu source<br/>172.17.1.3:502"]
    MO["Mo source<br/>172.17.1.5:502"]
    MOXA["Moxa terminal server<br/>172.17.1.14:4001-4016"]
    PORT["Portenta<br/>172.17.1.124:1111"]
  end
  subgraph ws["WS8665"]
    IOCS["10 EPICS IOCs<br/>systemd + procServ"]
    RE["RE Manager<br/>screen bluesky_RE"]
    HTTP["HTTP server<br/>screen mouse_http"]
    DASH["Dashboard containers<br/>screen bluesky_dashboard"]
    DATA["~/data"]
    TIMERS["sync, checksum and<br/>cleanup timers"]
  end
  subgraph ext["BAM network"]
    TILED["megatiled<br/>fb65.srv64.de"]
    DUP["SciCat server<br/>/mnt/dupstor"]
    VSI["vsi-db share<br/>logbook, proposals, data"]
  end
  inst --- IOCS --- RE
  RE --> TILED
  RE --> DATA --> TIMERS --> DUP --> VSI
  VSI -->|logbook, enqueue.sh| RE
  HTTP --- RE
  DASH --- HTTP
  DASH --> TILED
```

Three layers, each started differently:

| Layer | What | Started by | Starts after a reboot? |
|---|---|---|---|
| Hardware access | 10 EPICS IOCs | systemd units `softioc-<name>.service` (from `manage-iocs`), each inside procServ | yes |
| Experiment control | Queue Server RE Manager, HTTP server, dashboard | shell scripts in three `screen` sessions | **no**, start them by hand |
| Data handling | rsync to SciCat, checksums, cleanup | systemd timers | yes |

## Machine and operating system

| | |
|---|---|
| Hardware | Lenovo 11RBS04500, AMD Ryzen 7 PRO 5750G (16 threads), 30 GB RAM, one 512 GB NVMe disk (SK hynix) |
| Disk | LVM: root 467 GiB (77 % used on 2026-12-21), swap; EFI partition |
| OS | Ubuntu 22.04.5 LTS, kernel 6.8.0-149-generic, GNOME desktop (the operator works at the console) |
| Host name | `WS8665.zit.bam.de` |
| Managed by BAM IT | domain login via SSSD; Symantec Management Agent (`altiris`); Trend Micro Deep Security Agent (`ds_agent`, port 4118); unattended upgrades on, daily |
| Admin tools | Cockpit web interface (`cockpit.socket`, port 9090 on all interfaces) |
| Account | `ws8665-epics`, a domain account; groups `sudo`, `dialout`, `sshuser`; lingering enabled (`loginctl`), so its user services run without a login |
| SSH | keys in `~/.ssh/authorized_keys` (three: two `saxslab` hosts, one `ws8665`) |

System Python is 3.10; 3.11 and 3.13 come from the deadsnakes PPA. `uv` 0.13.15 is a snap.
Podman 4.6.2 comes from the Kubic repository. The full lists are in the snapshot
(`apt_sources.txt`, `apt_manual_packages.txt`, `snaps.txt`).

## Networks and devices

| Interface | Address | Network |
|---|---|---|
| `enp4s0f0` | 141.63.96.169/24, DHCP, default route | BAM network |
| `enp1s0` | 172.17.1.94/24, static (NetworkManager "Wired connection 1") | instrument network |

WS8665 is the **DHCP server** of the instrument network (`isc-dhcp-server` on `enp1s0`, domain
`mouse.local`, pool .200 to .230, fixed addresses for two cameras at .231 and .232 and the
source meter at .233). `/etc/dhcp/dhcpd.conf` is in the snapshot.

Devices the IOCs talk to:

| Address | Device | Used by |
|---|---|---|
| 172.17.1.2 | Dectris Eiger detector (frame 1030 × 1065 pixels) | `dectris_eiger` |
| 172.17.1.3:502 | Cu GeniX source, Modbus TCP | `source_cu` |
| 172.17.1.5:502 | Mo GeniX source, Modbus TCP (not answering on 2026-12-21) | `source_mo` |
| 172.17.1.14:4001, 4002, 4003, 4005, 4006 | Moxa terminal server, ports to the IMS motor drives (slits s1 to s3, detector, beamstop, source switch) | `ims` |
| 172.17.1.14:4007 | Moxa port to the Newport SMC100PP chain, controllers 1 to 6 | `newport` |
| 172.17.1.14:4011 | Harvard syringe pump | `harvard_phd_ioc` (not installed as a service) |
| 172.17.1.14:4012 | Pressure gauge | `pressure_gauge_ioc` |
| 172.17.1.14:4016 | Trinamic TMCM-6214 motor controller | `Trinamic_TMCL_IOC` |
| 172.17.1.124:1111 | Arduino Portenta Machine Control (valves, sensors) | `NetworkedPortentaIOC` |

The Newport controllers by address (from `motor.substitutions.SMC100_2`): 1 `pitchgi`, 2 `rollgi`,
3 `yawgi`, 4 `ysam`, 5 `zsam`, 6 `yheavy`. The IMS motors by port are in
`snapshot_2026-12-21/home/synApps/spec2epics/cfg/addressesAliases.md`.

## EPICS layer: the IOCs

EPICS base 7.0.8.1 is in `~/synApps/base` (on `PATH` via `~/.bashrc` and `~/.profile`, with
`EPICS_CA_AUTO_ADDR_LIST=YES`). The synApps support modules are in `~/synApps/synapps/support`
(among them motor R7-3-1, asyn R4-44-2, areaDetector R3-12-1). A separate areaDetector checkout,
`~/code/areaDetector` (master ed51ecf4), builds the Eiger IOC. `~/epics-base` is an older build
that is no longer on the path.

The IOCs are managed with `manage-iocs` from NSLS-II systemd-softioc (`/usr/bin/manage-iocs`, a
link into its source directory, probably `~/synApps/systemd-softioc`; not checked). `manage-iocs`
reads its search path `IOCPATH` from `epics-softioc.conf` in that source directory; upstream it is
`/epics/iocs:/opt/epics/iocs`, so on WS8665 it must include `/home/ws8665-epics/IOCs` (the file was
not read in the stocktaking). Each `~/IOCs/<name>/` has a `config` file (name, procServ port,
`HOST=WS8665`, user, `EXEC="$CHDIR/startup.sh"`); `manage-iocs` only handles an IOC whose `HOST`
matches the computer's short or full host name. It generated
`/etc/systemd/system/softioc-<name>.service` from these files on 2026-03-27.
procServ 2.7.0 gives each IOC a console on `127.0.0.1:<port>` (`telnet localhost 4061`) and a log
in `/var/log/softioc/<name>/`, rotated by `/etc/logrotate.d/epics-softioc.logrotate`.

| IOC | Port | Prefix | What runs | Source |
|---|---|---|---|---|
| `ims` | 4050 | `ims:` | synApps `motorIms` IOC with `~/synApps/spec2epics/calibrated/moxa0102030506.cmd` | [BAMresearch/spec2epics](https://github.com/BAMresearch/spec2epics) 8e33e62, **plus untracked `calibrated/` and `cfg/`** (copied in the snapshot) |
| `Trinamic_TMCL_IOC` | 4051 | (from the YAML) | Python, `--configfile ~/gi_config_inverted_zheavy.yaml` | [BAMresearch/Trinamic_TMCL_IOC](https://github.com/BAMresearch/Trinamic_TMCL_IOC) 0e3fea8; the YAML is in the home directory, not in the repository |
| `parrot` | 4052 | | Python soft IOC, own environment `.parrot_env` | [ahoermann/parrot](https://github.com/ahoermann/parrot) 5aefe6b |
| `source_cu` | 4053 | `source_cu:` | `MOUSEModbusDevices/src/Genix_IOC.py --host 172.17.1.3` | [BAMresearch/MOUSEModbusDevices](https://github.com/BAMresearch/MOUSEModbusDevices) 7b73f60; IOC directory not in git |
| `source_mo` | 4054 | `source_mo:` | the same, `--host 172.17.1.5` | as above |
| `pressure_gauge_ioc` | 4055 | `pressure_gauge:` | Python, 172.17.1.14:4012 | [BAMresearch/pressure_gauge_ioc](https://github.com/BAMresearch/pressure_gauge_ioc) c865830 |
| `NetworkedPortentaIOC` | 4056 | `portenta:` | Python, 172.17.1.124:1111 | [BAMresearch/NetworkedPortentaIOC](https://github.com/BAMresearch/NetworkedPortentaIOC) 4ac6e5f |
| `image_processing_ioc` | 4057 | `image:` | Python | [BAMresearch/image_processing_ioc](https://github.com/BAMresearch/image_processing_ioc) 1fa93fd |
| `dectris_eiger` | 4060 | `eiger:` | ADEiger `eigerDetectorApp st.cmd` in `~/code/areaDetector/ADEiger/iocs/eigerIOC/iocBoot/iocEiger1` | areaDetector ed51ecf4 with ADEiger 7f52423, **local changes** (the `st.cmd` and its diff are in the snapshot) |
| `newport` | 4061 | `newport1:` | synApps `motorNewport` IOC, `st.cmd.SMC100_2` | **not in git** (copied in the snapshot) |

The Python IOCs (except `parrot`) share the environment `~/IOCs/.ioc-env` and are started with
its `python3.11`. That environment was created with `/usr/bin/python3.11`, but its `bin/python`
reports 3.10.12, and its package list could not be collected; rebuild it from the IOCs'
`requirements.txt` files. `parrot` has its own environment `~/IOCs/parrot/.parrot_env` (Python
3.11, package list in `python_environments.txt`).

Present but not installed as services: `harvard_phd_ioc` (syringe pump), `Lauda_Proline_IOC`
(thermostat), `mako_camera_ioc` and the Vimba areaDetector IOC for the Mako cameras (started by hand,
see `~/screen-commands.txt`), and `_OLD_dectris_eiger_ioc`.

**The Newport IOC resets its controllers when it starts.** Its `startup.sh` sends `nRS` to
controllers 1 to 6, reads their parameters into `controller_parameters_<n>.txt`, and then starts the
IOC. A reset SMC100 has lost its reference, so the sample stages have to be homed after every start
of this IOC, which includes every reboot of WS8665. See the knowledge-bundle page "Homing the sample
stages after a reboot"; Y is controller 4 and Z controller 5, as `~/home_yz_stage.sh` also says.

## Bluesky layer

Everything runs from the checkout `~/code/mouse_bluesky` (main, 356d016 on 2026-12-21) and its
environment `.venv` (Python 3.13.18, built with `uv`). Main versions in that environment:
bluesky 1.14.6, bluesky-queueserver 0.0.24, bluesky-queueserver-api 0.0.14, bluesky-httpserver
0.0.15, ophyd 1.11.0, tiled 0.2.24, pyepics 3.5.9. The full list is in `python_environments.txt`,
next to the other environments on WS8665 (for example `~/.venv-jupyter-bluesky-server`, with
ophyd-async 0.15 and databroker 2.0.0, which the RE Manager does not use);
`~/venv-mouse_bluesky-before-tiled-0.2.24.txt` is the list from before the Tiled update of
2026-12-17.

| `screen` session | Script | Listens on |
|---|---|---|
| `bluesky_RE` | `./start-mouse-re-manager.sh`: RE Manager, profile `mouse` in `qserver_profile/`, IPython kernel, `MOUSE_CONFIG_ROOT=~/data/configurations` | ZMQ control `127.0.0.1:60615`, info `127.0.0.1:60625` |
| `mouse_http` | `./start-mouse-http-server.sh`, settings in `~/.config/mouse-http-server/env` | `127.0.0.1:60610` |
| `bluesky_dashboard` | `./start-mouse-dashboard.sh`: docker-compose v5.6.1 against rootless Podman (user unit `podman.socket`) | proxy `127.0.0.1:8080`, Grafana `127.0.0.1:3000`, adapter `127.0.0.1:8000` |

The RE Manager keeps its queue and history in Redis (`redis-server.service`, `127.0.0.1:6379`).
The startup files in `qserver_profile/profile_mouse/startup/` load the plans, the RunEngine, the
TiledWriter (to `https://megatiled.fb65.srv64.de`, with a local buffer in
`~/data/tiled_backup_buffer`), the devices and the baseline. The dashboard is
[BAMresearch/event_timeline_tiled](https://github.com/BAMresearch/event_timeline_tiled) (a2def1a) in
`~/code/event_timeline_tiled`; its Grafana data are in the Podman volume
`event-timeline-tiled_grafana-data`. A second stack for the electrochemistry set-up
(`event-timeline-tiled-k2460-*`) exists but was stopped.

The checkout has local changes: `start-mouse-dashboard.sh` (`ETT_CATALOG_ROOTS=/,electrochemistry`,
a hand edit), `history.sqlite` and `existing_plans_and_devices.yaml` (both written at run time), and
five stashes.

How to start, stop and check these is in [operations.md](operations.md) ("HTTP server",
"Event-timeline dashboard", "Tiled storage") and the [operator guide](operator_guide.md).

## Data flow

1. **Logbook to queue.** The logbook and proposal sheets are on vsi-db:
   `/mnt/vsi-db/Measurements/SAXS002/logbooks/Logbook_MOUSE.xlsx` and
   `/mnt/vsi-db/Proposals/SAXS002/`. `~/code/mouse_bluesky/enqueue.sh` (and
   `enqueue_with_priority.sh`) compile them into the queue, with
   `--root-path ~/data --config-root ~/data/configurations`. `validate.sh` still reads the
   configurations from vsi-db (`/mnt/vsi-db/Measurements/SAXS002/data/configurations/`).
2. **Configurations.** The instrument configurations are NeXus files in `~/data/configurations`
   (33 on 2026-12-21), a local copy of `/mnt/vsi-db/Measurements/SAXS002/data/configurations/`,
   because measurements stopped when the network share dropped out.
3. **Detector files.** The ADEiger FileWriter downloads each acquisition into `/tmp/current/` on
   WS8665; `measure_yzstage` moves the files to
   `~/data/<YYYY>/<YYYYMMDD>/<YYYYMMDD>_<batch>_<sequence>/` and writes `COMPLETE`.
4. **Documents.** The TiledWriter sends every run to megatiled, with the writer key; see
   [operations.md](operations.md#tiled-storage).
5. **To SciCat, every 10 minutes.** `rsync-ws8665-to-scicat.timer` copies `~/data/` to
   `syncbot@fb65.srv64.de:/mnt/dupstor/Measurements/SAXS002/data/` with the key
   `~/.ssh/id_ed25519-scicat`. Its filters `+ 20*` and `- old*` exclude only names starting with
   `old`; everything else is copied too, `configurations` and `tiled_backup_buffer` included. It
   does not delete at the target.
6. **To vsi-db, on the SciCat server.** `rsync-scicat-to-vsi-db.timer` copies
   `/mnt/dupstor/Measurements/SAXS002/data/` to `/mnt/vsi-db/Measurements/SAXS002/data/`, every
   5 minutes according to the unit files in the repository. Those files run on the SciCat server,
   not on WS8665; the units deployed there were not read.
7. **Checksums, every 30 minutes.** `data-checksums.timer` adds a SHA-256 line to `check.sha256` in
   every day folder (and `configurations`) for each new file.
8. **Cleanup, daily at 02:00.** When `~/data` is larger than 250 GiB (as `du -s` counts it),
   `data-cleanup.timer` removes the oldest day folders, down to 200 GiB, skipping folders with `.keep` or `.work-in-progress`. It is
   meant to remove only folders whose checksums verify on vsi-db, but see the
   [first finding](#findings-from-the-stocktaking).
9. **Processing.** A marker file per day tells the processing that a day is complete; see
   [operations.md](operations.md#triggering-data-processing).

The timers and their scripts are the repository
[DataAnalysis65/mouse-sync-services](https://git.bam.de/DataAnalysis65/mouse-sync-services)
(fc72774), checked out in `~/code/systemd`; copies of the unit files are in `systemd_units.txt`.

The vsi-db shares are mounted from `/etc/fstab` (CIFS 3.0, `noauto`, credentials in
`/root/.smbcreds_vsi-db`): `//gfs05.zit.bam.de/g55/vsi-db` on `/mnt/vsi-db` and
`//gfs04.zit.bam.de/g14/vsi-db-mx1` on `/mnt/vsi-db-archive`. `/usr/local/bin/smb_remount` remounts a
share as root. BAM's autofs maps (`/etc/auto.master.d/`, `/etc/auto.cifs.d/`, watched by
`watchautofs.path`) mount personal shares under `/smb/<user>`; the file for `ws8665-epics` is
rewritten at each login.

## Keys, passwords and certificates

By path only. None of these is in a repository; after a reinstall each has to be made again.

| Path on WS8665 | For | How to make it again |
|---|---|---|
| `~/.megatiled_writer.key` | TiledWriter, write access to megatiled; expires 2027-12-17 | [operations.md, Tiled server and keys](operations.md#tiled-server-and-keys) |
| `~/.megatiled_reader.key` | dashboard, read access; expires 2027-12-17 | the same |
| `~/.config/mouse-http-server/env`, `dashboard.key`, `dashboard.header` | HTTP server settings and the dashboard's API key | [operations.md, Account and API keys](operations.md#account-and-api-keys) |
| `~/.config/mouse-dashboard/grafana-admin.password`, `grafana-viewer.password` | Grafana logins | write new passwords into both files (mode 600) **before** the dashboard is installed; `start-mouse-dashboard.sh --viewer` then reads the viewer password and creates the login; see operations.md |
| `~/.ssh/id_ed25519-scicat` | rsync to `syncbot@fb65.srv64.de` | new key pair; the public key goes to the SciCat server's administrator |
| `/root/.smbcreds_vsi-db` | CIFS login for the vsi-db shares | from BAM IT or the share's owner |
| `~/.ssh/id_ed25519`, `id_github_toqduj`, `id_ed25519-anja` | outgoing SSH and Git | new key pairs, registered where they are used |
| `~/.tiled_api.key`, `~/tiled_api.key` | the previous Tiled server (March 2026) | not needed any more; see the findings |

## External dependencies

- **SciCat server `fb65.srv64.de`** (shown in some unit files under its earlier name ws8175): the
  megatiled Tiled server, and the rsync target `/mnt/dupstor`. Grafana may move there later.
- **vsi-db shares** on `gfs05.zit.bam.de` and `gfs04.zit.bam.de`: logbook, proposals,
  configurations and the long-term data.
- **BAM IT**: domain accounts (SSSD), the management and security agents, DNS and the firewall.
- **Code hosting**: GitHub (BAMresearch and personal accounts) and `git.bam.de` (DataAnalysis65,
  personal projects); see `repositories.md` in the snapshot.
- **Package sources**: Ubuntu, deadsnakes, Kubic (Podman), Rundeck (installed, not running), snap,
  PyPI.

## Backups

- `~/backup_ws8665-epics_home_20260320.tgz` (23 GB, 2026-03-20) and `~/epics_home.tgz` (7 GB,
  2024-03-11) are tarballs of the home directory **on the same disk**. They do not survive a disk
  failure.
- An older disk image may exist (the maintainer, 2026-12-20); where and from when is not recorded.
- Measurement data are kept long-term on vsi-db (step 6 above). The instrument configurations are on
  vsi-db too.
- Most code is in remote repositories, but not all: see `repositories.md` and the findings.
- **Nightly backup to vsi-db (running since 2026-12-21).** [deploy/ws8665_backup/](../deploy/ws8665_backup/README.md)
  backs up the home directory without `~/data`, `/etc`, `/root`, `/usr/local/bin` and
  `/usr/local/sbin` with restic, encrypted and versioned, to a repository on vsi-db, together with
  lists of the packages, units, IOCs and Python environments. The repository's password must also be
  kept outside WS8665.
  The first run (2026-12-21, by hand) read 705,250 files, 55.7 GiB, in 29 minutes. After
  de-duplication and compression it stored 14.6 GiB on vsi-db. Python environments are probably most
  of that. The nightly runs should add much less: compare the "Added to the repository" line in
  `journalctl -u ws8665-backup.service`.

## Restore procedure

In this order, after a crash or for a new machine. Each step ends with a check. Where the nightly
backup exists, restore from it what a step needs (see
[its README](../deploy/ws8665_backup/README.md#checking-and-restoring)), and use the snapshot for what
the backup does not hold.

1. **Operating system.** Ubuntu 22.04 LTS (a newer LTS needs the EPICS and Python builds checked).
   BAM IT joins it to the domain and installs its agents. Create or restore the account
   `ws8665-epics` with `sudo` and `dialout`, and `loginctl enable-linger ws8665-epics`.
2. **Networks.** `enp4s0f0` on DHCP; `enp1s0` static 172.17.1.94/24 without a gateway. Install
   `isc-dhcp-server`, restore `/etc/dhcp/dhcpd.conf` and set `INTERFACESv4="enp1s0"` in
   `/etc/default/isc-dhcp-server` (`network_and_mounts.txt`). Check: the devices in
   [Networks and devices](#networks-and-devices) answer `ping`.
3. **Packages.** Add the apt sources (`apt_sources.txt`), install the packages that matter from
   `apt_manual_packages.txt` (at least `build-essential`, `procserv`, `redis-server`, `cifs-utils`,
   `autofs`, `podman`, `screen`, `chrony`, `python3.11`, `python3.13`), and `snap install astral-uv --classic`.
4. **Mounts.** Restore the two `/etc/fstab` lines and `/root/.smbcreds_vsi-db`, then
   `sudo mount /mnt/vsi-db`. Check: the logbook file is readable.
5. **EPICS base and synApps.** Build EPICS base 7.0.8.1 in `~/synApps/base` and the synApps support
   modules with `~/synApps/assemble_synApps` (versions as listed above); build
   `~/code/areaDetector` at ed51ecf4 with ADEiger 7f52423 and put back its `st.cmd` from the
   snapshot. Install NSLS-II systemd-softioc and set `IOCPATH` in its `epics-softioc.conf` to
   include `/home/ws8665-epics/IOCs`. Check: `manage-iocs list` shows the IOC directories once they
   exist.
6. **IOCs.** The host must be named `WS8665` (the `HOST` in every IOC `config`).
   - Clone the IOC repositories into `~/IOCs/` (see `repositories.md`) and
     [spec2epics](https://github.com/BAMresearch/spec2epics) into `~/synApps/spec2epics`.
   - Copy the snapshot's `home/` tree over the home directory: every IOC's `config` and
     `startup.sh`, the files of `newport`, `spec2epics/calibrated/` and `spec2epics/cfg/`, and the
     Eiger `st.cmd`. The mapping is in the snapshot's README.
   - Still missing after that, to be found in a backup: `spec2epics/generated/basic_asyn_motor.db`,
     which `calibrated/moxa0102030506.substitutions` loads (a file of the same name is in
     `calibrated/`, but that it is the same was not checked), and
     `~/gi_config_inverted_zheavy.yaml` for the Trinamic IOC.
   - Rebuild `~/IOCs/.ioc-env` with Python 3.11 from the requirements of the Python IOCs, and
     `~/IOCs/parrot/.parrot_env` from the `parrot` list in `python_environments.txt`.
   - As root, for each of the ten IOCs: `manage-iocs install <name>` (writes the unit),
     `manage-iocs enable <name>` (starts it at boot) and `manage-iocs start <name>`. Restore
     `/etc/logrotate.d/epics-softioc.logrotate` (also in the systemd-softioc repository).
   - Check: `manage-iocs status` shows each IOC running, and `caget ims:s1top.RBV newport1:ysam.RBV
     source_cu:voltage_RBV eiger:cam1:Acquire_RBV` gives values.
7. **Home the sample stages** (knowledge-bundle page "Homing the sample stages after a reboot").
8. **mouse_bluesky.** Clone [BAMresearch/mouse_bluesky](https://github.com/BAMresearch/mouse_bluesky)
   into `~/code/mouse_bluesky`. The repository has no lock file, so reproduce the environment from
   the snapshot: `uv venv --python 3.13 .venv`, then install the packages of the `mouse_bluesky/.venv`
   section of `python_environments.txt` (without the line for `mouse_bluesky` itself) with
   `uv pip install -r`, then `uv pip install -e '.[qserver]'`. This route has not been tried; a lock
   file in the repository would make it one command. Activate the environment
   (`source .venv/bin/activate`) in every shell that runs a launcher script. Copy the configurations
   from vsi-db into `~/data/configurations`, and make the Tiled keys and the HTTP-server settings
   again (see [Keys](#keys-passwords-and-certificates)). Start the `bluesky_RE` and `mouse_http`
   `screen` sessions. Check: `qserver status` reports `idle`, opening the environment succeeds, and
   a `sim_count` run appears in megatiled.
9. **Dashboard.** Install the standalone `docker-compose` binary as `~/.local/bin/docker-compose`;
   clone `event_timeline_tiled` into `~/code`; `systemctl --user enable --now podman.socket`;
   write the two Grafana password files and the dashboard's queue key (see the keys table); then
   `./start-mouse-dashboard.sh --install`. Start it in the `bluesky_dashboard` session, and run
   `./start-mouse-dashboard.sh --viewer` once. Check: the timeline at `http://127.0.0.1:8080/`.
10. **Data services.** Clone `mouse-sync-services` into `~/code/systemd`, make a new
    `id_ed25519-scicat` and have its public key added for `syncbot`. **Do not enable
    `data-cleanup.timer` until a revision of `data-cleanup.sh` with the
    [first finding](#findings-from-the-stocktaking) fixed and its refusal path tested is in the
    repository.** Copy the unit files to `/etc/systemd/system/`, `systemctl daemon-reload`, then
    `systemctl enable --now rsync-ws8665-to-scicat.timer data-checksums.timer`. These two timers
    count from the last run of their service (`OnUnitActiveSec`), so start each service once:
    `systemctl start rsync-ws8665-to-scicat.service data-checksums.service`. Check:
    `systemctl list-timers` shows a next run for both, and a test folder appears on vsi-db.
11. **Hand-made scripts.** The helper scripts in the home directory (homing, `set0`, parking
    positions, calibrations, syringe pump) are not in any repository and were not copied; restore
    them from the nightly backup.

## Findings from the stocktaking

Ordered by consequence. None of these was changed on WS8665.

1. **The cleanup deletes local data without the checksum check.** In `data-cleanup.sh` the check is
   `if (cd "$remotedir/$dn" && sha256sum --quiet -c "$datadir/$dn/check.sha256" 2&>1); then rm -R "$dn"`.
   The script runs under `/bin/sh`, which is dash on Ubuntu; dash reads `2&>1` as "run the check in
   the background, then create an empty file `1`". The condition is therefore always true. On
   2026-12-20 at 02:00 the cleanup removed `2026/20261115`, `20261118` and `20261119` (about 59 GB)
   and logged "Successfully verified" for each; the `sha256sum` errors follow in the log, after the
   removal, and the empty file `~/data/1` is from that run. All three folders exist on vsi-db, each
   with at least as many files as the lines in its checksum list there; whether they are complete
   and intact has not been verified. The fix is `>/dev/null 2>&1`, and a test of the failure path,
   in the mouse-sync-services repository.
2. **The Bluesky services do not start after a reboot.** They run in `screen` sessions started by
   hand. systemd user units (the account already lingers) would start them, and restart them.
3. **Configuration that exists only on WS8665**: the `newport` IOC directory, `calibrated/` and
   `cfg/` of `spec2epics` (the IMS motor calibrations and limits), the IOC directories of the two
   sources and the Eiger, the local changes to areaDetector (eight submodules) and its `st.cmd`,
   `spec2epics/generated/`, `~/gi_config_inverted_zheavy.yaml`, and the helper scripts in the home
   directory. The snapshot has copies of the IOC directories, `calibrated/`, `cfg/` and the Eiger
   `st.cmd`, not of the rest; all of it belongs in repositories.
4. **No backup off the machine was identified.** The nightly backup in `deploy/ws8665_backup/` is the answer, once it is installed and a restore has been tried. See [Backups](#backups).
5. **The Mo source IOC restarts every few seconds.** 172.17.1.5:502 does not answer, so
   `Genix_IOC.py` exits and procServ starts it again. The rotated logs of early December are about
   12 MB each, about one a day. While the Mo
   source is out of order, `manage-iocs disable source_mo` (and `stop`) would end this.
6. **`~/home_gisaxs_stage.sh` never homes `pitchgi`.** It sends `2OR` twice (for `rollgi` and for
   `pitchgi`); `pitchgi` is controller 1.
7. **Two IOCs define the grazing-incidence axes.** The Newport IOC has `pitchgi`, `rollgi`, `yawgi`
   and `yheavy`; the Trinamic configuration has `ysam`, `yawgi`, `zheavy`, `rollgi` and `pitchgi`.
   Which motor is wired to which controller today should be confirmed before the grazing-incidence
   methods are moved to Bluesky.
8. **The Newport IOC resets the controllers at every start** (see the EPICS section). Without the
   `RS` commands, a restart of the IOC alone would keep the reference; a power cut would not.
9. **Smaller points.** The hand edit in `start-mouse-dashboard.sh` is not in the repository.
   `FILE_BASE_BLUESKY = "/mnt/iockad/tmp/"` in `03_init_devices.py` points to a path that does not
   exist and is not used elsewhere in the repository. The comment in the Eiger `st.cmd` says "Eiger1 500K" while the frame is a 1M.
   Two old Tiled keys are still in the home directory, one readable by others (`~/tiled_api.key`,
   mode 644, though the home directory itself is mode 700). The DHCP server names 172.17.1.94 as DNS
   server, but no DNS server runs there. In `~/IOCs/.ioc-env`, `python` reports 3.10.12 while the IOCs
   start `python3.11`. The `logbook2mouse` checkout (branch `use_areaDetector_ioc`) has 203 entries
   in `git status`, mostly untracked generated scripts. Rundeck 6.4 and MySQL 8.0 are installed; Rundeck does not run, and what uses MySQL was not
   established. Cockpit listens on all interfaces. Unattended upgrades install updates daily, which
   can restart services during a measurement.

## Methods not yet in Bluesky

Two groups of methods run outside the Queue Server, by driving EPICS directly. Both move motors
that the RE Manager also uses, so they must not run while a plan runs.

### Grazing incidence: alignment and measurement

| Where | What | State |
|---|---|---|
| `~/code/logbook2mouse/protocols/` ([BAMresearch/logbook2mouse](https://github.com/BAMresearch/logbook2mouse), branch `use_areaDetector_ioc`, 843e731) | logbook protocols, run as generated scripts: `20260324_alignment.py` (sample height, horizontal centre, pitch, roll, height again, one reference measurement), `20260520_gisaxs.py` (move to the aligned position stored in the alignment run's `im_craw.nxs`, realign the height when the configuration differs, since Cu and Mo differ by about 0.9 mm, set the incident angle, default 0.21°, and measure 600 s per repetition), `20260323_roll_alignment.py`, the reflectivity protocols, `20260209_GI_triangulation.py` | the most recent; the newest protocol is dated 2026-05-20 |
| `~/code/mouse-alignment-routines` ([ahoermann/mouse-alignment-routines](https://github.com/ahoermann/mouse-alignment-routines), 5c4e67c, one uncommitted change) | the alignment steps the protocols call: `zheavy_center`, `horizontal_center`, `center_pitch`, `pitch_align`, `roll_align`, and the transmission models `ZheavyModel` and `PitchModel` they fit | library, installed in the logbook2mouse environment |
| `~/scan-using-epics-ioc` (git.bam.de `ahoerman/scan-using-epics-ioc`, a79a274, 2025-01) | the earlier scan manager: `alignment_plus_gi.py`, `refine_alignment.py`, reflectivity scans, a Dash plot | superseded by the two above |

In Bluesky this would become: an ophyd device for the grazing-incidence stage (after finding 7), the
alignment steps as plans built from scans with a live fit, like the interactive scans and
`scan_sample_position` already in this repository, the alignment result kept in the run's metadata
in Tiled instead of in `im_craw.nxs`, and the protocols in the planner, like the triangulation
protocol.

### Bayesian optimisation of the slits

`~/beam_optimization` (git.bam.de `ahoerman/beam_optimization`, main f6462bd of 2026-08-26, which
merged the branch `slit3`; also branches `slit2`, `slit2_horizontal`, `slit2_vertical`, `beamstop`,
`experimental_arithmetic`). It sets slit blades (and the beamstop) to minimise a cost computed from
the detector image:

- `optbamlinecrlonly2.py`: command line, with `-i MOUSE`, the motors and their limits, the exposure
  time, a region of interest and the cost function (`beam_stop`, `maximize_center`, `soft_beam`),
  and `-xi` for the balance between exploration and exploitation;
- `cost_functions.py`, `MOUSE_motorlist.py`, `MOUSE_parrot_pvs.py`; a PyQt5 interface
  (`optguiaktuell.ui`) and plots of the Gaussian process (`plotgp.py`);
- its own environment `.beam_opt_env` (Python 3.11) with `bayesian-optimization` 1.5.0 (a Gaussian
  process with a Matérn kernel, sequential domain reduction), `pyepics` 3.5.6 and `scikit-image`;
  motors are moved with `caput`, and positions are written to the `parrot` IOC;
- logs of runs in `logfiles/`, the latest from January 2026; much of the directory is untracked
  (logs, `.npy` images).

The obvious route is [blop](https://github.com/bluesky/blop). Its [PyPI entry](https://pypi.org/project/blop/),
read on 2026-12-21, gives version 1.2.0 of 2026-10-23, requiring Python 3.11 or newer and bluesky
1.14.2 or newer, both met by the RE environment. Its optimisers come as
extras: `ax` (Ax and BoTorch, with PyTorch) or `xopt`; `queueserver` lets it submit plans through
the Queue Server instead of running inside the RE Manager. The work would be to express the cost
functions as blop objectives computed from the Eiger image, the blades as its degrees of freedom
with their limits, and to check that the optimum matches what the old code finds on the same beam.
PyTorch is large; installing it in the RE Manager's environment, or running blop as a separate
client through the Queue Server, is a choice to make first.

## Transplant notes

What carries over to a similar instrument, and what has to be replaced.

**The general pattern:**

- one control computer with two network cards, one of them the instrument's private network,
  served by the computer's own DHCP server;
- serial devices on a terminal server, network devices directly on the instrument network;
- one EPICS IOC per device or controller, each a systemd service inside procServ via
  `manage-iocs`, each from its own repository with its configuration in it;
- the Bluesky Queue Server with a profile from this repository, the read-only HTTP server and the
  event-timeline dashboard, all on loopback;
- documents to a Tiled server, files to a local data directory, a timer that copies them to
  central storage, checksums, and a cleanup that removes only what is verified there;
- every key outside the repositories, with a written way to make it again.

**MOUSE-specific, to be replaced:** the device addresses and IOC choices, the configurations
(`*.nxs`) and the logbook layout, `03_init_devices.py`, the plans that assume the MOUSE's motors
and sources, the vsi-db paths and the SciCat target.

**What to do better the second time:** start the Bluesky services from systemd; keep every IOC
configuration in git from the start; back up off the machine; and describe the machine in this way
before it becomes the only copy.
