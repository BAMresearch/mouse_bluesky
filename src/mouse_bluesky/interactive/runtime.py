"""Runtime helpers for resolving interactive defaults."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def get_ipython_user_ns() -> dict[str, Any]:
    """Return the active IPython namespace when available."""
    try:
        from IPython import get_ipython
    except ImportError:
        return {}

    shell = get_ipython()
    if shell is None:
        return {}
    return getattr(shell, "user_ns", {})


def resolve_run_engine(RE: Any | None) -> Any:
    """Resolve a RunEngine from the argument or the interactive namespace."""
    if RE is not None:
        return RE

    user_ns = get_ipython_user_ns()
    re_obj = user_ns.get("RE")
    if re_obj is None:
        raise ValueError("No RunEngine was provided and no `RE` was found in the interactive namespace.")
    return re_obj


def resolve_default_detector(dets: Sequence[Any] | Any | None) -> list[Any]:
    """Resolve detectors from the argument or the interactive `eiger` device."""
    if dets is None:
        user_ns = get_ipython_user_ns()
        eiger = user_ns.get("eiger")
        if eiger is None:
            raise ValueError("No detectors were provided and no `eiger` device was found in the interactive namespace.")
        return [eiger]

    if isinstance(dets, Sequence) and not isinstance(dets, (str, bytes)):
        return list(dets)
    return [dets]


def resolve_detector_field(dets: Sequence[Any], detector_field: str | None) -> str:
    """Resolve the data field used for fitting and plotting, and check that the detectors provide it.

    The default is the field that the detector marks as its main one (its hint),
    which the best-effort callback plots too. Without a hint, it is the only
    field recorded. A detector's own name need not be one of its data fields.
    """
    available = [field for det in dets for field in det.describe()]
    if detector_field is None:
        candidates = [field for det in dets for field in getattr(det, "hints", {}).get("fields", [])] or available
        if len(candidates) != 1:
            raise ValueError(f"`detector_field` must be provided: choose from {candidates!r}.")
        detector_field = str(candidates[0])

    if detector_field not in available:
        raise ValueError(f"Detector field {detector_field!r} is not recorded. Available fields: {available!r}.")
    return detector_field


def coerce_uid(uid: Any) -> Any:
    """Normalize a RunEngine result to a single uid when possible."""
    if isinstance(uid, tuple) and len(uid) == 1:
        return uid[0]
    return uid
