"""A measurement only runs in the configuration it asks for."""

from pathlib import Path

import h5py
import pytest
from bluesky import RunEngine
from ophyd import Signal
from ophyd.sim import make_fake_device

from mouse_bluesky.devices.mouse_motors import MouseEpicsMotor
from mouse_bluesky.plans.alignment import finish_alignment, prepare_alignment
from mouse_bluesky.plans.configure import ConfigNotAppliedError, apply_config, require_applied_config
from mouse_bluesky.plans.public import measure_yzstage
from tests.unit.plans.support import build_startup_namespace

CONFIG_ROOT = Path("tests/data/mouse_configs")
BEAMSTOP_OUT = 270.0
TRIANGULATION = {"detx": 185.0, "beam_stop_out": True}


def beamstop_in(config_id: int = 123) -> float:
    with h5py.File(CONFIG_ROOT / f"{config_id}.nxs") as f:
        return float(f["/saxs/Saxslab/bsr"][()])


class Rig:
    def __init__(self, root: Path):
        self.root = root
        self.namespace = build_startup_namespace(include_eiger=True)
        self.bsr = self.namespace["beam_stop"].bsr
        self.exposures: list[float] = []
        self.fail_at: int | None = None
        self.RE = RunEngine({})

    def expose(self, *args, **kwargs):
        self.exposures.append(self.bsr.position)
        if len(self.exposures) == self.fail_at:
            raise RuntimeError("exposure failed")
        yield from ()

    def apply(self, config_id: int = 123, config_root: Path = CONFIG_ROOT, **overrides):
        self.RE(apply_config(config_id=config_id, config_root=str(config_root), namespace=self.namespace, **overrides))

    def measure(self, config_id: int = 123, **kwargs):
        self.RE(measure_yzstage(config_id=config_id, root_path=str(self.root), namespace=self.namespace, **kwargs))

    def assert_refused(self, match: str, **kwargs):
        with pytest.raises(ConfigNotAppliedError, match=match):
            self.measure(**kwargs)
        assert self.exposures == []
        assert not list(self.root.iterdir())
        assert self.namespace["cu_generator"].shutter.get() == 0


@pytest.fixture
def rig(tmp_path, monkeypatch):
    rig = Rig(tmp_path)
    monkeypatch.setattr("mouse_bluesky.plans.atomic.mouse_eiger_measure", rig.expose)
    return rig


def test_measures_after_its_configuration(rig):
    rig.apply()
    rig.measure()

    assert rig.exposures == [BEAMSTOP_OUT, BEAMSTOP_OUT, beamstop_in()]


def test_measures_again_without_reapplying(rig):
    rig.apply()
    rig.measure()
    rig.measure()

    assert rig.exposures[3:] == rig.exposures[:3]


def test_refuses_in_a_new_environment(rig):
    rig.assert_refused("none was applied")


def test_refuses_another_configuration(rig):
    rig.apply(125)
    rig.assert_refused("configuration 125 was applied last")


def test_refuses_after_a_failed_configuration(rig, tmp_path_factory):
    rig.apply()
    with pytest.raises(FileNotFoundError):
        rig.apply(config_root=tmp_path_factory.mktemp("empty"))

    rig.assert_refused("did not finish")


@pytest.mark.parametrize(("device", "axis", "name"), [("det_stage", "x", "det_stage.x"), ("s3", "left", "s3.left")])
def test_refuses_after_a_motor_was_moved(rig, device, axis, name):
    rig.apply()
    getattr(rig.namespace[device], axis).set(400).wait()

    rig.assert_refused(f"moved since it was applied: {name}")


def test_refuses_after_a_configured_gi_motor_was_moved(rig, tmp_path_factory):
    root = tmp_path_factory.mktemp("configs")
    (root / "123.nxs").write_bytes((CONFIG_ROOT / "123.nxs").read_bytes())
    with h5py.File(root / "123.nxs", "a") as f:
        f["/saxs/Saxslab/gsx"], f["/saxs/Saxslab/gsy"] = 10.0, 20.0
    rig.namespace.update(build_startup_namespace(include_gi=True, include_eiger=True))
    rig.apply(config_root=root)
    rig.namespace["sample_stage_gi"].x.set(100).wait()

    rig.assert_refused("sample_stage_gi.x")


def test_refuses_after_preparing_an_alignment_until_it_is_finished(rig, monkeypatch):
    monkeypatch.setenv("MOUSE_CONFIG_ROOT", str(CONFIG_ROOT))
    monkeypatch.setattr("mouse_bluesky.plans.alignment.ad_configure_exposure", lambda *args, **kwargs: iter(()))
    monkeypatch.setattr("mouse_bluesky.plans.alignment.ad_configure_roi", lambda *args, **kwargs: iter(()))
    rig.RE(prepare_alignment(namespace=rig.namespace))
    rig.namespace["cu_generator"].shutter.put(0)
    rig.assert_refused("beam_stop_out=True")

    rig.RE(finish_alignment(namespace=rig.namespace))
    rig.measure()

    assert rig.exposures[-1] == beamstop_in()


def test_beamstop_left_out_by_hand_comes_back_for_the_main_exposure(rig):
    rig.apply()
    rig.bsr.set(BEAMSTOP_OUT).wait()

    rig.measure()

    assert rig.exposures == [BEAMSTOP_OUT, BEAMSTOP_OUT, beamstop_in()]


def test_repeating_a_failed_measurement_brings_the_beamstop_back(rig):
    rig.apply()
    rig.fail_at = 1
    with pytest.raises(RuntimeError, match="exposure failed"):
        rig.measure()
    assert rig.bsr.position == BEAMSTOP_OUT

    rig.measure()

    assert rig.exposures[1:] == [BEAMSTOP_OUT, BEAMSTOP_OUT, beamstop_in()]


def test_triangulation_point_needs_its_own_overrides(rig):
    rig.apply()
    rig.assert_refused("detx=None, beam_stop_out=False", config_overrides=TRIANGULATION)

    rig.apply(**{**TRIANGULATION, "detx": 500.0})
    rig.assert_refused("detx=500.0", config_overrides=TRIANGULATION)
    rig.assert_refused("detx=500.0")

    rig.apply(**TRIANGULATION)
    rig.measure(config_overrides=TRIANGULATION)

    assert rig.exposures == [BEAMSTOP_OUT] * 3


def test_check_can_be_turned_off(rig):
    rig.bsr.set(280.0).wait()

    rig.measure(require_config=False)

    assert rig.exposures == [BEAMSTOP_OUT, BEAMSTOP_OUT, 280.0]


def test_real_motor_compares_setpoints_with_its_deadband(rig):
    motor = make_fake_device(MouseEpicsMotor)("SIM:", name="detx")
    with h5py.File(CONFIG_ROOT / "123.nxs") as f:
        target = float(f["/saxs/Saxslab/detx"][()])
    motor.user_readback.sim_put(target)
    motor.user_setpoint.sim_put(target)
    motor.retry_deadband.sim_put(0.01)
    rig.namespace["det_stage"].x = motor
    rig.apply()

    motor.user_readback.sim_put(target + 0.5)  # Positioning error: not a commanded move.
    motor.user_setpoint.sim_put(target + 0.005)
    assert require_applied_config(123) == beamstop_in()

    motor.user_setpoint.sim_put(target + 0.02)
    with pytest.raises(ConfigNotAppliedError, match="det_stage.x"):
        require_applied_config(123)
