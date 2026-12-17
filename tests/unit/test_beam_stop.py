import pytest
from ophyd.sim import make_fake_device

from mouse_bluesky.devices.mouse_motors import BeamStop

IN_POSITION = 291.725


@pytest.fixture
def beam_stop(monkeypatch):
    device = make_fake_device(BeamStop)("SIM:", name="beam_stop")
    device.bsr.user_setpoint.sim_put(IN_POSITION)
    monkeypatch.setattr(device.bsr, "move", device.bsr.user_setpoint.sim_put)
    return device


@pytest.mark.parametrize("times", [1, 2, 3])
def test_beamstop_comes_back_however_often_it_was_moved_out(beam_stop, times):
    for _ in range(times):
        beam_stop.move_out()
    assert beam_stop.bsr.user_setpoint.get() == beam_stop.out_position

    beam_stop.move_in()

    assert beam_stop.bsr.user_setpoint.get() == IN_POSITION


def test_beamstop_comes_back_to_its_latest_position(beam_stop):
    beam_stop.move_out()
    beam_stop.move_in()
    beam_stop.bsr.user_setpoint.sim_put(291.6)

    beam_stop.move_out()
    beam_stop.move_in()

    assert beam_stop.bsr.user_setpoint.get() == 291.6


def test_beamstop_already_out_goes_to_a_default_position(beam_stop):
    beam_stop.bsr.user_setpoint.sim_put(beam_stop.out_position)

    beam_stop.move_out()
    beam_stop.move_in()

    assert beam_stop.bsr.user_setpoint.get() == beam_stop.in_position
