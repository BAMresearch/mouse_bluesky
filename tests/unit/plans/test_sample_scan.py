from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
import pytest
from bluesky.utils import RunEngineInterrupted
from ophyd import SoftPositioner
from ophyd.sim import SynSignal

from mouse_bluesky.interactive.sample_fit import describe_sample_scan, fit_sample_scan
from mouse_bluesky.plans.configure import ConfigNotAppliedError
from mouse_bluesky.plans.sample_scan import SampleScanRefused, scan_sample_position
from tests.unit.plans.test_alignment import Rig


def hole(x, center=35.3, half_width=2.2):
    return np.where(np.abs(x - center) < half_width, 1e5, 1e3)


def capillary(x, center=35.3, half_width=0.75):
    inside = np.abs(x - center) < half_width
    return 1e5 - np.where(inside, 6e4 - 3e4 * np.exp(-((x - center) ** 2) / 0.1), 0.0)


class ScanEiger(SynSignal):
    """Detector whose counts depend on the y stage, with the controls of the rig's fake Eiger."""

    def __init__(self, fake, stage):
        super().__init__(name="eiger_total", func=lambda: float(hole(stage.y.position)))
        self.cam = fake.cam
        self.roistat1_1 = fake.roistat1_1
        self.roistat1_1.total = SimpleNamespace(name="eiger_total")


@pytest.fixture
def rig():
    rig = Rig()
    rig.namespace["eiger"] = ScanEiger(rig.eiger, rig.namespace["sample_stage_yz"])
    rig.prepare()
    rig.docs.clear()
    rig.sets.clear()
    return rig


def run_scan(rig, *args, **kwargs):
    kwargs = {"num": 21, "exposure_time": 1.0, **kwargs}
    return rig.RE(scan_sample_position(*args, namespace=rig.namespace, **kwargs))


def moved(rig):
    return {name for name, _ in rig.sets} & {"ysam", "zsam"}


def recorded_run(docs):
    """Offer the documents of one run as Tiled does."""
    events = [doc["data"] for name, doc in docs if name == "event"]
    columns = {
        field: SimpleNamespace(read=lambda field=field: np.array([event[field] for event in events]))
        for field in events[0]
    }
    start = next(doc for name, doc in docs if name == "start")
    return type("Run", (dict,), {"metadata": {"start": start}})(primary=columns)


def test_scans_upwards_and_finds_the_hole(rig):
    run_scan(rig, "y", "hole", 35.0, 10.0, exposure_time=0.5, other_position=1.5)

    positions = [value for name, value in rig.sets if name == "ysam"]
    assert positions == pytest.approx(np.linspace(30.0, 40.0, 21))
    assert [value for name, value in rig.sets if name == "zsam"] == [1.5]
    assert rig.namespace["eiger"].cam.acquire_time.get() == 0.5
    assert rig.namespace["cu_generator"].shutter.get() == 1

    text = describe_sample_scan(recorded_run(rig.docs))
    assert "No problems found" in text
    assert "z was first moved to 1.5 mm" in text


class EndlessMotor(SoftPositioner):
    """Motor that reaches its first target at once, and is still on its way to the second when stopped."""

    def __init__(self):
        super().__init__(name="ysam")
        self.on_its_way = threading.Event()
        self.stops = 0

    def _setup_move(self, position, status):
        self._started_moving = True
        if self.position is None:
            self._set_position(position)
            self._done_moving()
        else:
            self.on_its_way.set()

    def stop(self, *, success=False):
        self.stops += 1
        super().stop(success=success)


def test_stopping_mid_move_stops_the_motor_and_leaves_the_shutter(rig):
    motor = EndlessMotor()
    rig.namespace["sample_stage_yz"] = SimpleNamespace(y=motor)
    pause = threading.Thread(target=lambda: motor.on_its_way.wait(10) and rig.RE.request_pause(defer=False))
    pause.start()
    with pytest.raises(RunEngineInterrupted):
        run_scan(rig, "y", "hole", 35.0, 10.0)
    pause.join()
    assert motor.stops >= 1

    rig.RE.stop()

    assert rig.RE.state == "idle"
    assert [value for name, value in rig.sets if name == "ysam"] == pytest.approx([30.0, 30.5])
    assert rig.namespace["cu_generator"].shutter.get() == 1
    stop = next(doc for name, doc in rig.docs if name == "stop")
    assert (stop["exit_status"], stop["num_events"]) == ("success", {"primary": 1})


