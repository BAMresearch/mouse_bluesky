"""Find the sample position in the data of ``scan_sample_position``."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial
from typing import Any

import attrs
import numpy as np

from mouse_bluesky.plans.sample_scan import SAMPLE_SCAN_ACTIVITY

from .fit_models import (
    capillary_init_guess,
    capillary_model,
    peak_or_valley_init_guess,
    peak_or_valley_model,
    safe_param_value,
)
from .scans import _fit_status, _GuessingLiveFit

# Per shape in the counts: the model, its starting values, and the prefix of the two edges in both.
_MODELS = {
    "flat top": (
        partial(peak_or_valley_model, "trapezoid"),
        partial(peak_or_valley_init_guess, "trapezoid", invert=False),
        "p_",
    ),
    "two walls": (capillary_model, capillary_init_guess, "cap_"),
}


def _shape(sample_type: str, axis: str) -> str:
    """Say what the counts look like. A scan in y runs along a horizontal capillary and shows the gap it spans."""
    return "two walls" if (sample_type, axis) == ("capillary", "z") else "flat top"


@attrs.frozen
class SampleScanFit:
    """Center and width in mm: ``half_height_*`` straight from the data, ``fit_*`` from the fit."""

    half_height_center: float
    half_height_width: float
    fit_center: float | None
    fit_width: float | None
    problems: tuple[str, ...]


def fit_sample_scan(sample_type: str, axis: str, x: Sequence[float], y: Sequence[float]) -> SampleScanFit:
    """Fit the counts ``y`` at the positions ``x``, and list every reason not to use the result."""
    build_model, guess, prefix = _MODELS[_shape(sample_type, axis)]
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 2 or len(x) != len(y):
        raise ValueError(f"Cannot fit {len(x)} positions and {len(y)} counts.")

    edges = guess(x, y)
    left, right = edges[f"{prefix}center1"], edges[f"{prefix}center2"]

    livefit = _GuessingLiveFit(build_model(), "counts", "position", guess, update_every=None)
    for position, counts in zip(x, y, strict=True):
        livefit.update_caches(float(counts), {"x": float(position)})
    livefit.update_fit()
    fit_left = safe_param_value(livefit.result, f"{prefix}center1")
    fit_right = safe_param_value(livefit.result, f"{prefix}center2")
    fitted = fit_left is not None and fit_right is not None
    fit_center = (fit_left + fit_right) / 2.0 if fitted else None

    problems = []
    usable, message = _fit_status(livefit, fit_center, float(x.min()), float(x.max()))
    if not usable:
        problems.append(str(message))
    if left <= x.min() or right >= x.max():
        problems.append("Only one edge, or none, is inside the scan: shift or widen it.")
    center = (left + right) / 2.0
    step = float(np.ptp(x)) / (len(x) - 1)
    if fit_center is not None and abs(fit_center - center) > step:
        problems.append("The fit and the half-height center differ by more than one step.")
    return SampleScanFit(
        half_height_center=float(center),
        half_height_width=float(right - left),
        fit_center=fit_center,
        fit_width=abs(fit_right - fit_left) if fitted else None,
        problems=tuple(problems),
    )


def describe_sample_scan(run: Any) -> str:
    """Describe a ``scan_sample_position`` run from Tiled: its data, the center, and whether to trust it."""
    start = run.metadata["start"]
    if start.get("activity") != SAMPLE_SCAN_ACTIVITY:
        raise ValueError(f"Run {start.get('uid')} is not a sample position scan.")
    scan = start["sample_scan"]
    stream = run["primary"]
    x = np.asarray(stream[scan["motor_field"]].read(), dtype=float)
    y = np.asarray(stream[scan["counts_field"]].read(), dtype=float)

    other = scan["other_position_mm"]
    lines = [
        f"run {start['uid']}: {scan['sample_type']}, {scan['axis']} {scan['start_mm']:g} to {scan['stop_mm']:g} mm, "
        f"{len(x)} of {scan['num']} points, {scan['exposure_time_s']:g} s each, configuration {scan['config_id']}",
        f"{scan['other_axis']} " + ("was not moved" if other is None else f"was first moved to {other:g} mm"),
        "",
        f"{scan['axis']} (mm)    counts",
        *(f"{position:10.4f}  {counts:.6g}" for position, counts in zip(x, y, strict=True)),
        "",
    ]

    problems = []
    if len(x) != scan["num"]:
        problems.append("The scan is incomplete.")
    asked = np.linspace(scan["start_mm"], scan["stop_mm"], scan["num"])[: len(x)]
    step = (scan["stop_mm"] - scan["start_mm"]) / (scan["num"] - 1)
    if np.any(np.abs(x - asked) > step / 2.0):
        problems.append("The stage was not where it was sent: check that it is homed.")
    if np.ptp(x) > 0:
        fit = fit_sample_scan(scan["sample_type"], scan["axis"], x, y)
        problems.extend(fit.problems)
        lines.append(f"fitted as:   {_shape(scan['sample_type'], scan['axis'])}")
        lines.append(f"half height: center {fit.half_height_center:.4f} mm, width {fit.half_height_width:.4f} mm")
        if fit.fit_center is not None:
            lines.append(f"fit:         center {fit.fit_center:.4f} mm, width {fit.fit_width:.4f} mm")
    lines.append(
        "DO NOT USE this center:" if problems else "No problems found. Compare with the counts before using it."
    )
    lines.extend(f"- {problem}" for problem in problems)
    return "\n".join(lines)
