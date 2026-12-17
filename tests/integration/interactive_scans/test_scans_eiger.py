"""Interactive scans with the instrument's own detector class and realistic counts."""

from __future__ import annotations

import numpy as np
import pytest
from bluesky import RunEngine
from ophyd.sim import SynAxis, make_fake_device
from ophyd.status import Status
from scipy.special import erf

from mouse_bluesky.devices.eiger import EigerWithStats, ad_setup
from mouse_bluesky.interactive import capillary_scan, ct, edge_scan, peak_scan, valley_scan

COUNTS = 1e6
CENTER = -24.2
FIELD = "eiger_roistat1_1_total"


def step(x: float, center: float = CENTER, width: float = 0.4) -> float:
    return 0.5 * (1 + erf((x - center) / (width * np.sqrt(2))))


def gaussian(x: float, sigma: float = 0.8) -> float:
    return float(np.exp(-((x - CENTER) ** 2) / (2 * sigma**2)))


def capillary(x: float) -> float:
    return 1 - 0.5 * (step(x, CENTER - 1, 0.3) - step(x, CENTER + 1, 0.3))


class SimulatedEiger(make_fake_device(EigerWithStats)):
    """The Eiger's real data fields, with counts that depend on a motor position."""

    def trigger(self):
        expected = COUNTS * self.counts(self.motor.position)
        value = float(self.rng.poisson(expected)) if np.isfinite(expected) else expected
        self.roistat1_1.total.sim_put(value)
        status = Status(self)
        status.set_finished()
        return status

    def stage(self):
        return [self]

    def unstage(self):
        return [self]


@pytest.fixture
def run():
    def _run(scan_function, counts, start=-30.0, stop=-20.0, num=41, **kwargs):
        eiger = SimulatedEiger("SIM:", name="eiger")
        ad_setup(eiger)
        eiger.motor = SynAxis(name="sample_stage_yz_y", value=start)
        eiger.counts = counts
        eiger.rng = np.random.default_rng(1)
        return scan_function(eiger.motor, start, stop, num, RE=RunEngine({}), dets=[eiger], table=False, **kwargs)

    return _run


@pytest.mark.parametrize(
    ("scan_function", "counts", "width"),
    [
        (peak_scan, lambda x: 0.01 + gaussian(x), 1.88),
        (valley_scan, lambda x: 1 - 0.6 * gaussian(x), 1.88),
        (edge_scan, lambda x: 0.01 + step(x), 0.57),
        (edge_scan, lambda x: 1.01 - step(x), 0.57),
        (capillary_scan, capillary, 2.0),
        (capillary_scan, lambda x: capillary(x) + 0.15 * gaussian(x, 0.4), 2.0),
    ],
    ids=["peak", "valley", "edge-up", "edge-down", "capillary", "capillary-with-bump"],
)
def test_default_scan_finds_the_position(run, scan_function, counts, width) -> None:
    result = run(scan_function, counts)

    assert result.detector_field == FIELD
    assert result.fit_success, result.fit_message
    assert result.fit_center == pytest.approx(CENTER, abs=0.05)
    assert result.cen == pytest.approx(CENTER, abs=0.05)
    assert result.com == pytest.approx(CENTER, abs=0.1)
    assert result.width == pytest.approx(width, rel=0.1)


@pytest.mark.parametrize("profile", ["lorentzian", "trapezoid"])
def test_other_peak_profiles_report_a_center(run, profile) -> None:
    result = run(peak_scan, lambda x: 0.01 + gaussian(x), profile=profile)

    assert result.fit_success, result.fit_message
    assert result.fit_center == pytest.approx(CENTER, abs=0.05)


@pytest.mark.parametrize("scan_function", [peak_scan, valley_scan, edge_scan, capillary_scan])
def test_scan_without_a_feature_is_not_a_success(run, scan_function) -> None:
    result = run(scan_function, lambda x: 1.0)

    assert not result.fit_success
    assert result.fit_message


def test_feature_outside_the_scan_is_not_a_success(run) -> None:
    result = run(peak_scan, lambda x: 0.01 + gaussian(x), start=-22.8, stop=-20.0)

    assert not result.fit_success
    assert "outside the scan range" in result.fit_message


@pytest.mark.parametrize("scan_function", [peak_scan, valley_scan, edge_scan, capillary_scan])
def test_invalid_counts_do_not_abort_the_scan(run, scan_function) -> None:
    result = run(scan_function, lambda x: np.nan if -25.1 < x < -24.9 else 0.01 + gaussian(x))

    assert len(result.livefit.ydata) == 41
    assert not result.fit_success
    assert "The fit failed" in result.fit_message


def test_too_few_points_are_reported(run) -> None:
    result = run(peak_scan, lambda x: 0.01 + gaussian(x), num=3)

    assert not result.fit_success
    assert "3 points" in result.fit_message


def test_unknown_field_is_refused_before_the_scan(run) -> None:
    with pytest.raises(ValueError, match="not recorded"):
        run(peak_scan, gaussian, detector_field="eiger")


def test_ct_returns_the_counts_by_default() -> None:
    eiger = SimulatedEiger("SIM:", name="eiger")
    ad_setup(eiger)
    eiger.motor = SynAxis(name="y", value=CENTER)
    eiger.counts = gaussian
    eiger.rng = np.random.default_rng(1)

    assert ct(1.0, RE=RunEngine({}), dets=[eiger]) == pytest.approx(COUNTS, rel=0.01)
