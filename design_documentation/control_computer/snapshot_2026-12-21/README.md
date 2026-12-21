# Snapshot of WS8665, 2026-12-21

Collected read-only over SSH, for [the control computer document](../../control_computer.md).
No keys or passwords are in these files; paths that hold them are named in that document.

## Lists

| File | What |
|---|---|
| [repositories.md](repositories.md) | every Git checkout that the instrument uses, with remote, branch, commit and local changes |
| `apt_sources.txt`, `apt_manual_packages.txt`, `snaps.txt` | package sources and the packages installed by hand |
| `python_environments.txt` | `pip freeze` of the Python environments on WS8665; the one of `~/IOCs/.ioc-env` could not be collected |
| `systemd_units.txt` | the unit files of one IOC (as `manage-iocs` writes them), the data timers and services, `watchautofs` |
| `network_and_mounts.txt` | interfaces, routes, `dhcpd.conf`, the CIFS lines of `/etc/fstab`, autofs |

## Files to put back

`home/` mirrors `/home/ws8665-epics/` on WS8665: copy it over the home directory after the
repositories are cloned.

| In the snapshot | Goes to | Not in Git because |
|---|---|---|
| `home/IOCs/<name>/config`, `startup.sh` (all ten IOCs) | `~/IOCs/<name>/` | `newport`, `ims`, `source_cu`, `source_mo` and `dectris_eiger` have no repository; the others have the same files in theirs, copied here for completeness |
| `home/IOCs/newport/st.cmd.SMC100_2`, `motor.substitutions.SMC100_2` | `~/IOCs/newport/` | no repository |
| `home/synApps/spec2epics/calibrated/` | `~/synApps/spec2epics/calibrated/` | untracked in spec2epics: the IMS IOC's start file and motor table |
| `home/synApps/spec2epics/cfg/` | `~/synApps/spec2epics/cfg/` | untracked: motor addresses, controller settings, limits |
| `home/code/areaDetector/ADEiger/iocs/eigerIOC/iocBoot/iocEiger1/st.cmd` | the same path | local change to ADEiger 7f52423; `st.cmd.diff-from-upstream` shows it |

Not in the snapshot, and needed: `~/synApps/spec2epics/generated/basic_asyn_motor.db` (loaded by
`calibrated/moxa0102030506.substitutions`), `~/gi_config_inverted_zheavy.yaml` (the Trinamic IOC's
configuration), the `epics-softioc.conf` of systemd-softioc on WS8665, the local changes in the
other seven areaDetector submodules, and the helper scripts in the home directory. Find them in a
backup, or copy them from WS8665 while it runs.
