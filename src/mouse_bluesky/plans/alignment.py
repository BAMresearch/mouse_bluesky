"""Plans that set up the instrument for an alignment scan and end the alignment."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from bluesky import preprocessors as bpp

from mouse_bluesky.devices.eiger import DIRECT_BEAM_ROI, ad_configure_exposure, ad_configure_roi
from mouse_bluesky.settings import Settings

from .configure import apply_config
from .public import _resolve_optional_device
from .shutter import close_shutter_best_effort, set_shutter
from .source import CU_SOURCE, MO_SOURCE, SourceSettings, check_source_power, source_settings_for_config_id

DEFAULT_ALIGNMENT_CONFIG_ID = 123


def _close_shutters(generator: object, source: SourceSettings, *, namespace: Mapping[str, object] | None) -> Iterator:
    """Close both shutters; only the one of ``source`` must confirm."""
    yield from set_shutter(generator.shutter, 0)

    other_source = MO_SOURCE if source is CU_SOURCE else CU_SOURCE
    try:
        other = _resolve_optional_device(None, name=other_source.generator_name, namespace=namespace)
    except ValueError as exc:
        print(f"Warning: {exc}")
        return
    yield from close_shutter_best_effort(other.shutter, other_source.generator_name)


def _default_config_root() -> str:
    return Settings.from_env().config_root.as_posix()


def prepare_alignment(
    config_id: int = DEFAULT_ALIGNMENT_CONFIG_ID,
    *,
    exposure_time: float = 1.0,
    roi: tuple[int, int, int, int] = DIRECT_BEAM_ROI,
    config_root: str | None = None,
    namespace: Mapping[str, object] | None = None,
) -> Iterator:
    """Set up the instrument for an alignment scan and leave the shutter open.

    ``config_id`` selects the source as everywhere else: an odd first digit is
    Cu, an even one is Mo. ``roi`` is the detector region that the scans plot, as
    (min x, min y, size x, size y) in pixels. ``config_root`` defaults to
    ``MOUSE_CONFIG_ROOT``. The y/z sample stage does not move.

    The plan:
    1. Requires at least 90% of nominal source power, before changing anything.
    2. Closes the shutters of both sources. Only the selected one must confirm.
    3. Applies the configuration with the beamstop out (see ``apply_config``).
    4. Sets the detector exposure time and region.
    5. Opens the selected source's shutter.

    If opening fails, or the plan is aborted or stopped while opening, the
    shutter is sent one best-effort close. Pausing leaves it as it is, and halt
    skips the close. Nothing closes it after the plan has finished: end the
    alignment with ``finish_alignment``.
    """
    source = source_settings_for_config_id(config_id)
    generator = _resolve_optional_device(None, name=source.generator_name, namespace=namespace)
    eiger = _resolve_optional_device(None, name="eiger", namespace=namespace)

    yield from check_source_power(generator, source)
    yield from _close_shutters(generator, source, namespace=namespace)

    yield from apply_config(
        config_id=config_id,
        config_root=_default_config_root() if config_root is None else config_root,
        beam_stop_out=True,
        namespace=namespace,
    )
    yield from ad_configure_exposure(eiger, exposure_time=exposure_time)
    yield from ad_configure_roi(eiger, roi)

    def close_shutter(exc):
        yield from close_shutter_best_effort(generator.shutter, source.generator_name)

    yield from bpp.contingency_wrapper(set_shutter(generator.shutter, 1), except_plan=close_shutter)
    print(
        f"Ready for an alignment scan: configuration {config_id}, beamstop out, {source.generator_name} shutter OPEN."
    )


def finish_alignment(
    config_id: int = DEFAULT_ALIGNMENT_CONFIG_ID,
    *,
    config_root: str | None = None,
    namespace: Mapping[str, object] | None = None,
) -> Iterator:
    """End an alignment: close the shutters and bring the beamstop back.

    Use the ``config_id`` that was given to ``prepare_alignment``, because the
    shutter of its source must confirm that it is closed. If it does not, the
    plan fails before anything moves. The configuration is then applied again,
    which puts the beamstop at its position. The detector exposure time and
    region stay as they are, and the y/z sample stage does not move.
    """
    source = source_settings_for_config_id(config_id)
    generator = _resolve_optional_device(None, name=source.generator_name, namespace=namespace)

    yield from _close_shutters(generator, source, namespace=namespace)
    yield from apply_config(
        config_id=config_id,
        config_root=_default_config_root() if config_root is None else config_root,
        namespace=namespace,
    )
    print(f"Alignment finished: configuration {config_id}, beamstop in, {source.generator_name} shutter closed.")
