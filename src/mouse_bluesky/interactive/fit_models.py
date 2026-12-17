"""Fitting models and lightweight numerical helpers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

import numpy as np
from lmfit.model import ModelResult
from lmfit.models import ConstantModel, GaussianModel, LorentzianModel, RectangleModel, StepModel
from scipy.integrate import trapezoid

PeakProfile = Literal["gaussian", "lorentzian", "trapezoid"]
ValleyProfile = Literal["gaussian", "lorentzian", "trapezoid"]
EdgeDirection = Literal["auto", "up", "down"]
EdgeForm = Literal["erf", "logistic", "atan", "linear"]


def safe_param_value(result: ModelResult | None, *names: str) -> float | None:
    """Return the first available fitted parameter value."""
    if result is None:
        return None
    for name in names:
        param = result.params.get(name)
        if param is not None and param.value is not None:
            return float(param.value)
    return None


def _sorted_xy(x: Sequence[float], y: Sequence[float]) -> tuple[np.ndarray, np.ndarray]:
    """Return the data as float arrays in order of increasing x."""
    x_array = np.asarray(x, dtype=float)
    y_array = np.asarray(y, dtype=float)
    order = np.argsort(x_array, kind="stable")
    return x_array[order], y_array[order]


def _min_width(x: np.ndarray) -> float:
    """Return half the mean point spacing: no narrower feature can be resolved."""
    return max(float(np.ptp(x)) / max(len(x) - 1, 1) / 2.0, np.finfo(float).eps)


def _crossing(x: np.ndarray, y: np.ndarray, level: float, inside: int, outside: int) -> float:
    """Interpolate where y passes ``level`` between two neighbouring points."""
    if y[inside] == y[outside]:
        return float((x[inside] + x[outside]) / 2.0)
    fraction = (y[inside] - level) / (y[inside] - y[outside])
    return float(x[inside] + fraction * (x[outside] - x[inside]))


def _bounds_above(x: np.ndarray, y: np.ndarray, level: float, first: int, last: int) -> tuple[float, float]:
    """Return where y falls to ``level`` on either side of the points ``first`` to ``last``."""
    left = _crossing(x, y, level, first, first - 1) if first > 0 else float(x[0])
    right = _crossing(x, y, level, last, last + 1) if last < len(x) - 1 else float(x[-1])
    return left, right


def peak_or_valley_model(profile: PeakProfile | ValleyProfile):
    """Build a peak-like model with constant background."""
    background = ConstantModel(prefix="bkg_")
    if profile == "gaussian":
        return background + GaussianModel(prefix="p_")
    if profile == "lorentzian":
        return background + LorentzianModel(prefix="p_")
    if profile == "trapezoid":
        return background + RectangleModel(prefix="p_", form="linear", independent_vars=["x"])
    raise ValueError(f"Unsupported profile: {profile!r}")


def peak_or_valley_init_guess(
    profile: PeakProfile | ValleyProfile,
    x: Sequence[float],
    y: Sequence[float],
    *,
    invert: bool,
) -> dict[str, float]:
    """Estimate starting values for a peak, or a valley when inverted, from the data."""
    x_data, y_data = _sorted_xy(x, y)
    upright = -y_data if invert else y_data
    sign = -1.0 if invert else 1.0
    background = float(upright.min())
    height = float(upright.max()) - background

    top = int(np.argmax(upright))
    half = background + height / 2.0
    first = last = top
    while first > 0 and upright[first - 1] > half:
        first -= 1
    while last < len(upright) - 1 and upright[last + 1] > half:
        last += 1
    left, right = _bounds_above(x_data, upright, half, first, last)
    width = max(right - left, _min_width(x_data))

    if profile == "trapezoid":
        return {
            "bkg_c": sign * background,
            "p_amplitude": sign * height,
            "p_center1": left,
            "p_center2": right,
            "p_sigma1": width / 4.0,
            "p_sigma2": width / 4.0,
        }

    # lmfit's amplitude is the area under the peak.
    sigma = width / 2.0 if profile == "lorentzian" else width / 2.3548
    area = height * sigma * (np.pi if profile == "lorentzian" else np.sqrt(2.0 * np.pi))
    return {
        "bkg_c": sign * background,
        "p_amplitude": sign * float(area),
        "p_center": float(x_data[top]),
        "p_sigma": sigma,
    }


def edge_model(form: EdgeForm = "erf"):
    """Build a sigmoidal edge model with constant background."""
    return ConstantModel(prefix="bkg_") + StepModel(prefix="edge_", form=form, independent_vars=["x"])


def edge_init_guess(x: Sequence[float], y: Sequence[float], *, direction: EdgeDirection) -> dict[str, float]:
    """Estimate starting values for an edge from the data; a falling edge has a negative sigma."""
    x_data, y_data = _sorted_xy(x, y)
    low, high = float(y_data.min()), float(y_data.max())
    n_end = max(len(y_data) // 5, 1)
    rising = y_data[-n_end:].mean() >= y_data[:n_end].mean()
    if direction != "auto":
        rising = direction == "up"

    # The area under a step gives its position without depending on single points.
    height = high - low
    fraction = float(trapezoid(y_data - low, x_data) / (height * np.ptp(x_data))) if height > 0 else 0.5
    span = float(np.ptp(x_data))
    center = x_data[-1] - fraction * span if rising else x_data[0] + fraction * span
    sigma = max(span / 20.0, _min_width(x_data))
    return {
        "bkg_c": low,
        "edge_amplitude": height,
        "edge_center": float(center),
        "edge_sigma": sigma if rising else -sigma,
    }


def capillary_model():
    """Build a pragmatic capillary profile model: two walls with a bump halfway between them.

    The bump's center is tied to the walls. A free one would be undetermined for
    a capillary that shows no bump, and it is the reported center.
    """
    background = ConstantModel(prefix="bkg_")
    valley = RectangleModel(prefix="cap_", form="erf", independent_vars=["x"])
    center_bump = GaussianModel(prefix="mid_")
    model = background + valley + center_bump
    model.set_param_hint("mid_center", expr="(cap_center1 + cap_center2) / 2")
    return model


def capillary_init_guess(x: Sequence[float], y: Sequence[float]) -> dict[str, float]:
    """Estimate starting values for a capillary from the data: two walls with a bump between them."""
    x_data, y_data = _sorted_xy(x, y)
    n_end = max(len(y_data) // 10, 1)
    outside = float(np.concatenate((y_data[:n_end], y_data[-n_end:])).mean())
    depth = max(outside - float(y_data.min()), 0.0)

    inside = np.flatnonzero(y_data < outside - depth / 2.0)
    first, last = (int(inside[0]), int(inside[-1])) if len(inside) else (0, len(x_data) - 1)
    left, right = _bounds_above(x_data, -y_data, depth / 2.0 - outside, first, last)
    width = max(right - left, _min_width(x_data))
    center = (left + right) / 2.0
    bump = float(np.interp(center, x_data, y_data)) - (outside - depth)
    bump_sigma = width / 5.0
    edge_sigma = max(width / 10.0, _min_width(x_data))
    return {
        "bkg_c": outside,
        "cap_amplitude": -depth,
        "cap_center1": left,
        "cap_center2": right,
        "cap_sigma1": edge_sigma,
        "cap_sigma2": edge_sigma,
        "mid_amplitude": bump * bump_sigma * float(np.sqrt(2.0 * np.pi)),
        "mid_sigma": bump_sigma,
    }
