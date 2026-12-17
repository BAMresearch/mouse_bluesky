from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import h5py
import pytest
from bluesky import RunEngine
from ophyd import Signal
from ophyd.sim import make_fake_device

from mouse_bluesky.devices.eiger import DIRECT_BEAM_ROI, EigerWithStats, ad_configure_roi, ad_setup
from mouse_bluesky.plans.alignment import finish_alignment, prepare_alignment
from mouse_bluesky.plans.source import CU_SOURCE, MO_SOURCE
from tests.unit.plans.support import build_startup_namespace

CONFIG_ROOT = Path("tests/data/mouse_configs")
BEAMSTOP_OUT = 270.0


class FailingShutter(Signal):
    """Shutter that fails on the given value and records every request."""

    def __init__(self, *, name: str, fail_on: int):
        super().__init__(name=name, value=0)
        self.fail_on = fail_on
        self.requests: list[int] = []

    def set(self, value, **kwargs):
        self.requests.append(value)
        if value == self.fail_on:
            raise RuntimeError("shutter fault")
        return super().set(value, **kwargs)


class Rig:
    def __init__(self):
        self.namespace = build_startup_namespace(include_eiger=True)
        self.eiger = self.namespace["eiger"]
        for name in ("num_images", "acquire_time", "acquire_period", "file_path"):
            setattr(self.eiger.cam, name, Signal(name=name, value=0))
        self.eiger.roistat1_1 = SimpleNamespace(
            min_=SimpleNamespace(x=Signal(name="min_x", value=1), y=Signal(name="min_y", value=2)),
            size=SimpleNamespace(x=Signal(name="size_x", value=3), y=Signal(name="size_y", value=4)),
        )
        self.docs: list[tuple[str, dict]] = []
        self.sets: list[tuple[str, object]] = []
        self.RE = RunEngine({})
        self.RE.subscribe(lambda name, doc: self.docs.append((name, doc)))
        self.RE.msg_hook = self._record

    def _record(self, msg):
        if msg.command == "set":
            self.sets.append((msg.obj.name, msg.args[0]))

    def roi(self) -> tuple:
        region = self.eiger.roistat1_1
        return tuple(signal.get() for signal in (region.min_.x, region.min_.y, region.size.x, region.size.y))

    def prepare(self, *args, config_root=CONFIG_ROOT, **kwargs):
        return self.RE(prepare_alignment(*args, config_root=str(config_root), namespace=self.namespace, **kwargs))

    def finish(self, *args, config_root=CONFIG_ROOT):
        return self.RE(finish_alignment(*args, config_root=str(config_root), namespace=self.namespace))


@pytest.fixture
def rig():
    return Rig()


@pytest.fixture
def mo_config_root(tmp_path: Path) -> Path:
    (tmp_path / "223.nxs").write_bytes((CONFIG_ROOT / "123.nxs").read_bytes())
    return tmp_path


def test_leaves_the_instrument_ready_for_a_scan(rig):
    rig.prepare()

    assert rig.namespace["beam_stop"].bsr.position == BEAMSTOP_OUT
    assert rig.namespace["cu_generator"].shutter.get() == 1
    assert rig.namespace["mo_generator"].shutter.get() == 0
    assert rig.eiger.cam.photon_energy.get() == CU_SOURCE.photon_energy_ev
    assert rig.eiger.cam.num_images.get() * rig.eiger.cam.acquire_time.get() == pytest.approx(1.0)
    assert rig.roi() == DIRECT_BEAM_ROI
    start = next(doc for name, doc in rig.docs if name == "start")
    assert (start["activity"], start["config_id"], start["beam_stop_out"]) == ("apply_config", 123, True)


def test_moves_with_both_shutters_closed_and_opens_last(rig):
    rig.namespace["cu_generator"].shutter.put(1)
    rig.namespace["mo_generator"].shutter.put(1)

    rig.prepare()

    assert rig.sets[:2] == [("cu_shutter", 0), ("mo_shutter", 0)]
    assert rig.sets[-1] == ("cu_shutter", 1)
    assert [value for name, value in rig.sets if name == "bsr"] == [BEAMSTOP_OUT]
    assert not {"ysam", "zsam"} & {name for name, _ in rig.sets}


def test_even_configuration_uses_molybdenum(rig, mo_config_root):
    rig.prepare(223, config_root=mo_config_root)

    assert rig.namespace["mo_generator"].shutter.get() == 1
    assert rig.namespace["cu_generator"].shutter.get() == 0
    assert rig.eiger.cam.photon_energy.get() == MO_SOURCE.photon_energy_ev


