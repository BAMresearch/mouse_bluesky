# Snapshot of WS8665, 2026-12-21

Collected read-only over SSH, for [the control computer document](../../control_computer.md).
No keys or passwords are in these files; paths that hold them are named in that document.

| File | What |
|---|---|
| [repositories.md](repositories.md) | every Git checkout that the instrument uses, with remote, branch, commit and local changes |
| `apt_sources.txt`, `apt_manual_packages.txt`, `snaps.txt` | package sources and the packages installed by hand |
| `python_environments.txt` | `pip freeze` of each Python environment on WS8665 |
| `systemd_units.txt` | the unit files of one IOC (as `manage-iocs` writes them), the data timers and services, `watchautofs` |
| `network_and_mounts.txt` | interfaces, routes, `dhcpd.conf`, the CIFS lines of `/etc/fstab`, autofs |
| `ims_ioc/` | `~/synApps/spec2epics/calibrated/` (the IMS motor IOC's start file and motor table) and `cfg/` (addresses, controller settings, limits); untracked in `spec2epics` |
| `newport_ioc/` | `~/IOCs/newport/`: start script, `st.cmd`, motor table, `manage-iocs` config; not in Git |
| `eiger_ioc/` | the Eiger IOC's `st.cmd` and its difference from ADEiger 7f52423 |

The Python IOCs' `config` and `startup.sh` files are quoted in the document's IOC table, which
gives each one's command line.
