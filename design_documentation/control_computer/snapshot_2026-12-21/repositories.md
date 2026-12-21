# Git checkouts on WS8665, 2026-12-21

"Local changes" counts the lines of `git status --porcelain`: modified and untracked files.

## Instrument control

| Path | Remote | Branch | Commit | Local changes |
|---|---|---|---|---|
| `~/code/mouse_bluesky` | https://github.com/BAMresearch/mouse_bluesky.git | main | 356d016 (2026-12-17) | 4 (dashboard hand edit, run-time files); 5 stashes |
| `~/code/event_timeline_tiled` | https://github.com/BAMresearch/event_timeline_tiled | main | a2def1a (2026-11-23) | 0 |
| `~/code/systemd` | https://git.bam.de/DataAnalysis65/mouse-sync-services.git | main | fc72774 (2026-12-16) | 0 |
| `~/code/areaDetector` | https://github.com/areaDetector/areaDetector.git | master | ed51ecf4 (2026-01-08) | 8 submodules modified (ADAravis, ADCore, ADEiger, ADPylon, ADTimePix3, ADUVC, ADViewers, ADVimba) |
| `~/code/pvxs` | https://github.com/epics-base/pvxs.git | master | 9c3a9ca (1.5.0) | 0 |
| `~/code/checksum-dir` | https://github.com/BAMresearch/checksum-dir.git | main | 02ea4b8 (2025-10-14) | 0 |
| `~/code/ansible` | https://git.bam.de/DataAnalysis65/ansible.git | main | 6b7f5ba (2024-07-24) | 0 |
| `~/synApps/spec2epics` | https://github.com/BAMresearch/spec2epics.git | | 8e33e62 (2024-10-08) | `calibrated/`, `cfg/` and others untracked |
| `~/IOCLauncher` | https://github.com/BAMresearch/IOCLauncher.git | | 0228eb6 (2024-02-20) | the earlier IOC launcher; replaced by `manage-iocs` |

## IOCs in `~/IOCs`

| Directory | Remote | Commit |
|---|---|---|
| `Trinamic_TMCL_IOC` | https://github.com/BAMresearch/Trinamic_TMCL_IOC.git | 0e3fea8 (2024-01-25) |
| `MOUSEModbusDevices` | git@github.com:BAMresearch/MOUSEModbusDevices.git | 7b73f60 (2024-12-03) |
| `NetworkedPortentaIOC` | git@github.com:BAMresearch/NetworkedPortentaIOC.git | 4ac6e5f (2025-01-06) |
| `pressure_gauge_ioc` | git@github.com:BAMresearch/pressure_gauge_ioc.git | c865830 (2024-12-06) |
| `image_processing_ioc` | git@github.com:BAMresearch/image_processing_ioc.git | 1fa93fd (2024-12-19) |
| `parrot` | git@github.com:ahoermann/parrot.git | 5aefe6b (2025-07-17) |
| `harvard_phd_ioc` | https://github.com/BAMresearch/harvard_phd_ioc.git | 2975036 (2026-01-19) |
| `Lauda_Proline_IOC` | https://github.com/BAMresearch/Lauda_Proline_IOC | caa6e7b (2025-02-07) |
| `mako_camera_ioc` | git@github.com:ahoermann/mako_camera_ioc.git | f326da3 (2025-10-13) |
| `_OLD_dectris_eiger_ioc` | git@github.com:BAMresearch/dectris_eiger_ioc.git | 6e1cb74 (2025-01-02) |
| `newport`, `ims`, `source_cu`, `source_mo`, `dectris_eiger` | none | |

## Methods not yet in Bluesky, and related code

| Path | Remote | Branch | Commit | Local changes |
|---|---|---|---|---|
| `~/code/logbook2mouse` | git@github.com:BAMresearch/logbook2mouse.git | use_areaDetector_ioc | 843e731 (2026-07-03) | 203 entries in `git status`; the first twenty are untracked generated scripts |
| `~/code/mouse-alignment-routines` | https://github.com/ahoermann/mouse-alignment-routines.git | main | 5c4e67c (2025-02-14) | 2: `alignment.py` modified, `.venv/` untracked |
| `~/scan-using-epics-ioc` | git@git.bam.de:ahoerman/scan-using-epics-ioc.git | | a79a274 (2025-01-09) | scan output in the working tree |
| `~/beam_optimization` | git@git.bam.de:ahoerman/beam_optimization.git | main | f6462bd (2026-08-26) | logs, images and its environment untracked |
| `~/code/mako_surface_snapshots` | git@github.com:ahoermann/mako_surface_snapshots.git | main | ddaa921 (2026-03-25) | 3 |
| `~/code/bluesky-web-plotting` | https://github.com/BAMresearch/bluesky-web-plotting.git | timeline | 665ce57 (2026-03-04) | 1 |

## Other set-ups on the same computer

| Path | Remote | Branch | Commit |
|---|---|---|---|
| `~/code/electrochemistry_bluesky` | https://github.com/BAMresearch/electrochemistry_bluesky.git | detached | 8b60f98 (2026-12-04) |
| `~/code/k2460-trigger/electrochemistry_bluesky` | the same | feat/load-line-cycle-trigger | ae64d4c (2026-12-04) |
| `~/code/k2460-trigger/keithley2460_ophyd` | https://github.com/BAMresearch/keithley2460_ophyd.git | feat/load-line-cycle-trigger | d24dbb1 (2026-12-04) |
| `~/code/eiger-detector-container/fastcs-eiger` | https://github.com/DiamondLightSource/fastcs-eiger.git | main | 1620928 (2025-12-02) |
| `~/code/VmbPy` | https://github.com/alliedvision/VmbPy.git | main | 6bd210b (2025-05-26) |

`~/code/electrochemistry_bluesky-dashboard` and `~/code/bluesky` (notebooks) are not Git checkouts.
