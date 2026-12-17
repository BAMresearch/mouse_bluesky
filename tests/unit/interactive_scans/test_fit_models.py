from __future__ import annotations

import numpy as np
import pytest

from mouse_bluesky.interactive.fit_models import (
    capillary_init_guess,
    capillary_model,
    edge_init_guess,
    peak_or_valley_init_guess,
)

X = np.linspace(-30.0, -20.0, 41)
COUNTS = 1e6


def gaussian(center: float = -24.0, sigma: float = 0.8) -> np.ndarray:
    return np.exp(-((X - center) ** 2) / (2 * sigma**2))


@pytest.mark.parametrize(("invert", "sign"), [(False, 1), (True, -1)])
def test_peak_and_valley_guesses_follow_the_data(invert, sign) -> None:
    guess = peak_or_valley_init_guess("gaussian", X, COUNTS * (2 + sign * gaussian()), invert=invert)

    assert guess["bkg_c"] == pytest.approx(2 * COUNTS, rel=0.01)
    assert guess["p_center"] == pytest.approx(-24.0)
    assert guess["p_sigma"] == pytest.approx(0.8, rel=0.1)
    assert guess["p_amplitude"] == pytest.approx(sign * COUNTS * 0.8 * np.sqrt(2 * np.pi), rel=0.1)


def test_edge_guess_finds_position_and_direction() -> None:
    rising = np.where(X > -24.0, COUNTS, 0.0)

    up = edge_init_guess(X, rising, direction="auto")
    down = edge_init_guess(X, COUNTS - rising, direction="auto")

    assert up["edge_center"] == pytest.approx(-24.0, abs=0.25)
    assert down["edge_center"] == pytest.approx(-24.0, abs=0.25)
    assert up["edge_sigma"] > 0 > down["edge_sigma"]


def test_edge_guess_respects_a_given_direction() -> None:
    assert edge_init_guess(X, np.where(X > -24.0, COUNTS, 0.0), direction="down")["edge_sigma"] < 0.0


def test_capillary_guess_finds_the_walls() -> None:
    guess = capillary_init_guess(X, np.where(abs(X + 24.0) < 1.0, 0.4 * COUNTS, COUNTS))

    assert guess["cap_center1"] == pytest.approx(-25.0, abs=0.25)
    assert guess["cap_center2"] == pytest.approx(-23.0, abs=0.25)
    assert guess["cap_amplitude"] == pytest.approx(-0.6 * COUNTS)


def test_capillary_center_is_tied_to_the_walls() -> None:
    params = capillary_model().make_params(cap_center1=-25.0, cap_center2=-23.0)
    assert params["mid_center"].value == -24.0


@pytest.mark.parametrize("y", [np.full_like(X, COUNTS), np.zeros_like(X)])
def test_guesses_are_finite_without_a_feature(y) -> None:
    guesses = (
        peak_or_valley_init_guess("gaussian", X, y, invert=False),
        peak_or_valley_init_guess("trapezoid", X, y, invert=True),
        edge_init_guess(X, y, direction="auto"),
        capillary_init_guess(X, y),
    )
    assert all(np.isfinite(value) for guess in guesses for value in guess.values())
