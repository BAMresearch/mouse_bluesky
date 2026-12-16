from pathlib import Path
from typing import OrderedDict

import numpy as np
from bluesky import plan_stubs as bps
from ophyd import EpicsSignal
from ophyd.areadetector import ADComponent, EigerDetector
from ophyd.areadetector.cam import EigerDetectorCam
from ophyd.areadetector.plugins import ImagePlugin, ROIPlugin, ROIStatNPlugin_V25, ROIStatPlugin_V35, StatsPlugin
from ophyd.areadetector.trigger_mixins import SingleTrigger

ENERGY_SET_TIMEOUT_S = 60
ENERGY_TOLERANCE_EV = 1

# Detector region around the direct beam, in pixels: min x, min y, size x, size y.
DIRECT_BEAM_ROI = (400, 300, 200, 200)
ROI_SET_TIMEOUT_S = 10


def ad_configure_energy(det, *, photon_energy_ev: float, threshold_energy_ev: float):
    """Set and verify source energies, reading the SignalWithRBV readbacks.

    Photon energy must be written first because the firmware may reset the
    threshold on that write. Skip both writes only when both readbacks match.
    """
    photon_energy = yield from bps.rd(det.cam.photon_energy)
    threshold_energy = yield from bps.rd(det.cam.threshold_energy)
    if (
        abs(photon_energy - photon_energy_ev) <= ENERGY_TOLERANCE_EV
        and abs(threshold_energy - threshold_energy_ev) <= ENERGY_TOLERANCE_EV
    ):
        return

    det.cam.photon_energy.tolerance = ENERGY_TOLERANCE_EV
    det.cam.threshold_energy.tolerance = ENERGY_TOLERANCE_EV
    yield from bps.abs_set(det.cam.photon_energy, photon_energy_ev, wait=True, timeout=ENERGY_SET_TIMEOUT_S)
    yield from bps.abs_set(det.cam.threshold_energy, threshold_energy_ev, wait=True, timeout=ENERGY_SET_TIMEOUT_S)

    photon_energy = yield from bps.rd(det.cam.photon_energy)
    threshold_energy = yield from bps.rd(det.cam.threshold_energy)
    for signal, target, readback in (
        (det.cam.photon_energy, photon_energy_ev, photon_energy),
        (det.cam.threshold_energy, threshold_energy_ev, threshold_energy),
    ):
        if not abs(readback - target) <= ENERGY_TOLERANCE_EV:
            raise RuntimeError(f"{signal.name}: target {target} eV, readback {readback} eV")


class EigerWithStats(SingleTrigger, EigerDetector):
    """
    ADEigerDetector

    SingleTrigger:

    * stop any current acquisition
    * sets image_mode to 'Multiple'
    """

    cam = ADComponent(EigerDetectorCam, "cam1:")

    image = ADComponent(ImagePlugin, "image1:")

    roi1 = ADComponent(ROIPlugin, "ROI1:")
    roistat1 = ADComponent(ROIStatPlugin_V35, "ROIStat1:")
    roistat1_1 = ADComponent(ROIStatNPlugin_V25, "ROIStat1:1:")
    stats1 = ADComponent(StatsPlugin, "Stats1:")
    Restart = ADComponent(EpicsSignal, "cam1:Restart")
    Initialize = ADComponent(EpicsSignal, "cam1:Initialize")
    FilePath = ADComponent(EpicsSignal, "cam1:FilePath")
    WaitForPlugins = ADComponent(EpicsSignal, "cam1:WaitForPlugins")


def _roi_signals(det):
    """Return the region's signals in the order of ``DIRECT_BEAM_ROI``."""
    region = det.roistat1_1
    return region.min_.x, region.min_.y, region.size.x, region.size.y


def ad_configure_roi(det, roi: tuple[int, int, int, int] = DIRECT_BEAM_ROI):
    """Set the detector region whose counts are read, as (min x, min y, size x, size y) in pixels."""
    for signal, value in zip(_roi_signals(det), roi, strict=True):
        yield from bps.abs_set(signal, int(value), wait=True, timeout=ROI_SET_TIMEOUT_S)


# areadetector setup
def ad_setup(det):
    det.wait_for_connection(timeout=3)
    det.roi1.nd_array_port.put("EIG")  # connect to the main ADEiger NDArray port
    det.roistat1.nd_array_port.put("EIG")  # ibid.
    det.stats1.nd_array_port.put("EIG")  # ibid.
    det.cam.fw_enable.put(1)
    det.cam.fw_name_pattern.put("eiger_$id")
    det.cam.fw_autoremove.put(1)
    det.cam.data_source.put("FileWriter")
    det.cam.save_files.put(1)
    det.cam.file_perms.put(422)
    det.roistat1.enable.put(1)
    det.roistat1_1.use.put(1)
    det.roistat1_1.name_.put("direct beam")
    for signal, value in zip(_roi_signals(det), DIRECT_BEAM_ROI, strict=True):
        signal.put(value)
    det.missing_plugins()

    # start the AD IOC and run the magic "test_capture_eiger.sh" script on the server
    det.stage_sigs = OrderedDict(
        [
            ("cam.acquire", 0),
        ]
    )

    det.roistat1_1.kind = "hinted"
    det.roistat1_1.total.kind = "hinted"
    # Nothing uses the ROI time series. They are waveforms, and TiledWriter's JSON backup cannot store arrays.
    for name in det.roistat1_1.component_names:
        if name.startswith("ts_"):
            getattr(det.roistat1_1, name).kind = "omitted"

    det.image.stage_sigs["blocking_callbacks"] = "No"


def ad_configure_exposure(det, exposure_time: int = 1, output_path: Path | str = "/tmp/current/"):
    def split_exposure_time_to_frames_and_time(exposure_time):
        # Eiger can only acquire frames of up to 10s, so we need to split the exposure time into multiple frames if it's longer than that.
        if exposure_time <= 0:
            exposure_time = 1  # dumbasses.
        if exposure_time <= 10:
            return 1, exposure_time
        else:
            n_frames = int(np.ceil(exposure_time / 10))
            frame_time = exposure_time / n_frames
            return n_frames, frame_time

    n_frames, frame_time = split_exposure_time_to_frames_and_time(exposure_time)
    out_path = Path(output_path)  # this is a directory
    if not out_path.exists():
        # create
        out_path.mkdir(parents=True, exist_ok=True)
    out_path = out_path.as_posix()  # convert to string for EPICS

    yield from bps.mv(det.cam.num_images, int(n_frames))
    yield from bps.mv(det.cam.acquire_time, frame_time)
    yield from bps.mv(det.cam.acquire_period, frame_time)
    yield from bps.mv(det.cam.file_path, Path(output_path).as_posix())