def test_accepts_exposure_time_and_region(rig):
    rig.prepare(exposure_time=0.5, roi=(10, 20, 30, 40))

    assert rig.eiger.cam.num_images.get() * rig.eiger.cam.acquire_time.get() == pytest.approx(0.5)
    assert rig.roi() == (10, 20, 30, 40)


def test_source_without_power_changes_nothing(rig):
    rig.namespace["cu_generator"].current.put(0)

    with pytest.raises(RuntimeError, match="source power"):
        rig.prepare()

    assert rig.sets == []
    assert rig.docs == []


def test_unavailable_other_source_does_not_stop_the_plan(rig, capsys):
    del rig.namespace["mo_generator"]

    rig.prepare()

    assert "mo_generator" in capsys.readouterr().out
    assert rig.namespace["cu_generator"].shutter.get() == 1


def test_nothing_moves_when_the_shutter_does_not_close(rig):
    shutter = FailingShutter(name="cu_shutter", fail_on=0)
    rig.namespace["cu_generator"].shutter = shutter

    with pytest.raises(RuntimeError, match="shutter fault"):
        rig.prepare()

    assert shutter.requests == [0]
    assert [name for name, _ in rig.sets] == ["cu_shutter"]


def test_missing_configuration_leaves_the_shutter_closed(rig, tmp_path):
    rig.namespace["cu_generator"].shutter.put(1)

    with pytest.raises(FileNotFoundError):
        rig.prepare(config_root=tmp_path)

    assert rig.namespace["cu_generator"].shutter.get() == 0


def test_failed_opening_closes_the_shutter_again(rig):
    shutter = FailingShutter(name="cu_shutter", fail_on=1)
    rig.namespace["cu_generator"].shutter = shutter

    with pytest.raises(RuntimeError, match="shutter fault"):
        rig.prepare()

    assert shutter.requests == [0, 1, 0]


def test_configuration_directory_defaults_to_the_environment(rig, monkeypatch):
    monkeypatch.setenv("MOUSE_CONFIG_ROOT", str(CONFIG_ROOT))

    rig.RE(prepare_alignment(namespace=rig.namespace))

    assert rig.docs[0][1]["config_root"] == CONFIG_ROOT.as_posix()


def test_finish_closes_the_shutter_before_the_beamstop_returns(rig):
    with h5py.File(CONFIG_ROOT / "123.nxs") as f:
        beamstop_in = float(f["/saxs/Saxslab/bsr"][()])
    assert beamstop_in != BEAMSTOP_OUT
    rig.prepare()
    rig.sets.clear()

    rig.finish()

    assert rig.sets[:2] == [("cu_shutter", 0), ("mo_shutter", 0)]
    assert rig.namespace["beam_stop"].bsr.position == beamstop_in
    assert rig.namespace["cu_generator"].shutter.get() == 0


def test_finish_after_molybdenum(rig, mo_config_root):
    rig.prepare(223, config_root=mo_config_root)

    rig.finish(223, config_root=mo_config_root)

    assert rig.namespace["mo_generator"].shutter.get() == 0
    assert rig.namespace["beam_stop"].bsr.position != BEAMSTOP_OUT


def test_finish_works_without_source_power(rig):
    rig.prepare()
    rig.namespace["cu_generator"].current.put(0)

    rig.finish()

    assert rig.namespace["cu_generator"].shutter.get() == 0


def test_finish_moves_nothing_when_the_shutter_does_not_close(rig):
    rig.namespace["cu_generator"].shutter = FailingShutter(name="cu_shutter", fail_on=0)

    with pytest.raises(RuntimeError, match="shutter fault"):
        rig.finish()

    assert [name for name, _ in rig.sets] == ["cu_shutter"]


def test_region_is_written_to_the_eiger_signals():
    eiger = make_fake_device(EigerWithStats)("SIM:", name="eiger")
    ad_setup(eiger)
    region = eiger.roistat1_1
    signals = (region.min_.x, region.min_.y, region.size.x, region.size.y)
    assert tuple(signal.get() for signal in signals) == DIRECT_BEAM_ROI

    RunEngine({})(ad_configure_roi(eiger, (10, 20, 30, 40)))

    assert tuple(signal.get() for signal in signals) == (10, 20, 30, 40)
