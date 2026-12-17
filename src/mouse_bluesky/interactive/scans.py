"""Public interactive scan functions with sensible defaults."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from functools import partial
from typing import Any

import bluesky.plans as bp
import matplotlib.pyplot as plt
import numpy as np
from bluesky import preprocessors as bpp
from bluesky.callbacks import LiveTable
from bluesky.callbacks.fitting import LiveFit, PeakStats
from bluesky.callbacks.mpl_plotting import LiveFitPlot, LivePlot

from mouse_bluesky.identity import refuse_identity_keys

from .defaults import (
    DEFAULT_EDGE_DIRECTION,
    DEFAULT_EDGE_FORM,
    DEFAULT_EXPOSURE_TIME,
    DEFAULT_NUM,
    DEFAULT_PLOT,
    DEFAULT_PROFILE,
    DEFAULT_TABLE,
    DEFAULT_UPDATE_EVERY,
)
from .exposure import configure_detectors_exposure
from .fit_models import (
    EdgeDirection,
    EdgeForm,
    PeakProfile,
    ValleyProfile,
    capillary_init_guess,
    capillary_model,
    edge_init_guess,
    edge_model,
    peak_or_valley_init_guess,
    peak_or_valley_model,
    safe_param_value,
)
from .results import ScanResult
from .runtime import coerce_uid, resolve_default_detector, resolve_detector_field, resolve_run_engine

InitGuess = Callable[[Sequence[float], Sequence[float]], dict[str, float]]


# A fit that explains less than this fraction of the scatter in the data does not count as a success.
MIN_EXPLAINED_VARIANCE = 0.5


class _GuessingLiveFit(LiveFit):
    """Live fit that takes its starting values from the data collected so far.

    A fit that fails, for example on invalid counts, is recorded in ``error``
    rather than raised: an exception in a callback would abort the scan.
    """

    def __init__(self, model: Any, y: str, x: str, guess: InitGuess, *, update_every: int | None) -> None:
        super().__init__(model, y=y, independent_vars={"x": x}, update_every=update_every)
        self._guess = guess
        self.error: str | None = None

    def update_fit(self) -> None:
        self.error = None
        try:
            self.init_guess = self._guess(self.independent_vars_data["x"], self.ydata)
            super().update_fit()
        except Exception as exc:
            self.result = None
            self.error = str(exc)


def _fit_status(livefit: _GuessingLiveFit, center: float | None, start: float, stop: float) -> tuple[bool, str | None]:
    """Return whether a fit can be used, and why not.

    lmfit reports success for any fit that converged, including one far away
    from the data, or one to the noise of a scan that shows no feature.
    """
    result = livefit.result
    if livefit.error is not None:
        return False, f"The fit failed: {livefit.error}"
    if result is None:
        return False, f"No fit: {len(livefit.ydata)} points, at least {len(livefit.model.param_names)} needed."
    if center is None or not min(start, stop) <= center <= max(start, stop):
        return False, f"Fitted center {center} is outside the scan range."
    y = np.asarray(livefit.ydata, dtype=float)
    if result.nfree <= 0:
        return False, f"Too few points to judge the fit: {len(y)} points, {result.nvarys} parameters."
    scatter = float(np.var(y, ddof=1))
    if scatter == 0 or 1.0 - result.redchi / scatter < MIN_EXPLAINED_VARIANCE:
        return False, "The fit does not describe the data: the scan may show no feature of this kind."
    return bool(result.success), result.message


def _dip_center_of_mass(livefit: LiveFit) -> float | None:
    """Return the center of mass of the missing counts; that of the counts themselves ignores a dip."""
    x = np.asarray(livefit.independent_vars_data["x"], dtype=float)
    y = np.asarray(livefit.ydata, dtype=float)
    if len(y) == 0 or np.ptp(y) == 0:
        return None
    return float(np.average(x, weights=y.max() - y))


def _build_callbacks(
    *,
    detector_field: str,
    motor: Any,
    livefit: LiveFit,
    peak_stats: PeakStats | None,
    plot: bool,
    table: bool,
) -> list[Any]:
    """Create the standard callback list for an interactive scan."""
    callbacks: list[Any] = []
    if peak_stats is not None:
        callbacks.append(peak_stats)
    if table:
        callbacks.append(LiveTable([motor.name, detector_field]))
    if plot:
        _, ax = plt.subplots()
        callbacks.append(LivePlot(detector_field, x=motor.name, ax=ax, marker="o", linestyle="none"))
        # LiveFitPlot passes the documents on to the fit, so the fit is not added itself.
        callbacks.append(LiveFitPlot(livefit, ax=ax, color="tab:red"))
    else:
        callbacks.append(livefit)
    return callbacks


def _run_scan(
    RE: Any,
    *,
    kind: str,
    dets: Sequence[Any],
    detector_field: str,
    motor: Any,
    start: float,
    stop: float,
    num: int,
    exposure_time: float,
    livefit: LiveFit,
    peak_stats: PeakStats | None,
    plot: bool,
    table: bool,
    md: Mapping[str, Any] | None,
) -> Any:
    """Execute a 1D scan with configured detector exposure and callbacks."""
    callbacks = _build_callbacks(
        detector_field=detector_field,
        motor=motor,
        livefit=livefit,
        peak_stats=peak_stats,
        plot=plot,
        table=table,
    )

    scan_md = {
        "interactive_scan_kind": kind,
        "interactive_fit_field": detector_field,
        "interactive_motor": motor.name,
        "interactive_exposure_time_s": exposure_time,
    }
    if md:
        scan_md.update(dict(md))

    plan = bp.scan(list(dets), motor, start, stop, num, md=scan_md)
    plan = bpp.pchain(configure_detectors_exposure(list(dets), exposure_time), plan)
    uid = RE(plan, callbacks)
    return coerce_uid(uid)


def peak_scan(
    motor: Any,
    start: float,
    stop: float,
    num: int = DEFAULT_NUM,
    exposure_time: float = DEFAULT_EXPOSURE_TIME,
    *,
    RE: Any | None = None,
    dets: Sequence[Any] | Any | None = None,
    detector_field: str | None = None,
    profile: PeakProfile = DEFAULT_PROFILE,
    plot: bool = DEFAULT_PLOT,
    table: bool = DEFAULT_TABLE,
    update_every: int | None = DEFAULT_UPDATE_EVERY,
    md: Mapping[str, Any] | None = None,
) -> ScanResult:
    """Scan across a peak and return fit center, CEN, COM, and width.

    Parameters
    ----------
    motor
        Motor-like object to scan.
    start, stop
        Scan endpoints.
    RE
        RunEngine. Defaults to `RE` from the interactive namespace.
    dets
        Detector or detectors. Defaults to the interactive `eiger` device.
    detector_field
        Data field to fit and plot. Defaults to the one field that the
        detectors mark as their main one (their hint).
    num
        Number of evenly spaced scan points.
    exposure_time
        Detector frame capture time in seconds.
    profile
        Peak model: `gaussian` (default), `lorentzian`, or `trapezoid`.
    plot
        Whether to attach a standard Bluesky live plot.
    table
        Whether to attach a live table.

    Examples
    --------
    Minimal:
        ``peak_scan(motor, -1.0, 1.0)``
    Extended:
        ``peak_scan(motor, -1.0, 1.0, 41, 0.2)``
    """
    refuse_identity_keys(md)
    resolved_RE = resolve_run_engine(RE)
    detectors = resolve_default_detector(dets)
    y_name = resolve_detector_field(detectors, detector_field)
    x_name = motor.name

    model = peak_or_valley_model(profile)
    livefit = _GuessingLiveFit(
        model,
        y_name,
        x_name,
        partial(peak_or_valley_init_guess, profile, invert=False),
        update_every=update_every,
    )
    peak_stats = PeakStats(x_name, y_name)
    uid = _run_scan(
        resolved_RE,
        kind="peak",
        dets=detectors,
        detector_field=y_name,
        motor=motor,
        start=start,
        stop=stop,
        num=num,
        exposure_time=exposure_time,
        livefit=livefit,
        peak_stats=peak_stats,
        plot=plot,
        table=table,
        md=md,
    )

    result = livefit.result
    center = safe_param_value(result, "p_center")
    width = safe_param_value(result, "p_fwhm")
    if width is None and profile == "trapezoid":
        left = safe_param_value(result, "p_center1")
        right = safe_param_value(result, "p_center2")
        width = abs(right - left) if left is not None and right is not None else None
        center = (left + right) / 2.0 if left is not None and right is not None else None
    fit_success, fit_message = _fit_status(livefit, center, start, stop)

    return ScanResult(
        uid=uid,
        kind="peak",
        detector_field=y_name,
        motor_field=x_name,
        fit_success=fit_success,
        fit_message=fit_message,
        fit_center=center,
        com=getattr(peak_stats, "com", None),
        cen=getattr(peak_stats, "cen", None),
        width=width if width is not None else getattr(peak_stats, "fwhm", None),
        fit_result=result,
        peak_stats=peak_stats,
        livefit=livefit,
        extra={"profile": profile, "exposure_time": exposure_time},
    )


def valley_scan(
    motor: Any,
    start: float,
    stop: float,
    num: int = DEFAULT_NUM,
    exposure_time: float = DEFAULT_EXPOSURE_TIME,
    *,
    RE: Any | None = None,
    dets: Sequence[Any] | Any | None = None,
    detector_field: str | None = None,
    profile: ValleyProfile = DEFAULT_PROFILE,
    plot: bool = DEFAULT_PLOT,
    table: bool = DEFAULT_TABLE,
    update_every: int | None = DEFAULT_UPDATE_EVERY,
    md: Mapping[str, Any] | None = None,
) -> ScanResult:
    """Scan across a valley and return fit center, CEN, COM, and width.

    Defaults to a Gaussian valley model. Override with ``profile=...`` when
    needed.

    Examples
    --------
    Minimal:
        ``valley_scan(motor, -1.0, 1.0)``
    Extended:
        ``valley_scan(motor, -1.0, 1.0, 41, 0.2)``
    """
    refuse_identity_keys(md)
    resolved_RE = resolve_run_engine(RE)
    detectors = resolve_default_detector(dets)
    y_name = resolve_detector_field(detectors, detector_field)
    x_name = motor.name

    model = peak_or_valley_model(profile)
    livefit = _GuessingLiveFit(
        model,
        y_name,
        x_name,
        partial(peak_or_valley_init_guess, profile, invert=True),
        update_every=update_every,
    )
    peak_stats = PeakStats(x_name, y_name)
    uid = _run_scan(
        resolved_RE,
        kind="valley",
        dets=detectors,
        detector_field=y_name,
        motor=motor,
        start=start,
        stop=stop,
        num=num,
        exposure_time=exposure_time,
        livefit=livefit,
        peak_stats=peak_stats,
        plot=plot,
        table=table,
        md=md,
    )

    result = livefit.result
    center = safe_param_value(result, "p_center")
    width = safe_param_value(result, "p_fwhm")
    if width is None and profile == "trapezoid":
        left = safe_param_value(result, "p_center1")
        right = safe_param_value(result, "p_center2")
        width = abs(right - left) if left is not None and right is not None else None
        center = (left + right) / 2.0 if left is not None and right is not None else None
    fit_success, fit_message = _fit_status(livefit, center, start, stop)

    return ScanResult(
        uid=uid,
        kind="valley",
        detector_field=y_name,
        motor_field=x_name,
        fit_success=fit_success,
        fit_message=fit_message,
        fit_center=center,
        com=_dip_center_of_mass(livefit),
        cen=getattr(peak_stats, "cen", None),
        width=width if width is not None else getattr(peak_stats, "fwhm", None),
        fit_result=result,
        peak_stats=peak_stats,
        livefit=livefit,
        extra={"profile": profile, "exposure_time": exposure_time},
    )


def edge_scan(
    motor: Any,
    start: float,
    stop: float,
    num: int = DEFAULT_NUM,
    exposure_time: float = DEFAULT_EXPOSURE_TIME,
    *,
    RE: Any | None = None,
    dets: Sequence[Any] | Any | None = None,
    detector_field: str | None = None,
    direction: EdgeDirection = DEFAULT_EDGE_DIRECTION,
    form: EdgeForm = DEFAULT_EDGE_FORM,
    plot: bool = DEFAULT_PLOT,
    table: bool = DEFAULT_TABLE,
    update_every: int | None = DEFAULT_UPDATE_EVERY,
    md: Mapping[str, Any] | None = None,
) -> ScanResult:
    """Scan across an edge and return center and characteristic width.

    Uses a sigmoidal edge model (``StepModel``) by default.

    Examples
    --------
    Minimal:
        ``edge_scan(motor, -1.0, 1.0)``
    Extended:
        ``edge_scan(motor, -1.0, 1.0, 41, 0.2)``
    """
    refuse_identity_keys(md)
    resolved_RE = resolve_run_engine(RE)
    detectors = resolve_default_detector(dets)
    y_name = resolve_detector_field(detectors, detector_field)
    x_name = motor.name

    model = edge_model(form=form)
    livefit = _GuessingLiveFit(
        model, y_name, x_name, partial(edge_init_guess, direction=direction), update_every=update_every
    )
    uid = _run_scan(
        resolved_RE,
        kind="edge",
        dets=detectors,
        detector_field=y_name,
        motor=motor,
        start=start,
        stop=stop,
        num=num,
        exposure_time=exposure_time,
        livefit=livefit,
        peak_stats=None,
        plot=plot,
        table=table,
        md=md,
    )

    result = livefit.result
    center = safe_param_value(result, "edge_center")
    sigma = safe_param_value(result, "edge_sigma")
    fit_success, fit_message = _fit_status(livefit, center, start, stop)

    return ScanResult(
        uid=uid,
        kind="edge",
        detector_field=y_name,
        motor_field=x_name,
        fit_success=fit_success,
        fit_message=fit_message,
        fit_center=center,
        com=center,
        cen=center,
        width=abs(sigma) if sigma is not None else None,
        fit_result=result,
        peak_stats=None,
        livefit=livefit,
        extra={"direction": direction, "form": form, "exposure_time": exposure_time},
    )


def capillary_scan(
    motor: Any,
    start: float,
    stop: float,
    num: int = DEFAULT_NUM,
    exposure_time: float = DEFAULT_EXPOSURE_TIME,
    *,
    RE: Any | None = None,
    dets: Sequence[Any] | Any | None = None,
    detector_field: str | None = None,
    plot: bool = DEFAULT_PLOT,
    table: bool = DEFAULT_TABLE,
    update_every: int | None = DEFAULT_UPDATE_EVERY,
    md: Mapping[str, Any] | None = None,
) -> ScanResult:
    """Scan across a capillary profile and return fitted mid-center and width.

    Examples
    --------
    Minimal:
        ``capillary_scan(motor, -1.0, 1.0)``
    Extended:
        ``capillary_scan(motor, -1.0, 1.0, 61, 0.2)``
    """
    refuse_identity_keys(md)
    resolved_RE = resolve_run_engine(RE)
    detectors = resolve_default_detector(dets)
    y_name = resolve_detector_field(detectors, detector_field)
    x_name = motor.name

    model = capillary_model()
    livefit = _GuessingLiveFit(model, y_name, x_name, capillary_init_guess, update_every=update_every)
    uid = _run_scan(
        resolved_RE,
        kind="capillary",
        dets=detectors,
        detector_field=y_name,
        motor=motor,
        start=start,
        stop=stop,
        num=num,
        exposure_time=exposure_time,
        livefit=livefit,
        peak_stats=None,
        plot=plot,
        table=table,
        md=md,
    )

    result = livefit.result
    left = safe_param_value(result, "cap_center1")
    right = safe_param_value(result, "cap_center2")
    mid_center = safe_param_value(result, "mid_center")

    width = abs(right - left) if left is not None and right is not None else None
    fit_success, fit_message = _fit_status(livefit, mid_center, start, stop)

    return ScanResult(
        uid=uid,
        kind="capillary",
        detector_field=y_name,
        motor_field=x_name,
        fit_success=fit_success,
        fit_message=fit_message,
        fit_center=mid_center,
        com=mid_center,
        cen=mid_center,
        width=width,
        fit_result=result,
        peak_stats=None,
        livefit=livefit,
        extra={
            "left_center": left,
            "right_center": right,
            "mid_center": mid_center,
            "exposure_time": exposure_time,
        },
    )