def test_other_motor_stays_without_a_position(rig):
    run_scan(rig, "z", "capillary", 0.0, 4.0)
    assert moved(rig) == {"zsam"}


@pytest.mark.parametrize(
    ("args", "kwargs"),
    [
        (("x", "hole", 35, 10), {}),
        (("y", "grid", 35, 10), {}),
        (("y", "hole", 35, 0), {}),
        (("y", "hole", 35, -5), {}),
        (("y", "hole", 61, 10), {}),
        (("z", "hole", -61, 10), {}),
        (("y", "hole", 0, 131), {}),
        (("y", "hole", float("nan"), 10), {}),
        (("y", "hole", 35, 10), {"num": 10}),
        (("y", "hole", 35, 10), {"num": 52}),
        (("y", "hole", 35, 10), {"exposure_time": 5.1}),
        (("y", "hole", 35, 10), {"exposure_time": 0}),
        (("y", "hole", 35, 10), {"other_position": 65.1}),
    ],
)
def test_outside_the_limits_nothing_moves(rig, args, kwargs):
    with pytest.raises(SampleScanRefused):
        run_scan(rig, *args, **kwargs)
    assert rig.sets == []
    assert rig.docs == []


def test_points_and_exposure_must_be_given(rig):
    with pytest.raises(TypeError, match="num.*exposure_time"):
        rig.RE(scan_sample_position("y", "hole", 35, 10, namespace=rig.namespace))
    assert rig.sets == []


def test_the_whole_travel_is_allowed(rig):
    run_scan(rig, "y", "hole", 0, 130, num=11)
    assert [value for name, value in rig.sets if name == "ysam"] == pytest.approx(np.linspace(-65, 65, 11))


@pytest.mark.parametrize("break_setup", ["shutter", "beamstop", "finished", "detector_moved"])
def test_needs_the_alignment_set_up(rig, break_setup):
    if break_setup == "shutter":
        rig.namespace["cu_generator"].shutter.put(0)
    elif break_setup == "beamstop":
        rig.namespace["beam_stop"].bsr.set(1.0)
    elif break_setup == "detector_moved":
        rig.namespace["det_stage"].x.set(1.0)
    else:
        rig.finish()
        rig.sets.clear()
    with pytest.raises((SampleScanRefused, ConfigNotAppliedError)):
        run_scan(rig, "y", "hole", 35, 10)
    assert not moved(rig)


@pytest.mark.parametrize(
    ("sample_type", "axis", "shape", "width"),
    [
        ("hole", "y", hole, 4.4),
        ("hole", "z", hole, 4.4),
        ("capillary", "z", capillary, 1.5),
        ("capillary", "y", hole, 4.4),  # along the capillary: the gap that it spans
    ],
)
def test_each_sample_type_gives_its_center(sample_type, axis, shape, width):
    x = np.linspace(32.0, 39.0, 51)
    fit = fit_sample_scan(sample_type, axis, x, shape(x) + np.random.default_rng(1).normal(0, 300, x.size))
    assert fit.problems == ()
    assert fit.fit_center == pytest.approx(35.3, abs=0.1)
    assert fit.half_height_center == pytest.approx(35.3, abs=0.1)
    assert fit.half_height_width == pytest.approx(width, abs=0.3)


@pytest.mark.parametrize(
    ("sample_type", "counts"),
    [
        ("hole", lambda x: 1e5 + np.random.default_rng(1).normal(0, 300, x.size)),  # nothing there
        ("capillary", lambda x: 1e5 + np.random.default_rng(1).normal(0, 300, x.size)),
        ("hole", lambda x: hole(x, center=40.0)),  # only one edge
        ("capillary", lambda x: capillary(x, center=39.5)),
        ("hole", np.zeros_like),
        ("hole", lambda x: np.full_like(x, np.nan)),
    ],
)
def test_doubtful_scans_are_reported(sample_type, counts):
    x = np.linspace(30.0, 40.0, 41)
    assert fit_sample_scan(sample_type, "z", x, counts(x)).problems


def test_stage_that_did_not_follow_is_reported(rig):
    run_scan(rig, "y", "hole", 35.0, 10.0)
    for name, doc in rig.docs:
        if name == "event":
            doc["data"]["ysam"] = 12.0
    text = describe_sample_scan(recorded_run(rig.docs))
    assert "DO NOT USE" in text
    assert "homed" in text
