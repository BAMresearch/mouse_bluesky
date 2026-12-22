"""Plan that scans one sample motor through the beam, with limits that the caller cannot change."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping

import bluesky.plans as bp
from bluesky import plan_stubs as bps

from mouse_bluesky.devices.eiger import ad_configure_exposure

from .alignment import DEFAULT_ALIGNMENT_CONFIG_ID
from .configure import _setpoint_tolerance, _setpoint_value, require_applied_config
from .public import _resolve_optional_device
from .source import check_source_power, source_settings_for_config_id

SAMPLE_SCAN_ACTIVITY = "scan_sample_position"
# What the scan looks for: an opening in an opaque holder, or a capillary with two walls.
SAMPLE_TYPES = ("hole", "capillary")

# Where the stages may go with any sample holder, in mm. Zero is the middle of the travel once homed.
TRAVEL_LIMITS_MM = {"y": (-65.0, 65.0), "z": (-65.0, 65.0)}
# These only stop a mistake from running for hours. The right values depend on the sample.
POINTS = (11, 51)
EXPOSURE_S = (0.1, 5.0)


class SampleScanRefused(ValueError):
    """The scan is outside its limits, or the instrument is not set up for it."""


def _require(condition: bool, problem: str) -> None:
    if not condition:
        raise SampleScanRefused(f"Sample position scan refused: {problem}. Nothing was moved.")


def _require_in_travel(axis: str, *positions: float) -> None:
    low, high = TRAVEL_LIMITS_MM[axis]
    for position in positions:
        _require(low <= position <= high, f"{axis} = {position:g} mm is outside {low:g} to {high:g} mm")


def scan_sample_position(
    axis: str,
    sample_type: str,
    center: float,
    width: float,
    *,
    num: int,
    exposure_time: float,
    other_position: float | None = None,
    config_id: int = DEFAULT_ALIGNMENT_CONFIG_ID,
    namespace: Mapping[str, object] | None = None,
) -> Iterator:
    """Scan ``axis`` ("y" or "z") over ``width`` mm around ``center`` and record the direct-beam counts.

    ``sample_type`` says how to read the result: "hole" for an opening in a
    holder, such as one for powders, or "capillary". It does not change the scan.
    The capillaries lie horizontally: scan z to cross one, and y to find the
    middle of the gap that it spans. ``width``, ``num`` and ``exposure_time``
    have no defaults, because they depend on the sample.
    ``other_position`` first moves the other sample motor there; without it,
    that motor stays where it is.

    Run ``prepare_alignment`` first. The scan refuses to start unless that
    configuration is in place with the beamstop out, the source has power and
    its shutter is open. It moves only the two sample motors, always scans in the
    positive direction, and leaves the stage at the end of the scan and the
    shutter open. End the alignment with ``finish_alignment``.
    """
    _require(axis in TRAVEL_LIMITS_MM, f"axis must be one of {sorted(TRAVEL_LIMITS_MM)}, not {axis!r}")
    _require(sample_type in SAMPLE_TYPES, f"sample_type must be one of {SAMPLE_TYPES}, not {sample_type!r}")
    numbers = [center, width, exposure_time, *([] if other_position is None else [other_position])]
    _require(all(math.isfinite(number) for number in numbers), "every number must be finite")
    _require(width > 0, "width must be more than 0 mm")
    _require(num == int(num) and POINTS[0] <= num <= POINTS[1], f"num must be {POINTS[0]} to {POINTS[1]}")
    _require(
        EXPOSURE_S[0] <= exposure_time <= EXPOSURE_S[1],
        f"exposure_time must be {EXPOSURE_S[0]:g} to {EXPOSURE_S[1]:g} s",
    )
    start, stop = center - width / 2.0, center + width / 2.0
    _require_in_travel(axis, start, stop)
    other_axis = "z" if axis == "y" else "y"
    if other_position is not None:
        _require_in_travel(other_axis, other_position)

    source = source_settings_for_config_id(config_id)
    generator = _resolve_optional_device(None, name=source.generator_name, namespace=namespace)
    stage = _resolve_optional_device(None, name="sample_stage_yz", namespace=namespace)
    eiger = _resolve_optional_device(None, name="eiger", namespace=namespace)
    beam_stop = _resolve_optional_device(None, name="beam_stop", namespace=namespace)

    out_position = require_applied_config(config_id, beam_stop_out=True)
    _require(
        abs(_setpoint_value(beam_stop.bsr) - out_position) <= _setpoint_tolerance(beam_stop.bsr),
        "the beamstop was moved since prepare_alignment",
    )
    yield from check_source_power(generator, source)
    _require((yield from bps.rd(generator.shutter)) == 1, f"the {source.generator_name} shutter is not open")

    yield from ad_configure_exposure(eiger, exposure_time=exposure_time)
    if other_position is not None:
        yield from bps.mv(getattr(stage, other_axis), other_position)

    motor = getattr(stage, axis)
    run_md = {
        "activity": SAMPLE_SCAN_ACTIVITY,
        "sample_scan": {
            "axis": axis,
            "sample_type": sample_type,
            "start_mm": float(start),
            "stop_mm": float(stop),
            "num": int(num),
            "exposure_time_s": float(exposure_time),
            "other_axis": other_axis,
            "other_position_mm": None if other_position is None else float(other_position),
            "config_id": int(config_id),
            "motor_field": motor.name,
            "counts_field": eiger.roistat1_1.total.name,
        },
    }
    return (yield from bp.scan([eiger], motor, start, stop, int(num), md=run_md))
